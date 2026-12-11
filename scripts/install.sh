#!/usr/bin/env bash
set -euo pipefail
# Run as the normal Ubuntu account that already has kubectl and NVIDIA access.
if [ "$(id -u)" = 0 ]; then echo 'Run as the deployment user, not root.' >&2; exit 1; fi
app_dir=$(cd "$(dirname "$0")/.." && pwd -P)
deploy_user=$(id -un)
deploy_group=$(id -gn)
deploy_home=$(getent passwd "$deploy_user" | cut -d: -f6)
if [[ "$app_dir" == *' '* || "$app_dir" == *$'\n'* ]]; then echo 'Use a deployment path without spaces/newlines.' >&2; exit 1; fi
python3 -m venv "$app_dir/.venv"
"$app_dir/.venv/bin/python" -m pip install -r "$app_dir/requirements.txt"
mkdir -p "$app_dir/data"
chmod 700 "$app_dir/data"
cat > "$app_dir/gpu-harbor.service" <<EOF
[Unit]
Description=GPU Harbor private GPU console and model gateway
After=network-online.target docker.service
Wants=network-online.target
[Service]
Type=simple
User=$deploy_user
Group=$deploy_group
WorkingDirectory=$app_dir
Environment=HOME=$deploy_home
Environment=CONSOLE_DATA=$app_dir/data
Environment=NIM_CREDENTIALS=$deploy_home/k8s-setup/nim-mig/api-keys.json
Environment=KUBE_CONTEXT=hami
Environment=CONSOLE_ALLOWED_HOSTS=127.0.0.1,localhost
ExecStart=$app_dir/.venv/bin/python -m uvicorn gpuconsole.main:app --host 127.0.0.1 --port 18080 --workers 1 --no-proxy-headers
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=read-only
ReadWritePaths=$app_dir/data
MemoryMax=768M
CPUQuota=150%
TimeoutStopSec=30
[Install]
WantedBy=multi-user.target
EOF
sudo install -m 644 "$app_dir/gpu-harbor.service" /etc/systemd/system/gpu-harbor.service
sudo systemctl daemon-reload
sudo systemctl enable --now gpu-harbor.service
echo 'Initial login for a NEW database: admin / admin; password change is required.'
echo 'Existing installations keep their password. See doc/admin-passwords.md for SSH recovery.'
echo 'Service: gpu-harbor.service; bound to 127.0.0.1:18080 only.'
