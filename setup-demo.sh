#!/bin/bash
# Creates the demo pharmacy in the back office and connects the till to it. Safe to run again.
# Run from the project folder in Git Bash, after: bash setup-env.sh && docker compose up -d
set -e
export MSYS_NO_PATHCONV=1
TOKEN=$(docker compose exec -T -w /home/frappe/frappe-bench/sites erpnext-bench ../env/bin/python - <<'PY' | tail -1
import frappe
frappe.init("pharmacy.local")
frappe.connect()
frappe.set_user("Administrator")
from nexus_pharmacy.setup.demo import create_demo_data, create_sync_token
create_demo_data()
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
echo "Demo pharmacy ready."
