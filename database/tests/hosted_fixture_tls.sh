#!/usr/bin/env bash
# Run only through docker exec on the recorded isolated PostgreSQL fixture.
set -euo pipefail
case "$WASTEOPTIMA_TEST_DATABASE" in wo_t09_*) ;; *) exit 1 ;; esac
fixture_dir="$PGDATA/h2-tls"
install -d -m 700 -o postgres -g postgres "$fixture_dir"
cd "$fixture_dir"
umask 077
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=WasteOptima disposable CA' \
    -addext 'basicConstraints=critical,CA:TRUE' -addext 'keyUsage=critical,keyCertSign,cRLSign' \
    -keyout ca.key -out ca.crt 2>/dev/null
openssl req -new -newkey rsa:2048 -nodes -subj '/CN=WasteOptima disposable server' \
    -keyout server.key -out server.csr 2>/dev/null
printf 'subjectAltName=IP:%s\nextendedKeyUsage=serverAuth\n' "$WASTEOPTIMA_TEST_HOST" > server.ext
openssl x509 -req -days 1 -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
    -extfile server.ext -out server.crt 2>/dev/null
chown postgres:postgres server.key server.crt
psql -X -q -U postgres -d "$WASTEOPTIMA_TEST_DATABASE" -v ON_ERROR_STOP=1 <<'SQL'
ALTER SYSTEM SET ssl_cert_file = 'h2-tls/server.crt';
ALTER SYSTEM SET ssl_key_file = 'h2-tls/server.key';
ALTER SYSTEM SET ssl = on;
SELECT pg_reload_conf();
SQL
for attempt in {1..20}; do
    if [[ "$(psql -XAt -U postgres -d "$WASTEOPTIMA_TEST_DATABASE" -c 'SHOW ssl')" == on ]]; then
        exit 0
    fi
    sleep 1
done
exit 1
