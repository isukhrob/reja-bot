#!/usr/bin/env bash
# Bazani zaxiralash. Har kuni avtomatik ishlashi uchun crontab'ga qo'shing:
#   crontab -e
#   0 3 * * * /home/ubuntu/reja-bot/deploy/backup.sh >/dev/null 2>&1
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p backups

STAMP=$(date +%Y%m%d-%H%M)
OUT="backups/reja-$STAMP.db"

if [ ! -f data/reja.db ]; then
    echo "Baza topilmadi: data/reja.db"
    exit 1
fi

# sqlite3 bo'lsa xavfsiz nusxa, bo'lmasa oddiy cp (bot to'xtatilmaydi)
if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 data/reja.db ".backup '$OUT'"
else
    cp data/reja.db "$OUT"
fi

gzip -f "$OUT"

# 14 kundan eski zaxiralarni o'chirish
find backups -name 'reja-*.db.gz' -mtime +14 -delete

echo "✓ Zaxira: $OUT.gz"
