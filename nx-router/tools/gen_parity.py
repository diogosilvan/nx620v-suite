"""Grava o que o backend Python original manda ao roteador, para o Go repetir igual.

Cada caso chama um servico com um roteador falso e registra, em ordem, scripts de shell (com tempo limite),
chamadas TR-181, respostas, resultado e ajustes salvos. Uso: python nx-router/tools/gen_parity.py
"""
import gzip, hashlib, json, re, sys, tempfile, time, types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from web.backend import esim_service, fan_service, modem_service, starlink_service, system_suites, tplink_api, wifi_service  # noqa: E402
from web.backend.db import AppDatabase  # noqa: E402
from web.backend.ssh_session import PersistentSSHBridge  # noqa: E402

NOW = 1_800_000_000.0
clock = [NOW]
time.sleep = lambda s: clock.__setitem__(0, clock[0] + s)
time.time = lambda: clock[0]
time.perf_counter = lambda: clock[0]


class Hex(str):
    pass


wifi_service.uuid = types.SimpleNamespace(uuid4=lambda: types.SimpleNamespace(hex="abcdef0123456789"))
wifi_service.WifiEngineeringService._prepare_e0_artifacts = lambda self: ""

AT = {
    "AT+EPBSEH?": '+EPBSEH: "0000009a","00000091","880800D5000007A0","080800D5000001A000003000"\nOK',
    "AT+EMMCHLCK?": "+EMMCHLCK: 1,7,0,3425,,3\nOK",
    "AT+ERAT?": "+ERAT: 11,0,15\nOK",
    "AT+E5GOPT?": "+E5GOPT: 5\nOK",
    "AT+CEMODE?": "+CEMODE: 1\nOK",
    "AT+ECELL": "+ECELL: 1,7,1,\"72435\",3425,100,-90,-10,5\nOK",
    "AT+ICCID": "+ICCID: 89550000000000000012\nOK",
}

SHELL = [
    (r"NX160_EOF", "DISPATCH_160_OK\n"),
    (r"NXREV_EOF", "DISPATCH_REVERT_OK\n"),
    (r"__S_CPU__", """__S_CPU__
CUR=1300000
GOV=schedutil
AFREQ=500000 1300000 2000000
AGOV=conservative ondemand schedutil performance
__S_CONN__
COUNT=123
MAX=16384
__S_ANT__
MAIN ANT GPIO(1)=1
DIV ANT GPIO(2)=0
led_switch=1
__S_ETHPHY__
0 1 0 0 0
0 1000M 0 0 0
0 FD 0 0 0
__S_ETHBR__
port=1 dev=eth0.3 group=0
port=2 dev=eth0.4 group=0
__S_ETH1__
link: 1
speed: 2500
duplex: 1
__S_ETH__
Speed: 1000Mb/s
Duplex: Full
Link detected: yes
__S_SW__
hw_led=1
port_mirror = 0
__S_HNAT__
disabling_hwnat=0
__S_DF__
Filesystem 1K-blocks Used Available Use% Mounted on
/dev/ubi0 300000 60000 240000 20% /data
tmpfs 200000 100 199900 0% /tmp
__S_MTD__
mtd0: 00100000 "bl"
__S_ARP__
IP address HW type Flags HW address Mask Device
192.0.2.5 0x1 0x2 aa:bb:cc:dd:ee:01 * br0
__S_ROUTE__
default via x
__S_PS__
  101 root 1000 S /usr/sbin/mobiledog
  102 root 1000 T cwmp
  103 root 1000 S dnsmasq
__S_END__
"""),
    (r"__P_CSCON__", "__P_CSCON__\n+CSCON: 0,1\nOK\n__P_CEMODE__\n+CEMODE: 2\nOK\n__P_CGDCONT__\n+CGDCONT: 1\nOK\n__P_CGACT__\nOK\n__P_CGPADDR__\nOK\n__P_IMS__\nims off\n__P_DATA__\nx\n__P_UBUS__\n{}\n"),
    (r"__D_IP__.*__D_PS__", "__D_IP__\n192.0.2.1\n__D_PS__\n  555 root 1 S /usr/bin/emdlogger1\n  556 root 1 S log_controld\n__D_NET__\ntcp 0 0 0.0.0.0:10001 0.0.0.0:* LISTEN\n"),
    (r"^ifconfig br0", "192.0.2.1\n"),
    (r"__CFG_START__", "__CFG_START__\nconfig x\n\toption md_start '0'\n\toption md_log_ip '1.1.1.1'\n__CFG_END__\n"),
    (r"scaling_governor", "GOV=performance\nFREQ=2000000\n"),
    (r"disabling_hwnat", "disabling_hwnat=1\n"),
    (r"rtl8367s/hw_led", "hw_led=0\nport_mirror = 0\nled_switch=0\n"),
    (r"__D_VER__", None),
    (r"show devinfo", "x NXDEV_abcdef NXDIAG_abcdef\nwdev(0) 5GHz band\n channel: 36 cen_ch1 : 42\n vht_bw : (1)\n bw : 80\nwdev(1)\n bw : 20\n"),
    (r"__W_PORTS__", None),
    (r"TMPFS=1.*e2p 52", "TMPFS=0\nPRIMED=0\nPRIMED_50=0\nPRIMED_114=0\nE0_50=0\nE0_114=0\nLOCKED=0\nDCF=0\n[0x0052]:0x1b1b\n[0x0190]:0x0064\n[0x0197]:0x0d15\n"),
    (r"md5sum", "d41d8cd98f00b204e9800998ecf8427e\n"),
    (r"operstate /sys/class/net/", "up\n0x1003\n"),
    (r"PowerDropCtrl", "Power Drop: -3 [dBm]\nPercentage: Enable\n"),
    (r"get_site_survey", "No Ch SSID BSSID Security Signal(%) W-Mode ExtCH\n0   36  Rede A       aa:bb:cc:dd:ee:01   WPA2PSK/AES  70  11a/n/ac/ax  ABOVE\n1   36       aa:bb:cc:dd:ee:02   OPEN  20  11a  NONE\n"),
    (r"iwpriv rai0 stat", "CurrentTemperature = 60\nTx success = 1000\nTx fail count = 10, PER=1.0%\nRx success = 900\nRx with CRC = 5, PER=0.5%\nChannel Utilization = 128\nPhy_Reset_Cnt = 0\n"),
    (r"show stainfo", "NXDIAG_abcdef\naa:bb:cc:dd:ee:ff STA   1    1  0  0  1  3  -31/-45/-103/-99  HE_SU/HE_SU 80M/80M 2S-M9/1S-M8 0.8us/0.8us 0/0 480 960/864 0,0,0%\n"),
    (r"mibinfo", "NXDIAG_abcdef\nChannelIdleCnt = 0x10\nAMPDU Cnt = 0x4\nAMPDU MPDU Cnt = 0x32\nAMPDU MPDU PER = 2.5%\nBand 1 MIB Status\nChannelIdleCnt = 0x99\n"),
    (r"show wtbl", "NXDIAG_abcdef\nDIS_BA256:0 TBF:1\nBA_WIN_SIZE:6/6\nUSER_RSSI:-40\nRate1(x): HE 80M \n"),
    (r"amsduinfo", "NXDIAG_abcdef\nAMSDU pack count of 1 MSDU in TXD: 0x10 (25%)\n"),
    (r"bainfo", "NXDIAG_abcdef\nAid = 1\nfoo\nBAWinSize = 64\n"),
    (r"ShowDfsRDMode", "NXDIAG_abcdef\nRDMode[0]=0\n"),
    (r"mec_ctrl", "NXDIAG_abcdef\nMEC Ctrl = 1\nlixo\n"),
    (r"__P_STAT__", "__P_STAT__\ncpu 1 2 3 4\ncpu3 100 0 50 800 0 0 50 0\n__P_IRQ__\n10: 1 2 3 4 0000:01:00.0\n__P_DROP__\n5\n100\n"),
    (r"head -n 1 /proc/stat", "cpu 100 0 50 800 0 0 50\n"),
    (r"class/leds/\*", "led0\t10\t255\tnone [timer] x \nled1\t\t\t[none] \n"),
    (r"__LED_OK__", "__LED_OK__\n"),
    (r"__TACH_OK__", "__TACH_OK__\n"),
    (r"call log read", '{"log":[{"time":1,"priority":6,"msg":"abc wan"},{"time":2,"priority":6,"msg":"xyz"}]}'),
    (r"^ps ", "  102 root 1000 T cwmp\n  103 root 1 S obuspa\n"),
    (r"reboot", "REBOOT_SCHEDULED\n"),
    (r"pidof mobiledog", "321\n"),
]
WSTATE = """__W_PORTS__
ra0:up:1:0x1003
rai0:up:1:0x1003
__W_DAT0__
Channel=6
HT_BW=1
SSID1=Casa
AuthMode=WPA2PSK
EncrypType=AES
HAS_PSK1=1
__W_DAT1__
Channel=36
HT_BW=1
VHT_BW=1
SSID1=Casa5
HideSSID=1
AuthMode=WPA2PSKWPA3PSK
EncrypType=AES
HAS_PSK1=1
__W_IWCFG0__
ra0 ESSID:"Casa" Channel=11
__W_IWCFG1__
rai0 ESSID:"Casa5" Channel=0
__W_RA0__
CurrentTemperature = 55
Channel Utilization = 10
__W_RAI0__
Tx success = 5
__W_MAC0__
m0
__W_MAC1__
m1
__W_BASE2__
TMPFS=1
PRIMED=1
PRIMED_50=1
LOCKED=0
DCF=0
[0x0197]:0x0d00
__W_DEV5__
velho wdev(0) bw : 20
NXDEV_abcdef
wdev(0)
 channel: 36
 cen_ch: 50
 bw : 160
__W_END__
"""
DIAG = """__D_VER__
1.3.0
__D_VEND__
V
__D_UP__
1234.5 99
__D_CPU__
CUR=1300000
GOV=schedutil
__D_HNAT__
0
__D_MNT__
tmpfs on x
__D_MD5__
T4_PRIMED=1
T4_PRIMED_50=1
T4_PRIMED_114=0
E0_PRIMED_50=0
E0_PRIMED_114=0
__D_HWREGS__
mac:[0x2456ac]:00000001
IRQ10_AFF=8
QDISC=qdisc mq
__D_STAT160__
STATE=ACTIVE_160
__D_LOG160__
l1
l2
__D_E2P_KEY__
[0x0197]:0x0D15
__D_E2P_DELTA__
[0x02A0]:0x0001
__D_DAT__
# c
SSID1=Minha Rede
WPAPSK1=segredo123
RADIUS_Key=
TxBurst=1
DisableCalFree=1
__D_DMESG__
a
__D_DMESG_TAIL__
b
c
__D_END__
"""
SHELL = [(re.compile(p, re.S), {"__D_VER__": DIAG, "__W_PORTS__": WSTATE}.get(p, r)) for p, r in SHELL]

ADT = [
    {"stack": "1,0,0,0,0,0", "band": "2.4GHz", "primaryEnable": "1", "primarySSID": "Casa", "primaryPSK": "x", "channel": "6", "bandwidth": "Auto", "autoChannel": "1", "primarySSIDAdvertise": "1"},
    {"stack": "2,0,0,0,0,0", "band": "5GHz", "primaryEnable": "0", "primarySSID": "Casa5", "primaryPSK": "", "channel": "36", "bandwidth": "80MHz", "primaryIsolationEnable": "1"},
]
DM = {
    "DEV2_ADT_WIFI_COMMON": ADT,
    "DEV2_WIFI_RADIO": [{"stack": "1,0,0,0,0,0", "name": "ra0", "operatingFrequencyBand": "2.4GHz", "enable": "1"}, {"stack": "2,0,0,0,0,0", "name": "rai0", "operatingFrequencyBand": "5GHz", "enable": "1", "transmitPower": "100"}],
    "DEV2_WIFI_SSID": [{"name": "ra0", "enable": "1", "status": "Up", "SSID": "Casa"}, {"name": "ra1", "enable": "0", "SSID": ""}],
    "DEV2_WIFI_ASSOC_DEV": [{"MACAddress": "aa"}],
    "DEV2_LTE_WAN_CFG": {"antennaType": "0", "dataSwitchStatus": "1", "imsSwitch": "0"},
    "DEV2_MANAGEMENT_SERVER": {"enableCWMP": "1", "periodicInformEnable": "1", "upgradesManaged": "0", "URL": "http://x"},
    "FW_CHECK": {"enable": "1"}, "FW_AUTO_UPGRADE": {"enable": "0"}, "FW_FORCE_UPGRADE": {"enable": "1"}, "DEV2_BULKDATA": {"enable": "0"},
    "DEV2_DHCPV4_SRV_POOL_CLIENT": [{"host": "pc"}], "DEV2_X_TP_EASYMESH": {"enable": "0"}, "DEV2_SSH_CFG": {"localEnabled": "0"},
}


class Router:
    """Respostas do roteador falso. tweak: {trecho do script ou OID: resposta | Exception}."""

    def __init__(self, tweak):
        self.tweak, self.log = tweak or {}, []

    def shell(self, script, timeout):
        out = None
        for k, v in self.tweak.items():
            if k in script:
                out = v.pop(0) if isinstance(v, list) and v else v
                break
        if out is None:
            if "__ATB_" in script:
                parts = []
                for i, c in re.findall(r"echo \"__ATB_(\d+)__\"; /usr/sbin/mobile_cli send_at_cmd (.*?); echo \"__ATE", script):
                    c = c.strip("'").replace("'\"'\"'", "'")
                    a = AT.get(c) or ("+ESBP: 1\nOK" if c.startswith(("AT+ESBP=7", "AT+ESBP=8")) else "OK")
                    parts.append(f"__ATB_{i}__\nstop log print.\nAT response:\n{a}\n__ATE_{i}__")
                out = "\n".join(parts)
            else:
                out = next((r for p, r in SHELL if p.search(script)), "ok\n")
        err = str(out) if isinstance(out, Exception) else None
        self.log.append({"sh": script, "t": timeout, "out": "" if err else out, "err": err})
        if err:
            raise RuntimeError(err)
        return out

    def dm(self, oid, op, data):
        r = self.tweak.get(f"{oid}:{op}", self.tweak.get(oid))
        if r is None:
            r = {"success": True, "errorcode": 0}
            if op in ("go", "gl"):
                d = DM.get(oid, {})
                if op == "go" and isinstance(d, list):
                    d = next((x for x in d if x["stack"] == (data or {}).get("stack")), {})
                r["data"] = d
        err = str(r) if isinstance(r, Exception) else None
        self.log.append({"dm": oid, "op": op, "data": data or {}, "out": None if err else json.loads(json.dumps(r)), "err": err})
        if err:
            raise RuntimeError(err)
        return json.loads(json.dumps(r))


class SSH(PersistentSSHBridge):
    router = None

    def run_shell(self, script, timeout=20.0, retry=False):
        return self.router.shell(script, timeout)


class API(tplink_api.TPLinkGDPRClient):
    router = None

    def login(self):
        self.cookie = self.token = "x"

    def logout(self):
        self.cookie = self.token = ""

    def dm(self, oid, operation="go", data=None, _retry=True):
        op = (operation or "go").strip().lower()
        if op not in ("go", "gl", "so", "ao", "do", "act", "cgi"):
            raise ValueError("op")
        return self.router.dm(oid, op, data)


CASES = []


def case(svc, fn, *args, tweak=None, settings=None, pre=None):
    CASES.append((svc, fn, list(args), tweak, settings or {}, pre))


E = RuntimeError("caiu")
KEY_ERR = {"AT+EPBSEH?": "sem dados"}
m = "modem"
for a in [(3425, None), (3425, 12, 7, 0, None, False), (300, 5, 2, 3, "3G", True), (-1, None), (262144, None), (1, 2000), (1, None, 3), (1, None, 7, 1), (1, None, 7, 3, "9g")]:
    case(m, "lock_earfcn", *a)
case(m, "lock_earfcn", 3425, None, tweak={"__ATB_0__": E})
for a in [([1, 3, 7, 28], [78], [1]), ([7], None, None, False), (None, [78, 41], None), ([], None, None), ([65], None, None), (None, None, [33]), (None, None, None)]:
    case(m, "lock_bands", *a)
case(m, "lock_bands", [7], None, None, tweak=KEY_ERR)
case(m, "lock_bands", [7], [78], [1], tweak=KEY_ERR)
for a in [("5g", True, True), (None, False, False), ("auto", True, False), ("x", True, True)]:
    case(m, "unlock_all", *a)
case(m, "unlock_all", "4g", True, True, tweak={"DEV2_LTE_4G_CELL_LOCK": E})
for a in [("5g", True, True), ("4G", False, False), ("auto", True, False), ("2g", True, True), ("zz", False, True)]:
    case(m, "set_rat", *a)
for a in [("off", False), ("SA", True), ("nsa", False), ("both", True), ("q", True)]:
    case(m, "set_5g_opt", *a)
for a in [(True, True), (False, True), (False, False)]:
    for r in ("+ERAT: 11,0,15\nOK", "+ERAT: 11,0,17\nOK", "+ERAT: 11,0,21\nOK"):
        case(m, "set_5g_sa_enabled", *a, tweak={"send_at_cmd 'AT+ERAT?'; echo \"__ATE_0__": f"__ATB_0__\n{r}\n__ATE_0__"})
for a in [(True, 7), (True, None), (False, 7), (True, 4)]:
    case(m, "set_epratl", *a)
for a in [("4g", "4x4"), ("4G", "2x2"), ("5g", "4X4"), ("5g", "2x2"), ("3g", "2x2"), ("4g", "1x1")]:
    case(m, "set_mimo", *a)
for a in ["2,1", "0", "1,2,3", "x", "", "1,2,3,4"]:
    case(m, "set_fast_dormancy", a)
for a in [("auto", "", 7), ("manual", "72435", 7), ("MANUAL", "72410", 11), ("manual", "7243", 7), ("manual", "72435", 5), ("x", "", 7)]:
    case(m, "set_plmn_selection", *a)
case(m, "scan_lte_bands", [7, 3, 7, 99], 2.0)
case(m, "scan_lte_bands", [3], 40.0)
case(m, "scan_lte_bands", [])
case(m, "scan_lte_bands", [3], 4.5, tweak=KEY_ERR)
case(m, "scan_lte_bands", [3], 4.5, tweak={"AT+EMMCHLCK?": "__ATB_0__\n+EMMCHLCK: 0\n__ATE_0__"})
case(m, "scan_operators")
case(m, "get_rf_perf_profile")
case(m, "apply_rf_perf_profile", {"srs": True, "qam": False}, True)
case(m, "apply_rf_perf_profile", {k: True for k in modem_service.ModemService.RF_PERF_BLOCKS}, False)
for k in modem_service.ModemService.RF_PERF_BLOCKS:
    case(m, "apply_rf_perf_profile", {k: True}, True)
    case(m, "apply_rf_perf_profile", {k: False}, False)
case(m, "apply_rf_perf_profile", {"nada": True}, True)
case(m, "apply_rf_perf_profile", {}, True)
case(m, "get_leds")
for a in [("led0", 300, None), ("led0", None, "timer"), ("led0", 5, "none"), ("led0", None, None), ("a;b", 1, None), ("led0", None, "x y")]:
    case(m, "set_led", *a)
case(m, "set_led", "led0", 1, None, tweak={"__LED_OK__": "__LED_ERR__\n"})
for a in ["pause", "resume", "stop", "start", "Status", "x"]:
    case(m, "control_mobiledog", a)
for a in ["binded", "unbinded", "invalid", "x"]:
    case(m, "get_hwnat", a)
case(m, "get_sim_info")
for a in ["6F7B", "0x6f07", "zz", "123"]:
    case(m, "read_sim_ef", a)
for a in [0, 1, 2, 3]:
    case(m, "sms_list", a)
for a in [("+55 (11) 9999-0000", "ol\u00e1 'mundo'\nfim"), ("abc", "x"), ("123", " "), ("1052", "simples")]:
    case(m, "sms_send", *a)
for a in ["*100#", "abc", "*1;2#"]:
    case(m, "send_ussd", a)
for a in [("status", ""), ("ims_on", ""), ("ims_off", ""), ("dial", "*21#"), ("dial", "x"), ("hangup", ""), ("dtmf", "d1"), ("dtmf", "z"), ("dtmf", ""), ("q", "")]:
    case(m, "voice_action", *a)
case(m, "test_gnss")
case(m, "get_apn_ia")
for a in [("zap.vivo.com.br", 1, 1), ("a b;c", 3, 3), ("ims", 2, 1), (";", 1, 1), ("a", 4, 1), ("a", 1, 0)]:
    case(m, "set_apn_ia", *a)
for a in [("zap.vivo.com.br", 1), ("x y", 3), ("", 1), ("x", 9)]:
    case(m, "fast_trigger_pdn", *a)

s = "sys"
case(s, "get_full_overview")
case(s, "get_full_overview", tweak={"DEV2_LTE_WAN_CFG": E, "DEV2_DHCPV4_SRV_POOL_CLIENT": E, "DEV2_X_TP_EASYMESH": E})
case(s, "get_full_overview", tweak={"__S_CPU__": ""})
for a in ["performance", "schedutil", "x"]:
    case(s, "set_cpu_governor", a)
case(s, "set_hwnat_enabled", False)
case(s, "set_hwnat_enabled", True)
for a in [(0, None, None), (None, 1, None), (None, None, 0), (0, 0, 0), (1, None, None), (None, None, None)]:
    case(s, "set_switch_option", *a)
for a in [{"dataSwitchStatus": True}, {"antennaType": "1", "NATEnabled": 0}, {"x": 1}, {}, {"imsSwitch": "2"}, {"imsSwitch": None}]:
    case(s, "update_wan_cfg", a)
case(s, "get_pdn_rrc_status")
case(s, "get_pdn_rrc_status", settings={"starlink_apn": "a b'c"}, tweak={"__P_CSCON__": "__P_CSCON__\n+CSCON: 0\n"})
for a in [("start", "zap.vivo.com.br", 1), ("stop", "zap.vivo.com.br", 1), ("status", "x;y", 1), ("data_act", "a", 1), ("data_deact", "a", 1), ("start", "a", 7), ("start", ";", 1), ("q", "a", 1)]:
    case(s, "pdn_action", *a)
for a in [0, 2, 4]:
    case(s, "set_cemode", a)
for a in [("shell", "ls /data; uptime"), ("shell", ""), ("ubus", "call x '{\"a\": 1}'"), ("mobile_cli", 'sim get_imsi "a b"'), ("ubus", "a; b"), ("ubus", "a 'b"), ("x", "a"), ("ethtool", "eth1"), ("tc", "")]:
    case(s, "run_suite_cli", *a)
for a in [("ping", "1.1.1.1"), ("ping", "1.1.1.1", "ccmni2", 99), ("traceroute", "a.b", "br0"), ("nslookup", "a.b"), ("ping", "a;b"), ("ping", "a", "x y"), ("q", "a")]:
    case(s, "run_router_diag", *a)
for a in [("dmesg", 80, ""), ("logread", 5, "wifi|a'b"), ("ubus_log", 900, ""), ("ubus_log", 80, "WAN"), ("x", 80, ""), ("dmesg", 80, "(")]:
    case(s, "get_logs", *a)
case(s, "get_logs", "ubus_log", 80, "", tweak={"call log read": "Not found\n"})
for a in ["airplane_on", "airplane_off", "modem_reboot", "rf_cycle", "router_reboot", "x"]:
    case(s, "power_action", a)
case(s, "get_diag_stream_status")
case(s, "get_diag_stream_status", tweak={"__D_IP__": "__D_IP__\n\n__D_PS__\n__D_NET__\n"})
case(s, "set_diag_stream", True, 12345)
case(s, "set_diag_stream", False)
case(s, "set_diag_stream", True, 80)
case(s, "get_privacy_status")
case(s, "get_privacy_status", tweak={"FW_CHECK": E, "DEV2_BULKDATA": {"success": False, "errorcode": 9}})
case(s, "disable_external_telemetry")
case(s, "disable_external_telemetry", tweak={"FW_CHECK:go": E, "FW_CHECK:so": {"success": False, "errorcode": 5}})
case(s, "revert_external_telemetry")
case(s, "revert_external_telemetry", settings={"privacy_backup_json": json.dumps({"DEV2_MANAGEMENT_SERVER": {"enableCWMP": "0", "periodicInformEnable": "1", "upgradesManaged": "1"}, "FW_CHECK": {"enable": "0"}})})
case(s, "apply_saved_boot_profile", settings={"boot_cpu_governor": "performance", "boot_hwnat_enabled": "0", "boot_eth_led": "0", "boot_master_led": "0", "privacy_locked": "1"})
case(s, "apply_saved_boot_profile", settings={"boot_cpu_governor": "powersave"})
case(s, "apply_saved_boot_profile")
case(s, "set_boot_reapply", True)

f = "fan"
for a in [("manual", 2), ("manual", 9), ("curve", None, 40.0, 50.0, 60.5, 2.0), ("curve", None, 60.0, 50.0, 70.0), ("factory",), ("x",), ("manual", 1, None, None, None, 99.0)]:
    case(f, "set_mode", *a)
case(f, "set_boot_reapply", True)

w = "wifi"
PRIMED = {"echo \"DCF=1\"": "TMPFS=1\nPRIMED=1\nPRIMED_50=1\nPRIMED_114=0\nLOCKED=0\nDCF=0\n[0x0052]:0x1b1b\n[0x0190]:0x0064\n[0x0197]:0x0d00\n"}
for ch in wifi_service.VALID_160_CHANNELS:
    case(w, "apply_160mhz_live", ch)
for a in [(37,), (36, False, "manual", False), (36, True, "x", True, True, False), (100, True, "manual", True, False, True)]:
    case(w, "apply_160mhz_live", *a)
case(w, "apply_160mhz_live", 40, tweak=PRIMED)
case(w, "apply_160mhz_live", 100, tweak=PRIMED)
case(w, "apply_160mhz_live", 36, True, "manual", False, tweak={"VhtBw=2": "Invalid argument"})
for a in [(True, False), (True, True), (False, False)]:
    case(w, "restore_stock_5g_eeprom", *a)
    case(w, "restore_stock_5g_eeprom", *a, tweak=PRIMED)
case(w, "read_base2_status")
case(w, "read_driver_5g")
for a in [(True, None), (True, 100), (False, None), (True, 37)]:
    case(w, "set_160_guard", *a)
case(w, "get_full_state")
case(w, "get_full_state", tweak={"DEV2_WIFI_RADIO": E, "DEV2_ADT_WIFI_COMMON": E, "DEV2_WIFI_SSID": E, "DEV2_WIFI_ASSOC_DEV": E})
case(w, "get_full_state", tweak={"DEV2_ADT_WIFI_COMMON": E, "__W_PORTS__": WSTATE.replace("rai0:up:1:0x1003", "rai0:down:0:0x1002")})
G = {"wifi_160_enforce": "1", "wifi_160_channel": "44"}
for a in [("ra0", "Nova"), ("rai0", "Caf\u00e9", "senha1234", "WPA2-Personal", True, False), ("ra0", "", None), ("ra0", "x" * 33), ("ra0", None, "curta"), ("ra0", None, "a" * 64), ("ra0", None, None, "None"), ("rai0", None, None, "WPA3-Personal"), ("ra0", None, None, "WPA2-Personal"), ("ra0", None, None, "WEP"), ("eth0", "x"), ("ra0", None, None, None, False, True)]:
    case(w, "update_ssid_security", *a)
case(w, "update_ssid_security", "rai0", "Nova", settings=G)
case(w, "update_ssid_security", "rai0", "Nova", settings=G, tweak={"DEV2_ADT_WIFI_COMMON:so": {"success": False, "errorcode": 9}})
S1, S2 = "1,0,0,0,0,0", "2,0,0,0,0,0"
for a in [(S1, {"channel": "6", "autoChannelEnable": "0"}), (S1, {"enable": "0"}), (S2, {"enable": "0"}), (S2, {"operatingChannelBandwidth": "160MHz", "channel": "44", "operatingStandards": "a,n,ac,ax"}),
          (S2, {"operatingChannelBandwidth": "160MHz", "channel": "0"}), (S2, {"operatingChannelBandwidth": "160MHz", "channel": "149"}), (S2, {"operatingChannelBandwidth": "80MHz", "IEEE80211hEnabled": "0"}),
          (S1, {"operatingChannelBandwidth": "160MHz"}), (S2, {"transmitPower": 50, "beaconPeriod": "100", "DTIMPeriod": "1", "RTSThreshold": "2347", "ATFEnable": "1", "regulatoryDomain": "BR"})]:
    case(w, "update_radio_tr181", *a)
    case(w, "update_radio_tr181", *a, tweak=dict(PRIMED))
case(w, "update_radio_tr181", S2, {"operatingChannelBandwidth": "160MHz", "channel": "36"}, tweak={"DEV2_ADT_WIFI_COMMON:so": {"success": False, "errorcode": 9}})
case(w, "update_radio_tr181", S2, {"operatingChannelBandwidth": "160MHz", "channel": "36"}, tweak={"DEV2_ADT_WIFI_COMMON:so": E})
for a in [("rai0", 50), ("ra0", 100), ("ra0", 500), ("x", 1)]:
    case(w, "set_tx_power_live", *a)
case(w, "set_tx_power_live", "rai0", 50, tweak={"operstate": "down\n0x1002\n"})
case(w, "set_tx_power_live", "rai0", 50, tweak={"PowerDropCtrl": "Invalid parameter"})
for a in [("rai0", "TxBurst", "1"), ("ra0", "X", "a b"), ("ra0", "a;b", "1"), ("ra0", "X", "a;b"), ("ra0", "X", ""), ("ra0", "TxPower", "40"), ("ra0", "TxPower", "z"), ("q", "X", "1")]:
    case(w, "iwpriv_set", *a)
case(w, "site_survey", "rai0")
case(w, "site_survey", "ra0")
case(w, "site_survey", "x")
case(w, "collect_wifi_diagnostic", 0, True, False, False)
case(w, "collect_wifi_diagnostic", 4, False, True, True, "", "minha nota")
case(w, "check_and_enforce_160mhz", settings=G)
case(w, "check_and_enforce_160mhz", settings=G, tweak=PRIMED)
case(w, "check_and_enforce_160mhz")

sl = "starlink"
D = {"earfcn": 3425, "plmn": "72435", "apn": "zap.vivo.com.br", "ipv4_only": True, "force_plmn": False, "fast_pdn": True, "pause_mobiledog": True, "keepalive": True}
for o in [{}, {"force_plmn": True, "ipv4_only": False, "pause_mobiledog": False}, {"earfcn": 200000}, {"plmn": "1"}, {"apn": ";"}, {"earfcn": -4}]:
    case(sl, "activate", {**D, **o})
for a in ["5g", "auto", "x"]:
    case(sl, "restore_normal", a)

# Sequencias no tempo: cada passo avanca o relogio e entrega uma leitura.
def cell(**k):
    return {"is_serving": True, "rat": 7, "arfcn": 3425, "plmn": "72435", "pci": 10, "cell_id": "A1", "rsrp": -110, "sinr": 1.5, **k}


LOCK = {"enabled": True, "earfcn": 3425}
PASSAGE = [
    [2, {"cells": [], "lock": LOCK, "reg_4g": 2}],
    [2, {"cells": [cell(rat=11), cell(is_serving=False)], "lock": LOCK, "reg_4g": 2}],
    [2, {"cells": [cell(plmn="")], "lock": LOCK, "reg_4g": 1, "serving": cell()}],
    [2, {"cells": [cell(rsrp=-105, sinr=None)], "lock": LOCK, "reg_4g": 1}],
    [3, {"cells": [cell(pci=11, cell_id="B2", rsrp=-120, sinr=4)], "lock": LOCK, "reg_4g": 1}],
    [2, {"cells": [cell(pci=11)], "lock": LOCK, "reg_4g": 1, "ipv4": "192.0.2.7", "wan_iface": "ccmni1"}],
    [2, {"cells": [cell(pci=11)], "lock": LOCK, "reg_4g": 1, "ipv4": "192.0.2.7", "wan_iface": "a b"}],
    [9, {"cells": [], "lock": LOCK, "reg_4g": 5, "ipv4": "192.0.2.7", "wan_iface": "a b", "serving": None}],
    [2, {"cells": [], "lock": LOCK, "reg_4g": 0}],
    [2, {"cells": [cell(rat=None, rsrp=None, sinr=None, pci=None, cell_id=None)], "reg_4g": 5, "ipv4": "192.0.2.9"}],
    [2, {"cells": []}],
]
for st in ({}, {"starlink_active": "1"}, {"starlink_active": "1", "starlink_fast_pdn": "0", "starlink_keepalive": "0"}, {"starlink_active": "1", "starlink_ipv4_only": "0"}):
    case(sl, "sequence", PASSAGE, settings=st)


def led(g):
    f0, f1, f2 = {0: (1, 0, 0), 1: (0, 1, 0), 2: (0, 0, 1), 3: (0, 1, 1)}[g]
    return f"FAN0 0 0 0 0 {f0}\nFAN1 0 0 0 0 {f1}\nFAN2 0 0 0 0 {f2}"


HEAT = [[5, x, led(g) if g is not None else "", rpm] for x, g, rpm in (
    (40.0, 0, "0"), (56.0, 0, "x 900"), (66.0, 1, "1500"), (63.0, 2, "2000"), (61.0, 2, ""), (73.0, 1, "99999"), (70.0, 3, "3000"),
    (68.0, 3, "3000"), (93.0, 1, "1"), (88.0, 3, "1"), (80.0, 3, "1"), (None, 1, "1"), (52.5, None, "1"), (30.0, 1, "1"))]
for st in ({}, {"fan_mode": "curve"}, {"fan_mode": "manual", "fan_manual_gear": "1"}, {"fan_mode": "manual", "fan_manual_gear": "0"}, {"fan_mode": "manual", "fan_manual_gear": "3"},
           {"fan_mode": "curve", "fan_temp_low": "45.0", "fan_temp_mid": "60.0", "fan_temp_turbo": "80.0", "fan_hysteresis": "5.0"}):
    case(f, "sequence", HEAT, settings=st)

ISD = "A0000005591010FFFFFFFF8900000100"


def tl(tag, val):
    t = tag.to_bytes(2 if tag > 255 else 1, "big")
    n = len(val)
    return t + (bytes([n]) if n < 128 else bytes([0x81, n]) if n < 256 else bytes([0x82, n >> 8, n & 255])) + val


class Chip:
    """eUICC minimo: guarda perfis e responde aos comandos ES10 por AT+CCHO/CGLA."""

    def __init__(self, **k):
        self.p = [["8955000000000000001f", 1, "Vivo", ""], ["8955000000000000002f", 0, "Op\u00e7\u00e3o", "viagem"]]
        self.code, self.aid, self.cut, self.pend, self.free = k.get("code", 0), k.get("aid", ISD), k.get("cut", 0), b"", 50000
        self.lose, self.stuck = k.get("lose"), k.get("stuck")

    def raw(self, i):
        h = i[:-1] + "f" if len(i) == 20 and i[-1] == "f" else i
        return bytes(int(h[j + 1], 16) << 4 | int(h[j], 16) for j in range(0, len(h), 2))

    def run(self, d):
        tag = int.from_bytes(d[:2], "big")
        body = d[3:]
        if tag == 0xBF3E:
            return tl(0xBF3E, tl(0x5A, bytes.fromhex("89049032000000000000000000000001")))
        if tag == 0xBF2D:
            o = b"".join(tl(0xE3, tl(0x5A, self.raw(i)) + tl(0x9F70, bytes([a])) + tl(0x90, n.encode()) + tl(0x91, pr.encode()) + tl(0x92, b"Plano") + tl(0x95, b"\x02")) for i, a, pr, n in self.p)
            r = tl(0xBF2D, tl(0xA0, o))
            if self.cut:
                self.cut -= 1
                return r[:-7]
            return r
        if tag == 0xBF22:
            return tl(0xBF22, tl(0x81, b"\x02") + tl(0x84, tl(0x81, b"\x04") + tl(0x82, self.free.to_bytes(3, "big")) + tl(0x83, b"\x10\x00")))
        code = self.code
        if not code and not self.stuck:
            for x in list(self.p):
                if self.raw(x[0]) in body:
                    if tag == 0xBF33:
                        self.p.remove(x)
                        self.free += 1000
                    if tag == 0xBF31:
                        for y in self.p:
                            y[1] = int(y is x)
                    if tag == 0xBF29:
                        x[3] = body[body.index(b"\x90") + 2:].decode()
        return tl(tag, tl(0x80, bytes([code])))

    def at(self, c):
        if c.startswith("AT+CCHO"):
            return "+CCHO: 1\nOK" if self.aid in c else "+CME ERROR: 100"
        if c.startswith("AT+CGLA"):
            a = bytes.fromhex(c.split('"')[1])
            if a[1] == 0xC0:
                n = a[4] or 256
                out, self.pend = self.pend[:n], self.pend[n:]
            else:
                if self.lose and bytes.fromhex(self.lose) in a:
                    self.lose = None
                    self.run(a[5:])
                    raise RuntimeError("caiu")
                r = self.run(a[5:])
                out, self.pend = b"", r
            sw = b"\x61" + bytes([min(len(self.pend), 255)]) if self.pend else b"\x90\x00"
            x = (out + sw).hex().upper()
            return f'+CGLA: {len(x)},"{x}"\nOK'
        if c == "AT+ICCID":
            return "+ICCID: 8955000000000000002\nOK"
        return "OK"


class ChipRouter(Router):
    def __init__(self, chip):
        super().__init__({})
        self.chip = chip

    def shell(self, script, timeout):
        c = re.search(r"send_at_cmd (.*?); echo \"__ATE", script).group(1).strip("'")
        try:
            out = f"__ATB_0__\n{self.chip.at(c)}\n__ATE_0__"
        except RuntimeError as e:
            self.log.append({"sh": script, "t": timeout, "out": "", "err": str(e)})
            raise
        self.log.append({"sh": script, "t": timeout, "out": out, "err": None})
        return out


e = "esim"
A1, A2 = "8955000000000000001", "8955000000000000002"
case(e, "read_info", tweak=Chip)
case(e, "read_info", tweak=lambda: Chip(aid="A0000005591010000000008900000300"))
case(e, "read_info", tweak=lambda: Chip(aid="nada"))
case(e, "read_info", tweak=lambda: Chip(cut=2))
case(e, "read_info", tweak=lambda: Chip(cut=9))
for a in [(A2,), (A2, "cfun4"), (A2, "cfun11"), (A1,), ("123",), ("8955999999999999999",), (A2, "x")]:
    case(e, "enable", *a, tweak=Chip)
for c in (3, 127, 77):
    case(e, "enable", A2, tweak=lambda c=c: Chip(code=c))
    case(e, "delete", A2, "0002", tweak=lambda c=c: Chip(code=c))
    case(e, "set_nickname", A2, "x", tweak=lambda c=c: Chip(code=c))
for a in [(A2, "0002"), (A2, "0001"), (A1, "0001"), ("8955999999999999999", "9999"), ("12", "12")]:
    case(e, "delete", *a, tweak=Chip)
case(e, "delete", A2, "0002", tweak=lambda: Chip(lose="BF33"))
case(e, "delete", A2, "0002", tweak=lambda: Chip(stuck=True))
for a in [(A2, "Casa \u00e9"), (A2, ""), (A1, "x" * 65), (A1, "a\nb"), ("8955999999999999999", "x")]:
    case(e, "set_nickname", *a, tweak=Chip)
case(e, "set_nickname", A2, "x", tweak=lambda: Chip(stuck=True))


def main():
    out = []
    tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    for n, (svc, fn, args, tweak, settings, _) in enumerate(CASES):
        clock[0] = NOW
        db = AppDatabase(Path(tmp.name) / f"{n}.db")
        db.set_settings(settings)
        router = ChipRouter(tweak()) if callable(tweak) else Router({k: (list(v) if isinstance(v, list) else v) for k, v in (tweak or {}).items()})
        ssh, api = SSH("h", "admin", "x"), API("h", "x")
        ssh.router = api.router = router
        modem = modem_service.ModemService(ssh, api)
        obj = {
            "modem": lambda: modem, "sys": lambda: system_suites.SystemSuitesService(ssh, api, db), "fan": lambda: fan_service.FanService(ssh, db),
            "wifi": lambda: wifi_service.WifiEngineeringService(ssh, api, db), "starlink": lambda: starlink_service.StarlinkHunterService(modem, db),
            "esim": lambda: esim_service.EsimService(ssh),
        }[svc]()
        if svc == "starlink":
            modem.collect_telemetry = lambda **k: {}
        rec = {"svc": svc, "fn": fn, "args": json.loads(json.dumps(args)), "settings": settings, "err": None, "bad": False, "res": None}
        try:
            if fn == "sequence":
                res = []
                for dt, *x in args[0]:
                    clock[0] += dt
                    if svc == "starlink":
                        res.append(obj.process_telemetry(json.loads(json.dumps(x[0]))))
                    else:
                        res.append(obj.evaluate_telemetry({"soc_max": x[0]}, x[1], x[2]))
                    res[-1] = json.loads(json.dumps(res[-1]))
                if svc == "starlink":
                    res.append(db.list_starlink_passes())
                rec["res"] = json.loads(json.dumps(res))
            else:
                rec["res"] = json.loads(json.dumps(getattr(obj, fn)(*args)))
        except Exception as exc:
            rec["err"], rec["bad"] = str(exc), isinstance(exc, (ValueError, esim_service.EsimError))
        rec["log"] = router.log
        rec["after"] = {k: v for k, v in db.get_settings().items() if re.match(r"(starlink|fan|wifi_160|privacy|boot)_", k)}
        out.append(rec)
    # Vetores do login da TP-Link, com chave e senha inventadas (servem tambem para o ESP32).
    n = "00" + "c9" * 63
    vec = []
    for plain, login in (("abc", True), ('{"data":{"stack":"0,0,0,0,0,0"},"operation":"go","oid":"X"}\r\n', False), ("x" * 200 + "ç", False)):
        c = tplink_api.TPLinkGDPRClient("h", "senha-falsa")
        vec.append({"n": n, "e": "010001", "seq": 123456, "key": "1234567890123456", "iv": "6543210987654321", "plain": plain, "login": login})
        c.nn, c.ee, c.seq, c.aes_key, c.aes_iv = n, "010001", 123456, "1234567890123456", "6543210987654321"
        c._aes = tplink_api._AES128(c.aes_key.encode())
        c.pwd_hash = hashlib.md5(b"adminsenha-falsa").hexdigest()
        vec[-1]["body"] = c._encrypt(plain, is_login=login)
    out.append({"svc": "crypto", "fn": "encrypt", "args": vec, "settings": {}, "after": {}, "log": [], "err": None, "bad": False, "res": None})
    p = Path(__file__).resolve().parent.parent / "testdata" / "parity.json.gz"
    p.write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False).encode(), 9, mtime=0))
    print(len(out), "casos;", sum(len(r["log"]) for r in out), "comandos;", sum(bool(r["err"]) for r in out), "com erro;", p.stat().st_size, "bytes")


main()
