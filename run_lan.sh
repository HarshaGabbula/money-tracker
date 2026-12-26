#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

LOCAL_IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "YOUR-MAC-IP")
echo "=================================================="
echo " Money Tracker — Home Wi-Fi / Multi-Device Mode"
echo "=================================================="
echo " Laptop:          http://127.0.0.1:8501"
echo " Phone / iPad:    http://${LOCAL_IP}:8501"
echo ""
echo " Tip: Enable App PIN Lock in Security & Backup"
echo " when opening over shared Wi-Fi."
echo "=================================================="

exec .venv/bin/streamlit run app.py --server.address 0.0.0.0 --server.port 8501
