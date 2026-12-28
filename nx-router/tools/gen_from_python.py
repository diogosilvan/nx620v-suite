"""Gera rf_tables_gen.go e scripts_gen.go a partir do backend Python (fonte da verdade).

Uso, na raiz do repositorio:  python nx-router/tools/gen_from_python.py
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from web.backend import modem_service as ms  # noqa: E402
from web.backend import rf_calc as rf  # noqa: E402
from web.backend import ssh_session as ss  # noqa: E402

OUT = ROOT / "nx-router"


def q(s: str) -> str:
    out = ['"']
    for c in s:
        if c in '"\\':
            out.append("\\" + c)
        elif c == "\n":
            out.append("\\n")
        elif c == "\t":
            out.append("\\t")
        else:
            out.append(c)
    return "".join(out) + '"'


HEAD = "// Gerado por tools/gen_from_python.py. Nao editar.\n\npackage main\n\n"


def tables() -> str:
    o = [HEAD]
    o.append("var lteBands = []lteBand{\n")
    for b in rf.LTE_BANDS:
        o.append(f"\t{{{b.band}, {q(b.name)}, {q(b.duplex)}, {b.dl_low_mhz}, {b.dl_earfcn_low}, {b.dl_earfcn_high}}},\n")
    o.append("}\n\nvar umtsBands = []umtsBand{\n")
    for b in rf.UMTS_BANDS:
        o.append(f"\t{{{b[0]}, {q(b[1])}, {b[2]}, {b[3]}, {b[4]}, {b[5]}}},\n")
    o.append("}\n\nvar nrBands = []nrBand{\n")
    for b in rf.NR_BANDS:
        o.append(f"\t{{{b[0]}, {q(b[1])}, {b[2]}, {b[3]}}},\n")
    o.append("}\n\nvar plmnOperators = map[string]string{\n")
    for k, v in rf.PLMN_OPERATORS_BR.items():
        o.append(f"\t{q(k)}: {q(v)},\n")
    o.append("}\n\n")
    for name, d in (
        ("activeRatNames", ms.ACTIVE_RAT_NAMES), ("eratPrefNames", ms.ERAT_PREF_NAMES),
        ("e5goptNames", ms.E5GOPT_NAMES), ("modNames", ms.EDMFAPP_MOD_NAMES),
    ):
        o.append(f"var {name} = map[int]string{{\n" + "".join(f"\t{k}: {q(v)},\n" for k, v in d.items()) + "}\n\n")
    for name, d in (("lteBwKHz", ms.LTE_BW_KHZ), ("nrBwKHz", ms.NR_BW_KHZ)):
        o.append(f"var {name} = map[int]int{{\n" + "".join(f"\t{k}: {v},\n" for k, v in d.items()) + "}\n\n")
    for name, l in (
        ("supportedUMTS", rf.SUPPORTED_UMTS_BANDS), ("supportedLTE", rf.SUPPORTED_LTE_BANDS),
        ("supportedNR", rf.SUPPORTED_NR_BANDS),
    ):
        o.append(f"var {name} = []int{{{', '.join(map(str, l))}}}\n")
    return "".join(o)


def scripts() -> str:
    tree = ast.parse((ROOT / "web/backend/modem_service.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "collect_telemetry")
    o = [HEAD, "// Trechos de shell somente leitura usados pela telemetria.\nvar scriptParts = map[string]string{\n"]
    seen = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith('echo "__B_'):
            name = n.value.split("__B_", 1)[1].split("__", 1)[0]
            assert name not in seen, name
            seen.add(name)
            o.append(f"\t{q(name)}: {q(n.value)},\n")
    o.append("}\n\n")
    o.append(f"const mpClntCleanup = {q(ss.MP_CLNT_CLEANUP_SH)}\n")
    return "".join(o)


def service_scripts() -> str:
    """Captura os scripts longos executando o backend original com um roteador falso."""
    import re
    from web.backend import system_suites as sy, wifi_service as wf
    from web.backend.ssh_session import PersistentSSHBridge
    from web.backend.tplink_api import TPLinkGDPRClient

    seen = []

    class SSH(PersistentSSHBridge):
        def run_shell(self, script, timeout=20.0, retry=False):
            seen.append(script)
            return ""

    class API(TPLinkGDPRClient):
        def dm(self, *a, **k):
            return {}

        def login(self):
            pass

    class U:
        hex = "@MARK@"

        def __getitem__(self, _):
            return "@MARK@"

    class FakeUUID:
        @staticmethod
        def uuid4():
            o = type("H", (), {})()
            o.hex = U()
            return o

    wf.uuid = FakeUUID
    ssh, api = SSH("h", "admin", "x"), API("h", "x")
    s, w = sy.SystemSuitesService(ssh, api), wf.WifiEngineeringService(ssh, api)
    out = {}

    def grab(name, fn, pick=0):
        seen.clear()
        fn()
        out[name] = seen[pick]

    # U() formatado em f-string precisa virar o marcador
    U.__str__ = lambda self: "@MARK@"
    grab("overview", s.get_full_overview)
    grab("pdn", s.get_pdn_rrc_status)
    out["pdn"] = out["pdn"].replace("""'{"apn":"zap.vivo.com.br"}'""", "@APN@")
    assert "@APN@" in out["pdn"]
    grab("diagStatus", s.get_diag_stream_status)
    grab("lanIP", s._detect_lan_ip)
    grab("diagOff", lambda: s.set_diag_stream(False))
    seen.clear()
    try:
        sy.time = type("T", (), {"sleep": staticmethod(lambda _: None), "time": staticmethod(lambda: 0.0)})
        s.set_diag_stream(True, 12345)
    except Exception:
        pass
    out["diagPrepare"] = seen[1]
    grab("base2", w.read_base2_status)
    grab("wifiState", w.get_full_state)
    grab("driver5g", w.read_driver_5g)
    grab("eepromCleanup", lambda: w.restore_stock_5g_eeprom(reload_iface=False), 1)

    def apply_template():
        t = wf.build_apply_160_script(36)
        head, sep, tail = t.partition("\nif [ -d ")
        for k, v in (("TARGET_CH", "CH"), ("CEN160", "CEN"), ("CEN80", "CEN80"), ("EXT_CHA", "EXT"),
                     ("FORCE_REPRIME", "FORCE"), ("WAIT_COS", "WAIT")):
            head, n = re.subn(rf"(?m)^{k}=\d+$", f"{k}=@{v}@", head)
            assert n == 1, k
        head, n = re.subn(r'(?m)^PRE_MD5=""$', 'PRE_MD5="@MD5@"', head)
        assert n == 1
        head, n = re.subn(r"_cen50", "_cen@CEN@", head)
        assert n == 2, n
        return head + sep + tail

    def revert_template():
        t = wf.build_revert_160_script()
        t, a = re.subn(r"(?m)^WAIT_COS=\d+$", "WAIT_COS=@WAIT@", t)
        t, b = re.subn(r'(?m)^PRE_MD5=""$', 'PRE_MD5="@MD5@"', t)
        assert a == b == 1
        return t

    out["apply160"], out["revert160"] = apply_template(), revert_template()
    for ch in wf.VALID_160_CHANNELS:
        for f in (False, True):
            for c in (False, True):
                a, b, e = wf._calc_160_geometry(ch)
                got = out["apply160"]
                for k, v in (("CH", ch), ("CEN", a), ("CEN80", b), ("EXT", e), ("FORCE", int(f)), ("WAIT", int(c)), ("MD5", "ab12")):
                    got = got.replace(f"@{k}@", str(v))
                assert got == wf.build_apply_160_script(ch, f, c, "ab12"), ch
    wf.speedtest_service = None
    grab_diag = []
    seen.clear()
    try:
        w.collect_wifi_diagnostic(0, False)
    except Exception:
        pass
    out["wifiDiag"] = seen[0]
    o = [HEAD, "// Scripts longos capturados do backend original; @NOME@ e substituido em tempo de execucao.\nvar svcScripts = map[string]string{\n"]
    o += [f"\t{q(k)}: {q(v)},\n" for k, v in out.items()]
    o.append("}\n\n")
    o.append("var ratCodes = map[string]int{\n" + "".join(f"\t{q(k)}: {v},\n" for k, v in ms.RAT_CODES.items()) + "}\n\n")
    o.append(f"const (\n\tdefGSM = {q(rf.DEFAULT_EPBSEH_GSM)}\n\tdefUMTS = {q(rf.DEFAULT_EPBSEH_UMTS)}\n\tdefLTE = {q(rf.DEFAULT_EPBSEH_LTE)}\n\tdefNR = {q(rf.DEFAULT_EPBSEH_NR)}\n)\n\n")
    o.append("var rfBlocks = []rfBlock{\n")
    modes = ms.ModemService.RF_PERF_FLAG_MODES

    def flag(name, on, factory):
        r, w = modes.get(name, (7, 5))
        return f"{{{q(name)}, {on}, {factory}, {r}, {w}}}"

    for k, fl in ms.ModemService.RF_PERF_BLOCKS.items():
        m = ms.ModemService.RF_PERF_BLOCK_META[k]
        o.append(f"\t{{{q(k)}, {q(m['label'])}, {q(m['description'])}, []rfFlag{{{', '.join(flag(*x) for x in fl)}}}}},\n")
    (gn, gv), = ms.ModemService.RF_PERF_GUARD_FLAGS.items()
    o.append(f"}}\n\nvar rfGuard = rfFlag{flag(gn, gv, gv)}\n")
    return "".join(o)


(OUT / "service_scripts_gen.go").write_text(service_scripts(), encoding="utf-8", newline="\n")
(OUT / "rf_tables_gen.go").write_text(tables(), encoding="utf-8", newline="\n")
(OUT / "scripts_gen.go").write_text(scripts(), encoding="utf-8", newline="\n")
print("ok")
