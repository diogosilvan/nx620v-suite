"""Gera testdata/golden.json.gz: respostas simuladas do roteador e a saida do backend Python.

O teste em Go repete as mesmas respostas e exige o mesmo resultado.
Uso, na raiz do repositorio:  python nx-router/tools/gen_golden.py
Todos os valores sao inventados.
"""
import gzip
import json
import random
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from web.backend import modem_service as ms  # noqa: E402
from web.backend import rf_calc as rf  # noqa: E402
from web.backend.db import AppDatabase  # noqa: E402
from web.backend.fan_service import FanService  # noqa: E402
from web.backend.ssh_session import PersistentSSHBridge  # noqa: E402

R = random.Random(620)
SENT = [255, 32767, -32768, 65535, 0, -1, ""]


def pick(*a):
    return R.choice(a)


def noisy(v, p=0.12):
    return pick(*SENT) if R.random() < p else v


def lte_ch():
    b = R.choice(rf.LTE_BANDS)
    return R.randint(b.dl_earfcn_low, b.dl_earfcn_high)


def nr_ch():
    return pick(R.randint(620000, 653333), R.randint(151600, 160600), R.randint(361000, 376000), R.randint(2054166, 2104165))


def ecell_row(rat, ch, pci, first):
    cid = f'"{R.randint(1, 0xFFFFFFF):07X}"' if first or R.random() < 0.4 else pick('"FFFFFFF"', '"00FFFFFFF"', '"0"', '""')
    tac = f'"{R.randint(1, 65534):04X}"' if first or R.random() < 0.5 else pick('"FFFF"', '"0"')
    mcc, mnc = pick(("724", "11"), ("724", "05"), ("724", "32"), ("310", "410"), ("724", "6"), ("", ""), ("FFF", "FF"))
    if rat in (7, 9, 14, 13):
        m = [R.randint(0, 97), R.randint(0, 34), R.randint(-520, -240), R.randint(-80, -10), 0, R.randint(-20, 40), 0, 0]
        if R.random() < 0.1:
            m[2] = m[3] = m[5] = 0
    elif rat >= 8:
        m = [R.randint(0, 127), R.randint(0, 127), 0, 0, 0, R.randint(0, 127), 0, 0]
    else:
        m = [R.randint(0, 91), R.randint(0, 49), R.randint(-480, -200), R.randint(-90, 5), 0, 0, 0, 0]
    m = [noisy(x) for x in m]
    return [rat, cid, tac, mcc, mnc, noisy(pci, 0.05), *m, noisy(ch, 0.05)]


def scenario():
    kind = pick("lte", "lte", "ltca", "sa", "sa", "nsa", "3g", "2g", "none")
    cells, ca, meas = [], [], []
    rat = {"lte": 7, "ltca": pick(7, 14), "sa": pick(8, 11, 12), "nsa": pick(13, 7), "3g": pick(2, 4, 5, 6), "2g": pick(0, 1, 3), "none": 255}[kind]
    L, N, lp, np = lte_ch(), nr_ch(), R.randint(0, 503), R.randint(0, 1007)
    lb = rf.earfcn_to_info(L)[0].band
    lte_pcc = [lb, lp, L, noisy(R.randint(0, 5)), noisy(R.randint(0, 5)), *[noisy(R.randint(0, 5)) for _ in range(pick(0, 8, 16))]]
    nr_pcc = [pick(78, 77, 3, 28, 258), np, N, noisy(R.randint(0, 14)), noisy(R.randint(0, 14)), *[noisy(R.randint(0, 5)) for _ in range(5)],
              noisy(R.randint(2, 4)), R.randint(0, 33), R.randint(0, 33), noisy(R.randint(-55, 40)), 0, 0, noisy(R.randint(0, 17)), 0,
              noisy(R.randint(0, 600)), 0, 0, noisy(pick(0, 1, 2, 3, 4, 15, 30, 60, 120))]
    if kind in ("lte", "ltca", "nsa"):
        cells.append(ecell_row(pick(7, 13) if kind == "nsa" else 7, L, lp, True))
        ca.append(("LTE PCC", lte_pcc))
        meas.append(("LTE PCC", [1, 2, noisy(R.randint(0, 125)), noisy(R.randint(-1, 42)), noisy(R.randint(0, 127)), noisy(R.randint(-145, -40))]))
    if kind == "ltca" or (kind == "nsa" and R.random() < 0.4):
        for i in range(1, R.randint(2, 4)):
            c = lte_ch()
            ca.append((f"LTE SCC{pick('', ' ')}{i}", [pick(0, 1, 2), pick(0, 2), rf.earfcn_to_info(c)[0].band, R.randint(0, 520), c, R.randint(0, 6), R.randint(0, 6)]))
            meas.append((ca[-1][0], pick([1, 4, 1, -1, 7, -140], [1, 2, R.randint(1, 97), R.randint(0, 34), R.randint(0, 90), R.randint(-120, -50)])))
    if kind in ("sa", "nsa"):
        if kind == "sa" or R.random() < 0.6:
            cells.append(ecell_row(rat if kind == "sa" else pick(11, 13), N, np, kind == "sa"))
        ca.append(("NR PCC", nr_pcc))
        meas.append(("NR PCC", [1, 1, 3, *[noisy(R.randint(0, 128)) for _ in range(9)]]))
    if kind == "sa" and R.random() < 0.3:
        ca.append(("NR SCC 1", [2, 2, 78, 11, nr_ch(), 11, 11]))
    if kind == "3g":
        u = pick(R.randint(10562, 10838), R.randint(2937, 3088), R.randint(4357, 4458), 1040, 500)
        cells.append(ecell_row(rat, u, R.randint(0, 511), True))
    if kind == "2g":
        cells.append(ecell_row(rat, 62, 20, True))
    for _ in range(R.randint(0, 4)):
        cells.append(ecell_row(rat if rat != 255 else 7, L if R.random() < 0.4 else nr_ch(), R.randint(0, 1007), False))
    R.random() < 0.1 and cells and cells[0].pop()
    ecell = "+ECELL: " + ",".join(map(str, [len(cells), *[x for c in cells for x in c]]))
    cal = [f'+EDMFAPP: 6,4,"{l}",' + ",".join(map(str, v)) for l, v in ca]
    if kind == "3g":
        cal = ["+EDMFAPP: 6,4,2,0,0", f"+EDMFAPP: 6,4,{pick(1, 8, 40)},{R.randint(0, 520)},{pick(10650, 3000, 300)},0,0"]
    mel = [f'+EDMFAPP: 6,10,"{l}",' + ",".join(map(str, v)) for l, v in meas]
    return rat, ecell, cal, mel


def at(*body):
    if R.random() < 0.05:
        return pick("", "ERROR", "+CME ERROR: 100", "OK")
    return "AT response:\r\n" + "".join(b + "\r\n" for b in body) + "\r\nOK\r\nstop log print.\n"


STATE = {"up": 5000.0, "cpu": [1000, 0, 500, 9000, 10, 0, 5, 0, 7, 0], "rx": 10**6, "tx": 10**5}


def sections():
    rat, ecell, cal, mel = scenario()
    STATE["up"] = 30.5 if R.random() < 0.04 else STATE["up"] + R.uniform(1, 30)
    STATE["cpu"] = [c + R.randint(0, 400) for c in STATE["cpu"]]
    if R.random() < 0.06:
        STATE["rx"], STATE["tx"] = R.randint(0, 1) * 500, 0
    STATE["rx"] += R.randint(0, 9 * 10**7)
    STATE["tx"] += R.randint(0, 10**7)
    dev = "    ".join(["ccmni2:" + str(STATE["rx"]), "9 0 0 0 0 0 0", str(STATE["tx"]), "8 0 0 0 0 0 0"])
    if STATE["rx"] == 0:
        dev = ""
    fl = lambda: pick("0x1003", "0x1002", "0x1", "", "zz")
    port = lambda n: f"{n}:{pick('up', 'down', 'unknown', '')}:{pick('1', '0', '')}:{fl()}"
    zones = ["soc_max", "nrpa_ntc", "ltepa_ntc", "md_5g", "md_4g", "md_rf", "rf_ntc", "soc_dram_ntc", "pmic", "dup", "dup", ""]
    utp = lambda f: " ".join(f() for _ in range(6))
    stat = lambda: "\n".join([
        f"CurrentTemperature              = {R.randint(-5, 90)}", f"Channel Utilization = {R.randint(0, 270)}",
        f"Tx fail to Rcv ACK after retry  = 25, PER={R.uniform(0, 30):.1f}%", f"Rx with CRC = 91, PER={R.uniform(0, 30):.1f}%"]) if R.random() < 0.85 else ""
    dat = lambda: "\n".join([f"Channel={pick(0, 1, 6, 36, 149)}", f"HT_BW={pick('0', '1', '1;1')}", f"VHT_BW={pick('0', '1', '2', '1;0')}",
                             f"TxPower={R.randint(1, 100)}", "SSID1=Rede = Teste"]) if R.random() < 0.9 else ""
    iw = lambda: pick("", f'ra0  ESSID:"Rede"  Channel={pick(0, 6, 44)}')
    cds = ["thermal-cpufreq-0", "thermal-devfreq-0", "tx-pwr-pa1", "tx-pwr-pa2", "mutt-pa1", "outro"]
    return {
        "UP": pick(f"{STATE['up']:.2f}", f"{STATE['up']:.2f}", f"{STATE['up']:.2f}", ""),
        "FAN": pick("", "\n".join(f"FAN{i} 1 2 3 4 {R.randint(0, 1)} 9" for i in range(3))),
        "FANRPM": pick("", str(R.randint(0, 30000)), "speed 4100 rpm"),
        "WANIF": pick("ccmni2", "ccmni2", "", "br0"),
        "IP": pick("", "IF=ccmni2\n  inet addr:10.1.2.3  Mask:255.0.0.0\n  inet6 addr: fe80::1/64 Scope:Link\n  inet6 addr: 2001:db8::5/64 Scope:Global",
                   "IF=ccmni1\n  inet6 addr: 2001:db8::9/64\nIF=ccmni3\n  inet addr:10.9.9.9  Mask:255.0.0.0"),
        "MDOG": pick("", "1234:S", "1234:T", "x:S"),
        "SYS": "\n".join(["cpu  " + " ".join(map(str, STATE["cpu"])), f"MemTotal: {R.randint(700000, 900000)} kB", "MemFree: 90000 kB",
                          pick(f"MemAvailable: {R.randint(100000, 400000)} kB", ""), "Buffers: 1000 kB", "Cached: 80000 kB", dev,
                          f"CPU_KHZ:{pick('', R.randint(500000, 2000000))}", f"CPU_GOV:{pick('schedutil', '')}",
                          f"CT_CNT:{pick('', R.randint(1, 900))}", "CT_MAX:65536"]),
        "PORTS": "\n".join(port(p) for p in pick(["eth0", "eth1", "ra0", "rai0", "ccmni2", "ccmni3"], ["ra0"])),
        "ETHPHY": pick("", "\n".join([utp(lambda: pick("0", "1")), utp(lambda: pick("1000M", "100M", "10M", "2500M", "5M")), utp(lambda: pick("FD", "HD", "-"))])),
        "ETHBR": pick("", "port=2 dev=eth0.4 group=0\nport=1 dev=eth0.3 group=0\nport=3 dev=eth0.5 group=-1"),
        "ETH1": pick("", "link: 0", f"link: 1\nspeed: {pick(2500, 1000, 100, 0)}\nduplex: {pick(0, 1, 2)}"),
        "THERM": "\n".join(f"thermal_zone{i}:{z}:{pick(R.randint(30000, 99999), R.randint(30000, 99999), R.randint(60000, 80000), -127000, '')}" for i, z in enumerate(zones)),
        "THROT": pick("", "\n".join([*[f"cooling_device{i}:{c}:{pick(0, 0, 0, 0, 0, 2, '')}:{pick(5, 5, 3, 0, '')}" for i, c in enumerate(cds)],
                                     f"CPU_MAX_HW:{pick(2000000, '')}", f"CPU_MAX_CUR:{pick(2000000, 2000000, 1500000, '')}"])),
        "TRIPS": pick("", f"soc_max:passive:{pick(95000, 85000, 60000, 150000)}\nltepa_ntc:hot:80000\nnrpa_ntc:critical:70000"),
        "WPORTS": port("ra0") + "\n" + port("rai0"),
        "WSTAT0": stat(), "WSTAT1": stat(), "WDAT0": dat(), "WDAT1": dat(), "IWCFG0": iw(), "IWCFG1": iw(),
        "DEVINFO": pick("", "BBA Platform version: 3.0\n---\nProduct: NX620v\nFirmware: 1.3.0"),
        "ERAT": at(f"+ERAT: {rat}" + pick("", f",0,{pick(3, 15, 19, 21, 99)}")), "E5GOPT": at(f"+E5GOPT: {pick(1, 3, 5, 7, 9)}"),
        "LCK": at(pick("+EMMCHLCK: 0", "+EMMCHLCK: 1,7,0,3425,", "+EMMCHLCK: 1,7,0,3425,11,3", "+EMMCHLCK: 1,11,0,640000,5")),
        "CEREG": at(f"+CEREG: {pick('2,', '')}{pick(0, 1, 5)}"), "C5G": at(f"+C5GREG: {pick('2,', '')}{pick(0, 1, 5)}"),
        "ECELL": at(ecell), "EDMFCA": at(*cal), "EDMFMEAS": at(*mel),
        "EPBSEH": at(pick('+EPBSEH: "0000009a","00000091","880800D5000007A0","080800D5000001A000003000"', '+EPBSEH: "1","2"', '+EPBSEH: "0","ZZ","12","00000001"')),
        **{n: at(f'+QNWCFG: "{n.lower()}",{R.randint(0, 999)}') for n in ("LAMBR", "NAMBR", "LTPUT", "NTPUT", "LRSRP", "NRSRP", "ERRC", "MIMO4", "MIMO5", "EFD")},
    }


class FakeSSH:
    connected = True
    clean_at = staticmethod(PersistentSSHBridge.clean_at)

    def run_shell(self, script, timeout=0, retry=False):
        s = sections()
        self.script = script
        self.raw = "".join(f"__B_{n}__\n{s.get(n, '')}\n" for n in re.findall(r'echo "__B_([A-Z0-9]+)__"', script))
        return self.raw


KEYS = ("at", "ca", "bands", "overview", "mimo", "wifi", "thermals", "throttling", "sysnet")
out = []
clock = [1_700_000_000.0]
ms.time = type("T", (), {"time": staticmethod(lambda: clock[0])})
for run in range(20):
    ssh = FakeSSH()
    modem = ms.ModemService(ssh, None)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        fan = FanService(ssh, AppDatabase(Path(td) / "t.db"))
        steps = []
        for step in range(30):
            clock[0] += pick(0.125, 2.0, 5.0, 60.0)
            f = {k: step == 0 or R.random() < 0.75 for k in KEYS}
            scope = {(0, 0): "none", (1, 0): "overview", (0, 1): "mimo", (1, 1): "all"}[(f["overview"], f["mimo"])]
            tel = modem.collect_telemetry(False, False, f["at"], f["ca"], include_bands=f["bands"], extra_scope=scope, include_wifi=f["wifi"],
                                          include_thermals=f["thermals"], include_throttling=f["throttling"], include_sys_net=f["sysnet"])
            tel["fan"] = fan.evaluate_telemetry(tel["thermals"], tel.pop("_fan_tpled_raw"), tel.pop("_fan_rpm_raw"), None)
            steps.append({"ts": clock[0], "flags": f, "script": ssh.script, "raw": ssh.raw, "want": json.loads(json.dumps(tel))})
        out.append(steps)
dst = ROOT / "nx-router/testdata/golden.json.gz"
dst.parent.mkdir(exist_ok=True)
dst.write_bytes(gzip.compress(json.dumps(out).encode(), mtime=0))
print("casos:", sum(map(len, out)), "bytes:", dst.stat().st_size)
