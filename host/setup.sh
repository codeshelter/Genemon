#!/usr/bin/env bash
# Runs on the Proxmox host. Idempotent: re-running updates config, never recreates the container.
#  1. node exporter + hardware collectors (SMART, IPMI) on the host, LAN address only
#  2. read-only Proxmox API token for the exporter
#  3. LXC 207 "monitor": Prometheus + exporters + Grafana (lxc/setup.sh)
set -euo pipefail
BASE=/root/monitoring
ID=207; NAME=monitor; IP=192.168.18.207; GW=192.168.18.1; HOSTIP=192.168.18.200
TEMPLATE=local:vztmpl/debian-13-standard_13.6-1_amd64.tar.zst
export DEBIAN_FRONTEND=noninteractive

echo "=== host exporters"
if ! dpkg -s prometheus-node-exporter >/dev/null 2>&1 || ! dpkg -s prometheus-node-exporter-collectors >/dev/null 2>&1; then
  apt-get update >/dev/null 2>&1 || true   # enterprise repos answer 401 without a subscription
  apt-get install -y --no-install-recommends prometheus-node-exporter prometheus-node-exporter-collectors >/dev/null
fi
# Only on the LAN address, plus the state of the Proxmox services.
cat > /etc/default/prometheus-node-exporter <<EOF
ARGS="--web.listen-address=$HOSTIP:9100 --collector.systemd --collector.systemd.unit-include=(pve.*|pvestatd|pveproxy|pvedaemon|pvescheduler|corosync|ssh|cron|chrony|tailscaled|smartmontools|lxcfs|watchdog-mux)[.]service"
EOF
mkdir -p /etc/systemd/system/prometheus-node-exporter.service.d
printf '[Unit]\nAfter=network-online.target\nWants=network-online.target\n[Service]\nRestart=always\nRestartSec=10\n' \
  > /etc/systemd/system/prometheus-node-exporter.service.d/override.conf
systemctl daemon-reload
systemctl enable -q prometheus-node-exporter
systemctl restart prometheus-node-exporter
for t in smartmon ipmitool-sensor; do
  systemctl enable -q --now "prometheus-node-exporter-$t.timer" 2>/dev/null \
    && systemctl start "prometheus-node-exporter-$t.service" 2>/dev/null || echo ":: WARN no $t collector timer"
done
echo ":: host node exporter $(systemctl is-active prometheus-node-exporter) on $HOSTIP:9100"

# CPU power (RAPL, root-only since Linux 5.10) + which DIMM/PCIe slots are fitted, for the
# "Server sensors & layout" and "Server specification" dashboards. Separate root service, read-only
# system. No network: AF_UNIX-only means it cannot open an IP socket. (PrivateNetwork is NOT used: it hides
# the real network adapters from /sys/class/net, which the adapter inventory needs.)
install -D -m 755 "$BASE/host/hwx_collector.py" /usr/local/lib/hwx/hwx_collector.py
cat > /etc/systemd/system/hwx-collector.service <<'EOF'
[Unit]
Description=Extra hardware metrics (CPU power, hardware inventory) for the node exporter
After=prometheus-node-exporter.service

[Service]
ExecStart=/usr/bin/python3 /usr/local/lib/hwx/hwx_collector.py
Restart=always
RestartSec=10
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/var/lib/prometheus/node-exporter
ProtectHome=true
PrivateTmp=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_UNIX
MemoryMax=64M

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable -q hwx-collector
systemctl restart hwx-collector
echo ":: hwx-collector $(systemctl is-active hwx-collector)"

echo "=== api token (read-only)"
pveum user add monitor@pve --comment "read-only metrics for Grafana (LXC $ID)" 2>/dev/null || true
pveum acl modify / --users monitor@pve --roles PVEAuditor
pveum user token remove monitor@pve grafana >/dev/null 2>&1 || true
tok=$(pveum user token add monitor@pve grafana --privsep 0 --output-format json \
      | python3 -c 'import json,sys; print(json.load(sys.stdin)["value"])')

echo "=== $ID $NAME"
if ! pct status "$ID" >/dev/null 2>&1; then
  pct create "$ID" "$TEMPLATE" \
    --hostname "$NAME" --cores 1 --memory 1536 --swap 512 --rootfs local-lvm:12 \
    --net0 "name=eth0,bridge=vmbr0,ip=$IP/24,gw=$GW" \
    --unprivileged 1 --features nesting=1 --onboot 1 --timezone Asia/Jakarta \
    --description "Monitoring: Prometheus + Grafana. Project: D:\\CI-CD\\proxmox-ml150\\monitoring"
fi
pct status "$ID" | grep -q running || pct start "$ID"
for _ in $(seq 30); do
  pct exec "$ID" -- getent hosts deb.debian.org </dev/null >/dev/null 2>&1 && break; sleep 2
done

pct exec "$ID" -- sh -c 'rm -rf /root/monitor-setup && mkdir -p /root/monitor-setup' </dev/null
tar -C "$BASE" --owner=0 --group=0 -cf - lxc dashboards | pct exec "$ID" -- tar --no-same-owner -xf - -C /root/monitor-setup
( umask 077
  printf 'default:\n  user: monitor@pve\n  token_name: grafana\n  token_value: %s\n  verify_ssl: false\n' "$tok" > /tmp/pve-exporter.yml )
pct push "$ID" /tmp/pve-exporter.yml /root/monitor-setup/pve.yml --perms 600
shred -u /tmp/pve-exporter.yml

if ! pct exec "$ID" -- bash /root/monitor-setup/lxc/setup.sh </dev/null >"$BASE/setup-$ID.log" 2>&1; then
  echo "SETUP FAILED, last lines:"; tail -30 "$BASE/setup-$ID.log"; exit 1
fi
grep -a '^::' "$BASE/setup-$ID.log" || true

# Same console admin as the other containers (hash from the Paseo project, if present).
if [ -f /root/paseo-family-ai/host/admin-password.hash ]; then
  hash=$(cat /root/paseo-family-ai/host/admin-password.hash)
  pct exec "$ID" -- sh -c '
    set -e
    command -v sudo >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -qq sudo >/dev/null
    id administrator >/dev/null 2>&1 || useradd -m -s /bin/bash -G sudo administrator
    echo "administrator:$1" | chpasswd -e
    sed -i "/^auth\s\+required\s\+pam_wheel.so\s\+group=sudo/d" /etc/pam.d/su
    sed -i "/^auth\s\+sufficient\s\+pam_rootok.so/a auth       required   pam_wheel.so group=sudo" /etc/pam.d/su
    echo ":: administrator ready (console only)"
  ' _ "$hash" </dev/null
fi
