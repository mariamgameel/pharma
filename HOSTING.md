# Hosting on a VPS

For a VPS with Ubuntu and Docker (for example Hostinger VPS). Shared hosting can't run this system. Start with about 4 CPU cores and 16 GB RAM; this is an estimate, not a measured need.

**Try it with test data first.** This set-up has not been run on a real server yet.

## 1. Prepare

1. Point two names at the server's IP address: one for the shop, one for the tills (for example `shop.example.com` and `till.example.com`).
2. Allow only ports 22, 80 and 443 in the VPS firewall. Everything else listens on the server itself only.
3. Copy the project to the server, then in its folder:

```bash
bash setup-env.sh
```

4. Fill in `SHOP_DOMAIN` and `TILL_DOMAIN` in `.env`. Keep a private copy of `.env` elsewhere.

## 2. Start

```bash
docker compose -f docker-compose.yml -f docker-compose.online.yml up -d --build
```

Add this line to `.env` so that later commands, and the set-up scripts, use both files:

```bash
COMPOSE_FILE=docker-compose.yml:docker-compose.online.yml
```

## 3. Open the back office

It is not on the internet. From your own computer, open a tunnel and keep it running:

```bash
ssh -L 8080:127.0.0.1:8080 USER@SERVER
```

Then open `http://127.0.0.1:8080` (user `Administrator`, password `ERPNEXT_ADMIN_PASSWORD` in `.env`).

## 4. Set up the pharmacy

**To try it:** `bash setup-demo.sh` makes the demo pharmacy and prints a code for the first till. Its PINs are public, so never use it for real sales on a server that is online.

**For a real pharmacy**, in the back office:

1. Finish ERPNext's set-up wizard with your company.
2. Make the branch Warehouse, its Quarantine warehouse, the POS Profile with its payment modes, and the staff with their roles and Till PINs.
3. Make one **POS Device Registry** entry for each till, with its POS Profile.
4. On the server, run once:

```bash
bash setup-tills.sh
```

## 5. Connect each till

1. In the back office, open the till in POS Device Registry and press **Connect a computer**.
2. On the cashier computer, open `https://TILL_DOMAIN` and type the code. It works once, for 15 minutes.
3. Install the page as an app from the Chrome or Edge menu.

- A till reaches only its own company and branch.
- For a lost or sold computer, press **Disconnect**. Its key stops working at once.
- Connecting another computer as the same till stops the first one.
- To use a computer for a **different** branch: let it send everything, then clear the site's data in the browser, then connect it.

## The Windows app

Computers download the app and its updates from `https://TILL_DOMAIN/desktop/`. After each release, copy the contents of `desktop-updates` to the same folder on the server: the `.exe` first, `latest.json` last. See step 5 in `DESKTOP-APP-PLAN.md`.

## Upgrading tills that were used before connection codes existed

Let every till send its sales **before** the upgrade. After it, run `bash setup-tills.sh` and connect each till. Unsent sales are kept and sent after connecting, if the code is for the same POS Profile.

## Backups

A backup is made every night on the same server, which doesn't help if the server is lost. Copy `sites/pharmacy.local/private/backups` (in the `sites-data` volume) to another place every day, together with `.env`, and try a restore before going live.

## Before going live

- Choose the server's country after checking where patient data may be stored.
- Egypt: test tax receipts with `ETA_MODE=preprod`, then `live`. Saudi and German reporting is test mode only.
- Try one till in one branch: printing, selling offline, a return, closing a shift.
