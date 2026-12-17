#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

sudo apt-get update
sudo apt-get install -y mosquitto mosquitto-clients python3-pip python3-venv

sudo mosquitto_passwd -b -c /etc/mosquitto/passwd magicchess magic2026
sudo tee /etc/mosquitto/conf.d/magicchess.conf > /dev/null << 'EOF'
listener 8883 0.0.0.0
allow_anonymous false
password_file /etc/mosquitto/passwd
EOF

sudo systemctl restart mosquitto
sudo systemctl enable mosquitto

python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install fastapi uvicorn paho-mqtt python-chess pydantic

sudo tee /etc/systemd/system/magicchess-cloud.service > /dev/null << EOF
[Unit]
Description=Magic Chess Central Cloud API & Matchmaker
After=network-online.target mosquitto.service
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$REPO_DIR
Environment=CLOUD_MQTT_HOST=127.0.0.1
Environment=CLOUD_MQTT_PORT=8883
Environment=CLOUD_MQTT_TLS=1
Environment=CLOUD_HTTP_HOST=127.0.0.1
Environment=CLOUD_MQTT_USER=magicchess
Environment=CLOUD_MQTT_PASS=magic2026
Environment=CLOUD_HTTP_HOST=0.0.0.0
Environment=CLOUD_HTTP_PORT=8000
ExecStart=$REPO_DIR/.venv/bin/python -m cloud_server.main
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now magicchess-cloud
echo "Servidor central Magic Chess activo en 8883 (MQTT TLS) y 127.0.0.1:8000 detras de Caddy (HTTPS 443)."