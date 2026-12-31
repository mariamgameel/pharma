#!/bin/bash
# Creates the demo pharmacy in the back office and connects the till to it. Safe to run again.
# Run from the project folder in Git Bash, after: bash setup-env.sh && docker compose up -d
set -e
cd "$(dirname "$0")"
export MSYS_NO_PATHCONV=1
CODE=$(docker compose exec -T -w /home/frappe/frappe-bench/sites erpnext-bench ../env/bin/python - <<'PY' | tail -1
import frappe
frappe.init("pharmacy.local")
frappe.connect()
frappe.set_user("Administrator")
from nexus_pharmacy.api.devices import create_pairing_code
from nexus_pharmacy.setup.demo import create_demo_data
create_demo_data()
code = create_pairing_code("POS-EG-CAIRO-01")["code"]
frappe.db.commit()
print()
print(code)
PY
)
[[ "$CODE" =~ ^[A-Z0-9]{4}-[A-Z0-9]{4}$ ]] || { echo "Setup failed. See: docker compose logs erpnext-bench"; exit 1; }
bash setup-tills.sh
echo "Demo pharmacy ready. Open http://127.0.0.1:5173 and connect the till with this code (15 minutes, works once): $CODE"
