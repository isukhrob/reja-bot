#!/usr/bin/env bash
# Reja Bot — serverni tayyorlash (Ubuntu 22.04 / 24.04, ARM yoki x86).
# Ishlatish:  bash deploy/setup.sh
set -euo pipefail

say() { printf "\n\033[1;36m==> %s\033[0m\n" "$*"; }
warn() { printf "\n\033[1;33m!! %s\033[0m\n" "$*"; }
die() { printf "\n\033[1;31mXATO: %s\033[0m\n" "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] && die "root sifatida ishlatmang. Oddiy foydalanuvchi (ubuntu) bilan bajaring."
command -v sudo >/dev/null || die "sudo topilmadi."

say "Tizim paketlari yangilanmoqda"
sudo apt-get update -qq
sudo apt-get install -y -qq ca-certificates curl git

if command -v docker >/dev/null 2>&1; then
    say "Docker allaqachon o'rnatilgan ($(docker --version))"
else
    say "Docker o'rnatilmoqda"
    curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
    sudo sh /tmp/get-docker.sh
    rm -f /tmp/get-docker.sh
fi

say "Docker avtomatik ishga tushishga sozlanmoqda"
sudo systemctl enable --now docker

if ! groups "$USER" | grep -qw docker; then
    sudo usermod -aG docker "$USER"
    NEED_RELOGIN=1
fi

say "Ma'lumotlar papkasi tayyorlanmoqda"
mkdir -p data

if [ ! -f .env ]; then
    cp .env.example .env
    warn ".env fayli yaratildi — endi uni to'ldirishingiz kerak:"
    echo "     nano .env"
else
    say ".env allaqachon mavjud, tegilmadi"
fi

say "Tayyor!"
echo
echo "Keyingi qadamlar:"
if [ "${NEED_RELOGIN:-0}" = "1" ]; then
    echo "  1. Chiqib qayta kiring (docker guruhi kuchga kirishi uchun):  exit  → qayta ssh"
    echo "  2. nano .env        — BOT_TOKEN va DEEPSEEK_API_KEY ni yozing"
    echo "  3. docker compose up -d --build"
    echo "  4. docker compose logs -f"
else
    echo "  1. nano .env        — BOT_TOKEN va DEEPSEEK_API_KEY ni yozing"
    echo "  2. docker compose up -d --build"
    echo "  3. docker compose logs -f"
fi
echo
