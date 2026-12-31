#!/bin/bash
# Starts the ERPNext back office. "web" sets the site up on first run; "worker" runs scheduled jobs.
set -e
cd /home/frappe/frappe-bench
SITE=pharmacy.local

# The Python environment lives in the container, so the app is linked again on every start.
env/bin/pip install -q --no-deps -e apps/nexus_pharmacy
# Only needed to send alerts to phones and browsers. The shop still opens when it can't be fetched.
if [ -n "$VAPID_PRIVATE_KEY" ]; then
  env/bin/pip install -q "pywebpush>=2.0.0,<3" || echo "Alerts are off: pywebpush could not be installed."
fi

if [ "$1" = "worker" ]; then
  until [ -f sites/$SITE/.nexus-ready ]; do sleep 5; done
  bench schedule &
  exec bench worker --queue short,default,long
fi

cat > sites/common_site_config.json <<'JSON'
{
 "db_host": "db",
 "db_port": 3306,
 "redis_cache": "redis://redis-cache:6379",
 "redis_queue": "redis://redis-queue:6379",
 "redis_socketio": "redis://redis-queue:6379"
}
JSON
grep -qx nexus_pharmacy sites/apps.txt || printf '\nnexus_pharmacy\n' >> sites/apps.txt
sed -i '/^$/d' sites/apps.txt

until (echo > /dev/tcp/db/3306) 2>/dev/null; do echo "waiting for the database"; sleep 2; done

if [ ! -f sites/$SITE/site_config.json ]; then
  : "${MYSQL_ROOT_PASSWORD:?MYSQL_ROOT_PASSWORD must be set}"
  : "${ERPNEXT_ADMIN_PASSWORD:?ERPNEXT_ADMIN_PASSWORD must be set}"
  MARIADB_SCOPE="${MARIADB_HOST_SCOPE:-172.%}"
  bench new-site $SITE --mariadb-root-password "$MYSQL_ROOT_PASSWORD" --admin-password "$ERPNEXT_ADMIN_PASSWORD" \
    --mariadb-user-host-login-scope="$MARIADB_SCOPE" --install-app erpnext
fi
if [ ! -f sites/$SITE/.nexus-ready ]; then
  bench --site $SITE install-app nexus_pharmacy
  # Only configured till origins may call the back office from a browser.
  ALLOW_CORS_JSON="${NEXUS_ALLOW_CORS:-[\"http://localhost:5173\", \"http://127.0.0.1:5173\"]}"
  bench --site $SITE set-config -p allow_cors "$ALLOW_CORS_JSON"
  bench --site $SITE enable-scheduler
  touch sites/$SITE/.nexus-ready
fi

# Nightly backups are kept 35 days, in sites/pharmacy.local/private/backups.
bench --site $SITE set-config -p keep_backups_for_hours 840

# Apply new fields and forms when the pharmacy app has changed since the last start.
APP_VERSION=$(find apps/nexus_pharmacy \( -name '*.json' -o -name 'custom_fields.py' -o -name 'patches.txt' \) -type f | sort | xargs cat | md5sum | cut -d' ' -f1)
if [ "$(cat sites/$SITE/.nexus-version 2>/dev/null)" != "$APP_VERSION" ]; then
  bench --site $SITE migrate
  echo "$APP_VERSION" > sites/$SITE/.nexus-version
fi
# The same production server the official image starts. nginx (erpnext-web) serves the pages' files.
exec env/bin/gunicorn --chdir=/home/frappe/frappe-bench/sites --bind=0.0.0.0:8000 --worker-class=gthread --worker-tmp-dir=/dev/shm \
  --workers="${GUNICORN_WORKERS:-2}" --threads="${GUNICORN_THREADS:-4}" --timeout=120 --preload frappe.app:application
