#!/usr/bin/env bash
set -euo pipefail
if [ "$(id -u)" = 0 ]; then echo 'Run as the GPU Harbor deployment user.' >&2; exit 1; fi
deploy_group=$(id -gn)
[[ "$deploy_group" =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ ]] || exit 1
app_dir=$(cd "$(dirname "$0")/.." && pwd -P)
command -v /usr/bin/nvidia-smi >/dev/null
command -v /usr/bin/fuser >/dev/null || { echo 'Install psmisc first: sudo apt-get install psmisc'; exit 1; }
sudo install -d -m 755 /usr/local/libexec /etc/gpu-harbor
sudo install -o root -g root -m 755 "$app_dir/scripts/mig_helper.py" /usr/local/libexec/gpu-harbor-mig.py
if ! sudo test -e /etc/gpu-harbor/mig-policy.json; then
    # All cards remain protected until the operator explicitly edits this root-owned policy.
    printf '{"gpus":{}}\n' | sudo tee /etc/gpu-harbor/mig-policy.json >/dev/null
    sudo chmod 600 /etc/gpu-harbor/mig-policy.json
fi
cat <<EOF | sudo tee /etc/systemd/system/gpu-harbor-mig.socket >/dev/null
[Unit]
Description=GPU Harbor restricted local MIG control socket
[Socket]
ListenStream=/run/gpu-harbor-mig.sock
SocketUser=root
SocketGroup=$deploy_group
SocketMode=0660
Accept=yes
MaxConnections=4
RemoveOnStop=true
[Install]
WantedBy=sockets.target
EOF
cat <<'EOF' | sudo tee /etc/systemd/system/gpu-harbor-mig@.service >/dev/null
[Unit]
Description=GPU Harbor MIG helper connection
[Service]
Type=exec
User=root
Group=root
ExecStart=/usr/bin/python3 -I /usr/local/libexec/gpu-harbor-mig.py
StandardInput=socket
StandardOutput=inherit
StandardError=journal
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/run/lock
RestrictAddressFamilies=AF_UNIX
UMask=0077
TimeoutStartSec=180
RuntimeMaxSec=180
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now gpu-harbor-mig.socket
echo 'MIG helper installed. All GPUs protected by default; no partition or mode was changed.'
echo 'Review doc/multi-gpu-mig.md before granting a specific shared GPU maintenance permission.'
