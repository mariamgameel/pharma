//! The window around the pharmacy's hosted till: which address it opens, and keeping it there.
//!
//! The till's page may print to a network printer and nothing else. The commands below are for the
//! app's own start page (capabilities/start.json).
//!
//! It also behaves like a till: full screen, started with Windows, the customer display on the second screen.

use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::Mutex;

use tauri::ipc::CapabilityBuilder;
use serde::{Deserialize, Serialize};
use tauri::menu::{CheckMenuItem, CheckMenuItemBuilder, MenuBuilder, MenuItemBuilder, SubmenuBuilder};
use tauri::webview::{NewWindowFeatures, NewWindowResponse, WebviewWindowBuilder};
use tauri::{AppHandle, Manager, PhysicalPosition, State, Url, WebviewUrl, WebviewWindow, WindowEvent, Wry};

use crate::update;

const START_HOST: &str = "tauri.localhost";

/// Must stay the product name: the uninstaller removes the start-up entry with that name.
const START_UP_NAME: &str = "Nexus PharmaOS POS";

#[derive(Default, Serialize, Deserialize)]
#[serde(default)]
struct Settings {
    /// Empty until the till was reached once.
    address: Option<String>,
    full_screen: bool,
    /// The last update that was started, so one that fails is not started again at every start.
    tried_update: Option<String>,
}

pub struct Till {
    settings: Mutex<Settings>,
    full_screen_item: CheckMenuItem<Wry>,
    start_up_item: CheckMenuItem<Wry>,
}

/// Turns what the person typed into the till's address. The error is a code the start page explains.
fn parse_address(text: &str) -> Result<Url, &'static str> {
    let text = text.trim();
    let full = if text.contains("://") { text.to_string() } else { format!("https://{text}") };
    let mut url = Url::parse(&full).map_err(|_| "invalid")?;
    let host = url.host_str().unwrap_or_default().to_string();
    // Plain names only: the address also becomes a permission pattern, where * and the like match other sites.
    let plain = !host.is_empty() && host.chars().all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-'));
    if !plain || host == START_HOST || !url.username().is_empty() || url.password().is_some() {
        return Err("invalid");
    }
    // Plain http only for a till on this computer, for testing.
    let this_computer = host == "localhost" || host == "127.0.0.1";
    if url.scheme() != "https" && !(url.scheme() == "http" && this_computer) {
        return Err("not_https");
    }
    url.set_path("/");
    url.set_query(None);
    url.set_fragment(None);
    Ok(url)
}

fn is_start_page(url: &Url) -> bool {
    url.scheme() == "tauri" || url.host_str() == Some(START_HOST)
}

/// The till's own pages, its downloads (blob:) and the empty windows it prints labels from.
fn belongs_to_till(url: &Url, till: Option<&Url>) -> bool {
    url.as_str() == "about:blank" || till.is_some_and(|t| t.origin() == url.origin())
}

/// Lets the till at this address print to network printers, from the main window only.
fn allow_printing(app: &AppHandle, till: &Url) -> tauri::Result<()> {
    app.add_capability(
        CapabilityBuilder::new("till-printing")
            .local(false)
            .remote(format!("{till}*"))
            .window("main")
            .permission("allow-print-escpos-lan"),
    )
}

fn open_in_browser(url: &Url) {
    if matches!(url.scheme(), "https" | "http" | "mailto" | "tel") {
        let _ = tauri_plugin_opener::open_url(url.as_str(), None::<&str>);
    }
}

fn settings_file(app: &AppHandle) -> tauri::Result<PathBuf> {
    Ok(app.path().app_config_dir()?.join("settings.json"))
}

fn load_settings(app: &AppHandle) -> Settings {
    let text = settings_file(app).ok().and_then(|file| fs::read_to_string(file).ok());
    text.and_then(|t| serde_json::from_str(&t).ok()).unwrap_or_default()
}

/// Written beside the old file and then swapped in, so a power cut can't leave half a file.
fn save_settings(app: &AppHandle, settings: &Settings) -> tauri::Result<()> {
    let file = settings_file(app)?;
    let new = file.with_extension("new");
    fs::create_dir_all(app.path().app_config_dir()?)?;
    fs::write(&new, serde_json::to_string_pretty(settings)?)?;
    Ok(fs::rename(new, file)?)
}

fn address_of(settings: &Settings) -> Option<Url> {
    parse_address(settings.address.as_deref()?).ok()
}

fn current(app: &AppHandle) -> Option<Url> {
    address_of(&app.state::<Till>().settings.lock().unwrap())
}

pub fn remember_update(app: &AppHandle, version: &str) {
    let mut settings = load_settings(app);
    settings.tried_update = Some(version.to_string());
    let _ = save_settings(app, &settings);
}

/// The entry that starts the app with Windows, for this Windows user only.
fn start_up() -> Option<auto_launch::AutoLaunch> {
    auto_launch::AutoLaunchBuilder::new()
        .set_app_name(START_UP_NAME)
        .set_app_path(std::env::current_exe().ok()?.to_str()?)
        .set_windows_enable_mode(auto_launch::WindowsEnableMode::CurrentUser)
        .build()
        .ok()
}

fn starts_with_windows() -> bool {
    start_up().is_some_and(|s| s.is_enabled().unwrap_or(false))
}

/// The tick in the menu shows what Windows really has, also when the change was refused.
fn set_start_with_windows(app: &AppHandle, on: bool) {
    if let Some(entry) = start_up() {
        let _ = if on { entry.enable() } else { entry.disable() };
    }
    let _ = app.state::<Till>().start_up_item.set_checked(starts_with_windows());
}

fn set_full_screen(app: &AppHandle, window: &WebviewWindow, on: bool) {
    let till = app.state::<Till>();
    let _ = window.set_fullscreen(on);
    let _ = till.full_screen_item.set_checked(on);
    let mut settings = till.settings.lock().unwrap();
    settings.full_screen = on;
    let _ = save_settings(app, &settings);
}

#[tauri::command]
pub fn current_address(till: State<Till>) -> Option<String> {
    address_of(&till.settings.lock().unwrap()).map(String::from)
}

#[tauri::command]
pub fn check_address(text: String) -> Result<String, &'static str> {
    parse_address(&text).map(String::from)
}

/// Remembers the address and opens it. The start page calls this only after the till answered.
#[tauri::command]
pub fn open_till(app: AppHandle, window: WebviewWindow, text: String) -> Result<(), &'static str> {
    let url = parse_address(&text)?;
    allow_printing(&app, &url).map_err(|_| "not_opened")?;
    let first_time = current(&app).is_none();
    {
        let till = app.state::<Till>();
        let mut settings = till.settings.lock().unwrap();
        let old = settings.address.replace(url.to_string());
        if save_settings(&app, &settings).is_err() {
            settings.address = old;
            return Err("not_saved");
        }
    }
    if first_time {
        // This computer is now a till. Both can be switched off in the menu.
        set_full_screen(&app, &window, true);
        set_start_with_windows(&app, true);
    }
    window.navigate(url).map_err(|_| "not_opened")
}

/// The customer display's screen: the first one that is not the till's own.
fn other_screen(screens: &[PhysicalPosition<i32>], own: PhysicalPosition<i32>) -> Option<PhysicalPosition<f64>> {
    screens.iter().find(|s| **s != own).map(|s| s.cast())
}

fn is_customer_display(url: &Url) -> bool {
    url.query_pairs().any(|(name, value)| name == "cfd" && value == "1")
}

/// Full screen on the second screen. With one screen it stays an ordinary window.
fn show_to_customer(app: &AppHandle, display: &WebviewWindow) {
    let Some(main) = app.get_webview_window("main") else { return };
    let (Ok(Some(own)), Ok(all)) = (main.current_monitor(), main.available_monitors()) else { return };
    let screens: Vec<_> = all.iter().map(|m| *m.position()).collect();
    if let Some(screen) = other_screen(&screens, *own.position()) {
        let _ = display.set_fullscreen_on_monitor(screen);
        let _ = main.set_focus(); // so the scanner keeps typing into the till
    }
}

/// Starting the app again brings this window forward instead.
pub fn show_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

/// True for the till's own pages. Anything else goes to the normal browser instead.
fn stay_on_till(app: &AppHandle, url: &Url) -> bool {
    let stay = belongs_to_till(url, current(app).as_ref());
    if !stay {
        open_in_browser(url);
    }
    stay
}

/// The customer display and the label printouts. They are windows of this app, so they close with it.
fn new_window(app: &AppHandle, url: &Url, features: NewWindowFeatures) -> NewWindowResponse<Wry> {
    static COUNT: AtomicU32 = AtomicU32::new(0);
    if !stay_on_till(app, url) {
        return NewWindowResponse::Deny;
    }
    let label = format!("till-{}", COUNT.fetch_add(1, Ordering::Relaxed));
    let (for_pages, for_windows) = (app.clone(), app.clone());
    let blank = WebviewUrl::External(Url::parse("about:blank").expect("a fixed address"));
    WebviewWindowBuilder::new(app, label, blank)
        .title("Nexus PharmaOS")
        .window_features(features)
        .on_navigation(move |url| stay_on_till(&for_pages, url))
        .on_new_window(move |url, _| {
            stay_on_till(&for_windows, &url);
            NewWindowResponse::Deny
        })
        .build()
        .map_or(NewWindowResponse::Deny, |window| {
            if is_customer_display(url) {
                show_to_customer(app, &window);
            }
            NewWindowResponse::Create { window }
        })
}

/// Looks for an update first, then opens the till. Without a saved address there is nowhere to look.
pub fn start(app: &AppHandle) -> tauri::Result<()> {
    let settings = load_settings(app);
    let Some(address) = address_of(&settings) else { return open_window(app) };
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        update::at_start(&app, &address, settings.tried_update.as_deref()).await;
        if open_window(&app).is_err() {
            app.exit(1);
        }
        update::hide_progress(&app);
    });
    Ok(())
}

fn open_window(app: &AppHandle) -> tauri::Result<()> {
    let handle = app;
    let settings = load_settings(handle);
    let address = address_of(&settings);
    let full_screen = address.is_some() && settings.full_screen;
    if let Some(till) = &address {
        allow_printing(handle, till)?;
    }

    let open = MenuItemBuilder::with_id("open", "فتح نقطة البيع / Reload till").build(app)?;
    let change = MenuItemBuilder::with_id("change", "تغيير العنوان / Change address…").build(app)?;
    let full_screen_item =
        CheckMenuItemBuilder::with_id("full_screen", "ملء الشاشة / Full screen").checked(full_screen).build(app)?;
    let start_up_item = CheckMenuItemBuilder::with_id("start_up", "التشغيل مع ويندوز / Start with Windows")
        .checked(starts_with_windows())
        .build(app)?;
    let update_item = MenuItemBuilder::with_id("update", update::menu_text(app)).build(app)?;
    let exit = MenuItemBuilder::with_id("exit", "إغلاق / Exit").build(app)?;
    let till_menu = SubmenuBuilder::new(app, "نقطة البيع / Till")
        .items(&[&open, &change])
        .separator()
        .items(&[&full_screen_item, &start_up_item])
        .separator()
        .items(&[&update_item, &exit])
        .build()?;
    let menu = MenuBuilder::new(app).item(&till_menu).build()?;
    app.manage(Till { settings: Mutex::new(settings), full_screen_item, start_up_item });

    let (for_pages, for_windows) = (handle.clone(), handle.clone());
    let first_page = address.map_or(WebviewUrl::App("index.html".into()), WebviewUrl::External);
    let window = WebviewWindowBuilder::new(app, "main", first_page)
        .title("Nexus PharmaOS")
        .inner_size(1280.0, 800.0)
        .fullscreen(full_screen)
        .menu(menu)
        .on_navigation(move |url| is_start_page(url) || stay_on_till(&for_pages, url))
        .on_new_window(move |url, features| new_window(&for_windows, &url, features))
        .build()?;

    let app_handle = handle.clone();
    window.on_window_event(move |event| {
        if matches!(event, WindowEvent::Destroyed) {
            app_handle.exit(0);
        }
    });

    let page = window.clone();
    window.on_menu_event(move |window, event| {
        let app = window.app_handle();
        let start = if cfg!(windows) { "http://tauri.localhost/" } else { "tauri://localhost/" };
        let start = Url::parse(start).expect("a fixed address");
        let _ = match event.id().as_ref() {
            "open" => page.navigate(current(app).unwrap_or(start)),
            "change" => page.navigate(start),
            "full_screen" => Ok(set_full_screen(app, &page, !page.is_fullscreen().unwrap_or(false))),
            "start_up" => Ok(set_start_with_windows(app, !starts_with_windows())),
            "update" => {
                tauri::async_runtime::spawn(update::from_menu(app.clone(), current(app), update_item.clone()));
                Ok(())
            }
            "exit" => page.close(),
            _ => Ok(()),
        };
    });
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parsed(text: &str) -> Result<String, &'static str> {
        parse_address(text).map(String::from)
    }

    #[test]
    fn keeps_only_the_site_and_adds_https() {
        assert_eq!(parsed(" till.example.com "), Ok("https://till.example.com/".into()));
        assert_eq!(parsed("https://till.example.com/a?b=1#c"), Ok("https://till.example.com/".into()));
        assert_eq!(parsed("till.example.com:8443"), Ok("https://till.example.com:8443/".into()));
    }

    #[test]
    fn plain_http_only_on_this_computer() {
        assert_eq!(parsed("http://till.example.com"), Err("not_https"));
        assert_eq!(parsed("http://192.168.1.5"), Err("not_https"));
        assert_eq!(parsed("http://localhost.example.com"), Err("not_https"));
        assert_eq!(parsed("file:///C:/x"), Err("invalid"));
        assert_eq!(parsed("http://127.0.0.1:5175"), Ok("http://127.0.0.1:5175/".into()));
    }

    #[test]
    fn refuses_what_is_not_an_address() {
        for text in ["", "   ", "my till", "https://user:pw@till.example.com", "http://tauri.localhost", "https://*.example.com", "https://*", "https://till(.*).com", "https://[::1]"] {
            assert_eq!(parsed(text), Err("invalid"), "{text}");
        }
    }

    #[test]
    fn stays_on_the_till() {
        let till = parse_address("till.example.com").unwrap();
        let stays = |url: &str| belongs_to_till(&Url::parse(url).unwrap(), Some(&till));
        assert!(stays("https://till.example.com/?cfd=1"));
        assert!(stays("blob:https://till.example.com/1234"));
        assert!(stays("about:blank"));
        for other in ["https://example.com/", "http://till.example.com/", "https://till.example.com.evil.test/", "data:text/html,x", "file:///C:/x"] {
            assert!(!stays(other), "{other}");
        }
        assert!(!belongs_to_till(&till, None));
    }

    #[test]
    fn customer_display_goes_to_the_other_screen() {
        let at = |x, y| PhysicalPosition::new(x, y);
        let to = |x: f64, y: f64| Some(PhysicalPosition::new(x, y));
        assert_eq!(other_screen(&[at(0, 0)], at(0, 0)), None);
        assert_eq!(other_screen(&[at(0, 0), at(1920, 0)], at(0, 0)), to(1920.0, 0.0));
        assert_eq!(other_screen(&[at(0, 0), at(-1280, 40)], at(-1280, 40)), to(0.0, 0.0));
        let display = |url: &str| is_customer_display(&Url::parse(url).unwrap());
        assert!(display("https://till.example.com/?cfd=1"));
        assert!(!display("about:blank") && !display("https://till.example.com/?cfd=0"));
    }

    #[test]
    fn a_damaged_settings_file_asks_for_the_address_again() {
        let address = |text: &str| address_of(&serde_json::from_str::<Settings>(text).unwrap_or_default());
        assert_eq!(address(r#"{"address":"https://till.example.com/"}"#).unwrap().as_str(), "https://till.example.com/");
        for text in ["", "{", "{}", r#"{"address":"http://evil.test"}"#, r#"{"address":5}"#] {
            assert!(address(text).is_none(), "{text}");
        }
    }
}
