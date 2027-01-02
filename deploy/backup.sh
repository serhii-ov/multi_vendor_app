#!/usr/bin/env bash
# Saves the database and the photos. Runs every night, and before every update.
#
# BACKUP_DIR     where to (/var/backups/booking)
# BACKUP_DAYS    how long backups are kept (14). Write the same number in legal.tsx: the
#                privacy policy promises it.
# BACKUP_REMOTE  a folder of rclone on ANOTHER computer, such as backup:booking. Without it
#                everything is lost if this server is.
set -euo pipefail
umask 077  # personal data
cd "$(dirname "$0")/.."

dir=${BACKUP_DIR:-/var/backups/booking}
days=${BACKUP_DAYS:-14}
name=$(date +%Y-%m-%d_%H%M%S)
python=.multi_vendor_app/bin/python

# Only these, because the shell would misread other lines of .env
eval "$("$python" - <<'PY'
import os, shlex
from dotenv import load_dotenv
load_dotenv(".env")
for name, variable, default in [
    ("DB_NAME", "PGDATABASE", "multivendor_db"), ("DB_USER", "PGUSER", "multivendort_user"),
    ("DB_PASSWORD", "PGPASSWORD", ""), ("DB_HOST", "PGHOST", "127.0.0.1"), ("DB_PORT", "PGPORT", "5432"),
]:
    print(f"export {variable}={shlex.quote(os.getenv(name) or default)}")
PY
)"

mkdir -p "$dir" media
work=$(mktemp -d "$dir/.unfinished.XXXXXX")
trap 'rm -rf "$work"' EXIT

pg_dump --format=custom --no-owner --file="$work/database.dump"
pg_restore --list "$work/database.dump" > "$work/contents"
grep -q "TABLE DATA public users_customuser" "$work/contents" || { echo "The backup has no users" >&2; exit 1; }
tar -czf "$work/media.tar.gz" media

# Only complete backups get their final name.
mv "$work/database.dump" "$dir/$name.dump"
mv "$work/media.tar.gz" "$dir/$name.media.tar.gz"
find "$dir" -maxdepth 1 -type f \( -name '*.dump' -o -name '*.media.tar.gz' \) -mtime "+$((days - 1))" -delete

if [ -n "${BACKUP_REMOTE:-}" ]; then
    rclone copy "$dir" "$BACKUP_REMOTE" --include '*.dump' --include '*.media.tar.gz'
    rclone delete "$BACKUP_REMOTE" --min-age "${days}d" --include '*.dump' --include '*.media.tar.gz'
else
    echo "Saved on this server only. Set BACKUP_REMOTE, see deploy/README.md." >&2
fi
echo "Saved: $dir/$name.dump ($(du -h "$dir/$name.dump" | cut -f1))"
