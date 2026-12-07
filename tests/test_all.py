#!/usr/bin/env python3
"""Testy pwkey bez hardvéru.  Spustenie:  python3 tests/test_all.py

1. layouts.h zodpovedá generátoru.
2. Firmware (pwkey.ino) sa skompiluje na Macu so stubmi; jeho HID reporty
   dekóduje model Windows rozložení zapísaný PO KLÁVESÁCH (nezávisle od
   tabuliek "znak -> klávesa" v generátore). Výsledný text sa musí zhodovať.
3. Mac skript: validácia, príkazy a end-to-end cez pseudo-terminál.
"""
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "mac"))
import gen_layouts  # noqa: E402
import pwkey  # noqa: E402

ALL = "".join(chr(c) for c in range(0x20, 0x7F))
USAGE_TO_KEY = {v: k for k, v in gen_layouts.US_KEY_USAGE.items()}

# ---------------------------------------------------------------- model Windows
# Klávesa (US popis) -> (bez modifikátora, Shift, AltGr). None = nie ASCII / nič.
# Prípona "D" = mŕtva klávesa (znak vznikne až po medzere).


def _letters(swap_yz):
    m = {}
    for c in "abcdefghijklmnopqrstuvwxyz":
        out = {"y": "z", "z": "y"}.get(c, c) if swap_yz else c
        m[c] = (out, out.upper(), None)
    return m


def us_model():
    base = "`1234567890-=[]\\;',./"
    shift = "~!@#$%^&*()_+{}|:\"<>?"
    m = _letters(False)
    m.update({b: (b, s, None) for b, s in zip(base, shift)})
    m["space"] = (" ", " ", None)
    m["ISO"] = ("\\", "|", None)
    return m


def _qwertz_digits():
    return {d: (None, d, None) for d in "0123456789"}


def sk_model():
    m = _letters(True)
    m.update(_qwertz_digits())
    m.update({
        "`": (";", None, None), "1": ("+", "1", "~"), "3": (None, "3", "^D"),
        "7": (None, "7", "`"), "-": ("=", "%", None), "=": (None, None, None),
        "q": ("q", "Q", "\\"), "w": ("w", "W", "|"), "p": ("p", "P", "'"),
        "[": (None, "/", None), "]": (None, "(", None), "\\": (None, ")", None),
        "f": ("f", "F", "["), "g": ("g", "G", "]"), ";": (None, '"', "$"),
        "'": (None, "!", None), "ISO": ("&", "*", "<"), "z": ("y", "Y", ">"),
        "x": ("x", "X", "#"), "c": ("c", "C", "&"), "v": ("v", "V", "@"),
        "b": ("b", "B", "{"), "n": ("n", "N", "}"), ",": (",", "?", "<"),
        ".": (".", ":", ">"), "/": ("-", "_", "*"), "space": (" ", " ", None),
    })
    return m


def cz_model():
    m = _letters(True)
    m.update(_qwertz_digits())
    m.update({
        "`": (";", None, None), "1": ("+", "1", "~"), "3": (None, "3", "^D"),
        "7": (None, "7", "`D"), "-": ("=", "%", None), "=": (None, None, None),
        "q": ("q", "Q", "\\"), "w": ("w", "W", "|"),
        "[": (None, "/", None), "]": (")", "(", None), "\\": (None, "'", None),
        "f": ("f", "F", "["), "g": ("g", "G", "]"), ";": (None, '"', "$"),
        "'": (None, "!", None), "ISO": ("\\", "|", None), "z": ("y", "Y", ">"),
        "x": ("x", "X", "#"), "c": ("c", "C", "&"), "v": ("v", "V", "@"),
        "b": ("b", "B", "{"), "n": ("n", "N", "}"), ",": (",", "?", "<"),
        ".": (".", ":", None), "/": ("-", "_", "*"), "space": (" ", " ", None),
    })
    return m


def macos_model():
    """macOS slovenská klávesnica priamo z výpisu UCKeyTranslate (tools/macos_slovak.json)."""
    import json
    data = json.loads((ROOT / "tools/macos_slovak.json").read_text(encoding="utf-8"))
    m = {}
    for key, row in data["keys"].items():
        def cell(name):
            kind, text = row[name]
            if len(text) != 1 or not 0x20 <= ord(text) <= 0x7E:
                return None
            return text + "D" if kind == "dead" else text
        m[key] = (cell("none"), cell("shift"), cell("opt"), cell("shift+opt"))
    return m


MODELS = {"US": us_model(), "SK": sk_model(), "CZ": cz_model(), "ALT": sk_model(),
          "MACSK": macos_model()}
KEYPAD = {0x62: "0", **{0x59 + i: str(i + 1) for i in range(9)}}
L_SHIFT, L_ALT, R_SHIFT, R_ALT = 0x02, 0x04, 0x20, 0x40


def windows_decode(reports, layout, caps=False, num=False):
    """Prevedie sekvenciu HID reportov na text tak, ako by to urobil hostiteľ.

    caps/num = počiatočný stav Caps/Num Lock. Písanie so zapnutým Caps Lock je chyba.
    """
    model = MODELS[layout]
    out, prev_keys, prev_mods, dead, altbuf = [], set(), 0, None, ""
    for mods, keys in reports:
        if prev_mods & L_ALT and not mods & L_ALT and altbuf:
            out.append(chr(int(altbuf)))
            altbuf = ""
        for k in [k for k in keys if k and k not in prev_keys]:
            if k == 0x39:
                caps = not caps
                continue
            if k == 0x53:
                num = not num
                continue
            if caps:
                raise AssertionError("písanie so zapnutým Caps Lock")
            if mods & L_ALT and layout != "MACSK":
                if k not in KEYPAD:
                    raise AssertionError(f"Alt + nie-numpad klávesa {k:#x}")
                if not num:
                    raise AssertionError("numerická klávesnica s vypnutým NumLock")
                altbuf += KEYPAD[k]
                continue
            if k == 0x28:
                out.append("\n")
                continue
            if k == 0x2B:
                out.append("\t")
                continue
            entry = model[USAGE_TO_KEY[k]]
            shift = bool(mods & (L_SHIFT | R_SHIFT))
            if layout == "MACSK":
                opt = bool(mods & (L_ALT | R_ALT))
                ch = entry[2 * opt + shift]
            else:
                ch = entry[2] if mods & R_ALT else entry[1] if shift else entry[0]
            if ch is None:
                raise AssertionError(f"Klávesa {USAGE_TO_KEY[k]!r} mods={mods:#x} nedáva ASCII znak")
            if dead:
                if ch != " ":
                    raise AssertionError(f"Mŕtva klávesa {dead!r} nasledovaná {ch!r}")
                out.append(dead)
                dead = None
            elif len(ch) == 2 and ch[1] == "D":
                dead = ch[0]
            else:
                out.append(ch)
        prev_keys, prev_mods = {k for k in keys if k}, mods
    if dead:
        raise AssertionError("Neukončená mŕtva klávesa")
    return "".join(out)


# ---------------------------------------------------------------- simulátor firmvéru

SIM = Path(tempfile.gettempdir()) / f"pwkey_sim_{os.getpid()}"


def build_sim():
    cmd = ["clang++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
           f"-I{ROOT / 'tests/stubs'}", str(ROOT / "tests/host_sim.cpp"), "-o", str(SIM)]
    subprocess.run(cmd, check=True)


def run_sim(*lines):
    res = subprocess.run([str(SIM)], input="\n".join(lines) + "\n", capture_output=True,
                         text=True, check=True)
    serial, reports, leak = [], [], False
    run_sim.leds = None
    for line in res.stdout.splitlines():
        if line.startswith("S "):
            serial.append(line[2:])
        elif line.startswith("R "):
            nums = list(map(int, line[2:].split()))
            reports.append((nums[0], nums[1:]))
        elif line.startswith("L "):
            run_sim.leds = int(line[2:])
        elif line == "LEAK":
            leak = True
    return serial, reports, leak


def hexpw(s):
    return s.encode().hex()


class TestLayoutsHeader(unittest.TestCase):
    def test_header_up_to_date(self):
        current = (ROOT / "firmware/pwkey/layouts.h").read_text(encoding="utf-8")
        self.assertEqual(current, gen_layouts.render(), "Spusti python3 tools/gen_layouts.py")

    def test_no_duplicate_keystrokes(self):
        for name, mapping in gen_layouts.LAYOUTS.items():
            seen = {}
            for ch, (key, flags) in mapping.items():
                sig = (key, flags & 0x0B)
                self.assertNotIn(sig, seen, f"{name}: {ch!r} a {seen.get(sig)!r} majú rovnakú klávesu")
                seen[sig] = ch


class TestFirmware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_sim()

    def test_boot_and_ping(self):
        serial, _, _ = run_sim("PING")
        self.assertEqual(serial, ["READY pwkey 1.2", "PONG pwkey 1.2"])

    def test_type_all_chars_every_layout(self):
        for layout in ("US", "SK", "CZ", "MACSK", "ALT"):
            with self.subTest(layout=layout):
                serial, reports, leak = run_sim(f"TYPE {layout} 1 20 {hexpw(ALL)}")
                self.assertEqual(serial[-1], "OK 95 NUMON" if layout == "ALT" else "OK 95")
                self.assertEqual(windows_decode(reports, layout), ALL + "\n")
                self.assertFalse(leak, "heslo zostalo v RAM")

    def test_realistic_passwords(self):
        for pw in ["Il1|lI1|O0o", "a^b`c~d'e\"f", "x7#Kq!vZ2&yP", "^^``"]:
            for layout in ("SK", "CZ", "US", "MACSK"):
                with self.subTest(pw=pw, layout=layout):
                    serial, reports, _ = run_sim(f"TYPE {layout} 0 10 {hexpw(pw)}")
                    self.assertEqual(serial[-1], f"OK {len(pw)}")
                    self.assertEqual(windows_decode(reports, layout), pw)

    def test_test_command(self):
        for layout in ("SK", "MACSK"):
            with self.subTest(layout=layout):
                serial, reports, _ = run_sim(f"TEST {layout} 15")
                self.assertEqual(serial[-1], "OK 95")
                self.assertEqual(windows_decode(reports, layout), ALL)

    def test_arm_and_button(self):
        serial, reports, leak = run_sim(f"ARM SK 1 20 {hexpw('Secr3t|l')}")
        self.assertEqual(serial[-1], "ARMED")
        self.assertEqual(windows_decode(reports, "SK"), "", "nesmie písať pred stlačením")
        serial, reports, leak = run_sim(f"ARM SK 1 20 {hexpw('Secr3t|l')}", "!BUTTON")
        self.assertEqual(serial[-1], "OK 8")
        self.assertEqual(windows_decode(reports, "SK"), "Secr3t|l\n")
        self.assertFalse(leak)

    def test_cancel(self):
        serial, _, leak = run_sim(f"ARM SK 0 20 {hexpw('abcd')}", "CANCEL", "!BUTTON")
        self.assertEqual(serial[-1], "CANCELLED")
        self.assertFalse(leak)

    def test_errors(self):
        cases = {
            "TYPE XX 0 20 6162": "ERR bad layout",
            "TYPE SK 2 20 6162": "ERR bad enter flag",
            "TYPE SK 0 1 6162": "ERR bad delay",
            "TYPE SK 0 20 616": "ERR bad hex length",
            "TYPE SK 0 20 zz": "ERR bad hex",
            "TYPE SK 0 20 610a": "ERR non-printable char",
            f"TYPE SK 0 20 {'61' * 201}": "ERR password too long",
            "TYPE SK 0 20": "ERR missing password",
            "HELLO": "ERR unknown command",
            "X" * 600: "ERR line too long",
        }
        for cmd, expected in cases.items():
            with self.subTest(cmd=cmd[:30]):
                serial, reports, leak = run_sim(cmd)
                self.assertEqual(serial[-1], expected)
                self.assertEqual(windows_decode(reports, "SK"), "")
                self.assertFalse(leak)

    def test_caps_lock_turned_off(self):
        for layout in ("MACSK", "SK"):
            with self.subTest(layout=layout):
                serial, reports, leak = run_sim("!CAPS", f"TYPE {layout} 1 20 {hexpw('Ab6|lI')}")
                self.assertEqual(serial[-1], "OK 6 CAPSOFF")
                self.assertEqual(windows_decode(reports, layout, caps=True), "Ab6|lI\n")
                self.assertEqual(run_sim.leds & 0x02, 0, "Caps Lock má zostať vypnutý")
                self.assertFalse(leak)

    def test_caps_lock_off_untouched(self):
        serial, reports, _ = run_sim(f"TYPE MACSK 0 20 {hexpw('Ab6|')}")
        self.assertEqual(serial[-1], "OK 4")
        self.assertNotIn(0x39, [k for _, keys in reports for k in keys])

    def test_caps_lock_stuck_aborts(self):
        serial, reports, leak = run_sim("!CAPS", "!STUCK", f"TYPE MACSK 0 20 {hexpw('Ab6|')}")
        self.assertEqual(serial[-1], "ERR caps lock is on and could not be turned off")
        typed = [k for _, keys in reports for k in keys if k not in (0, 0x39)]
        self.assertEqual(typed, [], "heslo sa nesmie napísať")
        self.assertFalse(leak)

    def test_leds_unknown(self):
        serial, reports, _ = run_sim("!NOLEDS", f"TYPE MACSK 0 20 {hexpw('Ab6|')}")
        self.assertEqual(serial[-1], "OK 4 NOLEDS")
        self.assertEqual(windows_decode(reports, "MACSK"), "Ab6|")

    def test_alt_numlock(self):
        serial, reports, _ = run_sim("!NUMON", f"TYPE ALT 0 20 {hexpw('Ab6|')}")
        self.assertEqual(serial[-1], "OK 4")
        self.assertEqual(windows_decode(reports, "ALT", num=True), "Ab6|")

    def test_arm_with_caps(self):
        serial, reports, leak = run_sim("!CAPS", f"ARM MACSK 0 20 {hexpw('Ab6|')}", "!BUTTON")
        self.assertEqual(serial[-1], "OK 4 CAPSOFF")
        self.assertEqual(windows_decode(reports, "MACSK", caps=True), "Ab6|")
        self.assertFalse(leak)

    def test_user_tab_password(self):
        for layout in ("MACSK", "SK", "ALT"):
            with self.subTest(layout=layout):
                text = "admin\tAb6|lI"
                serial, reports, leak = run_sim("!NUMON", f"TYPE {layout} 1 20 {hexpw(text)}")
                self.assertEqual(serial[-1], "OK 12")
                self.assertEqual(windows_decode(reports, layout, num=True), text + "\n")
                self.assertFalse(leak)

    def test_no_host(self):
        serial, reports, leak = run_sim("!NOHOST", f"TYPE SK 0 20 {hexpw('abcd')}")
        self.assertTrue(serial[-1].startswith("ERR target PC not connected"))
        self.assertEqual(windows_decode(reports, "SK"), "")
        self.assertFalse(leak)


class TestMacScript(unittest.TestCase):
    def test_validate(self):
        pwkey.validate("Ab1|lI0O#")
        for bad in ["", "abc", "a" * 129, "heslo s medzerou", "žltý1234", "ab\ncd"]:
            with self.subTest(bad=bad), self.assertRaises(pwkey.PwkeyError):
                pwkey.validate(bad)
        pwkey.validate("heslo s medzerou", allow_space=True)

    def test_build_command(self):
        self.assertEqual(pwkey.build_command("Ab|1", "SK", True, 20, False), "TYPE SK 1 20 41627c31")
        self.assertEqual(pwkey.build_command("Ab|1", "US", False, 30, True), "ARM US 0 30 41627c31")
        self.assertEqual(pwkey.build_command("Ab|1", "MACSK", True, 20, False, "adm"),
                         "TYPE MACSK 1 20 61646d0941627c31")

    def test_validate_user(self):
        pwkey.validate_user("admin")
        pwkey.validate_user("IT Admin")
        for bad in ["", "a" * 65, "ad\tmin", "žofia"]:
            with self.subTest(bad=bad), self.assertRaises(pwkey.PwkeyError):
                pwkey.validate_user(bad)

    def test_lock_notes(self):
        self.assertEqual(pwkey.lock_notes("OK 12"), "")
        self.assertIn("Caps Lock bol zapnutý", pwkey.lock_notes("OK 12 CAPSOFF"))
        self.assertIn("nehlási stav Caps Lock", pwkey.lock_notes("OK 12 NOLEDS"))

    def test_spell(self):
        out = pwkey.spell("lI|1")
        self.assertIn("malé L", out)
        self.assertIn("veľké i", out)
        self.assertIn("zvislá čiara", out)
        self.assertIn("jednotka", out)

    def test_end_to_end_over_pty(self):
        master, slave = os.openpty()
        slave_path = os.ttyname(slave)
        received = []

        def fake_arduino():
            buf = b""
            while True:
                try:
                    chunk = os.read(master, 1024)
                except OSError:
                    return
                if not chunk:
                    return
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.decode().strip()
                    received.append(line)
                    if line == "PING":
                        os.write(master, b"PONG pwkey 1.0\r\n")
                    elif line.startswith("TYPE"):
                        n = len(bytes.fromhex(line.split()[4]))
                        os.write(master, f"OK {n}\r\n".encode())
                        return

        t = threading.Thread(target=fake_arduino, daemon=True)
        t.start()
        res = subprocess.run(
            [sys.executable, str(ROOT / "mac/pwkey.py"), "--stdin", "-p", slave_path, "-l", "cz", "-e", "-u", "admin"],
            input="  Il1|O0#x\n", capture_output=True, text=True, timeout=20)
        t.join(2)
        os.close(slave)
        os.close(master)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Meno „admin“ + Tab + heslo napísané (8 znakov hesla, CZ, Enter)", res.stdout)
        self.assertNotIn("Il1|O0#x", res.stdout + res.stderr, "heslo sa nesmie vypisovať")
        self.assertEqual(received[-1], "TYPE CZ 1 20 " + b"admin\tIl1|O0#x".hex())

    def test_serve_mode_for_app(self):
        """pwkey.app: port ostane otvorený, viac odoslaní po sebe, chyby nič nerozbijú."""
        import io, json
        master, slave = os.openpty()
        slave_path = os.ttyname(slave)
        received = []

        def fake_arduino():
            buf = b""
            while True:
                try:
                    chunk = os.read(master, 1024)
                except OSError:
                    return
                if not chunk:
                    return
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.decode().strip()
                    received.append(line)
                    if line == "PING":
                        os.write(master, b"PONG pwkey 1.2\r\n")
                    elif line.startswith("TYPE"):
                        n = len(bytes.fromhex(line.split()[4]))
                        os.write(master, f"OK {n} CAPSOFF\r\n".encode())

        t = threading.Thread(target=fake_arduino, daemon=True)
        t.start()
        PW = "Il1|O0#x"
        reqs = [
            {"op": "status", "id": 1},
            {"op": "type", "user": "admin", "pw": " Il1|O0#x\n", "layout": "MACSK"},  # predvolené Tab, Enter
            {"op": "type", "user": "", "pw": PW, "layout": "macsk", "end": "none"},
            {"op": "type", "user": "", "pw": "", "layout": "MACSK"},
            {"op": "type", "user": "žofia", "pw": PW},
            {"op": "type", "pw": PW, "layout": "XX"},
            {"op": "nonsense"},
            {"op": "type", "user": "admin", "end": "tab"},                       # len meno + Tab
            {"op": "type", "user": "admin", "pw": PW, "sep": "enter", "end": "none"},
            {"op": "type", "user": "admin", "pw": PW, "sep": "none", "end": "tab", "layout": "SK"},
            {"op": "type", "user": "admin", "pw": PW, "sep": "space"},
        ]
        out = io.StringIO()
        pwkey.serve(slave_path, io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\nnot json\n"), out)
        os.close(slave)
        os.close(master)
        t.join(2)
        resp = [json.loads(l) for l in out.getvalue().splitlines()]
        self.assertEqual(len(resp), len(reqs) + 1)
        self.assertTrue(resp[0]["ok"] and resp[0]["connected"] and resp[0]["id"] == 1, resp[0])
        self.assertEqual(resp[0]["fw"], "1.2", "okno potrebuje verziu firmvéru")
        self.assertTrue(resp[1]["ok"], resp[1])
        self.assertIn("Napísané: meno „admin“ + Tab + heslo (8 znakov) + Enter.", resp[1]["msg"])
        self.assertIn("Caps Lock bol zapnutý", resp[1]["msg"])
        self.assertTrue(resp[2]["msg"].startswith("Napísané: heslo (8 znakov)."), resp[2])
        self.assertEqual(resp[3]["error"], "Zadaj meno alebo heslo.")
        self.assertIn("Meno používateľa", resp[4]["error"])
        self.assertIn("Neznáme rozloženie", resp[5]["error"])
        self.assertFalse(resp[6]["ok"])
        self.assertTrue(resp[7]["msg"].startswith("Napísané: meno „admin“ + Tab."), resp[7])
        self.assertTrue(resp[8]["msg"].startswith("Napísané: meno „admin“ + Enter + heslo (8 znakov)."), resp[8])
        self.assertTrue(resp[9]["msg"].startswith("Napísané: meno „admin“ + heslo (8 znakov) + Tab, rozloženie SK."), resp[9])
        self.assertIn("oddeľovač", resp[10]["error"])
        self.assertIn("Interná chyba", resp[11]["error"])
        for r in resp:
            self.assertNotIn(PW, json.dumps(r), "heslo sa nesmie vracať")
        h = lambda t: t.encode().hex()
        types = [l for l in received if l.startswith("TYPE")]
        self.assertEqual(types, [
            "TYPE MACSK 1 20 " + h("admin\t" + PW),
            "TYPE MACSK 0 20 " + h(PW),
            "TYPE MACSK 0 20 " + h("admin\t"),
            "TYPE MACSK 1 20 " + h("admin"),        # Enter medzi poľami = dva príkazy
            "TYPE MACSK 0 20 " + h(PW),
            "TYPE SK 0 20 " + h("admin" + PW + "\t"),
        ])
        # spojenie ostalo otvorené po celý čas (chyby ho nezavreli)
        self.assertTrue(all(r.get("connected") for r in resp), resp)

    def test_text_chunks(self):
        """Dlhý / viacriadkový príkaz: riadky končia Enterom, dlhé riadky po kúskoch <= 150."""
        c = pwkey.text_chunks("ls -la\r\n\n  cd /tmp && echo \"a|b\"\n", True)
        self.assertEqual(c, [("ls -la", True), ('  cd /tmp && echo "a|b"', True)])
        self.assertEqual(pwkey.text_chunks("echo hi", False), [("echo hi", False)])
        long = "".join(chr(0x21 + i % 94) for i in range(400))
        c = pwkey.text_chunks(long + "\nwhoami", False)
        self.assertEqual("".join(t for t, _ in c[:-1]), long)
        self.assertTrue(all(len(t) <= pwkey.TEXT_PIECE for t, _ in c))
        self.assertEqual([e for _, e in c], [False, False, True, False])
        for bad in ["", "\n\n", "echo „x“", "x" * (pwkey.MAX_TEXT + 1)]:
            with self.subTest(bad=bad[:20]), self.assertRaises(pwkey.PwkeyError):
                pwkey.text_chunks(bad, True)

    def test_serve_text_op(self):
        import io, json
        master, slave = os.openpty()
        received = []

        def fake_arduino():
            buf = b""
            while True:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    return
                if not chunk:
                    return
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.decode().strip()
                    received.append(line)
                    if line == "PING":
                        os.write(master, b"PONG pwkey 1.2\r\n")
                    elif line.startswith("TYPE"):
                        os.write(master, f"OK {len(bytes.fromhex(line.split()[4]))}\r\n".encode())

        t = threading.Thread(target=fake_arduino, daemon=True)
        t.start()
        cmd = "sudo softwareupdate -l\n" + "echo " + "x" * 200
        reqs = [{"op": "text", "text": cmd, "enter": True}, {"op": "text", "text": "echo ž"},
                {"op": "text", "text": "echo hi", "lang": "en"},
                {"op": "type", "user": "admin", "pw": "Il1|O0#x", "lang": "en", "layout": "SK"},
                {"op": "text", "text": "echo ž", "lang": "en"},
                {"op": "status", "lang": "en"},
                {"op": "text", "text": "echo hi"}]
        out = io.StringIO()
        pwkey.serve(os.ttyname(slave), io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n"), out)
        os.close(slave)
        os.close(master)
        t.join(2)
        resp = [json.loads(l) for l in out.getvalue().splitlines()]
        self.assertEqual(resp[0]["msg"], "Napísané: text (2 riadky, 227 znakov) + Enter.")
        self.assertIn("nedá napísať", resp[1]["error"])
        self.assertEqual(resp[2]["msg"], "Typed: text (1 line, 7 characters) + Enter.")
        self.assertEqual(resp[3]["msg"], "Typed: user “admin” + Tab + password (8 characters) + Enter, layout SK.")
        self.assertIn("cannot be typed", resp[4]["error"])
        self.assertTrue(resp[5]["msg"].startswith("Arduino connected"), resp[5])
        self.assertEqual(resp[6]["msg"], "Napísané: text (1 riadok, 7 znakov) + Enter.")  # bez lang = slovensky
        typed = [l.split() for l in received if l.startswith("TYPE")][:3]
        self.assertEqual("".join(bytes.fromhex(x[4]).decode() for x in typed), cmd.replace("\n", ""))
        self.assertEqual([x[2] for x in typed], ["1", "0", "1"])
        self.assertTrue(all(len(l) < 2 * 200 + 48 for l in received), "riadok sa musí zmestiť do firmvéru")

    def test_flash_firmware_with_fake_arduino_cli(self):
        """Nahratie firmvéru: nájde Due, skompiluje, nahrá, overí verziu (arduino-cli je falošný)."""
        import io, json, tempfile, textwrap
        master, slave = os.openpty()
        port = os.ttyname(slave)

        def fake_arduino():
            buf = b""
            while True:
                try:
                    chunk = os.read(master, 1024)
                except OSError:
                    return
                if not chunk:
                    return
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if line.strip() == b"PING":
                        os.write(master, b"PONG pwkey 1.2\r\n")

        threading.Thread(target=fake_arduino, daemon=True).start()
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "calls.log"
            cli = Path(tmp) / "arduino-cli"
            cli.write_text(textwrap.dedent(f"""\
                #!{sys.executable}
                import json, os, sys
                a = [x for x in sys.argv[1:]]
                open({str(log)!r}, "a").write(" ".join(a) + "\\n")
                sam = os.path.exists({str(Path(tmp) / "sam")!r})
                if "core" in a and "list" in a:
                    plat = [{{"id": "arduino:avr", "installed_version": "1.8.6"}}]
                    if sam:
                        plat.append({{"id": "arduino:sam", "installed_version": "1.6.12"}})
                    print(json.dumps({{"platforms": plat}}))
                elif "core" in a and "install" in a:
                    open({str(Path(tmp) / "sam")!r}, "w").close()
                elif "board" in a:
                    # bez balíka SAM arduino-cli Due nepozná (žiadne fqbn), len VID/PID
                    due = {{"port": {{"address": {port!r},
                                      "properties": {{"vid": "0x2341", "pid": "0x003D"}}}}}}
                    if sam:
                        due["matching_boards"] = [{{"fqbn": "arduino:sam:arduino_due_x_dbg"}}]
                    print(json.dumps({{"detected_ports": [
                        {{"port": {{"address": "/dev/cu.Bluetooth", "properties": {{}}}}}}, due]}}))
                elif "compile" in a and os.environ.get("FAKE_COMPILE_FAIL"):
                    print("pwkey.ino:1: error: boom"); sys.exit(1)
                """))
            cli.chmod(0o755)
            env = {"PWKEY_ARDUINO_CLI": str(cli)}
            with mock.patch.dict(os.environ, env):
                got = pwkey.flash_firmware(ROOT / "firmware/pwkey")
                self.assertEqual(got, (port, "1.2"))
                calls = log.read_text()
                # čerstvé Arduino IDE: najprv sa doinštaluje balík SAM, až potom hľadá Due
                self.assertLess(calls.index("core install arduino:sam"), calls.index("board list"))
                self.assertIn("compile --fqbn arduino:sam:arduino_due_x_dbg", calls)
                self.assertIn(f"upload --fqbn arduino:sam:arduino_due_x_dbg -p {port}", calls)

                out = io.StringIO()
                req = {"op": "flash", "source": str(ROOT / "firmware/pwkey"), "lang": "en"}
                pwkey.serve(None, io.StringIO(json.dumps(req) + "\n"), out)
                resp = json.loads(out.getvalue())
                self.assertTrue(resp["ok"], resp)
                self.assertEqual(resp["fw"], "1.2")
                self.assertEqual(resp["msg"], "Firmware 1.2 uploaded to the Arduino.")
                self.assertEqual(log.read_text().count("core install"), 1)  # druhýkrát už nie

                os.environ["FAKE_COMPILE_FAIL"] = "1"
                with self.assertRaises(pwkey.PwkeyError) as cm:
                    pwkey.flash_firmware(ROOT / "firmware/pwkey")
                self.assertIn("boom", str(cm.exception))
                self.assertNotIn("upload", log.read_text().splitlines()[-1])
        os.close(slave)
        os.close(master)

    def test_port_is_exclusive(self):
        """Obsadený port (TIOCEXCL, okno pwkey) -> zrozumiteľná chyba.

        Pseudo-terminál TIOCEXCL ignoruje, preto sa EBUSY simuluje; na /dev/cu.usbmodem
        Due overené ručne."""
        import errno
        from unittest import mock
        with mock.patch.object(pwkey.os, "open", side_effect=OSError(errno.EBUSY, "Resource busy")):
            with self.assertRaises(pwkey.PwkeyError) as cm:
                pwkey.SerialPort("/dev/cu.usbmodemX")
        self.assertIn("iný program", str(cm.exception))



@unittest.skipIf(os.environ.get("GITHUB_ACTIONS") or sys.platform != "darwin",
                 "kľúčenka macOS – len lokálne na Macu")
class VaultTest(unittest.TestCase):
    def test_vault_keychain(self):
        """Uloženie, prepísanie, zoznam, načítanie a expirácia hesiel v Keychain (služba pwkey-test)."""
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "vault_test"
            main = Path(d) / "main.swift"  # kód na najvyššej úrovni smie byť len v main.swift
            main.write_text((ROOT / "tests/vault_test.swift").read_text(encoding="utf-8"), encoding="utf-8")
            subprocess.run(["swiftc", "-swift-version", "5", str(ROOT / "mac/app/Vault.swift"),
                            str(main), "-o", str(exe)],
                           check=True, capture_output=True, timeout=300)
            res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("vault ok", res.stdout)

if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        SIM.unlink(missing_ok=True)
