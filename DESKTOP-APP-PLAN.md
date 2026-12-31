# Desktop app plan (Windows)

Status: steps 1 to 5 are built. In step 5, the update key and the code-signing certificate are left for the owner. Still to check on real equipment: a network printer, a second screen, and USB or COM printers. It was tested on one Windows 11 PC with a local test till and a simulated printer, not yet with a real `https` address. Step 6 is not started.

## Decision

The desktop app is a **thin Windows window around the hosted till** (`https://TILL_DOMAIN`), made with Tauri 2. It is not a second till.

| | Window around the hosted till (chosen) | Till packed inside the app |
| :--- | :--- | :--- |
| Till updates | Arrive with the server, for browser and desktop together | A new installer for every change |
| Calls to the back office | Same address, as today | Needs cross-site access opened on the server |
| Works offline | Yes, after the first opening (service worker + IndexedDB) | Yes, from the first opening |
| Tills connected with a code | Works as it is | Works, with changes |

It still needs the server (see `HOSTING.md`). The desktop app does not replace ERPNext or MariaDB.

## What it adds over the installed web app

- Printing straight to network receipt printers (port 9100) and opening the cash drawer, with no print window. The till and `src-tauri/src/main.rs` already contain this.
- Starts with Windows, full screen, one window only.
- Its own icon and installer.

If a pharmacy doesn't need these, the web app installed from Chrome or Edge is enough.

## Steps

### 1. Make it build (done)
- Added `src-tauri/build.rs`, the icons, a start page and the Tauri command-line tool.
- To build: `npm run desktop:build` in `pos-app`. It needs Rust and the Visual Studio C++ build tools. The installer is written to `pos-app/src-tauri/target/release/bundle/nsis/`.
- If the download of NSIS times out, run it again.

### 2. Open the pharmacy's own till (done)
- The first start asks for the till's address and remembers it once the till answers. Only `https` is accepted, except for a till on the same computer (`http://localhost`), for testing.
- The menu **نقطة البيع / Till** reloads the till or changes the address. Sales not sent yet stay with the old address, so let the till send them first.
- The app stays on that address; other links open in the normal browser. The customer display and label windows close with the app.
- Still to check: a real `https` address.

### 3. Allow printing, and nothing else (done, except for a real printer)
- The till at the saved address may print to network printers, from the main window only. It can't use any other command of the app, and neither can other sites or the customer display.
- Limits: private network addresses, ports 9100 to 9102, 256 KB for one receipt.
- Printing runs in the background, so a printer that is off doesn't freeze the window. The cashier gets a message after about 5 seconds.
- To set up: the printer settings button on the till, **LAN thermal printer**, the printer's IP address, then **Print a test**. The drawer opens only when **Print after every sale** is also on.
- Still to check on a real printer: the Arabic receipt, scanning its QR code, the cut, the drawer, and running out of paper.

### 4. Behave like a till (done, except for a real second screen)
- **One window:** starting the app again brings the open window forward.
- **Full screen** and **Start with Windows** are switched on when the till's address is first saved. Both can be switched off in the **نقطة البيع / Till** menu, which stays visible in full screen and also has **Exit**. The uninstaller is set to remove the start-up entry.
- **Customer display:** the CFD button opens it full screen on the second screen. With one screen it is an ordinary window.

What works inside the app:

| | |
| :--- | :--- |
| Receipts on this computer's printer, prescription labels | Yes. Windows' print screen opens each time. |
| Saving files | Yes, to Downloads |
| USB and COM printers | The list to choose from opens. Not tried with a real printer. |
| Scanning with the camera | Not supported: Windows doesn't offer it to web pages. Use a barcode scanner. |
| Alerts when the app is closed | Not tried |

- Still to check: a computer with two screens, and restarting Windows.

### 5. Install and update (built; needs your key and certificate)

**How it updates:** when the app starts, it asks the till's own server (`https://TILL_DOMAIN/desktop/`) for a new version, for at most 3 seconds. If there is one, it shows "Updating", installs it and opens again. It never updates by itself during a sale. **Check for updates** in the menu looks at any time and installs at once. The app refuses an update that is damaged, not signed with your key, or older than it claims, and then opens the till as usual. An update whose installation failed is tried again only from the menu.

**Do once, before the first real installer**

1. Make the update key with `npm run desktop:key` in `pos-app`, and choose a password for it. Copy the private key to a safe place outside this computer. **If the key or its password is lost, every computer needs a new installer by hand.**
2. Buy a code-signing certificate in the company's name and connect it to this PC, so that it appears in the Windows certificate list. A cloud signing service needs its own signing command instead: pass it with `--config`.
3. Set `NEXUS_SIGN_THUMBPRINT` to the certificate's thumbprint.

**For every new version**

1. Run `npm run desktop:release -- 0.2.0` in `pos-app`, with a higher number each time. It asks for the key's password.
2. Copy the contents of `desktop-updates` to the same folder on the server: the `.exe` first, `latest.json` last.
3. A new computer installs from the address that the command prints. The others update at their next start.

`npm run desktop:build` makes an installer without the update key, so it never updates itself. Use it for testing only.

- Tested with a throwaway key and certificate: install, update at start and from the menu, damaged and disguised updates, starting without the server, and uninstall. A silent uninstall kept the till's data.
- WebView2 is downloaded during installation when it is missing, so that computer needs internet. Not tested yet.
- Still to check: a clean Windows 10 PC and a clean Windows 11 PC, with the real certificate.

### 6. Trial
- One till, one branch, one week, next to a browser till. Compare sales, cash and receipts at each shift close.

## Moving a computer from the browser to the desktop app

The two don't share stored data. On that computer:

1. Let the browser till send everything and close the shift.
2. In the back office, open the till in POS Device Registry and press **Connect a computer**.
3. Type the code in the desktop app. The browser till stops working by itself.

## Order

The server must be online over https first (`HOSTING.md`), because steps 2 to 6 need a real till address. Step 1 can be done at any time.

## Needed from you

- The till's address (domain).
- The model of the receipt printer, and one to test with.
- The Windows versions on the cashier computers.
- A code-signing certificate, before giving the installer to branches.
