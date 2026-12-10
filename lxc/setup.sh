#!/usr/bin/env bash
# Runs as root inside LXC 207. Safe to re-run. Lines starting with "::" are the summary.
# Prometheus (30 days) + blackbox + Proxmox exporter listen on localhost only; Grafana on :3000.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
S=/root/monitor-setup
HOSTIP=192.168.18.200
PUBLIC=grafana.codeshelter.stream

apt-get update
apt-get -y full-upgrade
apt-get install -y curl ca-certificates gnupg python3-venv unattended-upgrades \
  prometheus prometheus-blackbox-exporter
ln -sf /usr/share/zoneinfo/Asia/Jakarta /etc/localtime

# --- Grafana, latest stable from the official repository ----------------------
install -d -m 755 /etc/apt/keyrings
curl -fsSL https://apt.grafana.com/gpg.key | gpg --dearmor --yes -o /etc/apt/keyrings/grafana.gpg
echo "deb [signed-by=/etc/apt/keyrings/grafana.gpg] https://apt.grafana.com stable main" > /etc/apt/sources.list.d/grafana.list
apt-get update
apt-get install -y grafana

# --- open-source panel plugins (all signed, no Angular, work on Grafana 13) ----------
#  gapit-htmlgraphics-panel  MIT         live SVG of the server board   github.com/gapitio/gapit-htmlgraphics-panel
#  grafana-polystat-panel    Apache-2.0  hexagon sensor wall            github.com/grafana/grafana-polystat-panel
#  volkovlabs-echarts-panel  Apache-2.0  ECharts gauges / heat strip    github.com/grafana/business-charts
#  grafana-clock-panel       Apache-2.0  clock                          github.com/grafana/clock-panel
for p in gapit-htmlgraphics-panel grafana-polystat-panel volkovlabs-echarts-panel grafana-clock-panel; do
  if [ -d "/var/lib/grafana/plugins/$p" ]; then a=update; else a=install; fi
  grafana cli --pluginsDir /var/lib/grafana/plugins plugins "$a" "$p" >/dev/null 2>&1 || echo ":: WARN plugin $a failed: $p"
done
chown -R grafana:grafana /var/lib/grafana/plugins

# --- Proxmox exporter (guests, storage, node status through the read-only API token) -----
id pve-exporter >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin pve-exporter
[ -x /opt/pve-exporter/bin/pip ] || python3 -m venv /opt/pve-exporter
/opt/pve-exporter/bin/pip install -q --upgrade prometheus-pve-exporter
install -d -m 750 -o root -g pve-exporter /etc/pve-exporter
install -m 640 -o root -g pve-exporter "$S/pve.yml" /etc/pve-exporter/pve.yml
rm -f "$S/pve.yml"
cat > /etc/systemd/system/pve-exporter.service <<'EOF'
[Unit]
Description=Prometheus exporter for Proxmox VE
After=network-online.target
Wants=network-online.target

[Service]
User=pve-exporter
ExecStart=/opt/pve-exporter/bin/pve_exporter --config.file /etc/pve-exporter/pve.yml --web.listen-address 127.0.0.1:9221
Restart=always
RestartSec=10
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

# --- service checks ----------------------------------------------------------
cat > /etc/prometheus/blackbox.yml <<'EOF'
modules:
  http_any:
    prober: http
    timeout: 8s
    http:
      preferred_ip_protocol: ip4
      follow_redirects: false
      valid_status_codes: [200, 204, 301, 302, 303, 307, 401, 403]
      tls_config:
        insecure_skip_verify: true
  tcp:
    prober: tcp
    timeout: 5s
    tcp:
      preferred_ip_protocol: ip4
EOF
echo 'ARGS="--config.file /etc/prometheus/blackbox.yml --web.listen-address=127.0.0.1:9115"' > /etc/default/prometheus-blackbox-exporter

# --- Prometheus --------------------------------------------------------------
echo 'ARGS="--web.listen-address=127.0.0.1:9090 --storage.tsdb.retention.time=30d --storage.tsdb.retention.size=6GB"' > /etc/default/prometheus
install -m 644 "$S/lxc/prometheus.yml" /etc/prometheus/prometheus.yml
promtool check config /etc/prometheus/prometheus.yml >/dev/null

# --- Grafana settings --------------------------------------------------------
# Public behind the Cloudflare tunnel: login required, no sign-up, no anonymous access,
# secure cookies, and no usage reporting or update checks (owner rule: no telemetry).
if [ ! -f /etc/grafana/admin.env ]; then
  ( umask 077; echo "GF_SECURITY_ADMIN_PASSWORD=$(head -c 21 /dev/urandom | base64 | tr -d '/+=')" > /etc/grafana/admin.env )
fi
mkdir -p /etc/systemd/system/grafana-server.service.d
cat > /etc/systemd/system/grafana-server.service.d/override.conf <<EOF
[Service]
EnvironmentFile=/etc/grafana/admin.env
Environment=GF_SERVER_DOMAIN=$PUBLIC
Environment=GF_SERVER_ROOT_URL=https://$PUBLIC/
Environment=GF_SERVER_HTTP_ADDR=0.0.0.0
Environment=GF_SERVER_HTTP_PORT=3000
Environment=GF_USERS_ALLOW_SIGN_UP=false
Environment=GF_USERS_ALLOW_ORG_CREATE=false
Environment=GF_AUTH_ANONYMOUS_ENABLED=false
Environment=GF_AUTH_DISABLE_LOGIN_FORM=false
Environment=GF_SECURITY_COOKIE_SECURE=true
Environment=GF_SECURITY_COOKIE_SAMESITE=lax
Environment=GF_SECURITY_DISABLE_GRAVATAR=true
Environment=GF_SECURITY_STRICT_TRANSPORT_SECURITY=true
Environment=GF_ANALYTICS_REPORTING_ENABLED=false
Environment=GF_ANALYTICS_CHECK_FOR_UPDATES=false
Environment=GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES=false
Environment=GF_ANALYTICS_FEEDBACK_LINKS_ENABLED=false
Environment=GF_NEWS_NEWS_FEED_ENABLED=false
Environment=GF_DASHBOARDS_MIN_REFRESH_INTERVAL=5s
Environment=GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH=/var/lib/grafana/dashboards/overview.json
EOF

install -d -m 755 /etc/grafana/provisioning/datasources /etc/grafana/provisioning/dashboards /var/lib/grafana/dashboards
cat > /etc/grafana/provisioning/datasources/prometheus.yml <<'EOF'
apiVersion: 1
datasources:
  - name: Prometheus
    uid: prometheus
    type: prometheus
    access: proxy
    url: http://127.0.0.1:9090
    isDefault: true
    editable: false
    jsonData:
      timeInterval: 10s
EOF
cat > /etc/grafana/provisioning/dashboards/homelab.yml <<'EOF'
apiVersion: 1
providers:
  - name: homelab
    folder: Homelab
    type: file
    disableDeletion: true
    updateIntervalSeconds: 30
    options:
      path: /var/lib/grafana/dashboards
EOF

# Our own overview + two well-known community dashboards (datasource placeholder -> our uid).
cp "$S"/dashboards/*.json /var/lib/grafana/dashboards/ 2>/dev/null || true
fetch_dash() {  # id file
  [ -s "/var/lib/grafana/dashboards/$2" ] && return 0
  if curl -fsSL --max-time 60 "https://grafana.com/api/dashboards/$1/revisions/latest/download" -o "/tmp/$2"; then
    sed -i 's/\${DS_[A-Z0-9_]*}/prometheus/g' "/tmp/$2"
    python3 -c "import json,sys; json.load(open(sys.argv[1]))" "/tmp/$2" && mv "/tmp/$2" "/var/lib/grafana/dashboards/$2"
  else
    echo ":: WARN could not download dashboard $1"
  fi
}
fetch_dash 1860 node-exporter-full.json
fetch_dash 10347 proxmox-via-prometheus.json
chown -R root:grafana /var/lib/grafana/dashboards && chmod -R a+rX /var/lib/grafana/dashboards

systemctl daemon-reload
systemctl enable -q prometheus prometheus-blackbox-exporter pve-exporter grafana-server
systemctl restart prometheus-blackbox-exporter pve-exporter prometheus grafana-server
for _ in $(seq 60); do curl -sf http://127.0.0.1:3000/api/health >/dev/null && break; sleep 2; done

echo ":: debian $(cat /etc/debian_version)  grafana $(grafana-server -v 2>/dev/null | awk '{print $2}' | head -1)  prometheus $(prometheus --version 2>&1 | awk 'NR==1{print $3}')"
for s in prometheus prometheus-blackbox-exporter pve-exporter grafana-server; do echo ":: $s $(systemctl is-active $s || true)"; done
echo ":: grafana health $(curl -s http://127.0.0.1:3000/api/health | tr -d '\n ' | cut -c1-80)"
echo ":: plugins $(ls /var/lib/grafana/plugins | grep -E 'htmlgraphics|polystat|echarts|clock' | tr '\n' ' ')"
