#!/usr/bin/python3
"""Extra hardware metrics for the node exporter's textfile collector (runs as root on the host).

Every 10 s : CPU energy per socket from Intel RAPL (package + DRAM), as a joules counter.
             The kernel counter wraps at max_energy_range_uj (about 40 minutes at 100 W),
             so this keeps its own running total and adds each step with wrap correction.
Every 10 min: what is fitted where and what it is: system/firmware, CPUs, DIMMs, PCIe slots, disks, network
             adapters (dmidecode, lspci, smartctl, sysfs). Feeds the "Server specification" dashboard row.

Only root can read RAPL since Linux 5.10, which is why this is a separate root service instead of
giving the network-facing node exporter permission to read every file on the host.
Output: /var/lib/prometheus/node-exporter/hwx_*.prom (metric names start with node_hwx_).
"""
import glob
import json
import os
import re
import subprocess
import time

OUT = "/var/lib/prometheus/node-exporter"
STEP, INVENTORY_EVERY = 10, 600


def write(name, lines):
    tmp = f"{OUT}/.{name}.tmp"
    with open(tmp, "w") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, f"{OUT}/{name}")


def esc(s):
    return s.strip().replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout


def short_vendor(v):
    """'Broadcom Inc. and subsidiaries' -> 'Broadcom', 'Advanced Micro Devices, Inc. [AMD/ATI]' -> 'Advanced Micro Devices'."""
    v = re.sub(r"\s*(\[[^\]]*\]|\(R\))", "", v)
    return re.sub(r",?\s+(Inc\.?|Corporation|Corp\.?|Ltd\.?|Co\.|and subsidiaries)\b.*$", "", v.strip())


def dmi_blocks(kind):
    for block in run("dmidecode", "-t", kind).split("\n\n"):
        fields = dict(re.findall(r"^\t([^:\n\t]+):[ \t]*(.*)$", block, re.M))
        if fields:
            yield fields


def short_device(addr):
    """Short label for what sits in a slot; looks through PCIe switches to the real devices."""
    root = f"/sys/bus/pci/devices/{addr}"
    if not os.path.isdir(root):
        return ""
    root = os.path.realpath(root)
    pci = re.compile(r"^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]$")
    paths = [root]
    for d, subdirs, _ in os.walk(root):                    # child devices are real dirs; links are not followed
        paths += [os.path.join(d, s) for s in subdirs if pci.match(s)]
    names = []
    for path in sorted(paths):
        if not os.path.exists(f"{path}/class"):
            continue
        cls = open(f"{path}/class").read().strip()
        if cls.startswith("0x0604"):            # PCIe bridge / switch: look behind it
            continue
        dev = os.path.basename(path)
        if cls.startswith("0x0403"):            # HDMI audio of a graphics card
            continue
        line = run("lspci", "-mm", "-s", dev)
        parts = re.findall(r'"([^"]*)"', line)
        name = parts[2] if len(parts) > 2 else dev
        m = re.search(r"\[([^\]]+)\]", name)
        if cls.startswith("0x03"):
            name = (m.group(1) if m else name).split(" / ")[0]
        elif cls.startswith("0x0c03"):
            name = "USB 3.0"
        elif cls[:6] in ("0x0106", "0x0101", "0x0107", "0x0104"):
            name = "SATA/SAS"
        elif cls.startswith("0x02"):
            name = "Network"
        if name not in names:
            names.append(name)
    return " + ".join(names)[:48]


def l3_cache(socket):
    """L3 size of one socket (1-based, like HPE) from sysfs, e.g. '25 MB'."""
    for cpu in sorted(glob.glob("/sys/devices/system/cpu/cpu[0-9]*")):
        try:
            if int(open(f"{cpu}/topology/physical_package_id").read()) + 1 == socket:
                kb = int(open(f"{cpu}/cache/index3/size").read().strip().rstrip("K"))
                return f"{kb // 1024} MB"
        except (OSError, ValueError):
            continue
    return ""


def system_info():
    """What node_dmi_info does not carry: serial number and iLO firmware (needs root)."""
    serial = next((f.get("Serial Number", "") for f in dmi_blocks("1")), "")
    ilo = next((f.get("Firmware Revision", "") for f in dmi_blocks("0")), "")
    return ["# HELP node_hwx_system_info Serial number and iLO firmware (the rest is node_dmi_info).",
            "# TYPE node_hwx_system_info gauge",
            'node_hwx_system_info{serial="%s",ilo_firmware="%s"} 1' % (esc(serial), esc(ilo))]


DISK_BRANDS = (("CT", "Crucial"), ("WDC", "Western Digital"), ("WD", "Western Digital"), ("ST", "Seagate"),
               ("SAMSUNG", "Samsung"), ("MZ", "Samsung"), ("KINGSTON", "Kingston"), ("TOSHIBA", "Toshiba"),
               ("HGST", "HGST"), ("INTEL", "Intel"))


def disk_brand(model, family):
    """smartctl's drive database knows most families ('Seagate Constellation ES ...'); else guess from the model prefix."""
    if family:
        return family.split()[0]
    return next((b for p, b in DISK_BRANDS if model.upper().startswith(p)), "")


def disk_info():
    """Every physical disk: model, brand family, type, interface, firmware, serial; value = size in bytes."""
    lines = ["# HELP node_hwx_disk_size_bytes Disk size; labels describe the drive.",
             "# TYPE node_hwx_disk_size_bytes gauge"]
    try:
        devs = json.loads(run("lsblk", "-J", "-b", "-d", "-o", "NAME,SIZE,ROTA,TRAN,MODEL,SERIAL,REV"))["blockdevices"]
    except (ValueError, KeyError):
        return lines
    for d in devs:
        if not re.match(r"^(sd[a-z]+|nvme\d+n\d+|vd[a-z]+)$", d["name"]):
            continue
        try:
            sm = json.loads(run("smartctl", "-i", "-j", f"/dev/{d['name']}"))
        except ValueError:
            sm = {}
        tran = (d.get("tran") or "").lower()
        rpm = sm.get("rotation_rate") or 0
        kind = "USB flash/drive" if tran == "usb" else ("HDD" if d.get("rota") else "SSD")
        iface = {"sata": "SATA", "sas": "SAS", "nvme": "NVMe", "usb": "USB"}.get(tran, tran.upper())
        speed = sm.get("interface_speed", {}).get("current", {}).get("string", "")
        model = sm.get("model_name") or d.get("model") or ""
        family = sm.get("model_family") or ""
        lines.append('node_hwx_disk_size_bytes{device="%s",brand="%s",model="%s",family="%s",kind="%s",rpm="%s",'
                     'interface="%s",form="%s",firmware="%s",serial="%s"} %d' % (
            d["name"], esc(disk_brand(model, family)), esc(model), esc(family),
            kind, rpm if rpm > 1 else "", esc((iface + " " + speed).strip()),
            esc(sm.get("form_factor", {}).get("name", "")), esc(sm.get("firmware_version") or d.get("rev") or ""),
            esc(sm.get("serial_number") or d.get("serial") or ""), d.get("size") or 0))
    return lines


def nic_info():
    """Physical network adapters (PCI class 0x02); value = link speed in Mb/s, 0 = no link."""
    lines = ["# HELP node_hwx_nic_speed_megabits Link speed of each physical network port (0 = no link).",
             "# TYPE node_hwx_nic_speed_megabits gauge"]
    for dev in sorted(glob.glob("/sys/bus/pci/devices/*")):
        try:
            if not open(f"{dev}/class").read().startswith("0x02"):
                continue
        except OSError:
            continue
        addr = os.path.basename(dev)
        parts = re.findall(r'"([^"]*)"', run("lspci", "-mm", "-s", addr))
        driver = os.path.basename(os.path.realpath(f"{dev}/driver")) if os.path.exists(f"{dev}/driver") else ""
        for net in sorted(glob.glob(f"{dev}/net/*")):
            try:
                speed = int(open(f"{net}/speed").read())
            except (OSError, ValueError):
                speed = -1
            try:
                mac = open(f"{net}/address").read().strip()
            except OSError:
                mac = ""
            lines.append('node_hwx_nic_speed_megabits{interface="%s",vendor="%s",model="%s",driver="%s",mac="%s",bus="%s"} %d' % (
                os.path.basename(net), esc(short_vendor(parts[1]) if len(parts) > 1 else ""),
                esc(parts[2] if len(parts) > 2 else ""), esc(driver), esc(mac), addr, max(speed, 0)))
    return lines


def inventory():
    lines = ["# HELP node_hwx_dimm_size_gigabytes Size of the module in each DIMM slot (0 = empty).",
             "# TYPE node_hwx_dimm_size_gigabytes gauge"]
    for f in dmi_blocks("17"):
        if "Locator" not in f:
            continue
        m = re.match(r"(\d+)\s*(GB|MB|TB)", f.get("Size", ""))
        gb = 0 if not m else int(m.group(1)) * {"MB": 1 / 1024, "GB": 1, "TB": 1024}[m.group(2)]
        total, data = (re.match(r"(\d+)", f.get(k, "")) for k in ("Total Width", "Data Width"))
        ecc = "ECC" if gb and total and data and int(total.group(1)) > int(data.group(1)) else ""
        lines.append('node_hwx_dimm_size_gigabytes{locator="%s",speed="%s",configured="%s",part="%s",'
                     'manufacturer="%s",type="%s",rank="%s",voltage="%s",ecc="%s"} %g' % (
            esc(f["Locator"]), esc(f.get("Speed", "")), esc(f.get("Configured Memory Speed", "")),
            esc(f.get("Part Number", "")), esc(f.get("Manufacturer", "")), esc(f.get("Type", "")),
            esc(f.get("Rank", "")), esc(f.get("Configured Voltage", "")), ecc, gb))
    lines += ["# HELP node_hwx_pcie_slot_used 1 when a card is fitted in the slot.",
              "# TYPE node_hwx_pcie_slot_used gauge"]
    for f in dmi_blocks("9"):
        m = re.search(r"Slot\s*(\d+)", f.get("Designation", ""))
        if not m:
            continue
        width = re.search(r"x(\d+)", f.get("Data Bus Width", ""))
        addr = f.get("Bus Address", "")
        used = f.get("Current Usage", "") == "In Use"
        lines.append('node_hwx_pcie_slot_used{slot="%s",width="x%s",device="%s",bus="%s"} %d' % (
            m.group(1), width.group(1) if width else "?", esc(short_device(addr) if used else ""), esc(addr), used))
    lines += ["# HELP node_hwx_cpu_info CPU model per socket.", "# TYPE node_hwx_cpu_info gauge"]
    for f in dmi_blocks("4"):
        m = re.search(r"(\d+)", f.get("Socket Designation", ""))
        if m and f.get("Version"):
            model = re.sub(r"Intel\(R\) Xeon\(R\) CPU\s*|\s*@.*", "", f["Version"])
            lines.append('node_hwx_cpu_info{socket="%s",model="%s",max_mhz="%s",vendor="%s",cores="%s",threads="%s",'
                         'base_mhz="%s",socket_type="%s",l3_cache="%s"} 1' % (
                m.group(1), esc(model), esc(f.get("Max Speed", "").replace(" MHz", "")),
                esc(short_vendor(f.get("Manufacturer", ""))), esc(f.get("Core Count", "")),
                esc(f.get("Thread Count", "")), esc(f.get("Current Speed", "").replace(" MHz", "")),
                esc(f.get("Upgrade", "").replace("Socket ", "")), esc(l3_cache(int(m.group(1))))))
    lines += system_info() + disk_info() + nic_info()
    write("hwx_inventory.prom", lines)


def rapl_domains():
    for d in sorted(glob.glob("/sys/class/powercap/intel-rapl:*")):
        name = open(f"{d}/name").read().strip()
        socket = int(d.split("intel-rapl:")[1].split(":")[0]) + 1          # 1-based like HPE
        domain = "package" if name.startswith("package") else name
        yield d, socket, domain, int(open(f"{d}/max_energy_range_uj").read())


def main():
    domains = list(rapl_domains())
    last = {d: int(open(f"{d}/energy_uj").read()) for d, *_ in domains}
    total = {d: 0.0 for d, *_ in domains}
    next_inventory = 0.0
    while True:
        now = time.monotonic()
        if now >= next_inventory:
            try:
                inventory()
            except Exception as e:                                     # keep the power counters going
                print("inventory failed:", e, flush=True)
            next_inventory = now + INVENTORY_EVERY
        lines = ["# HELP node_hwx_rapl_joules_total CPU energy used per socket (Intel RAPL).",
                 "# TYPE node_hwx_rapl_joules_total counter"]
        for d, socket, domain, maxr in domains:
            cur = int(open(f"{d}/energy_uj").read())
            total[d] += ((cur - last[d]) % (maxr + 1)) / 1e6
            last[d] = cur
            lines.append('node_hwx_rapl_joules_total{socket="%d",domain="%s"} %.3f' % (socket, domain, total[d]))
        write("hwx_rapl.prom", lines)
        time.sleep(STEP)


if __name__ == "__main__":
    main()
