# Nexus PharmaOS Design System

**Version:** 1.0  
**Covers:** every module in `features.md` (sections 1–20), on web back office, POS, kiosk, customer display, Flutter apps and print  
**Languages:** Arabic (RTL), English, German  
**Themes:** Light (default), Dark

IDs such as `POS-04` point to the requirement in `features.md`. Where this file and `features.md` disagree on behaviour, `features.md` wins. Where they disagree on appearance, this file wins.

---

## Contents

1. [Design direction](#1-design-direction)
2. [Principles](#2-principles)
3. [Color](#3-color)
4. [Typography](#4-typography)
5. [Space, shape and depth](#5-space-shape-and-depth)
6. [Icons, imagery and motion](#6-icons-imagery-and-motion)
7. [Layout and navigation](#7-layout-and-navigation)
8. [Core components](#8-core-components)
9. [Pharmacy components](#9-pharmacy-components)
10. [Status language](#10-status-language)
11. [Data visualization](#11-data-visualization)
12. [Screen patterns](#12-screen-patterns)
13. [Roles, plans and privacy in the UI](#13-roles-plans-and-privacy-in-the-ui)
14. [Arabic, English and German](#14-arabic-english-and-german)
15. [Accessibility](#15-accessibility)
16. [Voice and microcopy](#16-voice-and-microcopy)
17. [Mobile apps, kiosk and customer display](#17-mobile-apps-kiosk-and-customer-display)
18. [Print](#18-print)
19. [Design tokens (code)](#19-design-tokens-code)
20. [Feature coverage map](#20-feature-coverage-map)
21. [Review checklist and open decisions](#21-review-checklist-and-open-decisions)

---

## 1. Design direction

The look combines two references. Each contributes specific things.

| Taken from | What we keep | How it is used in PharmaOS |
| :--- | :--- | :--- |
| **Reference A** (green finance dashboard) | Warm stone canvas, white cards, sage-green gradient card, floating white icon rail, thin line charts, half-circle gauge, small tinted delta pills | Owner dashboard, reports, back-office shell, brand color |
| **Reference B** (cream learning dashboard) | Near-black pills for active items, one bright amber accent, sunken cream cards inside white cards, large radii, segmented filters, light/dark switch | Active states, task and approval lists, order cards, filters, "today" and AI markers |

**In one line:** a calm stone-and-white workspace, sage green for the brand, ink black for what is active, and amber for the one thing worth noticing.

### What we changed from the references, and why

| In the references | In PharmaOS | Reason |
| :--- | :--- | :--- |
| Pale grey small text | Text tokens that all reach 4.5:1 | Read quickly, at arm's length, under shop lighting |
| Light sage gradient under white text | Gradient starts at a deeper sage | White on the original light end is too faint |
| Icon-only navigation | Icons with labels, collapsible | The product has 15 destinations, too many to memorize |
| Loose layout everywhere | Three densities (§5.2) | A till and a stock table need more rows than an overview |
| Decorative illustrations | Removed from work screens | Screen area goes to batches, prices and warnings |

---

## 2. Principles

1. **Safety outranks beauty.** Expired, controlled, quarantined and falsified items look different from everything else, and nothing decorative borrows their styling.
2. **Color never works alone.** Every status has a color, an icon and a word.
3. **The till never waits.** Show the result locally first and sync afterwards. No full-screen spinner at POS.
4. **One primary action per view.** One green button. Everything else is quieter.
5. **Show the reason next to the block.** A blocked action says what is wrong and what to do next, in the same place.
6. **Arabic is designed first, not flipped afterwards.** Every component is reviewed in RTL before it is approved.
7. **AI suggests, people decide.** AI output always shows confidence and data period, and ends in a draft (`AI-GRD-01`, `AI-GRD-02`).

---

## 3. Color

### 3.1 Brand scales

**Sage (brand)**

| Token | Hex | Use |
| :--- | :--- | :--- |
| `sage-50` | `#F3F7F4` | Selected row background |
| `sage-100` | `#E4EEE8` | Icon tiles, soft buttons, gauge track |
| `sage-200` | `#C9DBD0` | Chart area fill, dividers on tint |
| `sage-300` | `#A3C2B0` | Dark-theme links |
| `sage-400` | `#7FA08D` | Decorative lines only, never text |
| `sage-500` | `#5C8570` | Icons, large graphics |
| `sage-600` | `#466B58` | **Primary button, links, focus** |
| `sage-700` | `#38574A` | Hover and pressed, text on `sage-100` |
| `sage-800` | `#2A4238` | Deep panels |

**Stone and ink (neutrals)**

| Token | Hex | Use |
| :--- | :--- | :--- |
| `canvas` | `#EAE9E3` | App background |
| `surface` | `#FFFFFF` | Cards, rail, tables |
| `sunken` | `#F4F2ED` | Cards inside cards, inputs, table headers |
| `line` | `#E2E0D9` | Dividers (decorative) |
| `line-control` | `#868D88` | Borders of inputs and checkboxes |
| `ink-3` | `#616864` | Captions, placeholders |
| `ink-2` | `#565D59` | Secondary text |
| `ink` | `#1C1F1E` | Main text, active pills |

**Amber (accent)**

| Token | Hex | Use |
| :--- | :--- | :--- |
| `amber` | `#FACB2E` | Active nav icon on ink, today marker, AI marker, focus ring on ink |
| `amber-soft` | `#FFF6D6` | Background of AI cards |

**Hero gradient:** `linear-gradient(135deg, #527A66 0%, #38574A 100%)` with white text. Use it on **one card per screen**, for the most important number.

### 3.2 Semantic colors

Each has a soft pair for badges and banners.

| Meaning | Text | Soft background | Use |
| :--- | :--- | :--- | :--- |
| `success` | `#1F6B45` | `#E3F3EA` | Accepted, paid, synced, in range |
| `warning` | `#7A5200` | `#FFF3CC` | Low stock, needs attention soon |
| `near-expiry` | `#8F4A00` | `#FFE8D1` | Near-expiry batches only |
| `danger` | `#A8281E` | `#FCE8E6` | Expired, rejected, blocked, destructive |
| `info` | `#2B5C8A` | `#E6EFF8` | Neutral system information, in transit |
| `clinical` | `#5B4691` | `#EEEAF8` | Prescription and controlled drugs only |
| `neutral` | `#565D59` | `#EFEDE7` | Draft, closed, not applicable |

Solid fills: `danger-solid #B3372B` and `clinical-solid #5B4691`, both with white text.

### 3.3 Rules

- **Violet belongs to clinical content.** It marks Rx and controlled drugs, never marketing, AI or decoration. The one exception is chart series 4 (§11), which is never used on a clinical chart.
- **Orange belongs to near-expiry.** General warnings use yellow.
- **Solid amber is a highlight, not a warning.** Warnings use the soft yellow pair with an icon.
- **Brand sage is not "success".** Success always has its own green and a check icon.
- **Ink fill means "currently active"**: a selected tab, filter or nav item. It is not a button style.
- `sage-400` and `sage-500` never carry small text.
- At POS, at most one solid danger area may be visible at a time.

### 3.4 Dark theme

For low-light counters and night shifts. The user can switch at any time, and the choice is stored per user.

| Role | Light | Dark |
| :--- | :--- | :--- |
| `canvas` | `#EAE9E3` | `#121514` |
| `surface` | `#FFFFFF` | `#1B1F1D` |
| `sunken` | `#F4F2ED` | `#242927` |
| `line` | `#E2E0D9` | `#303633` |
| `line-control` | `#868D88` | `#6F7873` |
| `ink` | `#1C1F1E` | `#F1F2EE` |
| `ink-2` | `#565D59` | `#B4BBB6` |
| `ink-3` | `#616864` | `#929A95` |
| `primary` / text on it | `#466B58` / `#FFFFFF` | `#8FB39F` / `#121514` |
| `active` / text on it | `#1C1F1E` / `#FFFFFF` | `#F1F2EE` / `#121514` |

In dark, depth comes from lighter surfaces, not shadows. The hero gradient stays the same. Receipts, labels, prescription scans and QR codes always sit on white.

---

## 4. Typography

### 4.1 Families

| Script | Family | Fallback |
| :--- | :--- | :--- |
| Latin (EN, DE) | **Figtree** | `system-ui, sans-serif` |
| Arabic | **IBM Plex Sans Arabic** | `Tahoma, sans-serif` |
| Codes (batch, serial, UUID, GTIN) | **IBM Plex Mono** | `ui-monospace, monospace` |

**Self-host all fonts and pre-cache them in the Service Worker.** The POS must run 72+ hours with no internet (`POS-11`), so a font CDN is not allowed.

### 4.2 Scale

| Token | Size / line | Weight | Use |
| :--- | :--- | :--- | :--- |
| `display` | 40 / 48 | 600 | POS grand total, kiosk headings |
| `metric` | 28 / 36 | 600 | Dashboard numbers |
| `h1` | 24 / 32 | 600 | Page title |
| `h2` | 18 / 26 | 600 | Card title |
| `h3` | 16 / 24 | 600 | Section inside a card, cart item name |
| `body` | 14 / 22 | 400 | Default text |
| `body-strong` | 14 / 22 | 600 | Emphasis, table totals |
| `label` | 13 / 18 | 500 | Form labels, badges, buttons |
| `caption` | 12 / 16 | 400 | Timestamps, helper text. **Smallest allowed size** |
| `code` | 13 / 20 | 500 | Batch, serial, GTIN |

### 4.3 Rules

- Arabic text uses the same size with **+2px line height**, and no letter spacing, italics or uppercase.
- Numbers that line up in columns use `font-variant-numeric: tabular-nums`. Any replacement font must support this (`tnum`). DM Sans, for example, does not, so prices would not line up.
- Money aligns to the end of the column. Currency code is `caption` size: `1,240.50 EGP`.
- POS density raises `body` to 16 and `label` to 14.
- Sentence case everywhere. Weights used: 400, 500, 600.

---

## 5. Space, shape and depth

### 5.1 Spacing

4px base: `4, 8, 12, 16, 20, 24, 32, 40, 48, 64` as `space-1` to `space-10`.

Default card padding is 20, gap between cards 16, page margin 24 (16 on mobile).

### 5.2 Density

| Density | Row | Control | Used in |
| :--- | :--- | :--- | :--- |
| `comfortable` | 56 | 44 | Dashboard, settings, customer app |
| `compact` | 40 | 36 | Stock, catalog, claims, ledgers, reports |
| `pos` | 64 | 56 | POS, kiosk (72 controls), driver app |

Compact is for mouse and keyboard. On touch devices, controls return to 44 or larger.

### 5.3 Radius

| Token | Value | Use |
| :--- | :--- | :--- |
| `radius-sm` | 8 | Checkbox, tag, code chip |
| `radius-md` | 12 | Inputs, inner tiles, table container |
| `radius-lg` | 20 | Cards, panels, dialogs |
| `radius-xl` | 28 | App frame, kiosk panels |
| `radius-full` | 999 | Buttons, tabs, badges, nav rail, search |

A nested shape always has a smaller radius than its container.

### 5.4 Elevation

| Token | Value | Use |
| :--- | :--- | :--- |
| `shadow-0` | none | Cards on canvas (default) |
| `shadow-1` | `0 1px 2px rgb(28 31 30 / .05), 0 4px 16px rgb(28 31 30 / .04)` | Rail, sticky pay bar |
| `shadow-2` | `0 8px 32px rgb(28 31 30 / .12)` | Menus, drawers, popovers |
| `shadow-3` | `0 24px 64px rgb(28 31 30 / .20)` | Dialogs, PIN pad |

White on stone already separates cards, so cards need no border and no shadow.

---

## 6. Icons, imagery and motion

**Icons:** Lucide or an equivalent outline set. 1.75px stroke, sizes 16, 20 and 24. Bundle locally. Fill an icon only in the active nav item.

| Concept | Icon | Concept | Icon |
| :--- | :--- | :--- | :--- |
| Prescription | `file-text` + "Rx" | Quarantine | `shield-alert` |
| Controlled drug | `lock` | Expired | `calendar-x` |
| Fridge | `snowflake` | Near-expiry | `calendar-clock` |
| Excursion | `thermometer` | Offline | `cloud-off` |
| Transfer | `arrow-left-right` | Tax document | `receipt` |
| Insurance | `umbrella` | AI | `sparkles` |

**Icon tile:** 40px circle, `sage-100` with a `sage-700` icon. This is the round tile from Reference A's stat cards.

**Imagery:** product photos on white, 12 radius, `object-fit: contain`. With no photo, show a dosage-form icon on `sunken`. Never use stock photos of people on work screens.

**Motion**

| Token | Duration | Use |
| :--- | :--- | :--- |
| `motion-fast` | 120ms | Hover, press, toggle |
| `motion-base` | 200ms | Menu, tab, toast |
| `motion-slow` | 280ms | Drawer, dialog |

Easing is `cubic-bezier(.2, 0, 0, 1)`. A scanned cart line appears immediately, then its highlight fades over 600ms. No count-up animation on money. With `prefers-reduced-motion`, keep opacity changes only.

---

## 7. Layout and navigation

### 7.1 Breakpoints

| Name | Width | Layout |
| :--- | :--- | :--- |
| `sm` | below 640 | One column, bottom tab bar |
| `md` | 640–1023 | 6 columns, collapsed rail |
| `lg` | 1024–1439 | 12 columns, collapsed rail |
| `xl` | 1440 and up | 12 columns, expanded rail, content max 1600 |

### 7.2 Back-office shell

```text
┌──────────────────────────────────────────────────────────────────┐
│ canvas                                                           │
│  ╭──────╮  Good morning, Mona        ( Search… ⌘K )  ☁  🔔  ◐  👤 │
│  │  ●   │  Branch ▾   Today ▾                                    │
│  │  ○   │                                                        │
│  │  ○   │  ┌ card ┐ ┌ card ┐ ┌ card ┐ ┌ hero card ┐             │
│  │  ○   │  └──────┘ └──────┘ └──────┘ └───────────┘             │
│  │      │  ┌ wide card ───────┐ ┌ card ┐ ┌ card ┐               │
│  │  ⚙   │  │                  │ │      │ │      │               │
│  ╰──────╯  └──────────────────┘ └──────┘ └──────┘               │
└──────────────────────────────────────────────────────────────────┘
```

- **Rail:** floating white capsule, 72 collapsed, 248 expanded. Active item is an ink pill with an amber icon. Collapsed items show a tooltip and have an accessible name.
- **Top bar:** page title, global **Branch** and **Date** filters, search, sync state, notifications, theme, profile.
- **Branch filter** is always visible for anyone with more than one branch, because roles differ per branch (`ROLE-01`). Changing branch reloads permissions.

### 7.3 Navigation map

| Group | Destinations |
| :--- | :--- |
| Daily work | Home, Sell (POS), Prescriptions, Orders |
| Stock | Catalog, Stock, Purchasing, Transfers |
| Money | Insurance, Finance, Reports |
| People | Customers |
| Control | AI analytics, Compliance, Settings |

Show only what the user's role, plan and country pack allow. If more than 8 items remain, the collapsed rail keeps the 7 most relevant to the role and adds **More**.

### 7.4 Overlays

| Need | Use |
| :--- | :--- |
| Quick look or edit while keeping the list visible | Side drawer, 480 wide |
| Short decision | Dialog, 440 wide |
| Second-user approval | PIN dialog (§9.4) |
| Long task (import, count, onboarding) | Full page with steps |

Never open a dialog on top of a dialog. The PIN dialog is the only exception.

---

## 8. Core components

Every interactive component defines these states: default, hover, focus, pressed, disabled, loading and, where relevant, error and read-only.

**Focus ring:** 2px `sage-600` with a 2px gap. On ink or gradient, the ring is `amber`.

### 8.1 Button

| Variant | Style | Use |
| :--- | :--- | :--- |
| Primary | `sage-600`, white | The main action, one per view |
| Secondary | `sunken`, `ink` | Other actions |
| Soft | `sage-100`, `sage-700` | Inline positive action, such as "Create PO" |
| Ghost | Transparent, `ink-2` | Toolbar |
| Danger | `danger-solid`, white | Void, dispose, delete |

- Shape is a full pill. Heights are 36, 44 and 56. Horizontal padding is 16, 20 and 28.
- Loading keeps the button width and replaces the icon with a spinner.
- If a disabled button's reason is not obvious, show it in text beside the button. A tooltip alone does not work on touch.

### 8.2 Card

| Variant | Style |
| :--- | :--- |
| Standard | `surface`, radius 20, padding 20 |
| Nested | `sunken`, radius 12, padding 16 (Reference B's task cards) |
| Hero | Gradient with white text, one per screen |
| AI | `amber-soft`, `sparkles` icon, "AI estimate" label |

Header: `h2` title at the start, filter or menu at the end. If the whole card opens a report, it has a hover state and one accessible link.

### 8.3 Stat card

Icon tile, label, `metric` number, delta pill, optional sparkline.

- The delta pill shows a sign, an arrow and the comparison: `▲ +4.2% vs last Tuesday`.
- Color follows **good or bad**, not up or down. A rise in expired stock is `danger`.

### 8.4 Tabs, segments and filters

- **Segmented pills:** the selected pill is ink with white text, others are `surface`. Use for 2–5 options.
- **Filter chips:** `sunken`, with a clear button when set. "Clear all" appears from two active filters.
- Filters are stored in the URL so a view can be shared.

### 8.5 Inputs

- Label above, helper or error below, radius 12, 1px `line-control` border.
- Error: `danger` border, icon and a message that says how to fix it.
- Barcode, batch, serial, phone and ID fields always use `dir="ltr"`.
- **Quantity stepper:** − and + buttons plus typed entry, with the unit shown inside the field.
- **Date:** Gregorian by default, with Hijri shown beside it for Saudi tenants. Expiry inputs accept `MM/YYYY`, which resolves to the last day of the month.

### 8.6 Table

- Sticky header on `sunken`, `line` dividers, no zebra stripes.
- First column identifies the row. Numbers and money align to the end.
- Selected rows use `sage-50`. A bulk action bar replaces the toolbar.
- Column visibility, sort and saved views are available on every long list.
- Below `md`, a table becomes a list of cards showing the 3–4 most important fields.
- Paginate or virtualize from 100 rows.

### 8.7 Badge

Soft background, 12px icon, `label` text, full pill, 24 high. Wording comes from §10. Maximum two badges per row, plus a "+n" for the rest.

### 8.8 Feedback

| Component | Use | Behaviour |
| :--- | :--- | :--- |
| Toast | Confirms something finished | 4s, bottom start, optional Undo |
| Inline message | Problem with one field or line | Stays until fixed |
| Banner | Affects the whole page or terminal | Stays until resolved, one action |
| Dialog | Needs a decision now | Blocks the page |

Errors never appear only in a toast.

### 8.9 Empty, loading and error states

- **Empty:** icon tile, one sentence, one action. Separate "nothing yet" from "no results for these filters".
- **Loading:** skeletons shaped like the content, shown only after 300ms.
- **Error:** what failed, whether data is safe, and Retry.
- **Offline:** show cached data with "Last updated 14:05".

### 8.10 Notification centre (`NOT-01`)

Drawer grouped into **Needs action** and **Updates**. Each item has an icon, a one-line summary, branch, time and one action. The bell shows a count of items needing action only.

---

## 9. Pharmacy components

### 9.1 Drug row

The standard way to show a medicine in search, cart, catalog and orders.

```text
┌───────────────────────────────────────────────────────────────┐
│ [img]  Augmentin 1 g            [Rx]                 98.00 EGP │
│        أوجمنتين ١ جم                                 per pack  │
│        Amoxicillin 875 mg + Clavulanic acid 125 mg            │
│        Tablet · 14 tabs · 23 packs in stock · Exp 08/2027     │
└───────────────────────────────────────────────────────────────┘
```

*(Example values only.)*

- Brand name in the interface language first, the other language second, active ingredients third.
- **Strength is never truncated.** If space is short, truncate the brand name instead.
- Search matches are bold, not colored.

### 9.2 Batch chip and expiry meter

- **Batch chip:** `B# 24A117 · 08/2027 · 42 strips` in `code` style. The FEFO choice carries a small "FEFO" tag.
- Choosing another batch opens a required reason field (`STK-02`).

| Days left | Badge | Color | Behaviour |
| :--- | :--- | :--- | :--- |
| 0 or less | Expired | `danger` | Hard block, no override |
| 1–30 | Expires in 12 days | `danger` | Near-expiry banner |
| 31–60 | Expires in 45 days | `near-expiry` | Near-expiry banner |
| 61–90 | 61–90 days | `warning` | Badge in stock views |
| 91–180 | 91–180 days | `neutral` | Badge in stock views |

The till banner follows the tenant's own near-expiry limit `N` (default 60, `POS-04`). If `N` is 90, the 61–90 band also shows the banner. An item expiring today counts as expired.

### 9.3 Pack / strip toggle (`POS-03`)

Two-segment control on each cart line: **Pack** | **Strip**. Beside it, show the unit price and what leaves stock: `2 strips · 32.67 each`. Changing the unit keeps the quantity number and updates the total at once.

### 9.4 PIN approval dialog (`ROLE-02`)

```text
┌──────────────────────────────────────┐
│  Approval needed                     │
│  12% discount on invoice #1042       │
│  Your limit is 5%                    │
│                                      │
│  Approver   [ Dr. Sara, Manager  ▾ ] │
│              ● ● ○ ○                 │
│            1   2   3                 │
│            4   5   6                 │
│            7   8   9                 │
│            ⌫   0   ✓                 │
│  Cancel                              │
└──────────────────────────────────────┘
```

- States the action, the value and the limit before asking for the PIN.
- Lists only users who hold the needed permission in this branch.
- Keypad keys are 64px. The keypad keeps the same digit order in Arabic.
- A wrong PIN clears the entry and shows the attempts left. The cart is never lost.
- After approval, the line shows "Approved by Dr. Sara". Both names go to the audit log.

### 9.5 Safety banner

| Level | Look | Example |
| :--- | :--- | :--- |
| Hard block | `danger-solid`, white | Expired batch, duplicate serial, broken seal, suspected falsification |
| Caution | Soft pair with icon | Near-expiry, fridge item, interaction reference |
| Clinical gate | `clinical` soft pair | Prescription required, controlled drug |

A hard block has **no "continue anyway"**. It offers a safe route: another batch, alternatives, quarantine or call the pharmacist.

### 9.6 Controlled-drug marker

`clinical-solid` badge with `lock` and the schedule, such as "Schedule II". The cart line has a 4px violet edge at its start side. Checkout shows a short list of what is still missing: prescription, patient ID, pharmacist PIN.

### 9.7 Alternatives drawer (`POS-12`, `CAT-03`)

Opens by itself when an item is out of stock or only has expired batches. Header: "Same ingredients, strength and form". Sort by stock, price or margin. **The margin column and sort appear only with the `cost.view` permission.** One tap swaps the item.

### 9.8 Sync indicator and legal deadline (`POS-11`)

| State | Look | Text |
| :--- | :--- | :--- |
| Online, all sent | `success` icon | Synced |
| Sending | `info` | Sending 4 of 12 |
| Offline, under 18h | `neutral` | Offline · 6 sales waiting · 21h left |
| 18h to under 22h | `warning` banner | Tax deadline in 5h. Connect soon |
| 22h and over | `danger` banner | Tax deadline in 1h 40m. Connect now |

Hours refer to the age of the oldest unsent document. The countdown shows **time left**. Selling continues in every state.

### 9.9 Payment split (`POS-05`)

A list of tender rows (method, amount, reference) above a bar showing **Paid** and **Remaining**. "Charge" stays disabled until the remainder is zero. The insurer's share is a locked row with the approval number.

### 9.10 Insurance split (`INS-02`)

A two-part bar: patient share in `sage-600`, insurer share in `info`. Both amounts are written out. Items not covered are listed separately with the reason.

### 9.11 Cold-chain card (`STK-08`)

Fridge name, latest temperature in `metric`, a line chart with the safe band shaded (default 2–8°C), and time of last reading. An excursion turns the card header `danger` and asks for a corrective action. A missing reading is shown as "No reading since 08:10", never as normal.

### 9.12 Prescription viewer (`RX-01`, `DEL-02`)

Split view: the scan at the start with zoom and rotate, mapped items at the end. Each line shows prescribed, dispensed and owed quantities. **Approve** remains disabled until every line is matched or rejected.

### 9.13 Interaction reference (`CAT-07`)

Shows severity, the two ingredients and the mechanism, with this fixed footer: "Reference for the pharmacist. Not a diagnosis or treatment recommendation." Severity uses words plus icons. It never blocks a sale by itself.

### 9.14 AI card (`AI-GRD-01`)

```text
┌ amber-soft ─────────────────────────────────┐
│ ✦ AI estimate                               │
│ Item X may run out Thursday at Branch 2     │
│ Suggested order: 40 packs (range 34–47)     │
│ Data: 1 Jun – 28 Nov · Forecast error 11%   │
│ [ Review draft PO ]   Dismiss               │
└─────────────────────────────────────────────┘
```

*(Example values only.)*

- Always shows the range and data period. Branches with under 180 days of history show "Rule-based estimate (< 6 months history)" instead of "AI estimate".
- Buttons say **Review draft**, never "Order now".
- The data assistant (`AI-ASK`) shows the answer first, then the SQL in a collapsed block. A clinical question gets a fixed redirect to the pharmacist.

### 9.15 Audit entry (`NFR-09`)

Who, what, when, device, then before and after values side by side. There is no edit or delete control for anyone, including the owner.

---

## 10. Status language

Use these words and colors everywhere: tables, filters, notifications and apps.

| Area | Status → color |
| :--- | :--- |
| **Sale** | Held → neutral · Paid → success · Partly returned → warning · Returned → neutral · Voided → danger |
| **Prescription** | Waiting for review → clinical · Approved → success · Partially filled → warning · Filled → success · Rejected → danger |
| **Serialized pack** (`STK-07`) | Received → info · In stock → success · Dispensed → neutral · Transferred → info · Returned → warning · Quarantined → warning · Disposed → neutral · Decommissioned → neutral · Suspected falsification → danger |
| **Purchase order** | Draft → neutral · Approved → info · Sent → info · Partly received → warning · Received → success · Cancelled → neutral |
| **Transfer** | Requested → neutral · In transit → info · Received → success · Discrepancy → danger |
| **Delivery** (`DEL-03`) | New → info · Rx review → clinical · Confirmed → info · Picking → warning · Out for delivery → info · Delivered → success · Failed / returned → danger |
| **Claim** | Draft → neutral · Submitted → info · Approved → success · Rejected → danger · Resubmitted → info · Paid → success |
| **Tax and track-and-trace** | Waiting → neutral · Sending → info · Accepted → success · Rejected → danger · Deadline missed → danger |
| **Consent** (`DP-01`) | Granted → success · Withdrawn → neutral · Not asked → neutral |
| **Stock level** | In stock → success · Low → warning · Out → danger |

The dashboard label **Preparing** groups the delivery statuses Confirmed and Picking. **Late** is a time flag added to an order, not a separate status.

---

## 11. Data visualization

### 11.1 Series colors

Assign in this order. Keep the same color for the same thing across all reports.

| # | Light | Dark | Default meaning |
| :--- | :--- | :--- | :--- |
| 1 | `#466B58` | `#8FB39F` | Main series, this period |
| 2 | `#B27A00` | `#E0A92E` | Second category |
| 3 | `#3F7CB5` | `#6BA3D8` | Third category |
| 4 | `#8A6FC4` | `#A893DC` | Fourth category |
| 5 | `#C2603F` | `#DD8464` | Fifth category |
| 6 | `#868D88` | `#929A95` | Other, previous period |

More than six categories: show the top five and "Other".

### 11.2 Which chart

| Question | Chart |
| :--- | :--- |
| Trend over time | Line, 2px, with an optional soft area fill |
| Compare branches, items, cashiers | Horizontal bars, sorted |
| Share of a whole (Rx / OTC / cosmetics / devices) | One stacked bar, or a donut with up to 5 parts |
| Progress to a target | Half-circle gauge (Reference A) |
| Expiry risk by bucket | Bars using the §9.2 colors |
| Forecast | Solid line for actual, dashed for forecast, shaded range |
| Retention cohorts | Heatmap on the sage scale with the value in each cell |

### 11.3 Rules

- Bars start at zero. No 3D and no dual axes.
- Light horizontal gridlines only.
- Label lines directly when there are three or fewer. Use a legend above that.
- Every chart has a title that states the measure, unit and period, plus a "View as table" option.
- Tooltips show the exact value, the date and the comparison.
- Do not smooth lines in a way that invents peaks.

---

## 12. Screen patterns

### 12.1 Owner dashboard (14 widgets)

12-column grid on `lg` and above.

| Row | Widgets (columns) |
| :--- | :--- |
| 1 | **Sales Today, hero (3)** · Gross Profit (3) · Cash Position (3) · Compliance Health (3) |
| 2 | Pending Approvals (3) · Out of Stock Now (3) · Low Stock (3) · Online Orders (3) |
| 3 | Expiry Risk (5) · Rx vs OTC Split (3) · Top 10 Items (4) |
| 4 | Insurance (4) · Supplier Dues (4) · AI Insights (4) |

- If a module is off, its widget disappears and the rest of the row widens to fill the space.
- Compliance Health stays in row 1, because a missed tax deadline is a legal problem.
- On mobile: Sales, Compliance, Approvals, Cash, then the rest.

### 12.2 POS

```text
┌────────────────────────────────────────────────────────────────────┐
│ Shift #18 · Ahmed ▾    ( Scan or search… )    Held 2   ☁ Synced    │
├──────────────────────────────────────┬─────────────────────────────┤
│ Customer: Add phone                  │  Subtotal          412.00   │
│                                      │  Discount          −20.00   │
│ Cart                                 │  VAT                 9.80   │
│ ┌ line · batch · pack/strip · qty ┐  │  Insurer share    −180.00   │
│ ┌ line · near-expiry badge        ┐  │                             │
│ ┌ line · Rx · violet edge         ┐  │  Total                      │
│                                      │  221.80 EGP      (display)  │
│ Quick items                          │                             │
│ [bag] [syringe] [swabs] [ … ]        │  Cash  Card  Wallet  Split  │
│                                      │  [      Charge 221.80     ] │
└──────────────────────────────────────┴─────────────────────────────┘
```

- Cart takes 65%, payment 35%. Total and Charge never scroll away. In Arabic the payment panel is on the left.
- **Scanner input is captured globally.** The scanner's final Enter key must never press a focused button or submit payment.
- After a scan: new line at the top with a short highlight and a soft beep. A failed scan has a different sound and a visible message.
- Scanning the same serial again shows "Already in this cart" and does not raise the quantity.
- Recalling a held cart while another is open asks **Hold current**, **Merge** or **Replace** (`POS-08`).

**Keyboard**

| Key | Action | Key | Action |
| :--- | :--- | :--- | :--- |
| `F2` | Search | `F8` | Hold cart |
| `F3` | Customer | `F9` | Recall cart |
| `F4` | Discount | `F10` | Pay |
| `F6` | Pack / strip | `Esc` | Close panel |

### 12.3 Returns (`POS-07`)

Find receipt → choose lines and quantity → reason → refund or exchange → done. Already-returned quantities are visible and locked. The final screen states "Items moved to quarantine".

**Quarantine queue:** cards with item, batch, reason and time. A checklist covers seal, storage and expiry, followed by **Release** or **Dispose**, both with a pharmacist PIN.

### 12.4 Shift close (`POS-09`)

Three steps: count by denomination, review difference, print Z-report. In blind mode, expected cash stays hidden until the count is submitted. The difference reads "Short 45.00" or "Over 45.00".

### 12.5 Lists and detail pages (catalog, stock, suppliers, customers, claims)

Title and primary action → summary strip of up to 4 numbers → filters → table → detail drawer. Use a full page only when the record has several sections, such as a drug item or a customer.

### 12.6 Expiry dashboard (`STK-03`, `STK-09`)

Five bucket cards across the top, each with value at cost, act as filters. Below is the batch table with row actions **Transfer**, **Return to supplier** and **Mark down**. Mark down is absent for regulated items.

### 12.7 Imports and price updates (`CAT-04`, `CAT-06`)

Upload → map columns → check rows → preview changes → apply. The preview has tabs for New, Increased, Decreased and Unchanged. Old and new prices sit side by side. Rows with errors can be downloaded.

### 12.8 Stock count (`STK-05`)

Made for phone or handheld: large scan area, last item scanned, running progress. Counted, system and difference appear on review, not during a blind count.

### 12.9 Order queue (`DEL-01`)

A board with one column per status, plus a list view. Cards use Reference B's nested card: customer area, item count, payment type, time left. Orders that need review show the violet gate and have no dispatch button.

### 12.10 Claims workspace (`INS-05`)

Table with ageing filter pills (0–30, 31–60, 61–90, 90+). The drawer shows the payer's rejection reason beside the exact field to correct, then **Resubmit**.

### 12.11 Compliance centre

One card per authority enabled by the country pack. Each shows accepted, waiting and rejected counts, the oldest waiting age, and **Retry**. Error rows give a plain explanation first and the authority's code second.

### 12.12 Privacy tools (`DP-01`–`DP-10`)

- **Consent:** four separate toggles, none pre-selected, each with the date, channel and wording version.
- **Data requests:** Export, Correct, Delete. Delete lists exactly what must be kept by law and why.
- **Breach:** a 72-hour countdown at the top, then a checklist and notification templates.

---

## 13. Roles, plans and privacy in the UI

### 13.1 Hide, disable or lock

| Situation | UI |
| :--- | :--- |
| Role never has this permission | **Hide** it |
| Allowed, but needs a second person | Show it, open the PIN dialog |
| Allowed, but something is missing | **Disable**, with the reason beside it |
| Not in the current plan | Show in Settings only, labelled with the plan. Never inside work screens |
| Not in this country pack or in adjacent retail mode | **Hide** completely |

Hiding is a convenience, not security. The server must enforce every permission.

### 13.2 Sensitive data

- National ID and phone are masked by default: `•••• •••• 4821`. **Show** requires permission and is logged.
- Health data (`ROLE-03`) is visible to Pharmacist, Branch Manager and Owner only.
- Cost and margin need `cost.view`. Remove the column instead of showing dashes.
- The customer display never shows health data, ID, phone or insurance numbers.
- Push notifications and lock screens never name a medicine.

### 13.3 Two overlaps in the feature spec, and how the UI resolves them

| Overlap | UI decision |
| :--- | :--- |
| `POS-13` shows the chronic medicine list at the till, while `ROLE-03` hides health data from cashiers | Cashiers see name, points and insurance status. The chronic list needs `customer.phi.view` |
| `POS-12` sorts alternatives by margin, while cashiers cannot see margin | The margin sort is hidden without `cost.view` |

### 13.4 Support access

While Nexus Support is viewing a tenant, a persistent ink bar with an amber icon reads "Nexus Support is viewing your account · 24 min left · End".

---

## 14. Arabic, English and German

- Set `dir` on the root and use **logical CSS properties** (`margin-inline-start`, never `margin-left`).
- **Mirror:** layout, drawers, arrows, steps, progress bars, back and next icons.
- **Do not mirror:** barcodes, QR codes, numbers, keypad, clock, media icons, check marks, logos.
- **Charts:** labels and legends are translated, but time runs left to right in every language so screens match exports.
- Wrap mixed text in `<bdi>`: drug names, batch numbers, phone numbers and units inside Arabic sentences.
- **Digits:** Western digits (0–9) by default in Arabic UI. Arabic-Indic digits are a tenant setting for display and labels, never for codes.
- **German** can be about 35% longer than English. Buttons grow in width and labels wrap to two lines instead of being cut.
- Drug names are never auto-translated. Show the registered Arabic and English names.

| Locale | Money | Date |
| :--- | :--- | :--- |
| Egypt | `1,240.50 EGP` / `1,240.50 ج.م` | 29/12/2026 |
| Saudi Arabia | `1,240.50 SAR` / `1,240.50 ر.س` | Gregorian, with Hijri below |
| Germany | `1.240,50 €` | 29.12.2026 |

---

## 15. Accessibility

Target: **WCAG 2.2 AA**.

- Text contrast is at least 4.5:1. Control borders, icons and chart marks are at least 3:1.
- Every task works by keyboard. A visible focus ring is always present.
- Touch targets: 44 minimum, 56 at POS, 72 on the kiosk.
- Dialogs trap focus and return it to the element that opened them.
- Cart changes, scan errors and sync warnings are announced through live regions. Hard blocks use `role="alert"`.
- Sounds always have a visual equivalent and can be muted per terminal.
- The layout works at 200% zoom with no horizontal scrolling except inside tables.
- POS auto-lock keeps the cart and shows only the PIN screen.

**Checked contrast for main pairs**

| Pair | Ratio |
| :--- | :--- |
| `ink` on `canvas` | 13.7 |
| `ink-2` on `canvas` | 5.6 |
| `ink-3` on `canvas` | 4.7 |
| White on `sage-600` | 6.0 |
| White on the lightest gradient point | 4.8 |
| `ink` on `amber` | 10.8 |
| `near-expiry` pair | 5.6 |
| `danger` pair | 6.0 |
| `clinical` pair | 6.5 |

---

## 16. Voice and microcopy

Short, calm and specific. State what happened, then what to do. No blame, no jokes, no exclamation marks.

| Situation | English | Arabic |
| :--- | :--- | :--- |
| Expired batch | This batch has expired. Choose another batch or see alternatives. | انتهت صلاحية هذه التشغيلة. اختر تشغيلة أخرى أو اعرض البدائل. |
| Near-expiry | Expires in 45 days. Tell the patient or choose a later batch. | تنتهي الصلاحية خلال 45 يومًا. أخبر المريض أو اختر تشغيلة أحدث. |
| Discount limit | 12% is above your 5% limit. A manager PIN is needed. | خصم 12% أعلى من حدّك 5%. يلزم رمز المدير. |
| Prescription needed | Add a prescription to sell this item. | أضف وصفة طبية لبيع هذا الصنف. |
| Offline | You're offline. Sales are saved and will be sent when you reconnect. | أنت غير متصل. تم حفظ المبيعات وستُرسل عند عودة الاتصال. |
| Return done | Return complete. Items moved to quarantine. | تم الإرجاع. نُقلت الأصناف إلى الحجر. |
| Empty search | No items match "{query}". Check the spelling or scan the barcode. | لا توجد أصناف تطابق "{query}". راجع الكتابة أو امسح الباركود. |
| Clinical question to bot | I can't give medical advice. A pharmacist can help you. | لا يمكنني تقديم نصيحة طبية. يمكن للصيدلي مساعدتك. |

**Buttons** use a verb and an object: "Create PO", "Release to shelf", "Resubmit claim". Avoid "OK", "Yes" and "Submit".

**One term per concept:** Batch (not Lot), Branch (not Store), Shift (not Session), Pack and Strip (not Box and Blister), Void (after payment), Remove (cart line).

A licensed pharmacist and a native Arabic speaker should approve all clinical and warning text before release.

---

## 17. Mobile apps, kiosk and customer display

| Surface | Navigation | Notes |
| :--- | :--- | :--- |
| **Owner app** | Tabs: Home, Approvals, Branches, Alerts, More | One-hand approval. Shows who, what and how much before approving |
| **Driver app** | Tabs: Orders, Cash, Profile | One active order, 56px buttons, high contrast for sunlight. Shows the address and amount to collect, never the medicine list |
| **Customer app** | Tabs: Home, Orders, Upload Rx, Refills, Profile | White-label (below). OTC items can be bought directly, Rx items say "A pharmacist will review this" |
| **Kiosk** (`POS-15`) | One task per screen | 72px controls, resets when idle, clears the previous customer's data, staff PIN to exit |
| **Customer display** (`POS-14`) | None | Items, discount, insurer share, total, change, QR. Total at 64px or larger |
| **WhatsApp bot** (`APP-04`) | Reply buttons, 3 or fewer | Always offers "Talk to a pharmacist" |

### White-label rules

A pharmacy may change its **logo, primary color and app name**. It may not change semantic colors, clinical violet, type scale, spacing or safety wording. A custom primary must reach 4.5:1 with its text color. If it does not, the theme tool darkens it automatically and shows the result.

---

## 18. Print

| Output | Rules |
| :--- | :--- |
| **Receipt, 58 / 80mm** | Pure black on white, no grey or tints. Order: pharmacy, tax ID, invoice, items, totals, VAT, payment, QR. Total is the largest text. QR at least 25mm with a clear margin |
| **Arabic on thermal** | Rendered as a bitmap when the printer has no Arabic support (`POS-10`) |
| **Rx label** (`RX-04`) | Patient name and dose are the largest text. Drug name with full strength. Warnings in a bordered box. If text does not fit, print a second label. Never shrink the dose |
| **Z-report** | Same grid as the receipt. The difference is boxed |
| **Controlled register** (`RX-03`) | A4 landscape, header repeated on every page, page x of y, signature block |
| **PO, claims and reports PDF** | A4, white background, sage used only in the header rule, 10pt or larger, filters and print time in the footer |

---

## 19. Design tokens (code)

These tokens are the source of truth. Components use semantic names, never raw hex.

### 19.1 CSS

```css
:root {
  color-scheme: light;

  /* brand */
  --sage-50: #F3F7F4;  --sage-100: #E4EEE8; --sage-200: #C9DBD0;
  --sage-300: #A3C2B0; --sage-400: #7FA08D; --sage-500: #5C8570;
  --sage-600: #466B58; --sage-700: #38574A; --sage-800: #2A4238;
  --amber: #FACB2E;
  --hero: linear-gradient(135deg, #527A66 0%, #38574A 100%);
  --on-hero: #FFFFFF;

  /* surfaces and text */
  --canvas: #EAE9E3;
  --surface: #FFFFFF;
  --sunken: #F4F2ED;
  --selected: #F3F7F4;
  --line: #E2E0D9;
  --line-control: #868D88;
  --ink: #1C1F1E;
  --ink-2: #565D59;
  --ink-3: #616864;

  /* actions */
  --primary: #466B58;
  --primary-hover: #38574A;
  --on-primary: #FFFFFF;
  --primary-soft: #E4EEE8;
  --on-primary-soft: #38574A;
  --active: #1C1F1E;
  --on-active: #FFFFFF;
  --active-icon: #FACB2E;
  --focus: #466B58;

  /* semantic: text / soft background */
  --success: #1F6B45;     --success-soft: #E3F3EA;
  --warning: #7A5200;     --warning-soft: #FFF3CC;
  --near-expiry: #8F4A00; --near-expiry-soft: #FFE8D1;
  --danger: #A8281E;      --danger-soft: #FCE8E6;
  --info: #2B5C8A;        --info-soft: #E6EFF8;
  --clinical: #5B4691;    --clinical-soft: #EEEAF8;
  --neutral: #565D59;     --neutral-soft: #EFEDE7;
  --ai-soft: #FFF6D6;
  --danger-solid: #B3372B;
  --clinical-solid: #5B4691;
  --on-solid: #FFFFFF;

  /* charts */
  --chart-1: #466B58; --chart-2: #B27A00; --chart-3: #3F7CB5;
  --chart-4: #8A6FC4; --chart-5: #C2603F; --chart-6: #868D88;

  /* type */
  --font-ui: "Figtree", "IBM Plex Sans Arabic", system-ui, sans-serif;
  --font-code: "IBM Plex Mono", ui-monospace, monospace;

  /* space */
  --space-1: 4px;  --space-2: 8px;  --space-3: 12px; --space-4: 16px;
  --space-5: 20px; --space-6: 24px; --space-7: 32px; --space-8: 40px;
  --space-9: 48px; --space-10: 64px;

  /* shape */
  --radius-sm: 8px; --radius-md: 12px; --radius-lg: 20px;
  --radius-xl: 28px; --radius-full: 999px;

  /* depth */
  --shadow-1: 0 1px 2px rgb(28 31 30 / .05), 0 4px 16px rgb(28 31 30 / .04);
  --shadow-2: 0 8px 32px rgb(28 31 30 / .12);
  --shadow-3: 0 24px 64px rgb(28 31 30 / .20);

  /* motion */
  --motion-fast: 120ms; --motion-base: 200ms; --motion-slow: 280ms;
  --ease: cubic-bezier(.2, 0, 0, 1);

  /* density: comfortable */
  --row-h: 56px; --control-h: 44px; --body-size: 14px;
}

[data-density="compact"] { --row-h: 40px; --control-h: 36px; }
[data-density="pos"]     { --row-h: 64px; --control-h: 56px; --body-size: 16px; }
[data-density="kiosk"]   { --row-h: 80px; --control-h: 72px; --body-size: 18px; }

@media (pointer: coarse) {
  [data-density="compact"] { --row-h: 48px; --control-h: 44px; }
}

:lang(ar) { --font-ui: "IBM Plex Sans Arabic", "Figtree", Tahoma, sans-serif; }

[data-theme="dark"] {
  color-scheme: dark;

  --canvas: #121514;
  --surface: #1B1F1D;
  --sunken: #242927;
  --selected: #22302A;
  --line: #303633;
  --line-control: #6F7873;
  --ink: #F1F2EE;
  --ink-2: #B4BBB6;
  --ink-3: #929A95;

  --primary: #8FB39F;
  --primary-hover: #A3C2B0;
  --on-primary: #121514;
  --primary-soft: #26362E;
  --on-primary-soft: #A3C2B0;
  --active: #F1F2EE;
  --on-active: #121514;
  --active-icon: #121514;
  --focus: #A3C2B0;

  --success: #8FD6AE;     --success-soft: #1A3326;
  --warning: #F5CF6B;     --warning-soft: #3A2E0E;
  --near-expiry: #FFB877; --near-expiry-soft: #40280F;
  --danger: #FFA79E;      --danger-soft: #43201C;
  --info: #9CC5EE;        --info-soft: #1B2F42;
  --clinical: #C7B8F2;    --clinical-soft: #2D2545;
  --neutral: #B4BBB6;     --neutral-soft: #2A2F2D;
  --ai-soft: #332B12;

  --chart-1: #8FB39F; --chart-2: #E0A92E; --chart-3: #6BA3D8;
  --chart-4: #A893DC; --chart-5: #DD8464; --chart-6: #929A95;

  --shadow-1: none;
  --shadow-2: 0 8px 32px rgb(0 0 0 / .40);
  --shadow-3: 0 24px 64px rgb(0 0 0 / .55);
}

:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }

@media (prefers-reduced-motion: reduce) {
  :root { --motion-fast: 0ms; --motion-base: 0ms; --motion-slow: 0ms; }
}
```

### 19.2 Flutter

Put brand values in `ColorScheme` and pharmacy meanings in a `ThemeExtension`, so white-label themes cannot override safety colors.

```dart
const lightScheme = ColorScheme(
  brightness: Brightness.light,
  primary: Color(0xFF466B58),
  onPrimary: Color(0xFFFFFFFF),
  primaryContainer: Color(0xFFE4EEE8),
  onPrimaryContainer: Color(0xFF38574A),
  secondary: Color(0xFF1C1F1E),
  onSecondary: Color(0xFFFFFFFF),
  tertiary: Color(0xFFFACB2E),
  onTertiary: Color(0xFF1C1F1E),
  error: Color(0xFFB3372B),
  onError: Color(0xFFFFFFFF),
  surface: Color(0xFFFFFFFF),
  onSurface: Color(0xFF1C1F1E),
  onSurfaceVariant: Color(0xFF565D59),
  outline: Color(0xFF868D88),
  outlineVariant: Color(0xFFE2E0D9),
);

@immutable
class PharmaColors extends ThemeExtension<PharmaColors> {
  const PharmaColors({
    required this.nearExpiry,
    required this.nearExpirySoft,
    required this.clinical,
    required this.clinicalSoft,
  });

  final Color nearExpiry, nearExpirySoft, clinical, clinicalSoft;

  static const light = PharmaColors(
    nearExpiry: Color(0xFF8F4A00),
    nearExpirySoft: Color(0xFFFFE8D1),
    clinical: Color(0xFF5B4691),
    clinicalSoft: Color(0xFFEEEAF8),
  );

  static const dark = PharmaColors(
    nearExpiry: Color(0xFFFFB877),
    nearExpirySoft: Color(0xFF40280F),
    clinical: Color(0xFFC7B8F2),
    clinicalSoft: Color(0xFF2D2545),
  );

  @override
  PharmaColors copyWith({
    Color? nearExpiry,
    Color? nearExpirySoft,
    Color? clinical,
    Color? clinicalSoft,
  }) =>
      PharmaColors(
        nearExpiry: nearExpiry ?? this.nearExpiry,
        nearExpirySoft: nearExpirySoft ?? this.nearExpirySoft,
        clinical: clinical ?? this.clinical,
        clinicalSoft: clinicalSoft ?? this.clinicalSoft,
      );

  @override
  PharmaColors lerp(PharmaColors? other, double t) {
    if (other == null) return this;
    return PharmaColors(
      nearExpiry: Color.lerp(nearExpiry, other.nearExpiry, t)!,
      nearExpirySoft: Color.lerp(nearExpirySoft, other.nearExpirySoft, t)!,
      clinical: Color.lerp(clinical, other.clinical, t)!,
      clinicalSoft: Color.lerp(clinicalSoft, other.clinicalSoft, t)!,
    );
  }
}
```

Add success, warning, info and neutral to the extension in the same way.

---

## 20. Feature coverage map

| `features.md` section | Main UI | Design reference |
| :--- | :--- | :--- |
| 1. Tenants and country packs | Settings, onboarding steps, plan and country visibility | §7.4, §13.1, §14 |
| 2. Roles (`ROLE-01`–`05`) | Role editor with permission table, PIN dialog, quick cashier switch, SSO button | §8.6, §9.4, §13 |
| 3. POS (`POS-01`–`15`) | Till, payment, returns, shift, customer display, kiosk | §9.1–9.10, §12.2–12.4, §17 |
| 4. Catalog (`CAT-01`–`07`) | Drug list, item page, imports, price history, interactions | §9.1, §9.7, §9.13, §12.5, §12.7 |
| 5. Stock (`STK-01`–`09`) | Batches, expiry dashboard, counts, adjustments, fridges | §9.2, §9.11, §12.6, §12.8 |
| 6. Prescriptions (`RX-01`–`07`) | Viewer, controlled register, labels, refills, owed items | §9.6, §9.12, §10, §18 |
| 7. Insurance (`INS-01`–`05`) | Contracts, share split, claims workspace | §9.10, §10, §12.10 |
| 8. Purchasing (`PUR-01`–`07`) | PO, goods receipt, supplier comparison, returns | §8.6, §10, §12.5, §12.8 |
| 9. Branches (`BR-01`–`05`) | Transfers, price overrides, allocation, owner view | §7.2, §10, §12.5, §17 |
| 10. Delivery (`DEL-01`–`05`) | Order board, Rx gate, driver app, zones | §9.12, §12.9, §17 |
| 11. Accounting (`ACC-01`–`05`) | Ledgers, ageing, expenses, VAT, exports | §8.6, §11, §12.5, §18 |
| 12. Customers (`CUS-01`–`04`) | Profile, loyalty, family, opt-in | §12.5, §12.12, §13.2 |
| 13. Reports (`REP-01`–`06`) | Report list, filters, chart and table, schedule | §8.4, §8.6, §11, §18 |
| 14. Customer app (`APP-01`–`04`) | White-label app, Rx upload, bot | §17 |
| 15. Dashboard (14 widgets) | Home | §8.3, §11, §12.1 |
| 16. Notifications (`NOT-01`–`03`) | Notification centre, push, WhatsApp | §8.8, §8.10, §13.2 |
| 17. Compliance (`CMP-*`) | Compliance centre, safety blocks, device onboarding | §9.5, §9.8, §12.11 |
| 18. AI (`AI-*`) | AI cards, segments, forecasts, assistant | §9.14, §11 |
| 19. Data protection (`DP-01`–`10`) | Consent, data requests, retention, breach | §12.12, §13.2 |
| 20. Offline, hardware, audit | Sync state, exceptions queue, audit log, devices | §9.8, §9.15, §15 |

---

## 21. Review checklist and open decisions

### Before a screen is approved

- [ ] Works in Arabic, English and German, in light and dark
- [ ] One primary button and no more than one hero card
- [ ] Every status has an icon and a word
- [ ] Empty, loading, error, offline and no-permission states are designed
- [ ] Checked with each role that can open it
- [ ] Cost, margin, ID and health data are hidden where required
- [ ] Full strength and expiry are readable without hovering
- [ ] Usable by keyboard and by scanner
- [ ] Uses tokens only, with no raw hex values

### Decisions made here that you may want to change

1. **Fonts:** Figtree with IBM Plex Sans Arabic. The references do not name their fonts. Figtree has a similar rounded look and fixed-width digits.
2. **Digits:** Western digits by default in Arabic.
3. **Chart time direction:** left to right in every language.
4. **Shortcuts:** the function keys in §12.2 need testing in the browser and on real till keyboards.
5. **Violet for clinical content:** new, not in the references. It keeps prescriptions separate from the warning colors.
