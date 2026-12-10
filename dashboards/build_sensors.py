#!/usr/bin/env python3
"""Generate sensors.json: "Server sensors & layout" (live board drawing + sensor wall).  Run:  python build_sensors.py
Edit here, not the JSON. Plugins (installed by lxc/setup.sh): gapit-htmlgraphics-panel, grafana-polystat-panel,
volkovlabs-echarts-panel, grafana-clock-panel. Metric names checked against this server on 2026-12-05;
node_hwx_* come from host/hwx_collector.py."""
import json
import os
import string

DS = {"type": "prometheus", "uid": "prometheus"}
panels, _id, _y = [], [0], [0]
N = 'job="node"'


def target(expr, legend="", instant=False):
    return {"datasource": DS, "expr": expr, "legendFormat": legend, "instant": instant, "range": not instant}


def add(panel, x, w, h):
    _id[0] += 1
    panel.update(id=_id[0], datasource=DS, gridPos={"x": x, "y": _y[0], "w": w, "h": h})
    for i, t in enumerate(panel.get("targets", [])):
        t["refId"] = string.ascii_uppercase[i]
    panels.append(panel)


def row(title):
    _id[0] += 1
    panels.append({"id": _id[0], "type": "row", "title": title, "collapsed": False,
                   "gridPos": {"x": 0, "y": _y[0], "w": 24, "h": 1}})
    _y[0] += 1


def steps(*pairs):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in pairs]}


def stat(title, targets, unit="none", th=None, decimals=0, desc="", graph="area", text="value"):
    return {"type": "stat", "title": title, "description": desc, "targets": targets,
            "fieldConfig": {"defaults": {"unit": unit, "decimals": decimals,
                                         "thresholds": th or steps((None, "#3b82f6"))}, "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                        "colorMode": "background", "graphMode": graph, "textMode": text,
                        "justifyMode": "center", "orientation": "auto", "wideLayout": True}}


def series(title, targets, unit, desc="", stack=False, fill=12, legend_right=False, minv=None, maxv=None):
    d = {"unit": unit, "custom": {"drawStyle": "line", "lineWidth": 2, "fillOpacity": fill, "gradientMode": "opacity",
                                  "showPoints": "never", "spanNulls": True,
                                  "stacking": {"mode": "normal" if stack else "none"}}}
    if minv is not None:
        d["min"] = minv
    if maxv is not None:
        d["max"] = maxv
    legend = ({"displayMode": "table", "placement": "right", "calcs": ["lastNotNull", "max"], "sortBy": "Last *",
               "sortDesc": True, "showLegend": True} if legend_right else
              {"displayMode": "list", "placement": "bottom", "showLegend": True})
    return {"type": "timeseries", "title": title, "description": desc, "targets": targets,
            "fieldConfig": {"defaults": d, "overrides": []},
            "options": {"legend": legend, "tooltip": {"mode": "multi", "sort": "desc"}}}


TEMP_TH = steps((None, "#22c55e"), (50, "#eab308"), (65, "#f97316"), (80, "#ef4444"))
INLET_TH = steps((None, "#22c55e"), (27, "#eab308"), (32, "#f97316"), (35, "#ef4444"))

# ============================================================ board drawing (HTML graphics panel)
W, H = 1040, 720
# Side view as in HPE's "Single-processor configuration" drawing: rear I/O on the LEFT, drive cage /
# front on the RIGHT, PSU top-left, fans in a column at the right edge of the system board, air flows
# right to left. CPU 1 = right socket (beside fan 2), CPU 2 = left socket (near the rear) - inferred from
# the drawing and from PCIe slots 1 and 3 (CPU 2's) sitting right under the left socket.
# Assumed, not confirmed by an HPE document: DIMM numbering direction (1-4 above the socket, 5-8 below,
# top to bottom) and where fan 3 sits (HPE's drawing only shows bays 1 and 2).
svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" height="100%" '
       f'preserveAspectRatio="xMidYMid meet" class="dark">',
       '<defs><pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse">'
       '<circle cx="2" cy="2" r="1" class="dots"/></pattern></defs>',
       f'<rect class="board" x="10" y="10" width="{W - 20}" height="{H - 20}" rx="18"/>',
       '<rect class="mobo" x="28" y="128" width="610" height="574" rx="10"/>',
       '<rect x="28" y="128" width="610" height="574" rx="10" fill="url(#dots)" opacity=".5"/>',
       '<rect class="cage" x="784" y="132" width="238" height="420" rx="10"/>']
for y in (160, 250, 440, 520, 610, 690):    # airflow: front (right) to rear (left); speed follows the fans
    svg.append(f'<path class="air" d="M{W - 22} {y} L22 {y}"/>')


def box(gid, x, y, w, h, inner, cls="comp", rx=10, title=""):
    tip = f"<title>{title}</title>" if title else ""
    svg.append(f'<g id="{gid}" class="{cls}">{tip}<rect class="box" x="{x}" y="{y}" width="{w}" height="{h}" '
               f'rx="{rx}"/>{inner}</g>')


def t(x, y, s, cls, tid=None, anchor="start", extra=""):
    i = f' id="{tid}"' if tid else ""
    return f'<text{i} class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}"{extra}>{s}</text>'


svg.append(t(19, 415, "REAR · I/O", "lbl", anchor="middle", extra=' transform="rotate(-90 19 415)"'))
svg.append(t(1027, 415, "FRONT", "lbl", "front-t", "middle", ' transform="rotate(90 1027 415)"'))

# --- top strip: PSU (top rear), memory, power, inlet (front)
box("psu", 30, 24, 270, 92, t(46, 46, "POWER SUPPLY", "lbl") + t(46, 84, "—", "val big", "psu-w")
    + t(46, 106, "", "sub", "psu-st"))
box("mem", 310, 24, 225, 92, t(326, 46, "MEMORY", "lbl") + t(326, 84, "—", "val big", "mem-gb")
    + t(326, 106, "", "sub", "mem-sub"))
box("pwr", 545, 24, 230, 92, t(561, 46, "CPU + RAM POWER", "lbl") + t(561, 84, "—", "val big", "pwr-tot")
    + t(561, 106, "", "sub", "pwr-sub"))
box("inlet", 785, 24, 237, 92, t(801, 46, "INLET AIR (FRONT)", "lbl") + t(801, 84, "—", "val big", "inlet-t")
    + t(801, 106, "", "sub", "inlet-st"))

# --- rear I/O: LOM
box("lom", 34, 268, 100, 112, t(46, 290, "LOM", "lbl") + t(46, 306, "2 × 1 GbE", "sub")
    + t(46, 338, "—", "val mid", "lom-t") + t(46, 362, "", "sub", "nic-t"), rx=8)


def dimm_group(s, first, x0, x1, y0, label_y):
    svg.append(t(x0, label_y, f"P{s} DIMM {first}–{first + 3}", "sub sm"))
    svg.append(t(x1, label_y, "", "sub sm", f"bank-{s}-{'a' if first == 1 else 'b'}", "end"))
    for i in range(4):
        n, y = first + i, y0 + i * 13
        box(f"d-{s}-{n}", x0, y, x1 - x0, 10, t(x0 + 8, y + 8.5, str(n), "dimmno", anchor="middle")
            + t(x0 + 22, y + 8.5, "", "dimmtxt", f"d-{s}-{n}-l"), cls="comp dimm empty", rx=2)


def socket(s, x, y, w, h):
    cx = x + w / 2
    box(f"cpu{s}", x, y, w, h,
        t(cx, y + 22, f"CPU {s}", "title", anchor="middle") + t(cx, y + 38, "", "sub", f"cpu{s}-model", "middle")
        + t(cx, y + 76, "—", "val big", f"cpu{s}-t", "middle") + t(cx, y + 100, "", "ink", f"cpu{s}-w", "middle")
        + t(cx, y + 118, "", "sub", f"cpu{s}-core", "middle"), rx=14)


def vr_pair(s, x, y):
    box(f"vr{s}", x, y, 64, 38, t(x + 32, y + 14, f"VR P{s}", "lbl sm", anchor="middle")
        + t(x + 32, y + 31, "—", "val", f"vr{s}-t", "middle"), rx=8)
    box(f"vrm{s}", x, y + 44, 64, 38, t(x + 32, y + 58, "VR MEM", "lbl sm", anchor="middle")
        + t(x + 32, y + 75, "—", "val", f"vrm{s}-t", "middle"), rx=8)


# CPU 2: left socket, DIMMs 1-4 above, 5-8 below
dimm_group(2, 1, 52, 340, 186, 180)
socket(2, 143, 250, 165, 134)
dimm_group(2, 5, 52, 340, 396, 458)
vr_pair(2, 314, 300)
# CPU 1: right socket next to the fans
dimm_group(1, 1, 352, 622, 232, 226)
socket(1, 383, 290, 165, 130)
dimm_group(1, 5, 352, 622, 438, 500)
vr_pair(1, 556, 300)

# --- PCIe slots, bottom left, slot 1 at the top; 3 and 5 are the long x16 slots
for n in range(1, 7):
    y, w = 470 + (n - 1) * 36, (260 if n in (3, 5) else 200)
    box(f"s-{n}", 60, y, w, 26, t(72, y + 18, str(n), "val", anchor="middle")
        + t(86, y + 17, "", "ink sm2", f"s-{n}-dev") + t(60 + w - 7, y + 18, "", "val", f"s-{n}-t", "end")
        + t(60 + w + 8, y + 17, "", "sub", f"s-{n}-w"), cls="comp slot empty", rx=5)

# --- chipset and board regulators, bottom middle
box("vr5", 410, 520, 100, 48, t(460, 539, "VR 5 V", "lbl", anchor="middle") + t(460, 561, "—", "val mid", "vr5-t", "middle"))
box("vr33", 520, 520, 106, 48, t(573, 539, "VR 3.3 V", "lbl", anchor="middle") + t(573, 561, "—", "val mid", "vr33-t", "middle"))
box("chip", 410, 578, 216, 60, t(426, 600, "CHIPSET C610", "lbl") + t(426, 627, "—", "val mid", "chip-t")
    + t(612, 627, "", "sub", "chipz-t", "end"))


# --- fans: bays 2 (top) and 1 (bottom) at the board's right edge, as in HPE's drawing
def fan(n, x, y, w, h, cx, cy, labels):
    blades = "".join(f'<ellipse cx="0" cy="-16" rx="8" ry="16" transform="rotate({a})"/>' for a in (0, 90, 180, 270))
    svg.append(f'<g id="fan{n}" class="comp fan"><rect class="box" x="{x}" y="{y}" width="{w}" height="{h}" rx="12"/>'
               f'<circle class="ring" cx="{cx}" cy="{cy}" r="40"/>'
               f'<g transform="translate({cx} {cy})"><g class="blades">{blades}<circle r="6"/></g></g>{labels}</g>')


fan(2, 648, 172, 122, 245, 709, 270, t(709, 342, "FAN 2", "lbl", anchor="middle")
    + t(709, 364, "—", "val", "fan2-v", "middle") + t(709, 382, "bay 2", "sub sm", anchor="middle"))
fan(1, 648, 427, 122, 255, 709, 530, t(709, 602, "FAN 1", "lbl", anchor="middle")
    + t(709, 624, "—", "val", "fan1-v", "middle") + t(709, 642, "bay 1", "sub sm", anchor="middle"))

# --- front: drive cage, then fan 3 (reported by iLO; not in HPE's single-processor drawing)
svg.append(t(800, 154, "DRIVE CAGE", "lbl"))
for i in range(4):
    y = 166 + i * 52
    box(f"disk-{i}", 796, y, 214, 44, t(810, y + 18, "", "ink", f"disk-{i}-n") + t(810, y + 35, "", "sub sm", f"disk-{i}-d")
        + t(998, y + 19, "", "val", f"disk-{i}-t", "end"), cls="comp disk", rx=8)
fan(3, 785, 568, 237, 116, 840, 626, t(898, 610, "FAN 3", "lbl") + t(898, 634, "—", "val mid", "fan3-v")
    + t(898, 655, "position assumed", "sub sm"))
svg.append("</svg>")
BOARD_SVG = "\n".join(svg)

BOARD_CSS = """
svg { font-family: Inter, "Segoe UI", Roboto, Helvetica, sans-serif;
  --board:#0d1729; --edge:#1e2b44; --panel:#101b30; --ink:#e2e8f0; --muted:#8a9ab3; --dim:#3a4a63; --air:#3b82f6; }
svg.light { --board:#eef3f9; --edge:#cfd9e6; --panel:#ffffff; --ink:#0f172a; --muted:#52627a; --dim:#b8c4d4; --air:#60a5fa; }
.board { fill: var(--board); stroke: var(--edge); stroke-width: 2; }
.mobo { fill: #0c2622; stroke: #1d4a40; stroke-width: 1.5; }
svg.light .mobo { fill: #e4f2ed; stroke: #b5d6cb; }
.cage { fill: none; stroke: var(--dim); stroke-width: 1.5; stroke-dasharray: 7 5; }
.dimmno { fill: var(--muted); font-size: 9px; font-weight: 700; }
.ink.sm2 { font-size: 10.5px; }
.fan.absent .box { fill: none; stroke-dasharray: 6 4; }
.dots { fill: var(--edge); }
.comp { --c: #64748b; }
.comp .box { fill: color-mix(in srgb, var(--c) 15%, var(--panel)); stroke: var(--c); stroke-width: 1.6;
  transition: fill .8s, stroke .8s; }
.val { fill: var(--c); font-weight: 700; font-size: 14px; }
.big { font-size: 30px; } .mid { font-size: 19px; } .sm { font-size: 10px !important; }
.lbl { fill: var(--muted); font-size: 11px; font-weight: 600; letter-spacing: .08em; }
.title { fill: var(--ink); font-size: 14px; font-weight: 800; letter-spacing: .08em; }
.ink { fill: var(--ink); font-size: 13px; }
.sub { fill: var(--muted); font-size: 11px; }
.dimmtxt { fill: var(--ink); font-size: 9px; font-weight: 700; }
.dimm.empty .box, .slot.empty .box { fill: none; stroke: var(--dim); stroke-dasharray: 3 3; }
.dimm.empty .dimmtxt, .slot.empty .ink, .slot.empty .val { fill: var(--dim); }
.fan .ring { fill: color-mix(in srgb, var(--c) 10%, var(--panel)); stroke: var(--c); stroke-width: 2; }
.fan .blades { fill: var(--c); opacity: .85; transform-box: fill-box; transform-origin: center;
  animation: spin 1.5s linear infinite; }
.fan.absent .blades { animation: none; opacity: .15; }
.air { stroke: var(--air); stroke-width: 2; stroke-dasharray: 6 16; fill: none; opacity: .35;
  animation: flow 1.4s linear infinite; }
.crit .box { animation: pulse 1.1s ease-in-out infinite; filter: drop-shadow(0 0 6px var(--c)); }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes flow { to { stroke-dashoffset: -44; } }
@keyframes pulse { 50% { fill: color-mix(in srgb, var(--c) 45%, var(--panel)); } }
"""

BOARD_JS = r"""
// Runs on every refresh. Values come from the queries below, keyed by their legend ("t:02-CPU 1", "fan:Fan 1", ...).
const R = htmlNode, $ = (id) => R.getElementById(id);
const svg = R.querySelector('svg');
svg.classList.toggle('light', !theme.isDark);
const V = {}, L = {};
for (const fr of data.series) for (const f of fr.fields) {
  if (f.type !== 'number') continue;
  const k = (f.config && (f.config.displayNameFromDS || f.config.displayName)) || fr.name;
  const vs = f.values, n = vs.length;
  if (!k || !n) continue;
  V[k] = vs.get ? vs.get(n - 1) : vs[n - 1];
  L[k] = f.labels || {};
}
const P = (typeof customProperties === 'object' && customProperties) || {};
const LIM = { cpu: [60, 75, 85], part: [50, 65, 80], inlet: [27, 32, 35], disk: [45, 50, 55] };
const COL = ['#22c55e', '#eab308', '#f97316', '#ef4444'];
const ok = (v) => v !== undefined && v !== null && !isNaN(v);
const lvl = (v, kind) => ok(v) ? LIM[kind].filter((x) => v >= x).length : -1;
const deg = (v) => ok(v) ? Math.round(v) + '°C' : '—';
const txt = (id, s) => { const e = $(id); if (e) e.textContent = s; };
const color = (id, c, crit) => { const e = $(id); if (e) { e.style.setProperty('--c', c); e.classList.toggle('crit', !!crit); } };
const paint = (id, v, kind) => { const l = lvl(v, kind); color(id, l < 0 ? '#64748b' : COL[l], l === 3); return l; };
const T = (suffix) => { const k = Object.keys(V).find((k) => k.startsWith('t:') && k.endsWith(suffix)); return k ? V[k] : undefined; };
const mx = (...a) => { const b = a.filter(ok); return b.length ? Math.max(...b) : undefined; };

// CPUs, voltage regulators, DIMM banks
const tdp = P.tdp_w || 105;
for (const s of [1, 2]) {
  const tc = T('CPU ' + s), w = V['w:' + s], wd = V['wd:' + s];
  paint('cpu' + s, tc, 'cpu'); txt('cpu' + s + '-t', deg(tc));
  txt('cpu' + s + '-w', ok(w) ? Math.round(w) + ' W of ' + tdp : '');
  txt('cpu' + s + '-core', ok(V['core:' + (s - 1)]) ? 'hottest core ' + deg(V['core:' + (s - 1)]) : '');
  txt('cpu' + s + '-model', (L['cpu:' + s] || {}).model || '');
  const vr = T('VR P' + s), vrm = mx(...Object.keys(V).filter((k) => k.startsWith('t:') && k.endsWith('VR P' + s + ' Mem')).map((k) => V[k]));
  paint('vr' + s, vr, 'part'); txt('vr' + s + '-t', deg(vr));
  paint('vrm' + s, vrm, 'part'); txt('vrm' + s + '-t', deg(vrm));
  for (const [bank, name] of [['a', 'DIMM 1-4'], ['b', 'DIMM 5-8']]) {
    const bt = T('P' + s + ' ' + name);
    txt('bank-' + s + '-' + bank, ok(bt) ? deg(bt) : '');
  }
}
let gb = 0, fitted = 0, speed = '';
for (const k of Object.keys(V).filter((k) => k.startsWith('dimm:'))) {
  const m = /PROC (\d+) DIMM (\d+)/.exec(k); if (!m) continue;
  const id = 'd-' + m[1] + '-' + m[2], size = V[k], lab = L[k] || {}, e = $(id);
  if (!e) continue;
  e.classList.toggle('empty', !(size > 0));
  if (size > 0) {
    gb += size; fitted++; speed = lab.configured || speed;
    const bt = T('P' + m[1] + ' DIMM ' + (m[2] <= 4 ? '1-4' : '5-8'));
    paint(id, ok(bt) ? bt : 30, 'part');
    txt(id + '-l', size + ' GB');
    let tip = e.querySelector('title'); if (!tip) { tip = document.createElementNS('http://www.w3.org/2000/svg', 'title'); e.prepend(tip); }
    tip.textContent = k.slice(5) + ': ' + size + ' GB, rated ' + (lab.speed || '?') + ', running ' + (lab.configured || '?') + ', part ' + (lab.part || '?');
  } else { color(id, '#64748b'); txt(id + '-l', ''); }
}
color('mem', '#38bdf8');
txt('mem-gb', gb ? gb + ' GB' : '—');
txt('mem-sub', fitted + ' of 16 slots' + (speed ? ' · running ' + speed : ''));

// Board sensors
const chip = T('Chipset'); paint('chip', chip, 'part'); txt('chip-t', deg(chip));
txt('chipz-t', ok(T('Chipset Zone')) ? 'zone ' + deg(T('Chipset Zone')) : '');
for (const [id, s] of [['vr5', 'VR 5V'], ['vr33', 'VR 3.3V']]) { const v = T(s); paint(id, v, 'part'); txt(id + '-t', deg(v)); }
const inlet = T('Inlet Ambient'), il = paint('inlet', inlet, 'inlet');
txt('inlet-t', deg(inlet));
txt('inlet-st', ['cool', 'warm', 'hot room', 'too hot'][il] || '');
txt('front-t', 'FRONT · air intake ' + deg(inlet));
const lom = T('LOM Zone'); paint('lom', lom, 'part'); txt('lom-t', deg(lom));
txt('nic-t', ok(V.nic) ? 'NIC chip ' + deg(V.nic) : '');
const psuIn = V['st:PS 1 Presence'] === 2;
color('psu', psuIn ? '#22c55e' : '#ef4444', !psuIn);
txt('psu-w', P.psu || '550 W'); txt('psu-st', psuIn ? 'present · not hot-plug' : 'NOT DETECTED');

// Fans: spin speed and airflow follow the duty cycle
let duties = [];
for (const n of [1, 2, 3]) {
  const d = V['fan:Fan ' + n], present = V['st:Fan ' + n + ' Presence'] === 2, e = $('fan' + n);
  if (!e) continue;
  e.classList.toggle('absent', !present);
  if (!present) { color('fan' + n, '#ef4444'); txt('fan' + n + '-v', 'NOT FITTED'); continue; }
  duties.push(d || 0);
  color('fan' + n, d >= 80 ? '#f97316' : '#22c55e');
  const b = e.querySelector('.blades'); if (b) b.style.animationDuration = (3.2 - 2.9 * Math.min(d || 0, 100) / 100).toFixed(2) + 's';
  txt('fan' + n + '-v', ok(d) ? Math.round(d) + ' %' : '—');
}
const avg = duties.length ? duties.reduce((a, b) => a + b, 0) / duties.length : 0;
R.querySelectorAll('.air').forEach((p) => { p.style.animationDuration = (2.6 - 2.2 * avg / 100).toFixed(2) + 's'; });

// PCIe slots (CPU 2 owns buses 0x80 and up)
for (let n = 1; n <= 6; n++) {
  const k = 'pcie:' + n, used = V[k] === 1, lab = L[k] || {}, zt = T('PCI ' + n + ' Zone');
  const e = $('s-' + n); if (!e) continue;
  e.classList.toggle('empty', !used);
  const cpu = lab.bus ? (parseInt(lab.bus.split(':')[1], 16) >= 0x80 ? 2 : 1) : '?';
  txt('s-' + n + '-dev', used ? (lab.device || 'card fitted') : 'empty');
  txt('s-' + n + '-w', (lab.width || '') + ' · CPU ' + cpu);
  paint('s-' + n, zt, 'part'); txt('s-' + n + '-t', deg(zt));
}

// Drives
const disks = Object.keys(V).filter((k) => k.startsWith('disk:')).sort();
for (let i = 0; i < 4; i++) {
  const e = $('disk-' + i); if (!e) continue;
  const k = disks[i]; e.style.display = k ? '' : 'none';
  if (!k) continue;
  const dev = k.slice(5);
  paint('disk-' + i, V[k], 'disk');
  txt('disk-' + i + '-n', dev.replace('/dev/', ''));
  txt('disk-' + i + '-d', (P.disks || {})[dev] || '');
  txt('disk-' + i + '-t', deg(V[k]));
}

// Power
const pk = [V['w:1'], V['w:2']].filter(ok), dr = [V['wd:1'], V['wd:2']].filter(ok);
const sum = (a) => a.reduce((x, y) => x + y, 0);
color('pwr', '#a78bfa');
txt('pwr-tot', pk.length ? Math.round(sum(pk) + sum(dr)) + ' W' : 'no data');
txt('pwr-sub', pk.length ? 'CPUs ' + Math.round(sum(pk)) + ' W · RAM ' + Math.round(sum(dr)) + ' W' : 'hwx-collector not running?');
"""

BOARD_PROPS = {
    "psu": "550 W",
    "tdp_w": 105,
    "disks": {"/dev/sda": "1 TB HDD · Proxmox system + guests", "/dev/sdb": "1 TB HDD · /slave/tools",
              "/dev/sdc": "500 GB SSD · old Ubuntu, unused", "/dev/sdd": "USB stick"},
}

board_targets = [
    target(f"node_ipmi_temperature_celsius{{{N}}}", "t:{{sensor}}", True),
    target(f'node_ipmi_percent{{{N},sensor=~"Fan [0-9]+"}}', "fan:{{sensor}}", True),
    target(f"node_ipmi_status{{{N}}}", "st:{{sensor}}", True),
    target(f"smartmon_temperature_celsius_raw_value{{{N}}}", "disk:{{disk}}", True),
    target(f'rate(node_hwx_rapl_joules_total{{{N},domain="package"}}[1m])', "w:{{socket}}", True),
    target(f'rate(node_hwx_rapl_joules_total{{{N},domain="dram"}}[1m])', "wd:{{socket}}", True),
    target(f'label_replace(max by (chip) (node_hwmon_temp_celsius{{{N},chip=~"platform_coretemp_.*"}}), '
           f'"s", "$1", "chip", "platform_coretemp_(.*)")', "core:{{s}}", True),
    target(f'max(node_hwmon_temp_celsius{{{N},chip=~".*_0000:02:00_[0-9]"}})', "nic", True),
    target(f"node_hwx_dimm_size_gigabytes{{{N}}}", "dimm:{{locator}}", True),
    target(f"node_hwx_pcie_slot_used{{{N}}}", "pcie:{{slot}}", True),
    target(f"node_hwx_cpu_info{{{N}}}", "cpu:{{socket}}", True),
]

# ============================================================ ECharts snippets (Business Charts panel)
LAST_JS = """const last = (name) => {
  for (const s of context.panel.data.series) {
    const f = s.fields.find((x) => x.type === 'number'); if (!f) continue;
    if ((f.config.displayNameFromDS || s.name) === name) { const v = f.values; return v.get ? v.get(v.length - 1) : v[v.length - 1]; }
  }
  return null;
};
const dark = context.grafana.theme.isDark, muted = dark ? '#8a9ab3' : '#52627a', ink = dark ? '#e2e8f0' : '#0f172a';
"""
GAUGES_JS = LAST_JS + """const items = [['CPU 1', last('1'), 105], ['CPU 2', last('2'), 105], ['RAM (both)', (last('d1') || 0) + (last('d2') || 0), 40]];
return {
  series: items.map(([name, v, max], i) => ({
    type: 'gauge', center: [(17 + i * 33) + '%', '52%'], radius: Math.min(context.panel.chart.getWidth() / 7.5, context.panel.chart.getHeight() / 2.6),
    startAngle: 215, endAngle: -35, min: 0, max,
    progress: { show: true, width: 14, roundCap: true,
      itemStyle: { color: (v || 0) / max < 0.6 ? '#22c55e' : (v || 0) / max < 0.85 ? '#eab308' : '#ef4444',
                   shadowBlur: 10, shadowColor: 'rgba(34,197,94,0.35)' } },
    axisLine: { roundCap: true, lineStyle: { width: 14, color: [[1, dark ? '#1e293b' : '#e2e8f0']] } },
    axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false }, pointer: { show: false }, anchor: { show: false },
    title: { offsetCenter: [0, '78%'], color: muted, fontSize: 13 },
    detail: { valueAnimation: true, offsetCenter: [0, '8%'], fontSize: 26, fontWeight: 700, color: ink,
              formatter: (x) => Math.round(x) + ' W' },
    data: [{ value: v == null ? 0 : +v.toFixed(1), name }],
  })),
};"""
CORES_JS = """const dark = context.grafana.theme.isDark, muted = dark ? '#8a9ab3' : '#52627a';
const rows = [[], []];
for (const s of context.panel.data.series) {
  const f = s.fields.find((x) => x.type === 'number'); if (!f) continue;
  const [chip, sensor] = (f.config.displayNameFromDS || s.name || '').split('|');
  const v = f.values, val = v.get ? v.get(v.length - 1) : v[v.length - 1];
  rows[chip.endsWith('_0') ? 0 : 1].push([parseInt(sensor.replace('temp', ''), 10), val]);
}
const cells = [];
rows.forEach((r, y) => r.sort((a, b) => a[0] - b[0]).forEach(([, val], x) => cells.push([x, y, Math.round(val)])));
const width = Math.max(1, ...rows.map((r) => r.length));
return {
  tooltip: { formatter: (p) => 'CPU ' + (p.value[1] + 1) + ', core ' + p.value[0] + ': ' + p.value[2] + ' °C' },
  grid: { left: 56, right: 16, top: 8, bottom: 52 },
  xAxis: { type: 'category', data: [...Array(width).keys()].map((i) => 'core ' + i), axisLabel: { color: muted },
           axisLine: { show: false }, axisTick: { show: false } },
  yAxis: { type: 'category', inverse: true, data: ['CPU 1', 'CPU 2'], axisLabel: { color: muted, fontWeight: 600 },
           axisLine: { show: false }, axisTick: { show: false } },
  visualMap: { min: 25, max: 90, orient: 'horizontal', left: 'center', bottom: 0, itemHeight: 220, itemWidth: 10,
               text: ['90 °C', '25 °C'], textStyle: { color: muted },
               inRange: { color: ['#0ea5e9', '#22c55e', '#eab308', '#f97316', '#ef4444'] } },
  series: [{ type: 'heatmap', data: cells, label: { show: true, formatter: (p) => p.value[2] + '°', color: '#0b1220', fontWeight: 700 },
             itemStyle: { borderRadius: 8, borderColor: 'rgba(0,0,0,0)', borderWidth: 4 } }],
};"""


def echarts(title, targets, code, desc=""):
    return {"type": "volkovlabs-echarts-panel", "title": title, "description": desc, "targets": targets,
            "options": {"renderer": "svg", "map": "none", "editorMode": "code", "getOption": code,
                        "editor": {"format": "auto"}, "themeEditor": {"name": "default", "config": "{}"}}}


# ============================================================ dashboard
row("Live sensors · HPE ProLiant ML150 Gen9")
add({"type": "grafana-clock-panel", "title": "", "transparent": True,
     "options": {"mode": "time", "clockType": "24 hour", "timezone": "Asia/Jakarta", "fontMono": False,
                 "timeSettings": {"fontSize": "38px", "fontWeight": "bold"},
                 "dateSettings": {"showDate": True, "dateFormat": "dddd, D MMM YYYY", "fontSize": "15px", "fontWeight": "normal"},
                 "timezoneSettings": {"showTimezone": True, "zoneFormat": "name", "fontSize": "11px", "fontWeight": "normal"}}},
    0, 4, 4)
add(stat("Inlet air", [target(f'node_ipmi_temperature_celsius{{{N},sensor=~".*Inlet Ambient"}}')], "celsius", INLET_TH,
         desc="Air entering the front. Keep it under 27 °C (ASHRAE recommended range)."), 4, 4, 4)
add(stat("CPU + RAM power", [target(f"sum(rate(node_hwx_rapl_joules_total{{{N}}}[1m]))")], "watt",
         steps((None, "#8b5cf6")), desc="Both CPU packages plus RAM, measured by the CPUs (Intel RAPL). "
                                        "The rest of the server (disks, fans, board, PSU losses) is not included."), 8, 4, 4)
add(stat("Hottest board sensor", [target(f"max(node_ipmi_temperature_celsius{{{N}}})")], "celsius", TEMP_TH), 12, 4, 4)
add(stat("Fans running", [target(f'count(node_ipmi_percent{{{N},sensor=~"Fan [0-9]+"}} > 0)')], "none",
         steps((None, "#ef4444"), (2, "#eab308"), (3, "#22c55e")), graph="none",
         desc="3 fan bays. Fan 2 is not fitted, so 2 of 3 is the normal reading on this server for now."), 16, 4, 4)
add(stat("RAM fitted", [target(f"sum(node_hwx_dimm_size_gigabytes{{{N}}})")], "decgbytes", graph="none",
         desc="From the DIMM inventory (hwx-collector, refreshed every 10 minutes)."), 20, 4, 4)
_y[0] += 4

add({"type": "gapit-htmlgraphics-panel", "title": "Server layout (live)",
     "description": "Side view as in HPE's ML150 Gen9 chassis drawing: rear I/O left, drive cage (front) right, "
                    "air flows right to left. Colours follow temperature: green, yellow, orange, red (red parts "
                    "pulse). Fans spin at their real duty cycle. Hover a DIMM for its details. Assumed, not "
                    "confirmed by HPE documentation: DIMM numbering direction and the position of fan 3. "
                    "Edit the drawing in monitoring/dashboards/build_sensors.py.",
     "targets": board_targets,
     "options": {"add100Percentage": True, "centerAlignContent": True, "overflow": "hidden",
                 "useGrafanaScrollbar": True, "SVGBaseFix": True, "rootCSS": "", "css": BOARD_CSS,
                 "html": BOARD_SVG, "renderOnMount": True, "panelupdateOnMount": True, "onRender": BOARD_JS,
                 "onInit": "", "dynamicData": False, "dynamicHtmlGraphics": False,
                 "dynamicFieldDisplayValues": False, "dynamicProps": False, "calcsMutation": "standard",
                 "reduceOptions": {"calcs": ["lastNotNull"]}, "codeData": json.dumps(BOARD_PROPS, indent=2)}},
    0, 16, 22)
add({"type": "grafana-polystat-panel", "title": "Every temperature sensor",
     "description": "Board sensors (iLO) and disks. Green under 50 °C, orange from 50, red from 70.",
     "targets": [
         target(f'label_replace(node_ipmi_temperature_celsius{{{N}}}, "name", "$1", "sensor", "[0-9]+-(.*)")', "{{name}}"),
         target(f'label_replace(smartmon_temperature_celsius_raw_value{{{N}}}, "name", "disk $1", "disk", "/dev/(.*)")', "{{name}}")],
     "fieldConfig": {"defaults": {"unit": "celsius", "decimals": 0}, "overrides": []},
     "options": {"autoSizeColumns": True, "autoSizeRows": True, "autoSizePolygons": True, "globalAutoScaleFonts": True,
                 "globalShape": "hexagon_pointed_top", "globalDisplayMode": "all", "globalOperator": "last",
                 "globalUnitFormat": "celsius", "globalDecimals": 0, "globalGradientsEnabled": True,
                 "globalPolygonBorderSize": 2, "globalPolygonBorderColor": "transparent",
                 "globalTextFontFamily": "Inter", "tooltipFontFamily": "Inter",
                 "globalThresholdsConfig": [{"color": "#22c55e", "state": 0, "value": 0},
                                            {"color": "#f97316", "state": 1, "value": 50},
                                            {"color": "#ef4444", "state": 2, "value": 70}],
                 "sortByField": "name", "sortByDirection": 1, "ellipseEnabled": True, "ellipseCharacters": 14}},
    16, 8, 12)
_ysave = _y[0]
_y[0] += 12
add(echarts("CPU power vs TDP", [
    target(f'rate(node_hwx_rapl_joules_total{{{N},domain="package"}}[1m])', "{{socket}}", True),
    target(f'rate(node_hwx_rapl_joules_total{{{N},domain="dram"}}[1m])', "d{{socket}}", True)], GAUGES_JS,
    desc="Package power per CPU against its 105 W TDP (E5-2660 v3), and RAM power for both sockets."), 16, 8, 10)
_y[0] = _ysave + 22

row("Detail")
add(echarts("CPU core temperatures", [
    target(f'node_hwmon_temp_celsius{{{N},chip=~"platform_coretemp_.*",sensor!="temp1"}}', "{{chip}}|{{sensor}}", True)],
    CORES_JS, desc="Each physical core, from the CPU's own sensors. Throttling starts around 90 °C."), 0, 12, 8)
add(series("Power (CPU packages + RAM)", [
    target(f"rate(node_hwx_rapl_joules_total{{{N}}}[$__rate_interval])", "CPU {{socket}} {{domain}}")],
    "watt", stack=True, fill=35, minv=0), 12, 12, 8)
_y[0] += 8
add(series("Board temperatures", [target(f"node_ipmi_temperature_celsius{{{N}}}", "{{sensor}}")], "celsius",
           fill=0, legend_right=True), 0, 14, 9)
add(series("Fans", [target(f'node_ipmi_percent{{{N},sensor=~"Fan [0-9]+"}}', "{{sensor}}")], "percent",
           fill=20, minv=0, maxv=100, desc="Duty cycle set by iLO. Fan 2 is not fitted."), 14, 10, 9)

dash = {"uid": "home-sensors", "title": "Server sensors & layout", "tags": ["homelab", "proxmox", "hardware"],
        "timezone": "browser", "editable": True, "graphTooltip": 1, "schemaVersion": 39, "version": 1,
        "refresh": "10s", "time": {"from": "now-3h", "to": "now"},
        "timepicker": {"refresh_intervals": ["5s", "10s", "30s", "1m", "5m"]},
        "panels": panels, "templating": {"list": []}, "annotations": {"list": []},
        "links": [{"title": "Home server overview", "type": "link", "url": "/d/home-overview", "icon": "dashboard"}]}
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sensors.json")
with open(out, "w", encoding="utf-8", newline="\n") as f:
    json.dump(dash, f, indent=1)
print("wrote", out, len(panels), "panels")
