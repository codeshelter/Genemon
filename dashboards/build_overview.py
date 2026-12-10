#!/usr/bin/env python3
"""Generate overview.json (the Grafana home dashboard). Run:  python build_overview.py
Edit the panels here, not the JSON. Metric names were checked against this server on 2026-12-05."""
import json, os

DS = {"type": "prometheus", "uid": "prometheus"}
panels, _id, _y = [], [0], [0]
GUEST = '{id=~"(lxc|qemu)/.*"}'
UPDOWN = [{"type": "value", "options": {"0": {"text": "DOWN", "color": "red"}, "1": {"text": "UP", "color": "green"}}}]


def target(expr, legend="", instant=False):
    return {"datasource": DS, "expr": expr, "legendFormat": legend, "instant": instant, "range": not instant,
            "refId": "ABCDEFGH"[0]}


def add(panel, x, w, h):
    _id[0] += 1
    panel.update(id=_id[0], datasource=DS, gridPos={"x": x, "y": _y[0], "w": w, "h": h})
    for i, t in enumerate(panel.get("targets", [])):
        t["refId"] = "ABCDEFGH"[i]
    panels.append(panel)


def row(title):
    _id[0] += 1
    panels.append({"id": _id[0], "type": "row", "title": title, "collapsed": False,
                   "gridPos": {"x": 0, "y": _y[0], "w": 24, "h": 1}})
    _y[0] += 1


def stat(title, expr, unit="none", steps=None, legend="", decimals=None, mappings=None, text="auto",
         color="value", desc=""):
    d = {"unit": unit, "mappings": mappings or [],
         "thresholds": {"mode": "absolute", "steps": steps or [{"color": "green", "value": None}]}}
    if decimals is not None:
        d["decimals"] = decimals
    return {"type": "stat", "title": title, "description": desc,
            "targets": [target(expr, legend, instant=True)],
            "fieldConfig": {"defaults": d, "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                        "colorMode": color, "graphMode": "none", "textMode": text, "justifyMode": "center",
                        "orientation": "auto"}}


def gauge(title, expr, steps):
    return {"type": "gauge", "title": title, "targets": [target(expr, instant=True)],
            "fieldConfig": {"defaults": {"unit": "percent", "min": 0, "max": 100, "decimals": 0,
                                         "thresholds": {"mode": "absolute", "steps": steps}}, "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                        "showThresholdLabels": False, "showThresholdMarkers": True}}


def bars(title, targets, unit="percent", maxv=100, steps=None, desc=""):
    return {"type": "bargauge", "title": title, "description": desc, "targets": targets,
            "fieldConfig": {"defaults": {"unit": unit, "min": 0, "max": maxv, "decimals": 0,
                                         "thresholds": {"mode": "absolute", "steps": steps or WARN}},
                            "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                        "orientation": "horizontal", "displayMode": "gradient", "showUnfilled": True,
                        "valueMode": "color", "namePlacement": "left"}}


def series(title, targets, unit, stack=False, fill=10, desc="", maxv=None, minv=None):
    d = {"unit": unit, "custom": {"drawStyle": "line", "lineWidth": 1, "fillOpacity": fill, "showPoints": "never",
                                  "spanNulls": True, "stacking": {"mode": "normal" if stack else "none"}}}
    if maxv is not None:
        d["max"] = maxv
    if minv is not None:
        d["min"] = minv
    return {"type": "timeseries", "title": title, "description": desc, "targets": targets,
            "fieldConfig": {"defaults": d, "overrides": []},
            "options": {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                        "tooltip": {"mode": "multi", "sort": "desc"}}}


def table(title, expr, cols, value=None, desc="", sort=None, value_at=None):
    """One row per series, one column per label. cols = [(label, header), ...] in display order.
    value = (header, unit, mappings) keeps the sample value as a column (placed after column number value_at,
    default last); None drops it."""
    keep = [c for c, _ in cols]
    if value:
        keep.insert(len(keep) if value_at is None else value_at, "Value")
    rename = {c: h for c, h in cols}
    order = {c: i for i, c in enumerate(keep)}
    props = []
    if value:
        head, unit, maps = value
        props = [{"id": "displayName", "value": head}, {"id": "unit", "value": unit},
                 {"id": "mappings", "value": maps}, {"id": "custom.cellOptions", "value": {"type": "color-text"}},
                 {"id": "color", "value": {"mode": "fixed", "fixedColor": "text"}}]   # only the mappings add colour
    t = target(expr, instant=True)
    t["format"] = "table"
    return {"type": "table", "title": title, "description": desc, "targets": [t],
            "transformations": [
                {"id": "filterFieldsByName", "options": {"include": {"names": keep}}},
                {"id": "organize", "options": {"indexByName": order, "renameByName": rename}}],
            "fieldConfig": {"defaults": {"custom": {"align": "left", "cellOptions": {"type": "auto"}, "inspect": False}},
                            "overrides": [{"matcher": {"id": "byName", "options": "Value"}, "properties": props}] if value else []},
            "options": {"showHeader": True, "cellHeight": "sm", "footer": {"show": False},
                        "sortBy": [{"displayName": sort, "desc": False}] if sort else []}}


GREEN = [{"color": "green", "value": None}]
WARN = [{"color": "green", "value": None}, {"color": "yellow", "value": 70}, {"color": "red", "value": 90}]
TEMP = [{"color": "green", "value": None}, {"color": "yellow", "value": 70}, {"color": "red", "value": 85}]
BAD = [{"color": "green", "value": None}, {"color": "red", "value": 1}]
N = '{job="node"}'

# ---------------------------------------------------------------- top line
row("Proxmox host: HPE ProLiant ML150 Gen9")
add(stat("Uptime", f"time() - node_boot_time_seconds{N}", "dtdurations", decimals=1), 0, 3, 4)
add(gauge("CPU used", f'100 * (1 - avg(rate(node_cpu_seconds_total{{job="node",mode="idle"}}[1m])))', WARN), 3, 3, 4)
add(gauge("RAM used", f"100 * (1 - node_memory_MemAvailable_bytes{N} / node_memory_MemTotal_bytes{N})", WARN), 6, 3, 4)
add(stat("Load (1 min)", f"node_load1{N}", decimals=2,
         steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 20}, {"color": "red", "value": 40}],
         desc="40 CPU threads: a load of 40 means fully busy."), 9, 3, 4)
add(stat("Hottest CPU core", 'max(node_hwmon_temp_celsius{job="node",chip=~"platform_coretemp_.*"})', "celsius",
         steps=TEMP, decimals=0), 12, 3, 4)
add(stat("Guests running", f"count(pve_up{GUEST} == 1)", decimals=0,
         desc="Running VMs and containers."), 15, 3, 4)
add(stat("Services down", "count(probe_success == 0) or vector(0)", steps=BAD, decimals=0, color="background"), 18, 3, 4)
add(stat("Disks failing SMART", "count(smartmon_device_smart_healthy == 0) or vector(0)", steps=BAD, decimals=0,
         color="background"), 21, 3, 4)
_y[0] += 4

add(series("CPU usage", [
    target('100 * sum(rate(node_cpu_seconds_total{job="node",mode="user"}[$__rate_interval])) / count(node_cpu_seconds_total{job="node",mode="idle"})', "user"),
    target('100 * sum(rate(node_cpu_seconds_total{job="node",mode="system"}[$__rate_interval])) / count(node_cpu_seconds_total{job="node",mode="idle"})', "system"),
    target('100 * sum(rate(node_cpu_seconds_total{job="node",mode="iowait"}[$__rate_interval])) / count(node_cpu_seconds_total{job="node",mode="idle"})', "waiting for disk"),
], "percent", stack=True, fill=30, minv=0, desc="Share of all 40 threads."), 0, 12, 7)
add(series("Memory", [
    target(f"node_memory_MemTotal_bytes{N} - node_memory_MemAvailable_bytes{N}", "used"),
    target(f"node_memory_Cached_bytes{N} + node_memory_Buffers_bytes{N}", "cache"),
    target(f"node_memory_MemTotal_bytes{N}", "installed"),
], "bytes", minv=0), 12, 12, 7)
_y[0] += 7

# ---------------------------------------------------------------- services
row("Services")
add(stat("Service checks (every 30 s)", "probe_success", legend="{{service}}", mappings=UPDOWN,
         text="value_and_name", color="background",
         desc="HTTP and TCP checks from the monitoring container. 'public' = through the Cloudflare tunnel."), 0, 24, 5)
_y[0] += 5
add(stat("Proxmox system services",
         'node_systemd_unit_state{job="node",state="active",name=~"(pveproxy|pvedaemon|pvestatd|pvescheduler|pve-cluster|pve-firewall|ssh|cron|chrony|tailscaled|lxcfs)[.]service"}',
         legend="{{name}}", mappings=UPDOWN, text="value_and_name", color="background"), 0, 18, 4)
add(stat("Guests without backup", "pve_not_backed_up_total", steps=BAD, decimals=0, color="background",
         desc="Guests not covered by any Proxmox backup job."), 18, 3, 4)
add(stat("Pending apt upgrades (host)", "sum(apt_upgrades_pending) or vector(0)", decimals=0,
         steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 1}]), 21, 3, 4)
_y[0] += 4

# ---------------------------------------------------------------- guests
row("VMs and containers")
add(stat("Status", f"pve_up{GUEST} * on(id) group_left(name) pve_guest_info", legend="{{id}} {{name}}",
         mappings=[{"type": "value", "options": {"0": {"text": "stopped", "color": "#5a6270"},
                                                  "1": {"text": "RUNNING", "color": "green"}}}],
         text="value_and_name", color="background"), 0, 24, 6)
_y[0] += 6
RUN = "and on(id) (pve_up == 1)"
add(bars("CPU per running guest (% of its own cores)", [
    target(f"(100 * pve_cpu_usage_ratio{GUEST} * on(id) group_left(name) pve_guest_info) {RUN}", "{{name}}", instant=True)]), 0, 8, 8)
add(bars("Memory per running guest (% of its allocation)", [
    target(f"(100 * pve_memory_usage_bytes{GUEST} / pve_memory_size_bytes{GUEST} * on(id) group_left(name) pve_guest_info) {RUN}", "{{name}}", instant=True)]), 8, 8, 8)
add(bars("Disk per running guest (% of its disk)", [
    target(f"(100 * pve_disk_usage_bytes{GUEST} / pve_disk_size_bytes{GUEST} * on(id) group_left(name) pve_guest_info) {RUN}", "{{name}}", instant=True)],
    desc="Containers report real usage; VMs report 0 unless the guest agent is installed."), 16, 8, 8)
_y[0] += 8

# ---------------------------------------------------------------- hardware
row("Hardware health")
add(series("Temperatures (board sensors)", [
    target('node_ipmi_temperature_celsius{job="node",sensor=~"01-Inlet Ambient|02-CPU 1|03-CPU 2|09-Chipset|13-VR P1|14-VR P2|05-P1 DIMM 5-8|06-P2 DIMM 1-4"}', "{{sensor}}")],
    "celsius", fill=0), 0, 10, 8)
add(series("Fans (duty cycle)", [
    target('node_ipmi_percent{job="node",sensor=~"Fan [0-9]+"}', "{{sensor}}")], "percent", fill=0, minv=0, maxv=100,
    desc="Fan 2 is not installed."), 10, 7, 8)
add(series("Disk temperatures", [
    target('smartmon_temperature_celsius_raw_value{job="node"}', "{{disk}}")], "celsius", fill=0), 17, 7, 8)
_y[0] += 8
add(stat("SMART health", 'smartmon_device_smart_healthy{job="node"}', legend="{{disk}}",
         mappings=[{"type": "value", "options": {"0": {"text": "FAILING", "color": "red"}, "1": {"text": "healthy", "color": "green"}}}],
         text="value_and_name", color="background"), 0, 8, 4)
add(stat("Power-on time", 'smartmon_power_on_hours_raw_value{job="node"} * 3600', "dtdurations", legend="{{disk}}",
         decimals=1, text="value_and_name",
         steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 157680000}],
         desc="Yellow after 5 years of running time."), 8, 8, 4)
add(stat("Reallocated sectors", 'smartmon_reallocated_sector_ct_raw_value{job="node"}', legend="{{disk}}", steps=BAD,
         decimals=0, text="value_and_name", color="background",
         desc="Any number above 0 means the disk is wearing out: plan a replacement."), 16, 8, 4)
_y[0] += 4

# ---------------------------------------------------------------- storage / io
row("Storage and network")
add(bars("Storage used", [
    target('100 * pve_disk_usage_bytes{id=~"storage/.*"} / pve_disk_size_bytes{id=~"storage/.*"}', "{{id}}", instant=True),
    target('100 * (1 - node_filesystem_avail_bytes{job="node",mountpoint=~"/|/slave/tools"} / node_filesystem_size_bytes{job="node",mountpoint=~"/|/slave/tools"})', "host {{mountpoint}}", instant=True),
]), 0, 8, 7)
add(series("Disk activity", [
    target('rate(node_disk_read_bytes_total{job="node",device=~"sd[a-d]"}[$__rate_interval])', "{{device}} read"),
    target('-rate(node_disk_written_bytes_total{job="node",device=~"sd[a-d]"}[$__rate_interval])', "{{device}} write"),
], "Bps", desc="Reads above the line, writes below."), 8, 8, 7)
add(series("Network (vmbr0)", [
    target('8 * rate(node_network_receive_bytes_total{job="node",device="vmbr0"}[$__rate_interval])', "in"),
    target('-8 * rate(node_network_transmit_bytes_total{job="node",device="vmbr0"}[$__rate_interval])', "out"),
], "bps", desc="Incoming above the line, outgoing below."), 16, 8, 7)
_y[0] += 7

# ---------------------------------------------------------------- server specification
# Static facts, so no refresh pressure. Brand/model/BIOS come from node_dmi_info (node exporter); the rest from
# host/hwx_collector.py (dmidecode, lspci, smartctl, sysfs; refreshed every 10 minutes).
row("Server specification")
add(stat("Model", f"node_dmi_info{N}", legend="{{system_vendor}} {{product_name}}", text="name", color="none"), 0, 6, 4)
add(stat("CPU threads", f'count(node_cpu_seconds_total{{job="node",mode="idle"}})', decimals=0,
         desc="2 sockets x 10 cores x 2 threads."), 6, 3, 4)
add(stat("RAM installed", f"sum(node_hwx_dimm_size_gigabytes{N})", "decgbytes", decimals=0), 9, 3, 4)
add(stat("DIMM slots used", f"count(node_hwx_dimm_size_gigabytes{N} > 0)", "suffix: of 16", decimals=0), 12, 3, 4)
add(stat("Disk capacity", f"sum(node_hwx_disk_size_bytes{N})", "decbytes", decimals=1,
         desc="All physical disks added together (not what Proxmox can use)."), 15, 3, 4)
add(stat("Kernel", f"node_uname_info{N}", legend="Linux {{release}}", text="name", color="none"), 18, 6, 4)
_y[0] += 4

add(table("System and firmware", f"node_dmi_info{N} * on() group_left(serial, ilo_firmware) node_hwx_system_info{N}", [
    ("system_vendor", "Brand"), ("product_name", "Model"), ("product_sku", "SKU"), ("serial", "Serial number"),
    ("bios_version", "BIOS family"), ("bios_release", "BIOS version"), ("bios_date", "BIOS date"),
    ("ilo_firmware", "iLO 4 firmware")],
    desc="HPE reports its brand as 'HP' in the firmware. Newer BIOS/firmware: see the firmware folder of the project."), 0, 24, 4)
_y[0] += 4

add(table("Processors", f"node_hwx_cpu_info{N}", [
    ("socket", "Socket"), ("vendor", "Brand"), ("model", "Model"), ("cores", "Cores"), ("threads", "Threads"),
    ("base_mhz", "Base clock (MHz)"), ("max_mhz", "Max clock (MHz)"), ("l3_cache", "L3 cache"),
    ("socket_type", "Socket type")], sort="Socket",
    desc="Max clock is what the firmware reports for the socket; it can be higher than the CPU's own turbo rating."), 0, 24, 5)
_y[0] += 5

add(table("Memory modules (fitted slots only)", f"node_hwx_dimm_size_gigabytes{N} > 0", [
    ("locator", "Slot"), ("manufacturer", "Brand"), ("type", "Type"), ("part", "Part number"), ("rank", "Ranks"),
    ("speed", "Rated speed"), ("configured", "Running speed"), ("voltage", "Voltage"), ("ecc", "Error correction")],
    value=("Size", "decgbytes", []), value_at=1, sort="Slot",
    desc="Running speed is what the BIOS settled on at boot; it can be lower than a module's rating."), 0, 24, 7)
_y[0] += 7

add(table("Disks", f"node_hwx_disk_size_bytes{N}", [
    ("device", "Device"), ("kind", "Type"), ("brand", "Brand"), ("model", "Model"), ("family", "Series"),
    ("interface", "Interface"), ("rpm", "RPM"), ("firmware", "Firmware"), ("serial", "Serial number")],
    value=("Capacity", "decbytes", []), value_at=4, sort="Device",
    desc="From the drives themselves (smartctl). 'HPE-labelled' drives such as MB1000GCEEK are rebadged Seagate."), 0, 24, 6)
_y[0] += 6

add(table("Network adapters", f"node_hwx_nic_speed_megabits{N}", [
    ("interface", "Port"), ("vendor", "Brand"), ("model", "Model"), ("driver", "Driver"), ("mac", "MAC address")],
    value=("Link speed", "Mbits", [{"type": "value", "options": {"0": {"text": "no link", "color": "#5a6270"}}}]),
    value_at=1, sort="Port"), 0, 14, 9)
add(table("PCIe slots", f"node_hwx_pcie_slot_used{N}", [
    ("slot", "Slot"), ("width", "Width"), ("device", "Fitted card")],
    value=("State", "none", [{"type": "value", "options": {"0": {"text": "empty", "color": "#5a6270"},
                                                          "1": {"text": "fitted", "color": "green"}}}]),
    sort="Slot"), 14, 10, 9)
_y[0] += 9

dash = {"uid": "home-overview", "title": "Home server overview", "tags": ["homelab", "proxmox"],
        "timezone": "browser", "editable": True, "graphTooltip": 1, "schemaVersion": 39, "version": 1,
        "refresh": "10s", "time": {"from": "now-1h", "to": "now"},
        "timepicker": {"refresh_intervals": ["5s", "10s", "30s", "1m", "5m"]},
        "panels": panels, "templating": {"list": []}, "annotations": {"list": []},
        "links": [{"title": "Server sensors & layout", "type": "link", "url": "/d/home-sensors",
                   "targetBlank": False, "icon": "dashboard"},
                  {"title": "Host details (Node Exporter Full)", "type": "link", "url": "/d/rYdddlPWk",
                   "targetBlank": False, "icon": "dashboard"}]}
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overview.json")
with open(out, "w", encoding="utf-8", newline="\n") as f:
    json.dump(dash, f, indent=1)
print("wrote", out, len(panels), "panels")
