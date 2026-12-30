# Nexus PharmaOS — Complete Feature Specification (All Modules & Phases)

**Scope:** Exhaustive, feature-only functional specification derived from `Pharmacy management system SRS.pdf` (Phases 1, 2 & 3 across Egypt, Saudi Arabia, and EU/Germany).  
**Priority Legend:** `M` = Must-have (MVP / Phase 1; Saudi-specific `M` ships in Phase 2 Saudi Pack) · `S` = Should-have (Phase 2) · `C` = Could-have (Phase 3)

---

## Table of Contents

1. [Multi-Tenant & Country-Pack Architecture](#1-multi-tenant--country-pack-architecture)
2. [User Roles, RBAC & Approval Controls (`ROLE-01` – `ROLE-05`)](#2-user-roles-rbac--approval-controls-role-01--role-05)
3. [Point of Sale (`POS-01` – `POS-15`)](#3-point-of-sale-pos-01--pos-15)
4. [Drug Catalog & Master Data (`CAT-01` – `CAT-07`)](#4-drug-catalog--master-data-cat-01--cat-07)
5. [Stock, Batches, Expiry & Cold Chain (`STK-01` – `STK-09`)](#5-stock-batches-expiry--cold-chain-stk-01--stk-09)
6. [Prescriptions & Controlled Drugs (`RX-01` – `RX-07`)](#6-prescriptions--controlled-drugs-rx-01--rx-07)
7. [Insurance & Claims (`INS-01` – `INS-05`)](#7-insurance--claims-ins-01--ins-05)
8. [Suppliers & Purchasing (`PUR-01` – `PUR-07`)](#8-suppliers--purchasing-pur-01--pur-07)
9. [Branches & Inter-Branch Transfers (`BR-01` – `BR-05`)](#9-branches--inter-branch-transfers-br-01--br-05)
10. [Delivery & Online Orders (`DEL-01` – `DEL-05`)](#10-delivery--online-orders-del-01--del-05)
11. [Accounting & Tax Reporting (`ACC-01` – `ACC-05`)](#11-accounting--tax-reporting-acc-01--acc-05)
12. [Customers & Loyalty (`CUS-01` – `CUS-04`)](#12-customers--loyalty-cus-01--cus-04)
13. [Reports Centre (`REP-01` – `REP-06`)](#13-reports-centre-rep-01--rep-06)
14. [Customer App & WhatsApp Channel (`APP-01` – `APP-04`)](#14-customer-app--whatsapp-channel-app-01--app-04)
15. [Owner & Branch Manager Home Dashboard (14 Widgets)](#15-owner--branch-manager-home-dashboard-14-widgets)
16. [Notifications Engine (`NOT-01` – `NOT-03`)](#16-notifications-engine-not-01--not-03)
17. [Regional Compliance Packs (Egypt, Saudi Arabia, EU/Germany)](#17-regional-compliance-packs-egypt-saudi-arabia-eugermany)
18. [AI Analytics Premium Tier (`AI-CUS`, Segments, Predictions, `AI-ALR`, `AI-ASK`, `AI-GRD`)](#18-ai-analytics-premium-tier-ai-cus-segments-predictions-ai-alr-ai-ask-ai-grd)
19. [Data Protection & Privacy Compliance (`DP-01` – `DP-10`)](#19-data-protection--privacy-compliance-dp-01--dp-10)
20. [Offline Engine, Hardware Integrations, Audit & Operational Features](#20-offline-engine-hardware-integrations-audit--operational-features)

---

## 1. Multi-Tenant & Country-Pack Architecture

### 1.1 Tenant & Plan Configuration
- **Single Codebase, Country-Pack Toggle per Tenant:** Each pharmacy or chain is an isolated `Tenant` (`Company`) configured with:
  - `country_pack`: `Egypt` | `Saudi Arabia` | `EU (Germany)`
  - `plan`: `Basic` (1 branch, up to 2 POS, 3 users, no Rx/insurance in adjacent retail mode) | `Pro` (multi-branch, up to 4 POS/branch, transfers, Rx, controlled register, insurance, loyalty, owner app, WhatsApp receipts, all reports) | `Enterprise` (unlimited POS/users, central warehouse, delivery & driver app, white-label customer app, public API, SSO, 99.9% SLA)
  - `ai_analytics_addon`: Boolean toggle unlocking Section 18 features
  - `data_region`: Regional hosting binding (`Egypt/MENA`, `Saudi Arabia`, `EU`) per `DP-04`
  - `adjacent_retail_mode`: Allows parapharmacy, cosmetics, vet, or optical shops to disable Rx and Insurance modules while keeping full POS, stock, expiry, and tax compliance.
- **Market-Specific Switchable Behaviors:**
  - Tax authority adapter, VAT rates/rules, track-and-trace adapter, insurance gateway, default language(s), currency & decimal places (`EGP`, `SAR`, `EUR`), calendar (`Gregorian` + `Hijri` in Saudi Arabia), legal retention periods, and privacy rules (Egypt PDPL, Saudi PDPL, EU GDPR).
  - German pharmacy branch-cap awareness (configurable validation rule: 1 main + 3 branches under ApoG, subject to legal verification).

---

## 2. User Roles, RBAC & Approval Controls (`ROLE-01` – `ROLE-05`)

### 2.1 Default Role Matrix (Branch-Scoped)
Users can hold **different roles in different branches** (e.g., Pharmacist in Branch A, Branch Manager in Branch B).

| Role | Primary Responsibilities | Explicitly Allowed | Explicitly Prohibited |
| :--- | :--- | :--- | :--- |
| **Owner / Admin** | Business-wide governance | All branches, billing, user/role management, price lists, AI analytics, tax settings | **Cannot delete** audit logs or posted tax documents |
| **Branch Manager** | Single-branch operations | Stock counts, branch transfers, shift reports, approve discounts above cashier limit, approve returns | **Cannot** change tax settings or view other branches unless explicitly granted |
| **Pharmacist** | Clinical dispensing | Sell Rx & OTC, verify prescriptions, controlled-drug register, drug substitution, counselling notes, insurance sales, release/dispose quarantine | **Cannot** change cost prices or delete invoices |
| **Pharmacy Assistant / Cashier** | Front-counter checkout | Sell OTC & pharmacist-dispensed orders, take payment, open/close shift, print receipts, returns up to configured limit | **Cannot** sell controlled drugs, override prices, or view item cost & profit margin |
| **Inventory / Purchasing** | Supply & warehouse control | Purchase orders, goods receipt, batch & expiry entry, track-and-trace receive scans, supplier returns, stock counts | **Cannot** sell at POS or view customer/patient data |
| **Accountant** | Financial books & tax | Invoices, payments, supplier balances, branch expenses, VAT & tax reports, accounting exports | **Cannot** sell at POS or edit stock quantities |
| **Insurance Officer** | Payer claims lifecycle | Eligibility checks, prior authorizations, claim batches, rejection corrections, resubmissions, payment reconciliation | **Cannot** change drug prices |
| **Delivery Driver** | Last-mile fulfillment | Mobile driver app only: assigned orders, turn-by-turn navigation, COD collection, proof of delivery | **Cannot** access any POS, stock, customer history, or back-office screen |
| **Customer** | Self-service ordering | App/Web/WhatsApp: upload Rx photo, order OTC, track delivery, view own history & refill reminders, loyalty points, consent/export settings | **Cannot** view any data belonging to another customer |
| **Nexus Support (Super Admin)** | Platform onboarding & support | Tenant setup, country packs, time-limited logged impersonation **only with explicit owner consent** | **Cannot** read patient/customer health data without logged owner consent |

### 2.2 Permission Rules
- **`ROLE-01` (M) — Named Permission Flags & Clonable Roles:**
  - Every capability is an atomic named flag (e.g., `sale.discount.above_limit`, `sale.price.override`, `sale.void.post_payment`, `rx.controlled.dispense`, `stock.adjustment.approve`, `customer.phi.view`, `cost.view`).
  - Roles are named sets of flags; Owners can clone any default role, add/remove flags, and assign it per `(user, branch)`.
- **`ROLE-02` (M) — Dual-User PIN Approval for Sensitive Actions:**
  - Triggered unconditionally on 4+ sensitive actions:
    1. **Price override** (selling below/above regulated or price-list rate)
    2. **Discount above cashier limit** (line-level or invoice-level)
    3. **Void / Cancel invoice after payment**
    4. **Controlled-drug sale** (Schedule I–IV)
    5. **Stock adjustment or count variance** exceeding tenant-configured currency threshold
    6. **Quarantine stock release / disposal** (Pharmacist PIN)
  - **Enforcement:** Second user selects their account and enters a 4–6 digit PIN verified against a salted PBKDF2/Argon2 hash (server-side when online, cached salted verifier offline). Backend verifies a cryptographically bound approval token/session so clients cannot spoof `approved_by_pin_user`. Both initiator and approver are recorded in the immutable audit log.
- **`ROLE-03` (M) — Protected Health Information (PHI) Visibility Gate:**
  - Prescriptions, chronic medicine profiles, health-based segments, and Rx scans are strictly restricted to **Pharmacist**, **Branch Manager**, and **Owner** roles across UI, APIs, reports, and printouts.
- **`ROLE-04` (S) — Shared Terminal Shift Login & Quick PIN Switch:**
  - Multiple cashiers sharing one POS terminal switch active cashier instantly via their personal PIN without closing the POS session or losing held carts; every sale stamps the active cashier ID.
- **`ROLE-05` (S) — Enterprise Single Sign-On (SSO):**
  - OAuth2/OIDC login via Google Workspace or Microsoft Entra ID for multi-branch chain head offices, mapped to Frappe users and roles.

---

## 3. Point of Sale (`POS-01` – `POS-15`)

### 3.1 `POS-01` (M) — Multi-Modal Item Entry
- **1D Barcodes:** EAN-8, EAN-13, UPC-A (12), GTIN-14 scanned via USB/Bluetooth HID keyboard-wedge scanner (captured globally even if text box loses focus) or manual entry.
- **2D Barcodes:** GS1 DataMatrix (see `POS-02`).
- **Bilingual Search:** Instant prefix/substring search (< 500ms across 100k items) across Arabic brand name, English brand name, generic/INN active ingredient name, item code, and GTIN.
- **Shortcut Buttons:** Configurable quick-tap tile grid on the POS screen for fast-moving OTC/consumable items (e.g., bags, syringes, Panadol, alcohol swabs).

### 3.2 `POS-02` (M) — GS1 DataMatrix Single-Scan Parsing & Exact Batch Selection
- Strips AIM symbology identifiers (`]d2`, `]C1`, `]Q3`, `]e0`).
- Parses both raw GS1 strings (with ASCII Group Separator `0x1D` terminating variable-length AIs) and human-readable parenthesized strings:
  - `(01)` GTIN (14 digits, fixed) — matched against item GTINs (including normalized 13/14-digit matching)
  - `(17)` Expiry Date (`YYMMDD`; if `DD == "00"`, resolves to the last calendar day of `YYYY-MM`)
  - `(10)` Batch / Lot Number (variable length, up to 20 chars)
  - `(21)` Unique Pack Serial Number (variable length, up to 20 chars)
  - Gracefully skips non-pharmacy AIs (e.g., `(11)` production date, `(30)` count) without aborting parse.
- Automatically selects that **exact batch** (overriding generic FEFO lookup) and attaches the unique `serial_no` to the sale line for track-and-trace (`SFDA RSD`, `EU FMD`, `EDA EPTTS`) and duplicate-serial prevention.

### 3.3 `POS-03` (M) — Full Pack & Strip/Unit Selling
- Inventory is always tracked and valued in the **smallest sellable unit** (e.g., strip, ampoule, tablet, sachet).
- Each item defines UOM conversions (e.g., `1 Box = 3 Strips`, `1 Strip = 10 Tablets`).
- At the till, the cashier toggles any cart line between **Full Pack** and **Strip / Unit**:
  - `Pack`: deducts `qty × units_per_pack` smallest units from the batch; line total = `qty × pack_price`.
  - `Strip/Unit`: deducts `qty` smallest units from the batch; line total = `qty × (pack_price / units_per_pack)`.
  - Validation verifies batch stock in smallest units `>= requested_smallest_units` before allowing checkout.
  - **Sync Contract:** Backend invoice line MUST receive matching `(qty, uom, rate)` — never multiplying both qty and pack rate.

### 3.4 `POS-04` (M) — Expiry Warning & Hard Block
- **Expired Batch (`expiry_date <= today`):** **Hard block** — cannot be added to cart or completed at checkout (enforced both in POS UI and server-side `POS Invoice.validate`). Automatically triggers the Alternatives Drawer (`POS-12`).
- **Near-Expiry Batch (`0 < days_left <= N`):** `N` is configurable per tenant/branch (default 60 days). Displays a high-visibility amber/orange warning banner and persistent line badge showing exact expiry date and days remaining so the pharmacist can inform the patient or pick a fresher batch.

### 3.5 `POS-05` (M) — Multi-Method & Split Payments
- Supports single or **unlimited split tenders** across one invoice:
  - **Cash** (with tendered amount & change-due calculation)
  - **Card** (Egypt bank POS: Geidea, Paymob, NBE; Saudi: mada; EU: Girocard/Visa/Mastercard)
  - **Digital Wallets** (Egypt: Vodafone Cash, InstaPay; Saudi: Apple Pay, STC Pay)
  - **Customer Credit Account** (posts to customer AR ledger, checked against credit limit)
  - **Insurance Share** (auto-computed insurer receivable portion + approval/prior-auth reference)
- Every non-cash tender captures an optional/required transaction reference number.
- Checkout is blocked unless `sum(payments) + insurer_share == grand_total` (within rounding tolerance `0.01`).

### 3.6 `POS-06` (M) — Line & Invoice Discounts with Cashier Limit
- Cashiers may enter `%` or flat amount discounts at **line level** and/or **invoice level** up to their role's configured maximum (e.g., 5%).
- Any discount exceeding the cashier limit locks checkout until a Branch Manager or Owner enters their second-user PIN (`ROLE-02`).
- Discounts on regulated fixed-price drugs can optionally be restricted by tenant policy.

### 3.7 `POS-07` (M) — Linked Returns, Exchanges & Mandatory Quarantine
- **Lookup:** Find original receipt by receipt number, printed QR scan, or customer phone number.
- **Partial & Full Returns / Exchanges:** Select specific lines and return quantities (`<= original_qty - already_returned_qty`), preventing duplicate returns of the same line/serial. Exchanges seamlessly apply the return credit toward replacement items in one flow.
- **Mandatory Quarantine Routing:** Returned pharmaceutical stock is **never** placed back into sellable shelf stock; it is automatically transferred into the branch's designated `Quarantine` warehouse (`Warehouse.pharmacy_location_type = "Quarantine"`).
- **Pharmacist Release / Disposal Gate:** Only a **Pharmacist** (with PIN verification `ROLE-02`) can inspect quarantined items in the Quarantine Queue and either:
  - **Release to Sellable** (transfers from Quarantine → Sellable Shelf after verifying intact seal/cold-chain/expiry), OR
  - **Dispose / Write-Off** (posts `Material Issue` adjustment with reason code `Damaged/Expired Return`).
- Generates a linked tax Credit Note / Return e-Receipt referencing the original document's UUID (`referenceUUID` for ETA, Credit Note `381` for ZATCA).

### 3.8 `POS-08` (M) — Hold & Recall Multiple Carts
- Cashiers can park/hold any number of open carts on a terminal (e.g., while a customer fetches their prescription or checks with family), preserving items, batches, pack/unit flags, discounts, customer link, and insurance toggle.
- Recalling a held cart when an active cart already has items prompts the cashier to either **auto-hold the current cart** or **merge/replace** (never silently discarding active items).
- Held carts persist in local IndexedDB across browser refreshes/restarts and can be individually deleted.

### 3.9 `POS-09` (M) — Shift Open, Close, Cash Count & Z-Report
- **Open Shift:** Cashier logs opening cash float (by denomination or total) when starting a shift on a POS terminal; creates `POS Opening Entry` (queued offline if disconnected).
- **During Shift:** Supports paid-in / cash-drop entries if needed; tracks sales strictly within the current shift's `[open_time, close_time]` window.
- **Close Shift:** Cashier enters blind or guided count by currency denomination (bills & coins tailored to EGP/SAR/EUR). System calculates:
  - Expected cash = `opening_float + shift_cash_sales - shift_cash_returns`
  - Over / Short variance = `counted_cash - expected_cash`
  - Tender breakdown (Cash, Card, Wallets, Credit, Insurance)
  - Tax totals, gross/net sales, discounts, returns, void count
- Persists `POS Closing Entry` locally and syncs to ERPNext, prints thermal **Z-Report**, and triggers owner alert (`NOT-02`) if variance exceeds threshold.

### 3.10 `POS-10` (M) — Thermal Receipt Printing & Digital e-Receipts
- **Thermal Print (58mm & 80mm ESC/POS):** Connects via USB, LAN (TCP raw 9100), or Bluetooth (through Tauri desktop wrapper / Android bridge).
  - Includes pharmacy legal name, branch address, tax registration number (RIN/VAT ID), invoice #, cashier, date/time (Gregorian + Hijri in Saudi), bilingual AR/EN item lines, qty/unit, discounts, VAT breakdown, payment splits, insurer vs patient share, authority UUID/ICV, and **native scannable QR code** (`GS ( k` command): ETA QR URL, ZATCA Phase 2 Base64 TLV QR (Tags 1–9), or Germany TSE QR.
  - **Arabic Shaping Fallback:** When the printer lacks native Arabic codepage support, Arabic lines are shaped and rendered as monochrome bitmap raster commands (`GS v 0`).
  - Triggers cash drawer kick (`ESC p`) on cash sales and auto-cuts paper (`GS V`).
- **Digital e-Receipt:** Optional one-click send via **WhatsApp Business** or **SMS** (respecting customer transactional consent).

### 3.11 `POS-11` (M) — Full Offline Operation & Sync
- POS loads and operates with **zero internet for 72+ hours** via PWA Service Worker + local IndexedDB/SQLite cache storing: full branch drug catalog, batch stock snapshots, customers, price lists, offline PIN verifiers, open shifts, held carts, and queued sales/returns.
- Displays live connection status and a **periodic 24-hour legal deadline countdown** (warning amber at `>= 18h`, critical red at `>= 22h` for Egypt ETA / Saudi ZATCA).
- Automatically syncs FIFO (oldest-first) upon reconnect, updating server invoice IDs, tax UUIDs/QR payloads, and logging conflicts (e.g., duplicate serial sold on two terminals) to `POS Sync Exception` without blocking the cashier.

### 3.12 `POS-12` (M) — Automatic Out-of-Stock Alternatives Panel
- Automatically opens whenever a searched/scanned item has zero sellable stock or only expired batches.
- Lists pharmacologically equivalent alternatives (same active ingredients, strengths, and dosage form per `CAT-03`), sortable by **Stock on Hand**, **Lowest Price**, or **Highest Margin**, with one-click substitution into the cart.

### 3.13 `POS-13` (S) — Customer Lookup by Phone at Till
- Instant lookup by mobile number (online or cached offline) showing customer name, family members (`CUS-03`), loyalty points balance & quick-redeem toggle, active insurance policy & co-pay %, and **Chronic Medicine List** with last fill date and one-tap refill addition.

### 3.14 `POS-14` (S) — Customer-Facing Display (CFD)
- Secondary monitor / tablet window (synced via BroadcastChannel or local WebSocket) or USB/Serial 2-line pole display showing live scanned items, unit prices, discounts, insurer share, grand total, change due, and payment/receipt QR code.

### 3.15 `POS-15` (C) — OTC & Cosmetics Self-Checkout Kiosk
- Dedicated fullscreen kiosk mode locked away from cashier controls (exit requires staff PIN).
- Strictly displays and accepts **only OTC, cosmetics, and parapharmacy items** (`is_rx_only = 0` AND `controlled_drug_schedule = "None"`); scanning any Rx or controlled item displays a polite prompt directing the customer to the pharmacist counter.
- Includes standalone kiosk cart, barcode scan prompt, integrated card/wallet self-payment, thermal receipt print, and idle auto-reset.

---

## 4. Drug Catalog & Master Data (`CAT-01` – `CAT-07`)

### 4.1 `CAT-01` (M) — Country Master Drug Lists & Tenant Local Items
- Ships pre-seeded master catalogs per country pack:
  - **Egypt:** EDA (Egyptian Drug Authority) registered pharmaceuticals + EGS/GS1 codes
  - **Saudi Arabia:** SFDA registered drug list + GTINs + SFDA registration numbers
  - **Germany:** Licensed national pharmacy master data (ABDA/IFA — pending commercial licensing)
- Tenants can create custom local items (cosmetics, baby care, optical, medical supplies) that coexist cleanly alongside centrally updated master items without being overwritten during official updates.

### 4.2 `CAT-02` (M) — Comprehensive Drug Item Record
Every catalog item stores:
- **Names:** Brand Name (Arabic), Brand Name (English), Generic / Scientific Name (INN)
- **Composition:** Structured many-to-many `Active Ingredients` table (`Drug Ingredient` INN + numeric `strength` + `strength_uom`, e.g., `Amoxicillin 875 mg` + `Clavulanic Acid 125 mg`)
- **Form & Packaging:** Dosage form (`Tablet`, `Capsule`, `Syrup`, `Injection`, `Cream`, `Drops`, `Inhaler`, etc.), Route of administration (`Oral`, `IV`, `IM`, `Topical`, `Ophthalmic`, etc.), Pack size & UOM conversion hierarchy (`Box → Strip → Tablet/Ampoule`)
- **Identifiers & Regulation:** Manufacturer, multiple GTINs/barcodes, Country Registration Number (EDA/SFDA/PZN), Tax Item Code (`EGS`/`GS1` for Egypt `CMP-EG-02`), Regulated Public Price, VAT rate / tax template (`0%` exempt vs `14%`/`15%`/`19%`/`7%`), `is_rx_only` flag, `controlled_drug_schedule` (`None`, `Schedule I`–`IV`, `Narcotic`, `Psychotropic`), Storage condition (`Room 15–25°C`, `Fridge 2–8°C`, `Freezer`), Category/Item Group, and `ATC Code` (`CAT-05`).

### 4.3 `CAT-03` (M) — Exact Therapeutic Alternatives Engine
- Computes exact ingredient signature: sorted set of `(ingredient_inn, strength, strength_uom)` + matching `dosage_form`.
- Returns all matching active items with branch stock on hand, selling price, and batch-cost profit margin (`selling_price - batch_cost`), sortable by **Stock**, **Price (Asc)**, or **Margin (Desc)**.

### 4.4 `CAT-04` (M) — Official Price Updates, History & Mismatch Alerts
- Imports official regulator price bulletins (e.g., EDA/SFDA updates) via a staged `Price Update Import Batch` showing a **Preview Diff** (New Items, Price Increased, Price Decreased, Unchanged) before committing.
- Every price change writes an immutable `Drug Price History` entry (`item`, `old_price`, `new_price`, `effective_date`, `source_batch`, `changed_by`).
- Continuously monitors and alerts when any branch shelf selling price differs from the official `regulated_public_price` (critical compliance check in Egypt & Saudi Arabia).

### 4.5 `CAT-05` (S) — ATC Therapeutic Classification
- Standard WHO Anatomical Therapeutic Chemical (ATC) code stored on both `Drug Ingredient` and `Item` (e.g., `J01CA04`, `A10BA02`), powering category reports, chronic-buyer AI segments, and bilingual assistant filtering.

### 4.6 `CAT-06` (S) — Bulk Excel/CSV Import with Column Mapping
- Supports `.csv` and `.xlsx` uploads with an interactive **Column Mapping Screen** (map arbitrary supplier/regulator headers to `CAT-02` fields), row-level validation preview (highlighting invalid GTINs, missing VAT/UOM, negative prices), and transactional batch apply.

### 4.7 `CAT-07` (C) — Drug-Drug Interaction (DDI) Reference Aid
- Queries a licensed interaction database against active ingredients in the current POS cart or Prescription (and optionally the customer's consented chronic medicines).
- Classifies severity (`Major`, `Moderate`, `Minor`) with mechanism summary.
- **Medical-Device Boundary (`§5.4`):** Explicitly presented as a pharmacist **reference aid only** — never a diagnosis, treatment recommendation, or automated clinical decision.

---

## 5. Stock, Batches, Expiry & Cold Chain (`STK-01` – `STK-09`)

### 5.1 `STK-01` (M) — Batch & Expiry Tracking by Granular Location
- Every stock ledger movement references `(item, batch_no, expiry_date, location, qty_in_smallest_unit)`.
- Locations are typed: `Shop` (main branch), `Shelf`, `Fridge` (cold chain), `Quarantine` (returns/recalls), `Warehouse` (central/backroom), and `In-Transit` (inter-branch transfers).

### 5.2 `STK-02` (M) — FEFO Picking & Audited Override
- Sales and outbound branch transfers automatically allocate the **earliest non-expired batch** (`First Expiry, First Out`).
- Pharmacists may manually override FEFO to select a different valid batch **only by supplying a mandatory `fefo_override_reason`** (e.g., patient travelling for 3 months needs longer expiry, damaged outer box), which is validated server-side and logged.

### 5.3 `STK-03` (M) — Expiry Risk Dashboard
- Aggregates real per-warehouse/per-branch batch balances (not global batch totals) into 5 actionable buckets:
  1. `Expired` (`<= 0 days`)
  2. `0–30 Days`
  3. `31–60 Days`
  4. `61–90 Days`
  5. `91–180 Days`
- Shows exact batch quantity, actual batch unit cost, and total **Value at Cost** at risk, filterable by company, branch, location type, category, and supplier.

### 5.4 `STK-04` (M) — Branch-Level Min/Max Low-Stock Alerts
- Configurable `min_qty` (reorder level) and `max_qty` (target stock) per `(item, branch)`.
- Scheduled monitor triggers in-app & owner alerts (`NOT-01`/`NOT-02`) whenever branch stock drops below minimum and feeds Suggested Purchase Orders (`PUR-02`).

### 5.5 `STK-05` (M) — Full & Cycle Stock Counts with Variance Approval
- Supports **Full Physical Inventory** and **Cycle Counts** scoped by Shelf, Fridge, Category, or ABC velocity class.
- Staff scan packs using handheld scanners or phone cameras (`§9`) to record counted quantities per batch.
- System calculates `variance_qty = counted - system_qty` and `variance_value = variance_qty × batch_cost`.
- Submitting a count with variances exceeding the branch threshold requires **Branch Manager / Owner PIN approval (`ROLE-02`)** before posting `Stock Reconciliation` and GL adjustment entries.

### 5.6 `STK-06` (M) — Stock Adjustments with Reason Codes & Approval
- Non-sale stock write-offs/receipts require structured reason codes: `Damage`, `Expiry`, `Theft / Shrinkage`, `Medical Sample`, `Quarantine Disposal`, `Breakage`.
- Any adjustment whose total cost value exceeds the tenant's `stock_adjustment_pin_threshold` enforces second-user PIN approval (`ROLE-02`) and writes an audit trail.

### 5.7 `STK-07` (M) — Serialized Pack Track-and-Trace Lifecycle
- Tracks every serialized pack (`GTIN + Serial No + Batch`) through an explicit state machine:
  `Received → In Stock → Dispensed` (or `Transferred` / `Returned → Quarantined → In Stock | Disposed` / `Decommissioned` / `Suspected Falsification Blocked`).
- Automatically updated on Goods Receipt (`Purchase Receipt`), POS Sale (`POS Invoice`), Return, Branch Transfer, and Compliance Adapter dispatch; blocks double-dispensing of an already-dispensed serial on both online and offline sales.

### 5.8 `STK-08` (S) — Cold-Chain Temperature Monitoring & Excursion Alerts
- Records temperature readings (`°C`) per `Fridge` location either manually (twice-daily log) or via automated IoT sensor HTTP/MQTT webhook feed.
- Configurable safe band per fridge (default `2.0°C – 8.0°C`).
- Any out-of-range reading flags `is_excursion = 1`, immediately notifies **Pharmacist**, **Branch Manager**, and **Owner** (`NOT-01`/`NOT-02`), logs corrective action, and flags batches stored in that fridge for clinical stability review.

### 5.9 `STK-09` (S) — Near-Expiry Action Workflows
- Directly from the Expiry Dashboard (`STK-03`), managers can trigger one-click remediation workflows for expiring batches:
  1. **Transfer to Faster-Moving Branch** (pre-fills `BR-02` transfer dispatch)
  2. **Return to Supplier** (pre-fills `PUR-05` supplier return & credit note)
  3. **Mark Down / Promotional Discount** (applies controlled temporary discount on OTC/cosmetics where legally permitted).

---

## 6. Prescriptions & Controlled Drugs (`RX-01` – `RX-07`)

### 6.1 `RX-01` (M) — Prescription Recording & Scan Archiving
- Captures: Patient (`Customer`), Prescriber Name & Medical License #, Prescription Date, Clinical/Counselling Notes, Attached Photo or PDF Scan (camera capture or upload), and Line Items (Item, Prescribed Qty, Dosage Instructions AR/EN, Duration, Warnings AR/EN).

### 6.2 `RX-02` (M) — Mandatory Rx-to-Sale Linkage & Legal Retention
- Any POS sale containing an `is_rx_only` or controlled item links directly to its `Prescription` record (`POS Invoice.prescription`).
- Prescription records and scans are **protected against deletion or tampering** for the legally mandated country retention period (configurable per country pack, e.g., 2–10 years; `DP-06`).

### 6.3 `RX-03` (M) — Controlled-Drug Register (Narcotics & Psychotropics)
- Automatically records **every** stock movement of controlled-schedule drugs:
  - `Purchase In` (on Goods Receipt `Purchase Receipt.on_submit`)
  - `Dispense Out` (on `POS Invoice.on_submit`, gated by Pharmacist PIN `ROLE-02` + mandatory Patient National ID)
  - `Return In` (on quarantined return)
  - `Adjustment / Destruction` (on `Stock Entry.on_submit` for expiry/damage destruction)
- Maintains an immutable, strictly ordered **Running Balance** per `(item, batch, branch)`.
- Includes a date-range, regulator-formatted printable register (Arabic/English) listing Date, Movement Type, Batch, Qty In/Out, Running Balance, Prescriber Name/License, Patient Name & ID, Reference Document, and Dispensing Pharmacist Signature block.

### 6.4 `RX-04` (M) — Bilingual Prescription Label Printing
- Generates patient-specific dispensing labels in **Arabic & English** containing: Pharmacy Name & Phone, Patient Name, Drug Brand & Strength (AR/EN), Dose & Frequency Instructions (AR/EN), Special Warnings (e.g., *"Take after meals"*, *"Keep refrigerated 2–8°C"*, *"May cause drowsiness"*), Date, Batch/Expiry, and Pharmacist Name.
- Outputs to **Zebra (ZPL)** (with Unicode/Arabic font or bitmap rendering), **TSC (TSPL)** label printers, and browser print HTML. Gated by `ROLE-03` PHI permissions.

### 6.5 `RX-05` (S) — National e-Prescription Ingestion
- Receives electronic prescriptions via country gateways where permitted:
  - **Saudi Arabia:** NPHIES / MoH Wasfaty e-Rx fetch by prescription ID + patient national ID/Iqama
  - **Germany:** E-Rezept (via certified local partner/TI connector)
- Maps incoming e-Rx lines directly into `Prescription` + POS cart and transmits dispense confirmation back.

### 6.6 `RX-06` (S) — Chronic Medicine Profile & Consented Refill Reminders
- Tracks recurring chronic medications per patient (e.g., insulin, antihypertensives, statins) with cycle length (e.g., every 30 days) and last dispense date.
- Automatically updates on Rx dispense and schedules proactive **WhatsApp / SMS Refill Reminders** `3–5 days` before run-out **only if the patient has granted `consent_refill_reminders`** (`DP-01`, `DP-02`).

### 6.7 `RX-07` (C) — Partial Fills & Owed Quantities
- Allows dispensing a partial quantity when branch stock is insufficient or the patient requests a split fill: tracks `prescribed_qty`, `dispensed_qty`, and `owed_qty = prescribed_qty - dispensed_qty` on each `Prescription Item`.
- Marks Prescription status as `Partially Filled` until remaining owed units are dispensed across subsequent linked sales (preventing over-dispensing beyond `prescribed_qty`).

---

## 7. Insurance & Claims (`INS-01` – `INS-05`)

### 7.1 `INS-01` (M Saudi / S Elsewhere) — Insurers, Contracts, Networks & Formularies
- Manages Insurance Companies, TPA Networks, Policy Classes (`VIP`, `A`, `B`, `C`), Contract-specific Price Lists, Co-Pay Rules (percentage co-pay, per-visit/per-item max cap, deductible), Credit Limits, and Covered/Excluded Drug Formularies (including prior-authorization-required flags).

### 7.2 `INS-02` (M) — Real-Time Till Co-Pay Split
- At POS checkout, selecting an insured customer + active policy automatically splits every eligible line into:
  - `patient_share_amount = min(line_total × copay_pct, max_copay_cap)` (for covered items; `100%` for uncovered/OTC items)
  - `insurer_share_amount = line_total - patient_share_amount`
- Captures Approval / Prior-Auth Number, generates a linked `Insurance Claim` on invoice submission, collects `patient_share` at the till, and posts `insurer_share` to the Insurer's Accounts Receivable ledger.

### 7.3 `INS-03` (M Saudi) — NPHIES Integration (HL7 FHIR R4)
- Full HL7 FHIR R4 `Bundle` (`type="message"` with `MessageHeader`, `Patient`, `Coverage`, `Organization`, `Practitioner`) messaging via `saudi-service`:
  1. **Eligibility Check (`CoverageEligibilityRequest` / `Response`)** at till lookup
  2. **Prior Authorization (`Claim` `use="preauthorization"`)** for high-cost/restricted drugs
  3. **Claim Submission (`Claim` `use="claim"`)** on dispense
  4. **Claim Status Polling (`Task` / `ClaimResponse`)**
  5. **Payment Reconciliation (`PaymentReconciliation`)** matching insurer remittances against open AR.

### 7.4 `INS-04` (S) — Egypt Contracted Insurers & Corporate Medical Card Batch Exports
- Groups claims by insurer/TPA/corporate contract for a billing period and exports submission packs in **Excel (`.xlsx`)** and **PDF** summary formats (including attached Rx scan references, member card #, approval #, gross, co-pay, and net claim amounts).

### 7.5 `INS-05` (S) — Rejection Management, Resubmission & Insurer Ageing
- Logs rejected claim lines with payer rejection codes/reasons (e.g., missing diagnosis code, expired approval, wrong quantity).
- Enables Insurance Officers to edit/correct rejected claims, attach updated justification/scans, increment `resubmission_count`, and re-submit while tracking **Accounts Receivable Ageing** (`0–30`, `31–60`, `61–90`, `90+ days`) and rejection rates per insurer.

---

## 8. Suppliers & Purchasing (`PUR-01` – `PUR-07`)

### 8.1 `PUR-01` (M) — Supplier Profiles, Discounts, Bonus Units & Terms
- Maintains supplier master data: distributor/manufacturer details, payment terms (net 30/60/90), buying price lists, trade discounts (`%`), **free bonus unit deals** (e.g., *Buy 10 + 2 Free*), and credit limits.

### 8.2 `PUR-02` (M) — Manual & Auto-Suggested Purchase Orders
- Supports manual PO creation and one-click **Suggested PO Generation** computed from:
  - Branch Min/Max thresholds (`STK-04`), OR
  - AI Demand Forecast + Lead Time + Safety Stock + Pack Size + Bonus Tiers + Expiring Stock (`§6.3`).
- Always creates **Draft POs** for human review and approval (`AI-GRD-02`).

### 8.3 `PUR-03` (M) — Goods Receipt (GRN) with Barcode Scan, Bonus & Compliance
- Receives stock against an open PO via barcode/DataMatrix scan (desktop scanner or mobile camera).
- Captures exact `batch_no`, `expiry_date`, received qty, and **bonus units** (correctly lowering effective weighted batch unit cost: `effective_cost = total_paid / (paid_qty + bonus_qty)`).
- Posts linked `Purchase Invoice` (AP ledger) and automatically triggers:
  - Track-and-trace `Serial No` creation (`Received → In Stock`) and **SFDA RSD `Accept`** (`CMP-SA-02`)
  - **Controlled-Drug Register `Purchase In`** (`RX-03`)
  - Supplier price-change check (`§6.3`).

### 8.4 `PUR-04` (M) — Cross-Supplier Price Comparison
- Side-by-side comparison for any drug across all active suppliers showing base buying rate, trade discount, bonus-adjusted net unit cost, payment terms, and last purchase date — helping purchasing staff pick the cheapest distributor immediately.

### 8.5 `PUR-05` (M) — Supplier Returns & Credit Notes
- Initiates returns of expired, near-expiry, damaged, or manufacturer-recalled batches to the originating supplier, reducing batch stock, generating a linked **Debit/Credit Note** against supplier AP, and transmitting SFDA RSD `Return` where required.

### 8.6 `PUR-06` (S) — PO Dispatch via WhatsApp / Email PDF
- Generates a formatted PDF Purchase Order and sends it directly to the supplier's purchasing contact via Email or WhatsApp Business API with delivery status logging.

### 8.7 `PUR-07` (C) — Distributor Portal / API Ordering
- Submits electronic POs directly to major national distributors (e.g., Ibnsina Pharma, UCP, Nahdi/Al-Dawaa distributors) via REST/EDI APIs, receiving real-time stock availability, invoice confirmation, and shipment ASN (Advanced Shipping Notice) with batch/serial manifests.

---

## 9. Branches & Inter-Branch Transfers (`BR-01` – `BR-05`)

### 9.1 `BR-01` (M for Chains) — Unlimited Branches & Warehouses
- Single tenant supports unlimited retail branches, central warehouses, and specialized sub-locations (shelf/fridge/quarantine/in-transit) with independent license numbers, tax branch codes, POS profiles, and stock ledgers.

### 9.2 `BR-02` (M) — Batch-Level Transfer Requests, Dispatch, In-Transit & Receipt
- Full 4-step workflow:
  1. **Transfer Request:** Branch submits `Material Request` for needed items/quantities.
  2. **Dispatch:** Source branch picks exact batches (FEFO default, override with reason) and posts `Material Transfer` into an `In-Transit` warehouse (preserving `use_serial_batch_fields` per exact batch/serial).
  3. **Receipt:** Receiving branch scans incoming packs; handles multi-batch items accurately (`(item_code, batch_no)` key).
  4. **Discrepancy Handling:** Any short/damaged quantity in transit is explicitly logged as a transfer discrepancy, routed to investigation/adjustment with manager approval, and audited.

### 9.3 `BR-03` (M) — Central Catalog with Branch-Level Price Overrides
- Head office maintains one central catalog and regulated/base price list; individual branches may override OTC/cosmetics prices where permitted, with clear visibility of overrides.

### 9.4 `BR-04` (S) — Central Warehouse Purchasing & Branch Allocation
- Enables chains to place consolidated bulk POs into a central warehouse (maximizing supplier discounts/bonuses) and run an **Allocation Wizard** distributing stock across branches based on branch demand, min/max gaps, or AI forecasts.

### 9.5 `BR-05` (M) — Owner Live Mobile View
- Real-time mobile dashboard (responsive PWA + Flutter Owner App) showing live revenue, cash position, stock valuation, and expiry risk **per branch** and consolidated across the chain.

---

## 10. Delivery & Online Orders (`DEL-01` – `DEL-05`)

### 10.1 `DEL-01` (S) — Unified Omnichannel Order Queue
- Aggregates incoming orders from the **Customer Mobile App**, **Website Ordering Widget**, and **WhatsApp Bot** into a single pharmacy Order Queue storing full `Delivery Order Items` (product, qty, unit, price, Rx flag), customer address, delivery fee, payment mode (prepaid vs COD), and SLA timestamps.

### 10.2 `DEL-02` (S) — Mandatory Pharmacist Prescription Review Gate
- Any delivery order flagged `requires_rx_review = 1` (contains an Rx item or uploaded prescription photo) is **hard-locked against confirmation, picking, or dispatch** until a licensed **Pharmacist** opens the scan viewer, validates the prescription, maps dispensed items, and approves with their credentials/PIN.

### 10.3 `DEL-03` (S) — Driver Assignment, Live Tracking, COD & Proof of Delivery
- Assigns picked & invoiced orders to an internal driver via the **Flutter Driver App**.
- Status pipeline: `New → Rx Review → Confirmed → Picking → Out for Delivery → Delivered | Failed/Returned`.
- Driver app provides turn-by-turn navigation, records **Cash on Delivery (COD)** collected, captures **Proof of Delivery** (photo and/or customer signature/OTP), and feeds an end-of-shift **Driver Cash Settlement** screen reconciling cash held vs delivered COD invoices.

### 10.4 `DEL-04` (S) — Delivery Zones, Fees & Nearest-Branch-with-Stock Routing
- Defines polygon/district **Delivery Zones** with delivery fees, free-delivery thresholds, and estimated ETAs per branch.
- Incoming online orders are automatically routed to the **nearest branch that holds full sellable stock** for all requested items (falling back to split-fulfillment or manual triage if no single branch has 100% stock).

### 10.5 `DEL-05` (C) — Third-Party Courier API Hand-Off
- Dispatches non-cold-chain / eligible orders to external courier APIs (e.g., Bosta in Egypt, Aramex/SMSA in Saudi) with automated airway-bill (AWB) generation, COD registration, and webhook tracking status updates.

---

## 11. Accounting & Tax Reporting (`ACC-01` – `ACC-05`)

### 11.1 `ACC-01` (M) — Automatic Double-Entry GL Posting
- Every POS sale, return, purchase invoice, supplier credit note, stock adjustment, payment receipt, and bank/wallet transfer automatically posts balanced debit/credit entries to the tenant's Chart of Accounts (`ERPNext GL Entry`).

### 11.2 `ACC-02` (M) — Customer Credit & Supplier Balances with Ageing
- Real-time Accounts Receivable (customer credit accounts, corporate accounts, insurers) and Accounts Payable (suppliers/distributors) ledgers with `0–30 / 31–60 / 61–90 / 90+ day` ageing buckets.

### 11.3 `ACC-03` (M) — Branch-Level Expense Management
- Records rent, utilities, salaries, delivery fuel, and petty cash expenses tagged by **Branch / Cost Center**, enabling true per-branch net profit reporting.

### 11.4 `ACC-04` (M) — Country-Specific VAT Reports
- **Line-level tax accuracy** (never classifying whole mixed invoices under one rate):
  - **Egypt VAT Return:** Separates `0%` Exempt pharmaceuticals from `14%` standard-rated cosmetics/devices across both B2C `POS Invoice` and B2B `Sales Invoice` (Output VAT), plus `Purchase Invoice` Input VAT and net VAT payable.
  - **Saudi Arabia VAT Return (15%):** ZATCA-aligned boxes separating standard-rated `15%` supplies, zero-rated/exempt qualifying medicines & medical devices, and input VAT.
  - **Germany VAT (UStVA):** Separates `19%` standard and `7%` reduced-rate lines plus input tax (`Vorsteuer`).

### 11.5 `ACC-05` (S) — Financial Statements & External Accounting Exports
- Live **Profit & Loss** (consolidated and per-branch) and **Balance Sheet**.
- One-click export of posted `GL Entry` journals to **Excel/CSV** and pre-mapped templates/APIs for **Odoo**, **ERPNext**, **Daftra**, **Qoyod**, and **DATEV (Germany — compliant `EXTF` Buchungsstapel CSV with `BU-Schlüssel` and CP1252 encoding)**.

---

## 12. Customers & Loyalty (`CUS-01` – `CUS-04`)

### 12.1 `CUS-01` (M) — Customer Profile & Consent Flags
- Stores name, phone (primary lookup key), optional National ID (collected **only** when legally required, e.g., controlled drugs or insurance), delivery addresses, linked insurance policies, segment tags, and granular privacy consent statuses (`DP-01`).

### 12.2 `CUS-02` (S) — Category-Based Loyalty Points / Cashback & Till Redemption
- Configurable earn rates by item category (e.g., `0` or low points on regulated Rx drugs where restricted by local law; higher earn rate on OTC, skincare, baby care).
- Maintains a persistent **Loyalty Points Ledger** (accruals, expiries, reversals on returns, redemptions) and supports instant point redemption as a payment/discount line at POS checkout and in the Customer App.

### 12.3 `CUS-03` (S) — Family Accounts
- Links multiple patient profiles (e.g., parents, children, elderly relatives) under a single household phone number and shared loyalty wallet, while keeping each individual's prescriptions, chronic medications, and health consents distinctly separated.

### 12.4 `CUS-04` (S) — Opt-In Marketing & One-Click Opt-Out
- Promotional SMS/WhatsApp campaigns filter strictly to customers with active `consent_marketing = Granted` (and strictly **exclude** health-segment targeting in Saudi Arabia per `DP-03`).
- Every marketing message includes a working **one-click opt-out** link/keyword (`STOP` / `إلغاء`) that immediately updates `Customer Consent` to `Withdrawn` and logs the event.

---

## 13. Reports Centre (`REP-01` – `REP-06`)

Provides a unified Report Centre (~40 ready reports combining ERPNext financial/stock reports + custom pharmacy reports) with branch/date/category filters:
- **`REP-01` (M) — Sales Analytics:** Sales by day, hour, branch, cashier, item, category, ATC class, and payment method.
- **`REP-02` (M) — Batch-Cost Profitability:** True gross profit and margin `%` per item, batch, and category calculated as `net_sale_price (excl. VAT) - actual_batch_cost` (not average item cost).
- **`REP-03` (M) — Inventory Health:** Stock valuation at cost & retail, slow movers (low turnover), dead stock (zero sales in 90/180 days), and realized expiry write-off losses.
- **`REP-04` (M) — Shift & Cash Reconciliation:** Shift open/close summaries, cash drawer over/short variances per cashier, voids/discounts/returns breakdown.
- **`REP-05` (S) — Insurance Performance:** Insurer receivables ageing, claim approval vs rejection rates, and top rejection reasons.
- **`REP-06` (S) — Scheduled Delivery & Exports:** Export any report to **Excel (`.xlsx`)** or **PDF**, and schedule automated daily/weekly/monthly delivery via **Email** or **WhatsApp**.

---

## 14. Customer App & WhatsApp Channel (`APP-01` – `APP-04`)

### 14.1 `APP-01` (S) — White-Label Customer App & Web Ordering Page
- Branded iOS/Android Flutter app and responsive web ordering link per pharmacy or chain (custom logo, colors, branch selector, Arabic/English/German).

### 14.2 `APP-02` (S) — Prescription Upload, OTC Ordering & Checkout
- Customers photograph/upload a paper prescription (routed to `DEL-02` pharmacist review), browse & add OTC/cosmetics, choose **Home Delivery** or **Click-and-Collect Branch Pickup**, and pay **Online** (Paymob/Fawry in Egypt, Moyasar/HyperPay/Tap in Saudi, Stripe in EU) or **Cash/Card on Delivery**.

### 14.3 `APP-03` (S) — Customer Self-Service Portal
- Displays past order history & live delivery tracking, upcoming chronic refill reminders, loyalty points balance, and self-service **Consent Management + Data Export/Delete Request** controls (`DP-01`, `DP-05`).

### 14.4 `APP-04` (S) — Guided WhatsApp Ordering Bot
- Powered by the official **WhatsApp Business Cloud API**.
- Guided interactive menu collects customer name, delivery area, OTC items or Rx photo, creates a `Delivery Order` in the pharmacy queue, and hands off to a pharmacist.
- **Hard Guardrail (`§5.4`):** Never gives medical advice, diagnoses, drug recommendations, or dosing instructions — immediately deflects clinical questions to a licensed pharmacist.

---

## 15. Owner & Branch Manager Home Dashboard (14 Widgets)

Every widget responds to global **Branch** and **Date Range** filters and drills down into its underlying detailed report:

| # | Widget | Metrics Displayed | Drill-Down Target |
| :--- | :--- | :--- | :--- |
| 1 | **Sales Today** | Net revenue, invoice count, average basket, `% vs same day last week` | Sales by hour / cashier / category |
| 2 | **Gross Profit Today** | Batch-cost gross profit (excl. VAT) and margin `%` | Batch Profit Report (`REP-02`) |
| 3 | **Cash Position** | Cash in open drawers, card settlements, digital wallets, pending insurance share | Shift & Cash Reports (`REP-04`) |
| 4 | **Rx vs OTC Split** | Revenue & share `%` across Prescription, OTC, Cosmetics, Medical Devices | Category Sales Report |
| 5 | **Top 10 Items** | Top 10 ranked by Revenue and by Quantity Sold | Item Card (`CAT-02`) |
| 6 | **Out of Stock Now** | Items at `0` qty that had sales in the last 30 days | One-click Create PO (`PUR-02`) |
| 7 | **Low Stock** | Items currently below branch `min_qty` | Suggested PO (`PUR-02`) |
| 8 | **Expiry Risk** | Stock value at cost expiring within `30 / 60 / 90` days | Expiry Dashboard (`STK-03`) |
| 9 | **Pending Approvals** | Counts of waiting Discounts, Quarantine Returns, Stock Adjustments, Transfers | Approval Queue |
| 10 | **Online Orders** | Live counts: New, Preparing, Out for Delivery, Late | Delivery Order Queue (`DEL-01`) |
| 11 | **Insurance** | Claims pending, claims rejected this week, total insurer receivable | Claims Console (`INS-05`) |
| 12 | **Supplier Dues** | Supplier invoices due for payment this week | Supplier AP Ledger (`ACC-02`) |
| 13 | **Compliance Health** | Unaccepted tax e-receipts/e-invoices, failed T&T messages, unsynced offline POS terminals | Compliance Error List with Retry |
| 14 | **AI Insights (Premium)** | 3–5 prioritized action cards (e.g., *"Order 40 packs of X before Thursday"*, *"12 refill customers due this week"*) | AI Analytics Hub (`§18`) |

---

## 16. Notifications Engine (`NOT-01` – `NOT-03`)

- **`NOT-01` (M) — In-App Notification Centre:** Per-user notification feed driven by configurable role rules covering: ETA/ZATCA/RSD/FMD failures, 24h tax window warnings, quarantine returns pending pharmacist review, cold-chain fridge excursions (to Pharmacist + Manager + Owner), low-stock & near-expiry alerts, offline sync conflicts, pending PIN approvals, and privacy breach 72h deadlines.
- **`NOT-02` (S) — Owner WhatsApp / SMS Alerts:** Automated alerts to the Owner for: Daily End-of-Day Sales Summary, Shift Cash Over/Short exceeding threshold, Large Discount/Void override, Cold-Chain Excursion, and Failed Tax/T&T Submission.
- **`NOT-03` (S) — Mobile Push Notifications:** Native FCM/APNs push alerts for the Flutter Owner App (approvals, compliance failures, daily KPIs) and Driver App (new order assignment, route updates).

---

## 17. Regional Compliance Packs (Egypt, Saudi Arabia, EU/Germany)

### 17.1 Egypt Compliance Pack
- **`CMP-EG-01` (M) — ETA e-Receipt Adapter (B2C):**
  - Registers each POS device with ETA (`pos_serial`, `os_version`, OAuth2 client credentials per POS).
  - Builds full **ETA e-Receipt v1.2** JSON (`seller.rin`, `branchCode`, `branchAddress`, `activityCode`, `deviceSerialNumber`, `header.previousUUID`, `header.referenceUUID` for returns, `itemData` with `unitType`, `taxableItems`, discounts, root `taxTotals`, `paymentMethod`).
  - Computes canonical uppercase serialization & SHA-256 `uuid`, chains `previousUUID` atomically per registered POS device, generates scannable ETA QR URL, submits in real time via per-POS OAuth2 token, parses both `acceptedDocuments` and `rejectedDocuments`.
  - Runs an **automatic background retry worker** enforcing ETA's strict **24-hour submission window** (refusing/alerting stale receipts rather than submitting past deadline) and firing failure alerts (`NOT-01`/`NOT-02`).
- **`CMP-EG-02` (M) — EGS / GS1 Item Code Mapping:** Mandatory validated EGS (`EG-<RIN>-<code>`) or GS1 GTIN mapping on every sellable catalog item; blocks submission of unmapped items.
- **`CMP-EG-03` (S) — ETA e-Invoice Adapter (B2B):** Signed B2B e-Invoice v1.0 generation (CAdES-BES via USB token/HSM) and submission to `/api/v1/documentsubmissions` for corporate clients, clinics, and hospitals.
- **`CMP-EG-04` (C) — EDA EPTTS Track-and-Trace Adapter:** Ready to transmit GS1 EPCIS 2.0 pharmacy dispense/return events once EDA extends EPTTS beyond Phase 1 importers to retail pharmacies (built on top of `POS-02` DataMatrix scanning).

### 17.2 Saudi Arabia Compliance Pack
- **`CMP-SA-01` (M Saudi) — ZATCA Phase 2 (Fatoora) Adapter:**
  - Full cryptographic onboarding: ECDSA `secp256k1` keypair + CSR generation → Compliance CSID → Production CSID renewal.
  - Generates schema-valid **UBL 2.1 XML** (supporting standard B2B `0100000`, simplified B2C `0200000`, credit note `381`, debit note `383`, full addresses, CRN, VAT IDs, line tax categories, `UBLExtensions`, `Signature`).
  - Canonicalizes XML (C14N 1.1 excluding extensions/signature/QR), signs with real **ECDSA XMLDSig**, maintains an atomic per-branch **ICV & PIH hash chain** (using ZATCA's spec genesis PIH `base64(SHA256("0").hexdigest())`), and encodes **all 9 TLV QR tags** (including Tag 9 CSID signature).
  - Submits to Fatoora API: **real-time Clearance** for B2B before sharing; **Reporting within 24 hours** for simplified B2C, persisting signed XML for legal retention.
- **`CMP-SA-02` (M Saudi) — SFDA Drug Track & Trace (RSD) Adapter:**
  - Integrates with SFDA RSD SOAP/XML interface (with WS-Security auth) to report per-pack `(GTIN, Serial, Batch, Expiry, GLN)` events: **Accept** (goods receipt), **Dispense** (POS sale), **Return** (supplier/customer), and **Transfer** (inter-branch).
  - Includes persistent offline retry queue and an automated **Daily Reconciliation Report** comparing dispensed packs vs RSD confirmations to prevent SAR 1.7M–5M non-compliance penalties.
- **`CMP-SA-03` (M Saudi) — SFDA Shortage Notice:** Records expected supply interruptions, enforces SFDA's **6-month (`>= 180 days`) advance notice** validation, alerts management, and logs authority submission status.
- **`CMP-SA-04` (S) / `INS-03` (M Saudi) — NPHIES Adapter:** Full HL7 FHIR R4 payer exchange (detailed in `§7.3`).

### 17.3 European Union / Germany Compliance Pack
- **`CMP-EU-01` (C) — FMD / securPharm (Delegated Reg. EU 2016/161):**
  - **Art. 25:** Verifies safety features & decommissions the pack's unique identifier via national repository (securPharm NMVS mTLS API) at the moment of supply; also supports Art. 13 10-day reactivation on undo/return.
  - **Art. 29:** When repository is unreachable, buffers identifier offline for automatic decommissioning on reconnect (while preventing duplicate local dispensing of buffered serials).
  - **Art. 30:** If anti-tampering seal is broken, pack is already decommissioned, or previously flagged as suspected falsification, enforces a **permanent hard stop** (`allow_dispense = False` on 2nd, 3rd, and all subsequent scans) and dispatches authority notification.
- **`CMP-EU-02` (C) — German e-Invoicing (XRechnung & ZUGFeRD — EN 16931):**
  - Generates and parses schema-valid **XRechnung 3.0** (UBL/CII) and **ZUGFeRD** (PDF/A-3 with embedded CII XML) supporting mixed `19%` / `7%` VAT rates.
  - Flags small receipts `<= EUR 250` as exempt from structured B2B mandate; archives all B2B e-invoices immutably for **8 years**.
- **`CMP-EU-03` (C) — KassenSichV Certified Cloud TSE:**
  - Integrates with a BSI-certified Cloud TSE provider (e.g., fiskaly / Swissbit) executing full `start → update → finish` transaction signing, monotonic `transaction_number` & `signature_counter`, receipt KassenSichV §6 QR/metadata printing, and **DSFinV-K / TAR** tax-audit export.

---

## 18. AI Analytics Premium Tier (`AI-CUS`, Segments, Predictions, `AI-ALR`, `AI-ASK`, `AI-GRD`)

### 18.1 Infrastructure & Cold-Start Behavior
- Runs on a dedicated **Analytics Warehouse (ClickHouse or PostgreSQL)** populated by a **nightly ETL pipeline** from MariaDB/ERPNext, isolating analytical queries from live POS traffic.
- **6-Month Cold-Start Rule:** Branches with `< 180 days` of sales history transparently use rule-based statistical fallbacks and display a clear `"Rule-based estimate (< 6 months history)"` indicator; branches with `>= 180 days` run trained per-tenant ML models (`LightGBM` / `statsmodels`).

### 18.2 Customer Analytics (`AI-CUS-01` – `AI-CUS-05`)
- **`AI-CUS-01` — Customer 360:** Aggregated profile per pseudonymized customer: total visits, spend, average basket size, category mix, payment method breakdown, insurance vs cash share, preferred branch, and ordering channel (in-store / app / web / WhatsApp).
- **`AI-CUS-02` — Nightly RFM Scoring:** Nightly batch recalculation of Recency, Frequency, and Monetary quintiles (1–5) normalized per tenant & currency.
- **`AI-CUS-03` — Customer Lifetime Value (CLV):** 12-month predicted spend per customer (with confidence interval and annualization for newer cohorts).
- **`AI-CUS-04` — Retention Cohorts:** Month-by-month retention matrix grouped by month of first purchase, filterable by **Branch** and **Channel**.
- **`AI-CUS-05` — Market Basket Analysis:** Association rule mining across transaction lines outputting **Support**, **Confidence** (bidirectional `A → B` and `B → A`), and **Lift** (2+ item sets) to power shelf placement and promotional bundles.

### 18.3 Customer Segments (9 Default Rules & Privacy Gating)
| # | Segment | Definition Rule | Health-Sensitive? |
| :--- | :--- | :--- | :--- |
| 1 | **High Spenders** | Dynamic top 10% (90th percentile) of tenant's 12-month spend | No |
| 2 | **Regular Refill Buyers** | Same item purchased `3+` times at steady intervals | **Yes** (when chronic Rx) |
| 3 | **Chronic Category Buyers** | Repeat purchases within a chronic ATC therapeutic group (e.g., diabetes `A10`, hypertension `C09`) | **Yes** |
| 4 | **Seasonal Buyers** | Purchase volume clusters strongly in specific seasons (cold/flu, allergy, Ramadan, summer) | Usually No |
| 5 | **Mother & Baby** | Purchases baby formula, diapers, baby-care categories | Low |
| 6 | **Beauty & Cosmetics** | Skincare & cosmetics account for `> 50%` of spend | No |
| 7 | **At Risk** | Current visit gap `>= 2×` customer's usual purchase interval | No |
| 8 | **Lost** | No purchase in `(2× usual interval) + 60 days` | No |
| 9 | **New** | First purchase within the last 30 days | No |

- **Consent & Saudi PDPL Enforcement (`DP-02`, `DP-03`):** Customers without explicit `consent_ai_health_segments` are excluded from individual sensitive segments (while still counted in anonymized aggregate statistics). In **Saudi Arabia**, health-segment marketing is **unconditionally blocked** regardless of consent.

### 18.4 Predictive Models (8 Predictions)
1. **Demand Forecast:** Daily units per `(item, branch)` for the next `4–12 weeks` with upper/lower confidence bounds via per-tenant `LightGBM` incorporating seasonality, **Ramadan / Eid & national holiday calendars**, price changes, and promotions (moving-average fallback for sparse items or `< 6 months` history).
2. **Reorder Suggestion:** Combines demand forecast + supplier lead time + demand-variance safety stock + pack-size rounding + supplier bonus tiers − net usable stock (excluding units expiring before expected sale).
3. **Next Refill Date:** Per-item purchase-interval model predicting the exact next refill window for each consented chronic customer.
4. **Churn Risk:** 60-day stop-buying probability from a classification model trained on RFM features and visit-gap trajectory.
5. **Expiry Risk:** Predicts unsold units per `(batch, branch)` by comparing remaining batch quantity against forecasted demand before `expiry_date`.
6. **Stock-Out Risk:** Computes exact `days_of_cover` and projected `stockout_date` per `(item, branch)`.
7. **Price Change Watch:** Detects supplier cost increases/decreases relative to the last purchase receipt and regulated retail margin impact.
8. **Sales Anomalies:** Statistical outlier detection flagging unusual spikes **or** drops per **Branch**, **Item**, and **Cashier** (monitoring voids, discounts, and returns normalized by shift volume).

### 18.5 Smart Alerts & Offers (`AI-ALR-01` – `AI-ALR-07`)
- **`AI-ALR-01` Stock-Out Alert:** *"Item X runs out on Thursday at Branch 2; order 40 packs today"* → one-click Draft PO.
- **`AI-ALR-02` Expiry Transfer Alert:** *"EGP 6,200 of Batch Y expires within 60 days at Branch 1; Branch 3 sells it 4× faster"* → one-click Draft Transfer (or markdown/return fallback if no faster branch exists).
- **`AI-ALR-03` Refill Due Queue:** Customers due this week with verified consent status and one-click approved WhatsApp/SMS reminder template.
- **`AI-ALR-04` Win-Back Offers:** At-risk customers paired with suggested non-health promotional offers.
- **`AI-ALR-05` Suggested Bundles:** High-lift product bundles (e.g., cold-and-flu pack) with margin preview.
- **`AI-ALR-06` Best Send Time:** Optimal hour-of-day per customer inferred from historical purchase & interaction timestamps.
- **`AI-ALR-07` Cashier Anomaly:** Flags abnormal void, discount, or return rates per shift for owner fraud review.

### 18.6 Bilingual AI Data Assistant (`AI-ASK-01` – `AI-ASK-02`)
- **`AI-ASK-01` Natural-Language Tenant Analytics (Arabic & English):** Translates business questions (e.g., *"What were my top-selling antibiotics last month in Branch 2?"* / *"ما هي أكثر المضادات الحيوية مبيعاً الشهر الماضي؟"*) into verified read-only SQL strictly scoped to `tenant_id`, executes against the tenant's analytics warehouse, displays both the **generated SQL query** and the **result answer**, and sends **zero customer PII** to any LLM.
- **`AI-ASK-02` Hard Medical-Device Guardrail:** Immediately blocks any diagnostic, treatment, recommendation, or dosing query in Arabic (handling all orthographic variants with/without hamza/tatweel) or English, while allowing legitimate business analytics questions (e.g., *"Top prescribed items last month"*).

### 18.7 AI Guardrails (`AI-GRD-01` – `AI-GRD-04`)
- **`AI-GRD-01`:** Every prediction outputs its **confidence range** and exact **data period (`start_date`–`end_date`)** used.
- **`AI-GRD-02`:** Strictly advisory — **zero automated execution**; a human must approve every PO, transfer, discount, or customer message.
- **`AI-GRD-03`:** Models train strictly **per tenant** with zero cross-tenant customer data mixing; cross-tenant benchmarks use only anonymized aggregates with explicit tenant opt-in.
- **`AI-GRD-04`:** Tracks and displays historical forecast accuracy (**MAPE %**) per tenant over time.

---

## 19. Data Protection & Privacy Compliance (`DP-01` – `DP-10`)

- **`DP-01` (M) — Granular Consent Manager:** Separate consent records per customer (`transactional_messages`, `refill_reminders`, `marketing`, `ai_health_segments`), storing status (`Granted`/`Withdrawn`), timestamp, capture channel (`POS`/`App`/`WhatsApp`/`Paper`), consent text wording version, and Arabic-first wording in Egypt & Saudi Arabia.
- **`DP-02` (M) — Health Consent Enforcement:** Without explicit health consent, customers are automatically excluded from sensitive AI segments and refill reminders while remaining counted in anonymized aggregate metrics.
- **`DP-03` (M) — Saudi PDPL Health-Marketing Ban:** Hard-blocks all marketing messages derived from health/Rx segments for Saudi tenants regardless of consent (handles all region aliases: `Saudi Arabia`, `SA`, `KSA`). Refill reminders are strictly positioned as customer-requested service notifications.
- **`DP-04` (M) — Regional Data Residency:** Routes and hosts Saudi tenants in KSA, EU tenants in the EU, and Egypt tenants in Egypt (or documented lawful transfer region).
- **`DP-05` (M) — Data Subject Rights (DSR):**
  - **Export:** Full customer data export in **PDF** and **JSON** covering profile, consents, invoices, prescriptions, chronic profile, delivery orders, insurance claims, and loyalty.
  - **Rectify:** Audited customer data correction workflow.
  - **Delete / Anonymise:** Irreversibly scrubs PII across `Customer`, linked `Contact`, and `Address` records while **preserving legally mandated records** (tax documents, controlled-drug register, Rx archives) anonymized or locked per statute.
- **`DP-06` (M) — Retention Schedules & Auto-Anonymisation:** Configurable retention periods per record type and country pack with a scheduled background job that automatically anonymizes expired records once statutory retention ends.
- **`DP-07` (M) — Breach Incident Workflow:** Incident log with an accurate UTC-synchronized **72-hour regulatory deadline countdown** (hourly escalation alerts to Owner/DPO) and pre-built notification templates for **Egypt PDPC** (72h + 3 working days to subjects), **Saudi SDAIA**, and **EU supervisory authorities**.
- **`DP-08` (M) — Role Limits & Field-Level Masking:** Enforces `ROLE-03` PHI restrictions and masks sensitive fields (National ID, phone number) by default in exports and non-regulator reports.
- **`DP-09` (S) — Pseudonymised Analytics:** Replaces customer identifiers with salted per-tenant HMAC-SHA256 tokens (salt stored in secrets manager/vault, never hardcoded) before data enters the analytics store; real names/phones are re-joined only inside authorized UI sessions.
- **`DP-10` (S) — Governance Documentation:** Built-in GDPR Art. 30-style **Record of Processing Activities (ROPA)** register and **DPIA** template per tenant.

---

## 20. Offline Engine, Hardware Integrations, Audit & Operational Features

### 20.1 Offline Resilience & Conflict Resolution (`NFR-01`, `NFR-02`)
- Local POS database (IndexedDB / SQLite) + PWA Service Worker guarantees **72+ hours** uninterrupted selling, returns, held carts, and shift close.
- Server remains source of truth for inventory; offline sales post as stock movements (never overwriting quantities).
- Sync conflicts (`Duplicate Serial Sold`, `Negative Stock Conflict`, `Invalid Batch`, `Tax Window Exceeded`) route to a dedicated **Sync Exceptions Queue** with manager resolution workflows and notifications.

### 20.2 Performance, Scale & Availability (`NFR-03` – `NFR-05`)
- Barcode scan → cart line `< 300 ms`; item search `< 500 ms` across 100k items; checkout `< 2 s` (excluding external card terminal); 50-branch owner dashboard load `< 3 s`.
- Horizontally scalable to 1,000 tenants, 5,000 POS terminals, 50M sale lines/year; 99.5% cloud uptime (99.9% Enterprise); POS completely unaffected by cloud downtime.

### 20.3 Security, Audit Log & Operations (`NFR-08` – `NFR-15`)
- **Security (`NFR-08`):** TLS 1.2+, AES-256 encryption at rest, strict per-tenant isolation + API authentication on every microservice, OWASP ASVS Level 2, mandatory 2FA (TOTP) for Owner/Admin, password policy, POS inactivity auto-lock/session timeout, API rate limiting.
- **Immutable Audit Log (`NFR-09`):** Append-only log recording every create, edit, cancel, and delete on prices, stock, sales, users/roles, PIN overrides, and settings (`who`, `when`, `device/IP`, `before/after` diff), retained at least as long as tax records and impossible to delete even by Owner.
- **Backups & DR (`NFR-10`):** Automated nightly full + 15-minute point-in-time recovery (PITR), 35-day retention, same-country secondary region replication (`RPO <= 15 min`, `RTO <= 4 h`).
- **Observability & Updates (`NFR-14`, `NFR-15`):** Centralized per-tenant metrics/logs/alerts, Nexus Support compliance failure-rate monitor (tax & T&T), zero-downtime cloud deploys, and signed POS auto-updates outside shift hours with rollback.

### 20.4 Hardware & External Integrations (`§9`)
- **Hardware:** USB/Bluetooth 1D/2D GS1 HID scanners; mobile/tablet camera scanning (counts, GRN, driver app); 58/80mm ESC/POS thermal printers (USB/LAN/Bluetooth + Arabic raster); Zebra ZPL & TSC TSPL label printers; printer-kick cash drawer; USB/serial/secondary-screen customer display.
- **Payments:** Standalone & integrated bank/mada card terminals (Geidea, Paymob, NBE, Neoleap); online gateways (Paymob, Fawry, Moyasar, HyperPay, Tap, Stripe); wallets (Vodafone Cash, InstaPay, STC Pay, Apple Pay).
- **Messaging & External APIs:** WhatsApp Business Cloud API, country SMS gateways, transactional email, accounting APIs/exports (Odoo, ERPNext, Daftra, Qoyod, DATEV), third-party couriers (Bosta, etc.), and a scoped **Public REST API + HMAC-signed Webhooks** for chains and partners.
