//! Automatic updates of the app itself, from the till's own server: `<till address>/desktop/`.
//!
//! They are looked for when the app starts, before anyone sells, or from the menu. Every update must be signed with the
//! pharmacy's own update key, for exactly the version it says it is. scripts/desktop-release.mjs makes them.

use std::time::Duration;

use tauri::menu::MenuItem;
use tauri::webview::WebviewWindowBuilder;
use tauri::{AppHandle, Manager, Url, WebviewUrl, WebviewWindow, Wry};
use tauri_plugin_updater::{Update, UpdaterExt};

use crate::till;

/// Kept short: without internet the till must still open quickly.
const CHECK_TIME: Duration = Duration::from_secs(3);
const DOWNLOAD_TIME: Duration = Duration::from_secs(120);

/// Off until the app was built with an update key.
fn has_update_key(app: &AppHandle) -> bool {
    let updater = app.config().plugins.0.get("updater");
    updater.and_then(|u| u.get("pubkey")).and_then(|k| k.as_str()).is_some_and(|k| !k.is_empty())
}

/// The installer beside latest.json, so it always comes from the till's own server, whatever the file says.
fn beside(list: &Url, announced: &Url) -> Option<Url> {
    let name = announced.path_segments()?.next_back().filter(|n| n.ends_with(".exe"))?;
    list.join(&format!("./{name}")).ok()
}

async fn find(app: &AppHandle, till: &Url) -> Result<Option<Update>, String> {
    let list = till.join("desktop/latest.json").map_err(|e| e.to_string())?;
    let updater = app.updater_builder().endpoints(vec![list.clone()]).map_err(|e| e.to_string())?.timeout(CHECK_TIME);
    let found = updater.build().map_err(|e| e.to_string())?.check().await.map_err(|e| e.to_string())?;
    let Some(mut update) = found else { return Ok(None) };
    update.download_url = beside(&list, &update.download_url).ok_or("no installer in latest.json")?;
    update.timeout = Some(DOWNLOAD_TIME);
    Ok(Some(update))
}

fn show_progress(app: &AppHandle) -> tauri::Result<WebviewWindow> {
    WebviewWindowBuilder::new(app, "update", WebviewUrl::App("update.html".into()))
        .title("Nexus PharmaOS")
        .inner_size(480.0, 260.0)
        .center()
        .resizable(false)
        .build()
}

/// Closes the progress window after a failed update. At start-up only once the till is open: without any window the app ends.
pub fn hide_progress(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("update") {
        let _ = window.destroy();
    }
}

/// Ends the app when it works: the installer replaces it and starts it again. Returns only when something failed.
async fn install(app: &AppHandle, update: Update) {
    let _ = show_progress(app);
    if let Ok(installer) = update.download(|_, _| {}, || {}).await {
        till::remember_update(app, &update.version);
        let _ = update.install(installer);
    }
}

/// Before the till opens. A version that was tried already is left alone, so a failing installer can't loop.
pub async fn at_start(app: &AppHandle, till: &Url, tried: Option<&str>) {
    if !has_update_key(app) {
        return;
    }
    if let Ok(Some(update)) = find(app, till).await {
        if tried != Some(update.version.as_str()) {
            install(app, update).await;
        }
    }
}

pub fn menu_text(app: &AppHandle) -> String {
    format!("البحث عن تحديث / Check for updates ({})", app.package_info().version)
}

/// From the menu. The answer is shown in the menu itself.
pub async fn from_menu(app: AppHandle, till: Option<Url>, item: MenuItem<Wry>) {
    let found = match till {
        Some(till) if has_update_key(&app) => find(&app, &till).await,
        _ => Err("updates are not set up".into()),
    };
    let version = &app.package_info().version;
    let answer = match found {
        Ok(None) => format!("لا يوجد تحديث / Up to date ({version})"),
        Ok(Some(update)) => {
            install(&app, update).await;
            hide_progress(&app);
            format!("تعذر التحديث / Update failed ({version})")
        }
        Err(_) => format!("تعذر البحث عن تحديث / Could not check for updates ({version})"),
    };
    let _ = item.set_text(answer);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_installer_comes_from_the_tills_own_server() {
        let list = Url::parse("https://till.example.com/desktop/latest.json").unwrap();
        let from = |url: &str| beside(&list, &Url::parse(url).unwrap()).map(String::from);
        assert_eq!(from("https://evil.test/x/setup-0.2.0.exe").unwrap(), "https://till.example.com/desktop/setup-0.2.0.exe");
        assert_eq!(from("https://evil.test/a:b.exe").unwrap(), "https://till.example.com/desktop/a:b.exe");
        assert_eq!(from("https://evil.test/setup.msi"), None);
        assert_eq!(from("https://evil.test/"), None);
    }
}
