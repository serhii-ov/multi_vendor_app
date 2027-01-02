#!/usr/bin/env bash
# Brings the newest version from GitHub online. Run as root: sudo /srv/booking/deploy/update.sh
# It stops at the first problem, before the running site is touched if possible.
set -euo pipefail

# All of it is read before it starts, because git replaces this file meanwhile.
main() {
    cd /srv/booking
    as_booking() { sudo -u booking "$@"; }
    local python=.multi_vendor_app/bin/python

    systemctl start booking-backup.service
    as_booking git pull --ff-only
    as_booking "$python" -m pip install --quiet -r requirements.txt
    as_booking "$python" manage.py check --deploy --fail-level ERROR

    # Built beside the present one, which visitors still use.
    (cd frontend && as_booking npm ci --no-audit --no-fund && as_booking npm run build -- --outDir dist.new --emptyOutDir)

    as_booking "$python" manage.py collectstatic --noinput
    as_booking "$python" manage.py migrate --noinput
    systemctl restart booking-web booking-emails
    rm -rf frontend/dist.old
    if [ -d frontend/dist ]; then mv frontend/dist frontend/dist.old; fi
    mv frontend/dist.new frontend/dist

    local domain answer
    domain=$(as_booking "$python" -c "from dotenv import dotenv_values; print(dotenv_values('.env')['FRONTEND_URL'])")
    for _ in $(seq 15); do
        sleep 1
        answer=$(curl -s -m 10 "$domain/api/health/" || true)
        if [ "$answer" = '{"status":"ok"}' ]; then echo "The new version is online."; return; fi
    done
    echo "The site does not answer as it should: $answer" >&2
    echo "See: journalctl -u 'booking-*' --since -10min" >&2
    exit 1
}
main; exit
