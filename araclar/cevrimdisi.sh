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
# Aynı Python sürümündeki yerel QC paketleriyle gerçek piksel ölçümü yap.
py_version=$(.venv/bin/python -B -c 'import sys; print("python%d.%d" % sys.version_info[:2])')
qc_lib="$PWD/../film-agency-qc/.venv/lib/$py_version/site-packages"
PYTHONPATH="$PWD:$qc_lib" .venv/bin/python -B -c 'import numpy'
PYTHONPATH="$PWD:$qc_lib" .venv/bin/python -B -m unittest araclar/test_take_*.py araclar/test_continuity_pass.py
docker compose config --quiet
docker compose --env-file .env.example config --quiet
