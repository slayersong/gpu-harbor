#!/usr/bin/env bash
set -euo pipefail
if [ "$(id -u)" = 0 ]; then echo 'Run as the deployment/SSH user, not root.' >&2; exit 1; fi
app_dir=$(cd "$(dirname "$0")/.." && pwd -P)
command -v /usr/bin/docker >/dev/null
command -v /usr/bin/nvidia-smi >/dev/null
sudo install -d -m 755 /usr/local/libexec
sudo install -o root -g root -m 755 "$app_dir/scripts/node_worker.py" /usr/local/libexec/gpu-harbor-node.py
sudo install -o root -g root -m 644 "$app_dir/scripts/mig_helper.py" /usr/local/libexec/gpu-harbor-discovery.py
# This is a regular executable, not setuid and not a daemon. It uses the SSH
# user's existing permissions. Existing MIG helper remains separately protected.
mkdir -p "$HOME/.config/gpu-harbor" "$HOME/.local/share/gpu-harbor-node"
chmod 700 "$HOME/.config/gpu-harbor" "$HOME/.local/share/gpu-harbor-node"
if [ ! -e "$HOME/.config/gpu-harbor/node.json" ]; then
    printf '{"services":{},"templates":{}}\n' > "$HOME/.config/gpu-harbor/node.json"
    chmod 600 "$HOME/.config/gpu-harbor/node.json"
fi
echo 'Ordinary-user node worker installed; no TCP listener, GPU or container was changed.'
echo 'Declare allowed containers and replica templates in ~/.config/gpu-harbor/node.json.'
