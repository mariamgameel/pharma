#!/bin/bash
# Fills .env with the secrets the containers need. Keeps everything that is already there. Run once, before: docker compose up -d
# If the database was created earlier, put its real passwords in .env first: a new one here would not change them.
set -e
cd "$(dirname "$0")"
umask 077
touch .env
[ -z "$(tail -c1 .env)" ] || echo >> .env
for key in MYSQL_ROOT_PASSWORD ERPNEXT_ADMIN_PASSWORD NEXUS_SERVICE_API_KEY AI_PSEUDONYM_SALT SAUDI_PHI_ENCRYPTION_KEY EU_TSE_SIGNING_SECRET; do
  if ! grep -q "^$key=." .env; then
    sed -i "/^$key=/d" .env
    echo "$key=$(openssl rand -hex 24)" >> .env
    echo "Added $key"
  fi
done
chmod 600 .env
echo "Done. The passwords are in .env. Keep a private copy: without SAUDI_PHI_ENCRYPTION_KEY stored claims can't be read."
