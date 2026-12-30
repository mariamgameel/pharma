# SRS coverage, 30 December 2026

Checked against `Pharmacy management system SRS.pdf`, requirement by requirement, in the till (`pos-app`), the back office (`nexus_pharmacy`) and the four services.

- **Built**: there is a screen and back-office code for it. Tested here with automated tests and sample data, not on a running back office.
- **Partly**: something named in the last column is missing.
- **Not built**: nothing usable yet.

## Not built, or only partly

| Requirement | State | What is missing |
|---|---|---|
| APP-01 customer app (iOS/Android) | Partly | The web shop works on phones. There are no native apps in the stores. |
| BR-05, NOT-03, NFR-12 owner and driver apps | Partly | The till's web app covers the owner's view and browser notifications. There are no native apps. A driver has no screen of their own; staff update the order. |
| CMP-SA-01 ZATCA | Partly | Invoices, QR, hash chain and onboarding run in test mode only. The live connection is not built. |
| CMP-SA-02 RSD, CMP-SA-03 shortage notice | Partly | Messages are made and stored; nothing is sent to SFDA. |
| INS-03, CMP-SA-04 NPHIES | Partly | Eligibility, pre-approval, claims and matching run in test mode only. |
| RX-05 national e-prescriptions | Not built | Wasfaty and E-Rezept need the authorities' access rules. The screen says "not connected". |
| CMP-EU-01 FMD, CMP-EU-03 TSE | Partly | Test mode. A certified TSE and access to the national repository are needed. |
| CMP-EG-03 ETA e-invoice (B2B) | Partly | Invoices are prepared and wait for a signature. ETA requires a signing token or HSM, which is not connected. |
| CMP-EG-04 EPTTS | Partly | Pack events are prepared; EDA has not published where pharmacies send them. |
| CAT-01 master drug list | Partly | Import works. The official EDA and SFDA lists are not included and have to be loaded. |
| CAT-07 drug interactions | Partly | A short built-in list. The SRS asks for a licensed database. |
| CMP-SA payments (§9) | Partly | Moyasar and Tap are there. HyperPay is not. |
| Plans (§13) | Partly | Shops, tills and people per plan are limited. Features are not switched off by plan, except AI. |
| NFR-03, NFR-04 speed and scale | Not measured | Needs a load test on the real server. |
| NFR-05, NFR-11, DP-04 availability, hosting, data region | Not built | Depends on where you host. The region is only recorded on the company. |
| NFR-08 security | Partly | Two-step sign-in, sessions, rate limits and isolation are there. Encryption of the server's disks and the yearly penetration test are not. |
| NFR-10 backups | Partly | Nightly copy kept 35 days, plus a log of every change to roll forward. Copying to a second place and testing a restore are yours to arrange. |
| NFR-14 observability | Partly | Health checks and failure counts exist. There is no central log and alert system. |
| NFR-15 updates | Partly | The web till updates itself. The Windows app has no automatic update. |

## Built

| Area | Requirements | Where on the till |
|---|---|---|
| Roles | ROLE-01 to 05, copying a role, support access with the owner's consent | Settings; the rest in the back office |
| Selling | POS-01 to 15, including exchanges, camera scan and SMS or WhatsApp receipts | Sell, OTC kiosk |
| Catalog | CAT-02 to 06 | Catalog, Price import |
| Stock | STK-01 to 09, including counting by shelf and approved adjustments | Stock & Expiry, Stock count, Quarantine |
| Prescriptions | RX-01 to 04, 06, 07 | Prescriptions, Customers |
| Insurance | INS-01, 02, 04, 05 | Insurance |
| Purchasing | PUR-01 to 07 (PUR-07 sends to one address you configure; not tried with a real distributor) | Purchasing |
| Branches | BR-01 to 04 (a branch has its own prices through the price list on its POS Profile) | Transfers, Purchasing |
| Delivery | DEL-01 to 05 (courier: Bosta) | Orders & Drivers |
| Accounting | ACC-01 to 05 | Accounting & Reports |
| Customers | CUS-01 to 04 | Customers |
| Reports | REP-01 to 06 | Accounting & Reports |
| Web shop | APP-02, 03, 04 | Web shop, WhatsApp |
| Home | SRS 4.13, for any branch and period | Home |
| Alerts | NOT-01, 02 | Bell, Settings |
| Egypt | CMP-EG-01, 02 (live mode exists; needs your ETA credentials) | Automatic |
| Germany | CMP-EU-02 XRechnung and ZUGFeRD | Purchasing |
| AI | AI-CUS-01 to 05, AI-ALR-01 to 07, AI-ASK, AI-GRD (the comparison with other pharmacies needs several to take part) | AI analytics, Customers |
| Privacy | DP-01 to 03, 05 to 10 | Compliance & Privacy, Customers |
| General | NFR-01, 02, 06, 07 (Arabic digits by setting), 09, 13 (built to it, no formal audit) | Everywhere |

## Written but never run against the real service

Paymob, Fawry, Moyasar, Tap, Stripe, Bosta, the distributor link, SMS, WhatsApp and browser notifications. Each needs your account; the names to fill in are in `.env.example`. Try each one in its test mode first.
