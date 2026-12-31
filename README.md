# Nexus PharmaOS — Complete Phases 1, 2 & 3 Workspace

Full-stack Pharmacy Management System built on **Frappe v15 + ERPNext v15** with cleanly separated country compliance microservices, AI analytics, and an offline-first POS/Owner workspace.

## Services & Apps

| Folder | Port | Phase | Purpose |
| :--- | :---: | :---: | :--- |
| `frappe/` & `erpnext/` | `8080` | Base | Official **v15** framework & ERP core (GL, Stock/FEFO, Purchasing, Multi-Warehouse, RBAC) |
| `nexus_pharmacy/` | `8080` | 1–3 | Custom Frappe v15 app: Drug catalog + EDA importer, Rx & Controlled Register, Quarantine returns, Stock counts, Branch transfers, Insurance/TPA, Cold-chain, Delivery/WhatsApp bot, Loyalty + Saudi PDPL guard, Daftra/Qoyod/Odoo exports, DDI reference aid, Partial fills, EPTTS, Courier/Distributor APIs, Signed Webhooks, Reports |
| `pos-app/` | `5173` | 1–3 | Offline-first React/TS PWA + IndexedDB + Tauri v2 desktop wrapper (Arabic RTL / English / German): Cashier POS, Owner Dashboard, Quarantine Queue, Stock Count, EDA Price Import, Delivery Queue, AI Insights + Data Assistant, OTC Self-Checkout Kiosk, ESC/POS QR + Arabic `GS v 0` raster printing |
| `eta-service/` | `8010` | 1 | **Egypt Compliance:** ETA e-Receipt v1.2 canonical UUID chain, QR URL, 24h deadline guard, SQLite queue, OAuth2 client |
| `saudi-service/` | `8020` | 2 | **Saudi Compliance:** ZATCA Phase 2 (UBL 2.1 XML, ICV/PIH chain, TLV QR), SFDA RSD pack track-and-trace + 6-month shortage notices, NPHIES HL7 FHIR R4 |
| `ai-service/` | `8030` | 2–3 | **AI Analytics Premium Tier:** Pseudonymized Customer 360 / RFM / CLV, consent-gated segments, basket bundles, demand forecast + MAPE, smart reorder, refill dates, expiry transfer alerts, cashier anomaly detection, Arabic/English AI Data Assistant (zero medical advice) |
| `eu-service/` | `8040` | 3 | **EU / Germany Compliance:** FMD / securPharm (Art. 25/29/30), KassenSichV Cloud TSE signing, XRechnung (EN 16931) XML generate & parse, DATEV Buchungsstapel CSV |

## Quick Start

### Run Offline POS & All 8 Tabs Immediately on Windows (No Docker Needed)
```powershell
cd pos-app
npm install
$env:VITE_ENABLE_DEV_AUTH = "1"
npm run dev
```
Open `http://localhost:5173` (this development mode shows sample data and has one built-in user, PIN `4829`; Demo Customer Phone: `01012345678`).

### Run the Entire Stack Together (Requires Docker Desktop)
Create the passwords and keys first (Git Bash). It fills in what is missing in `.env` and keeps what is there:
```bash
bash setup-env.sh
```
If you already have a database from an earlier version, put its real passwords in `.env` **before** running this (names in `.env.example`): a new password there does not change the database's own. Then:
```powershell
docker compose up -d --build
```
If a tax service then keeps restarting with "readonly database", its data is from an older version. Run this once for each (`eta-service`, `saudi-service`, `eu-service`): `docker compose run --rm --no-deps -u 0 --entrypoint chown eta-service -R appuser:appuser /data`, then `docker compose restart`.

The first start installs ERPNext and takes a few minutes. Then create the demo pharmacy (Git Bash). It prints a code: type it on the till to connect it:
```bash
bash setup-demo.sh
```
- Till: `http://127.0.0.1:5173`
- Back office: `http://127.0.0.1:8080` (user `Administrator`; the password is `ERPNEXT_ADMIN_PASSWORD` in `.env`).
- Web shop: `http://127.0.0.1:5174`. To put the shop and the tills online, follow `HOSTING.md`; don't publish 5173 or 5174 in any other way.
- Keep a private copy of `.env`. Without `SAUDI_PHI_ENCRYPTION_KEY`, stored claims can't be read again.
- Stored customer data on a till is encrypted only when the till is opened over HTTPS or at `localhost`/`127.0.0.1`; browsers don't offer encryption on other plain `http://` addresses.
- Only the Docker till sends sales to the back office; `npm run dev` keeps them on the device.
- Pharmacists record prescriptions on the till under Prescriptions. They sync before the sales that use them.
- **Connecting tills:** each computer is connected once, with a code from its POS Device Registry entry (Connect a computer). The till takes its company, branch and device from there, and reaches only those. A real pharmacy runs `bash setup-tills.sh` once instead of `setup-demo.sh`. See `HOSTING.md`.
- **Discounts and returns:** each person may give discounts up to Max Cashier Discount on their User (5% if not set). More than that, and every return, needs another pharmacist's or manager's PIN. Only a Pharmacy Owner may approve their own.
- **API documentation (Swagger):** `http://127.0.0.1:8050`. Without Docker: `python -m http.server 8050 --bind 127.0.0.1 --directory api-docs`. The page is for reading; it needs internet for Swagger's own files. To try calls to a tax or AI service, open that service's own page, for example `http://127.0.0.1:8010/docs`, with `NEXUS_SERVICE_API_KEY` as `X-API-Key`. After changing an API, run `python api-docs/build.py`.
- **Desktop app:** build the installer with `npm run desktop:build` in `pos-app`. It opens the hosted till, online or offline, and prints to network receipt printers (not yet tried on a real one). `npm run desktop:release` makes the signed installer and automatic updates; see step 5 in `DESKTOP-APP-PLAN.md`.
- **Till staff:** people sign in on the till with a PIN. In the back office, open the User, give them a role (Pharmacy Cashier, Pharmacist, Branch Manager or Pharmacy Owner) and type a Till PIN (4 to 6 digits). To remove someone, disable the user; tills follow within 5 minutes while online.
- Demo PINs: Ahmed (cashier) `5713`, Dr. Sara (pharmacist) `4829`, Mona (owner) `7264`. They are public, so change them before real use.
- PINs are checked by the back office. Without internet, a PIN works only on a till where it was used in the last 7 days. Five wrong tries lock that person for 10 minutes.
- **Who may do what:** signing in on the till with a connection gives a session for that person. Back-office screens on the till (purchasing, claims, exports, privacy) use that person's own role. After signing in offline, sign in again once connected to use them. Selling works either way.
- **What is built and what isn't:** see `SRS-COVERAGE.md`.
- **Items, prices and stock:** a manager changes them on the till, and the change is saved in the back office. New prices and stock adjustments need a second person's PIN.
- **Plans:** Basic allows 1 shop, 2 tills and 3 people; Pro allows 4 tills per shop. New companies start on Basic. Change Subscription Plan on the Company to add more; what already exists keeps working.
- **Backups:** every night at 02:30, kept 35 days in `sites/pharmacy.local/private/backups` inside the `sites-data` volume. That is the same computer, so copy them somewhere else, and try a restore.
- **Payments, courier, distributor and notifications** are off until their names in `.env` are filled in (see `.env.example`).
- **Other systems** can read items, stock, orders and sales at `/api/v1/` on port 5174 with a key made in the back office (Pharmacy API Key, sent as `X-Pharmacy-Key`).
- **Interactions:** a pharmacist or manager confirms the warning; for a cashier it takes a pharmacist's PIN at payment.
- **Prescriptions** expire after the number of days set in the back office (90 if not set).
- **Loyalty points** are earned and given back by the back office. The till only takes off what is spent; a refund pays back money, not the part paid with points.
- **Data kept on a till:** sent sales and prescriptions are removed after 90 days. Unsent ones, and returns still in quarantine, stay.
- **WhatsApp:** outside 24 hours after the customer's last message, WhatsApp accepts only approved templates.
- **Test mode only:** the Saudi and EU services don't talk to the real authorities yet. Don't rely on them for legal filing.
- **Approvals:** the back office signs each approval for exactly that sale, count or order. One without valid proof (given offline, copied or altered) is still recorded, but listed under POS Sync Exception as "Approval Not Proven" for a manager to review and mark Resolved. Sales under the list price appear there too. Alerts go to Pharmacy Owner and Branch Manager.
- The till takes items, prices and stock from the back office when it opens, after each sync and every 5 minutes. Stock counts, quarantine decisions and price imports approved on the till are sent back.
- An item needs batch tracking and a selling price to appear on the till. Set Units Per Pack on the Item; Item Price is the price of one unit (a strip).
- Delivery orders entered on a till or in the back office (Delivery Order, with items) appear on every till of the branch. Stock is set aside when an order leaves; the sale is recorded when it is delivered and paid.
- Drivers are users with the Delivery Driver role. The suggested fee is Delivery Fee on the branch Warehouse. The fee is sold as the item DELIVERY-FEE; add a tax template to it if delivery is taxed.
- Receipts use the Company (Tax ID, Name on Receipts (Arabic), Pharmacy License No, Receipt Footer) and the branch Warehouse (address, phone).
- Tax receipts (Egypt) also need: Company Tax Activity Code; branch Warehouse Tax Branch Code, State (governorate), City, Address Line 1 (street) and Building Number; a Tax Item Code on every item; and on each POS Device Registry the POS serial, Client ID and Client Secret from the ETA portal. A receipt with something missing waits and says what, in Compliance Message Queue.
- `ETA_MODE` in `.env` is `sandbox` (nothing leaves this PC), `preprod` (the authority's test system) or `live`. Try `preprod` first.
- After correcting a refused receipt, open it in Compliance Message Queue and choose Send Again.
- Printer settings are the gear button on the till. For printing without a window through the computer's printer, start the browser with --kiosk-printing.
- Closing a shift on the till closes it in the back office, which is when back-office stock goes down.

## Insight cards

The till's insight cards are calculated in the back office (`nexus_pharmacy/api/insights.py`) from the last 28 full days of sales and current stock. No AI model is used.

- **Reorder** and **Bought together** start after 14 full days of sales; expiry cards work from day one.
- Reorder uses the item's Lead Time in days (3 if empty), a 7-day safety margin and enough stock for 21 days after delivery. Open purchase orders and submitted requests are subtracted.
- A button only creates a **draft** Material Request. Someone must review and submit it in the back office.
