#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

sudo apt update
sudo apt install -y mosquitto mosquitto-clients python3-pip python3-venv

python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r server_python/requirements.txt pyserial

if [ ! -f .env ]; then
  cp deploy/.env.pi.example .env
  echo "ATENCION: Edita $REPO_DIR/.env con la IP y clave real de Azure antes de jugar."
fi

sudo tee /etc/systemd/system/magicchess-board.service > /dev/null << EOF
[Unit]
Description=Magic Chess Autonomous Board Controller
After=network-online.target mosquitto.service
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$REPO_DIR
EnvironmentFile=$REPO_DIR/.env
ExecStart=$REPO_DIR/.venv/bin/python -m server_python.main
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now mosquitto magicchess-board
echo "Servicio magicchess-board instalado y activo."