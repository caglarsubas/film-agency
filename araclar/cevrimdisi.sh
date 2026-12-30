#!/usr/bin/env bash
# Tam yerel devir + hazırlanmış bağımlılıklar. Dış servis çağrısı yok.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
test -f kurallar/index.html || { echo "Tam kural testi için yerel hazırlık sayfası gerekli."; exit 2; }
test -f ../film-agency-qc/scan.py || { echo "Bağımsız yerel QC paketi gerekli."; exit 2; }
node kurallar/test.js
python3 -B -m unittest -v m3.test_contract
if [[ -f ozel/envanter.json ]]; then python3 -B araclar/envanter.py; fi
cmp kurallar/kabul.json ../film-agency-qc/kabul.json
(cd ../film-agency-qc && bash BASLAT.command)
(cd clients && npm --offline test)
(cd frontend && npm --offline test && npm --offline run build)
.venv/bin/python -B -m backend.local test
docker compose config --quiet
docker compose --env-file .env.example config --quiet
