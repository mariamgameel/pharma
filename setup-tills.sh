#!/bin/bash
# Gives the tills' web server its key to the back office. Run once for every new system (setup-demo.sh runs it for you). Safe to run again.
# Then each computer is connected with its own code: back office > POS Device Registry > Connect a computer.
set -e
cd "$(dirname "$0")"
export MSYS_NO_PATHCONV=1
TOKEN=$(docker compose exec -T -w /home/frappe/frappe-bench/sites erpnext-bench ../env/bin/python - <<'PY' | tail -1
import frappe
frappe.init("pharmacy.local")
frappe.connect()
frappe.set_user("Administrator")
from nexus_pharmacy.setup.tills import create_sync_token
print()
print(create_sync_token())
PY
)
[[ "$TOKEN" =~ ^[a-z0-9]+:[a-z0-9]+$ ]] || { echo "Setup failed. See: docker compose logs erpnext-bench"; exit 1; }
# Only this line of .env changes: the other secrets stay.
umask 077
touch .env
{ grep -v '^ERP_SYNC_TOKEN=' .env || true; printf 'ERP_SYNC_TOKEN=%s\n' "$TOKEN"; } > .env.new
chmod 600 .env.new
mv .env.new .env
docker compose up -d pos-app
echo "The tills' web server is ready."
