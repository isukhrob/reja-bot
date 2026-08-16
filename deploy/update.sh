#!/usr/bin/env bash
# Botni yangilash: kodni tortib olib, qayta yig'adi va ishga tushiradi.
# Baza (./data) tegilmaydi.
set -euo pipefail

cd "$(dirname "$0")/.."

printf "\n\033[1;36m==> Kod yangilanmoqda\033[0m\n"
git pull --ff-only

printf "\n\033[1;36m==> Konteyner qayta yig'ilmoqda\033[0m\n"
docker compose up -d --build

printf "\n\033[1;36m==> Eski image'lar tozalanmoqda\033[0m\n"
docker image prune -f

printf "\n\033[1;32m✓ Yangilandi.\033[0m Loglar:  docker compose logs -f\n\n"
