#!/usr/bin/env bash
# Run from Git Bash / Linux / macOS on the workstation. Copies this project to the Proxmox host and
# creates / updates the monitoring container (LXC 207).   ./deploy.sh
#
# Needs: python + paramiko (pip install -r tools/requirements.txt), tar, base64.
# Login to the Proxmox host (root over SSH), either:
#   PVE_PW=<root password> ./deploy.sh          (PVE_HOST=<ip> to override the default address)
#   or a file ../remote-resource.txt with a block "#Proxmox# ... P:<password> ... #Driver#" (original layout)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); root=$(dirname "$here")
export PYTHONIOENCODING=utf-8
PVE_HOST="${PVE_HOST:-192.168.18.200}"
if [ -z "${PVE_PW:-}" ] && [ -f "$root/remote-resource.txt" ]; then
  PVE_PW="$(sed -n '/^#Proxmox#/,/^#Driver#/s/^P:\(.*\)$/\1/p' "$root/remote-resource.txt" | tr -d '\r')"
fi
: "${PVE_PW:?set PVE_PW to the Proxmox root password (see the header of this script)}"
export PVE_PW
payload=$(tar -C "$here" --owner=0 --group=0 -czf - host lxc dashboards | base64 -w0)
python "$here/tools/pve_run.py" "$PVE_HOST" - <<EOS
set -e
mkdir -p /root/monitoring && cd /root/monitoring && rm -rf host lxc dashboards
echo '$payload' | base64 -d | tar --no-same-owner -xzf -
find host lxc dashboards -type f -exec sed -i 's/\r\$//' {} +
bash host/setup.sh
EOS
