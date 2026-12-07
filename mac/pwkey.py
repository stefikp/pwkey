#!/usr/bin/env python3
"""pwkey – pošle heslo zo schránky Macu do Arduino Due, ktoré ho napíše ako USB klávesnica.

Použitie:
    pwkey.py                 # heslo zo schránky -> napísať (Mac, slovenská klávesnica)
    pwkey.py --enter         # ... a stlačiť Enter
    pwkey.py -u admin -e     # napíše meno "admin", Tab, heslo, Enter
    pwkey.py -l SK           # cieľ je Windows so slovenskou klávesnicou
    pwkey.py --arm           # napíše sa až po stlačení tlačidla na Arduine
    pwkey.py --spell         # len vypíše heslo s názvami zameniteľných znakov
    pwkey.py --test          # napíše na cieľovom PC všetky ASCII znaky (overenie rozloženia)
    pwkey.py --ping          # overí spojenie s Arduinom
    pwkey.py --flash         # skompiluje a nahrá firmvér do Arduina (cez arduino-cli z Arduino IDE)
    pwkey.py --serve         # pomocný proces pre okno pwkey.app (JSON riadky na stdin/stdout)

Bez externých závislostí (len štandardná knižnica Pythonu, macOS).
Predvolené hodnoty sa dajú nastaviť premennými PWKEY_LAYOUT, PWKEY_PORT,
PWKEY_DELAY, PWKEY_ENTER=1, PWKEY_USER.
"""
import argparse
import errno
import fcntl
import glob
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
import select
import subprocess
import sys
import termios
import time
import tty

BAUD = termios.B115200  # NIKDY nie 1200 baud – otvorenie Due na 1200 vymaže jeho flash!
LAYOUTS = ("MACSK", "SK", "US", "CZ", "ALT")
MIN_LEN, MAX_LEN = 4, 128

NAMES = {
    "l": "malé L", "I": "veľké i", "i": "malé i", "|": "zvislá čiara", "1": "jednotka",
    "!": "výkričník", "O": "veľké O", "o": "malé o", "0": "nula",
    "`": "spätný apostrof", "'": "apostrof", '"': "úvodzovky",
    ",": "čiarka", ".": "bodka", ";": "bodkočiarka", ":": "dvojbodka", "-": "pomlčka",
    "_": "podčiarkovník", "~": "vlnovka", "^": "strieška", " ": "MEDZERA",
}


class PwkeyError(Exception):
    pass


LANG = "sk"  # jazyk hlásení; okno pwkey.app posiela "en" alebo "sk" v každej požiadavke


def tr(sk, en):
    """Hlásenie v aktuálnom jazyku (terminál je po slovensky, okno predvolene anglicky)."""
    return en if LANG == "en" else sk


# --------------------------------------------------------------------------- serial

class SerialPort:
    """Minimalistický serial port cez termios (bez pyserial)."""

    def __init__(self, path):
        self.path = path
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except OSError as exc:
            if exc.errno == errno.EBUSY:
                raise PwkeyError(tr("Port používa iný program (otvorené okno pwkey alebo Arduino IDE).",
                                  "The port is in use by another program (pwkey window or Arduino IDE)."))
            raise
        try:
            # výhradný prístup: kým je port otvorený, iný program ho neotvorí
            fcntl.ioctl(self.fd, termios.TIOCEXCL)
            tty.setraw(self.fd)
            attrs = termios.tcgetattr(self.fd)
            attrs[2] |= termios.CLOCAL | termios.CREAD
            attrs[4] = attrs[5] = BAUD
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
            termios.tcflush(self.fd, termios.TCIOFLUSH)
        except Exception:
            os.close(self.fd)
            raise
        self.buf = b""
        self.fw = None  # verzia firmvéru z odpovede PONG

    def close(self):
        os.close(self.fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def write_line(self, text):
        data = (text + "\n").encode("ascii")
        while data:
            _, w, _ = select.select([], [self.fd], [], 2)
            if not w:
                raise PwkeyError(tr("Zápis do Arduina zlyhal (timeout).", "Writing to the Arduino timed out."))
            data = data[os.write(self.fd, data):]

    def read_line(self, timeout):
        deadline = time.monotonic() + timeout
        while b"\n" not in self.buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            r, _, _ = select.select([self.fd], [], [], remaining)
            if r:
                try:
                    chunk = os.read(self.fd, 256)
                except BlockingIOError:
                    continue
                if not chunk:
                    raise PwkeyError(tr("Arduino sa odpojilo.", "The Arduino was disconnected."))
                self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("ascii", "replace").strip()

    def expect(self, prefixes, timeout):
        """Číta riadky, kým nepríde riadok začínajúci jedným z prefixov (alebo ERR)."""
        deadline = time.monotonic() + timeout
        while True:
            line = self.read_line(max(0.0, deadline - time.monotonic()))
            if line is None:
                return None
            if line.startswith("ERR"):
                raise PwkeyError(tr("Arduino hlási chybu: ", "Arduino reports an error: ") + line[4:])
            if any(line.startswith(p) for p in prefixes):
                return line


def connect(path):
    """Otvorí port a overí, že na ňom beží pwkey firmware.

    Otvorenie Programming portu Due zvyčajne Arduino reštartuje, preto čakáme
    na READY a potom pošleme PING (funguje aj vtedy, keď k reštartu nedôjde).
    """
    port = SerialPort(path)
    try:
        port.expect(["READY"], 2.5)
        for _ in range(3):
            port.write_line("PING")
            pong = port.expect(["PONG pwkey"], 1.5)
            if pong:
                port.fw = pong.split()[2] if len(pong.split()) > 2 else None
                return port
        raise PwkeyError(tr(f"Na {path} neodpovedá pwkey firmware.", f"No pwkey firmware responds on {path}."))
    except Exception:
        port.close()
        raise


def find_port(explicit):
    if explicit:
        return connect(explicit)
    candidates = sorted(glob.glob("/dev/cu.usbmodem*"))
    if not candidates:
        raise PwkeyError(tr("Arduino Due sa nenašlo. Je jeho Programming port pripojený do Macu?",
                          "Arduino Due not found. Is its Programming port connected to this Mac?"))
    errors = []
    for path in candidates:
        try:
            return connect(path)
        except (PwkeyError, OSError) as exc:
            errors.append(f"{path}: {exc}")
    raise PwkeyError(tr("Žiadny port neodpovedal:", "No port responded:") + "\n  " + "\n  ".join(errors))


# --------------------------------------------------------------------------- schránka

def _utf8_env():
    return {**os.environ, "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8"}


def read_clipboard():
    out = subprocess.run(["pbpaste", "-Prefer", "txt"], capture_output=True, env=_utf8_env())
    return out.stdout.decode("utf-8", "replace")


def clear_clipboard_if(expected_raw):
    """Vymaže schránku, ak v nej stále je heslo (nechceme zmazať niečo novšie)."""
    if read_clipboard() == expected_raw:
        subprocess.run(["pbcopy"], input=b"", env=_utf8_env())


def validate(pw, allow_space=False, what="Text v schránke"):
    if not pw:
        raise PwkeyError("Schránka je prázdna." if what == "Text v schránke" else tr("Zadaj heslo.", "Enter a password."))
    for i, ch in enumerate(pw, 1):
        if not (0x20 <= ord(ch) <= 0x7E):
            raise PwkeyError(tr(f"Znak č. {i} ({ch!r}) nie je obyčajný ASCII znak, nedá sa napísať.",
                             f"Character #{i} ({ch!r}) is not plain ASCII and cannot be typed."))
    if not (MIN_LEN <= len(pw) <= MAX_LEN):
        raise PwkeyError(tr(f"{what} má {len(pw)} znakov, nevyzerá ako heslo "
                            f"(povolené {MIN_LEN}–{MAX_LEN}).",
                            f"The password has {len(pw)} characters (allowed {MIN_LEN}–{MAX_LEN})."))
    if " " in pw and not allow_space:
        raise PwkeyError(f"{what} obsahuje medzeru, nevyzerá ako heslo. "
                         "Ak to naozaj je heslo, použi --allow-space.")


def char_name(ch):
    if ch in NAMES:
        return NAMES[ch]
    if ch.isalpha():
        return ("veľké " if ch.isupper() else "malé ") + ch.upper()
    if ch.isdigit():
        return "číslica"
    return "symbol"


def spell(pw):
    return "\n".join(f"{i:3}.  {ch}   {char_name(ch)}" for i, ch in enumerate(pw, 1))


def notify(message, enabled):
    if not enabled:
        return
    safe = message.replace("\\", "/").replace('"', "'")
    subprocess.run(["osascript", "-e", f'display notification "{safe}" with title "pwkey"'],
                   capture_output=True)


def lock_notes(ok_line):
    """Doplňujúce informácie z odpovede 'OK n [CAPSOFF] [NUMON] [NOLEDS]'."""
    tokens = ok_line.split()[2:]
    notes = []
    if "CAPSOFF" in tokens:
        notes.append(tr("Caps Lock bol zapnutý, vypol som ho.", "Caps Lock was on, turned it off."))
    if "NUMON" in tokens:
        notes.append(tr("NumLock bol vypnutý, zapol som ho.", "Num Lock was off, turned it on."))
    if "NOLEDS" in tokens:
        notes.append(tr("Počítač nehlási stav Caps Lock, nemohol som ho skontrolovať.",
                        "The computer does not report Caps Lock state, could not check it."))
    return (" " + " ".join(notes)) if notes else ""


def validate_user(user):
    if not 1 <= len(user) <= 64:
        raise PwkeyError(tr("Meno používateľa musí mať 1–64 znakov.", "The user name must have 1–64 characters."))
    for ch in user:
        if not 0x20 <= ord(ch) <= 0x7E:
            raise PwkeyError(tr(f"Meno používateľa obsahuje znak {ch!r}, ktorý sa nedá napísať.",
                             f"The user name contains {ch!r}, which cannot be typed."))


def build_command(pw, layout, enter, delay, arm, user=None):
    """Príkaz pre Arduino. S menom: meno <Tab> heslo."""
    text = f"{user}\t{pw}" if user else pw
    cmd = "ARM" if arm else "TYPE"
    return f"{cmd} {layout} {1 if enter else 0} {delay} {text.encode('ascii').hex()}"


def type_timeout(pw, user, layout, delay):
    taps_per_char = 6 if layout == "ALT" else 4
    n_chars = len(pw) + (len(user) + 1 if user else 0)
    return 12 + n_chars * taps_per_char * delay * 2 / 1000


def done_message(pw, user, layout, enter, ok_line):
    what = f"Meno „{user}“ + Tab + heslo" if user else "Heslo"
    msg = f"{what} napísané ({len(pw)} znakov hesla, {layout}{', Enter' if enter else ''})."
    return msg + lock_notes(ok_line)


# --------------------------------------------------------------------------- nahratie firmvéru

DUE_FQBN = "arduino:sam:arduino_due_x_dbg"  # Arduino Due (Programming Port)
ARDUINO_CLI_PATHS = [
    "/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli",
    "/opt/homebrew/bin/arduino-cli",
    "/usr/local/bin/arduino-cli",
]


def default_firmware_dir():
    return Path(__file__).resolve().parent.parent / "firmware" / "pwkey"


def firmware_version(src):
    """FW_VERSION zo zdrojáku firmvéru (napr. "1.2")."""
    m = re.search(r'#define\s+FW_VERSION\s+"([0-9.]+)"', (Path(src) / "pwkey.ino").read_text())
    return m.group(1) if m else None


def arduino_cli():
    """Príkaz arduino-cli (z Arduino IDE alebo Homebrew) aj s konfiguráciou Arduino IDE."""
    for path in [os.environ.get("PWKEY_ARDUINO_CLI")] + ARDUINO_CLI_PATHS + [shutil.which("arduino-cli")]:
        if path and os.access(path, os.X_OK):
            cmd = [path]
            cfg = Path.home() / ".arduinoIDE" / "arduino-cli.yaml"
            if cfg.exists():
                cmd += ["--config-file", str(cfg)]
            return cmd
    raise PwkeyError(tr("Nenašiel som arduino-cli. Nainštaluj Arduino IDE (arduino.cc/en/software).",
                        "arduino-cli not found. Install Arduino IDE (arduino.cc/en/software)."))


def _run(cmd, timeout):
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return res.returncode, (res.stdout + res.stderr).strip()


DUE_USB_ID = ("0x2341", "0x003d")  # Arduino Due Programming port (VID, PID)


def sam_core_installed(cli):
    code, out = _run(cli + ["core", "list", "--format", "json"], 60)
    if code:
        return False
    try:
        data = json.loads(out[out.find("{"):] or "{}")
    except ValueError:
        return False
    return any(p.get("id") == "arduino:sam" and p.get("installed_version")
               for p in data.get("platforms", []))


def ensure_sam_core(cli, log=lambda msg: None):
    """Doinštaluje Arduino SAM Boards (balík pre Due), ak v Arduino IDE ešte nie je.
    Bez neho arduino-cli Due nespozná ani neskompiluje."""
    if sam_core_installed(cli):
        return
    log(tr("Inštalujem Arduino SAM Boards (len prvýkrát, pár minút)…",
           "Installing Arduino SAM Boards (first time only, a few minutes)…"))
    _run(cli + ["core", "update-index"], 300)
    code, out = _run(cli + ["core", "install", "arduino:sam"], 900)
    if code:
        raise PwkeyError(tr("Nepodarilo sa nainštalovať Arduino SAM Boards:",
                            "Could not install Arduino SAM Boards:") + "\n" + "\n".join(out.splitlines()[-6:]))


def due_port(cli, hint=None):
    """Port Programming portu Due podľa USB VID/PID (funguje aj s prázdnym Arduinom)."""
    code, out = _run(cli + ["board", "list", "--format", "json"], 60)
    ports = []
    if code == 0:
        data = json.loads(out[out.find("{"):] or "{}")
        for entry in data.get("detected_ports", []):
            props = entry.get("port", {}).get("properties") or {}
            usb_id = (str(props.get("vid", "")).lower(), str(props.get("pid", "")).lower())
            if usb_id == DUE_USB_ID or any(b.get("fqbn") == DUE_FQBN for b in entry.get("matching_boards", [])):
                ports.append(entry["port"]["address"])
    if hint in ports or (not ports and hint and os.path.exists(hint)):
        return hint
    if ports:
        return ports[0]
    raise PwkeyError(tr("Arduino Due sa nenašlo. Je jeho Programming port pripojený do Macu?",
                        "Arduino Due not found. Is its Programming port connected to this Mac?"))


def flash_firmware(src=None, hint=None, log=lambda msg: None):
    """Skompiluje a nahrá firmvér. Vráti (port, verzia hlásená Arduinom).

    Nahrávanie Due najprv vymaže (arduino-cli to robí cez 1200 baud). Keď nahrávanie zlyhá,
    Arduino ostane prázdne, preto sa skúša dvakrát; znova spustiť sa dá kedykoľvek."""
    src = Path(src) if src else default_firmware_dir()
    if not (src / "pwkey.ino").exists():
        raise PwkeyError(tr(f"Nenašiel som firmvér v {src}.", f"Firmware source not found in {src}."))
    cli = arduino_cli()
    ensure_sam_core(cli, log)  # najprv balík pre Due, inak ho arduino-cli nespozná
    port = due_port(cli, hint)
    with tempfile.TemporaryDirectory(prefix="pwkey-fw-") as build:
        log(tr("Kompilujem firmvér…", "Compiling firmware…"))
        code, out = _run(cli + ["compile", "--fqbn", DUE_FQBN, "--build-path", build, str(src)], 600)
        if code:
            raise PwkeyError(tr("Kompilácia zlyhala:", "Compilation failed:") + "\n" + "\n".join(out.splitlines()[-6:]))
        for attempt in (1, 2):
            log(tr(f"Nahrávam do {port}…", f"Uploading to {port}…"))
            code, out = _run(cli + ["upload", "--fqbn", DUE_FQBN, "-p", port, "--input-dir", build], 180)
            if code == 0:
                break
            time.sleep(2)
            port = due_port(cli, port)
        else:
            raise PwkeyError(tr("Nahrávanie zlyhalo (skús znova):", "Upload failed (try again):")
                             + "\n" + "\n".join(out.splitlines()[-6:]))
    time.sleep(1.5)
    with connect(port) as p:
        return port, p.fw


# --------------------------------------------------------------------------- okno (--serve)

KEYS = {"tab": "Tab", "enter": "Enter", "none": ""}  # oddeľovač medzi poľami / kláves na konci


def plan_chunks(user, pw, sep="tab", end="enter"):
    """Čo poslať Arduinu: zoznam (text, enter). Enter medzi menom a heslom = dva príkazy,
    aby mal cieľový počítač po Enteri chvíľu čas (napr. prejsť na pole pre heslo)."""
    if sep not in KEYS or end not in KEYS:
        raise PwkeyError(tr("Neznámy oddeľovač alebo kláves na konci.", "Unknown separator or end key."))
    if user and pw:
        if sep == "enter":
            chunks = [[user, True], [pw, False]]
        else:
            chunks = [[user + ("\t" if sep == "tab" else "") + pw, False]]
    elif user or pw:
        chunks = [[user or pw, False]]
    else:
        raise PwkeyError(tr("Zadaj meno alebo heslo.", "Enter a user name or password."))
    if end == "enter":
        chunks[-1][1] = True
    elif end == "tab":
        chunks[-1][0] += "\t"
    return [tuple(c) for c in chunks]


def plural(n, one, few, many):
    return f"{n} {one if n == 1 else few if 1 < n < 5 else many}"


MAX_TEXT = 2000   # ~1–2 min písania
TEXT_PIECE = 150  # firmware prijme max. 200 znakov na príkaz


def text_chunks(text, enter):
    """Dlhý / viacriadkový text (napr. príkaz do Terminálu) -> zoznam (text, enter).
    Každý riadok končí Enterom, dlhý riadok sa pošle po kúskoch. Prázdne riadky sa vynechajú
    (firmware nevie poslať samotný Enter bez textu)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for i, ch in enumerate(text, 1):
        if ch not in "\n\t" and not 0x20 <= ord(ch) <= 0x7E:
            raise PwkeyError(tr(f"Znak č. {i} ({ch!r}) sa nedá napísať (len ASCII, bez diakritiky).",
                             f"Character #{i} ({ch!r}) cannot be typed (plain ASCII only)."))
    if len(text) > MAX_TEXT:
        raise PwkeyError(tr(f"Text má {len(text)} znakov, max. je {MAX_TEXT}.", f"The text has {len(text)} characters, the maximum is {MAX_TEXT}."))
    lines = [line for line in text.split("\n") if line]
    if not lines:
        raise PwkeyError(tr("Zadaj text.", "Enter some text."))
    chunks = []
    for li, line in enumerate(lines):
        pieces = [line[i:i + TEXT_PIECE] for i in range(0, len(line), TEXT_PIECE)]
        for pi, piece in enumerate(pieces):
            line_end = pi == len(pieces) - 1
            chunks.append((piece, line_end and (li < len(lines) - 1 or enter)))
    return chunks


def describe(user, pw, sep, end, layout):
    parts = []
    if user:
        parts.append(tr(f"meno „{user}“", f"user “{user}”"))
    if user and pw and KEYS[sep]:
        parts.append(KEYS[sep])
    if pw:
        parts.append(tr(f"heslo ({plural(len(pw), 'znak', 'znaky', 'znakov')})",
                        f"password ({plural(len(pw), 'character', 'characters', 'characters')})"))
    if KEYS[end]:
        parts.append(KEYS[end])
    where = "" if layout == "MACSK" else tr(f", rozloženie {layout}", f", layout {layout}")
    return tr("Napísané: ", "Typed: ") + " + ".join(parts) + where + "."

class Session:
    """Trvalé spojenie pre okno pwkey.app: port ostáva otvorený, Arduino sa nereštartuje."""

    def __init__(self, port_path=None):
        self.port_path = port_path
        self.port = None
        self.last_path = port_path

    def close(self):
        if self.port:
            try:
                self.port.close()
            except OSError:
                pass
            self.port = None

    def alive(self):
        if self.port is None:
            return False
        try:
            self.port.buf = b""
            self.port.write_line("PING")
            if self.port.expect(["PONG pwkey"], 1.0):
                return True
        except (PwkeyError, OSError):
            pass
        self.close()
        return False

    def ensure(self):
        if not self.alive():
            self.port = find_port(self.port_path)
            self.last_path = self.port.path
        return self.port

    def flash(self, req):
        self.close()  # arduino-cli potrebuje port pre seba
        port, fw = flash_firmware(req.get("source"), self.last_path)
        self.last_path = port
        ver = firmware_version(req.get("source") or default_firmware_dir())
        if ver and fw != ver:
            raise PwkeyError(tr(f"Nahrané, ale Arduino hlási verziu {fw} namiesto {ver}.",
                                f"Uploaded, but the Arduino reports version {fw} instead of {ver}."))
        return {"ok": True, "fw": fw,
                "msg": tr(f"Firmvér {fw} je nahratý v Arduine.", f"Firmware {fw} uploaded to the Arduino.")}

    def status(self):
        port = self.ensure()
        return {"ok": True, "msg": tr("Arduino pripojené", "Arduino connected") + f" ({os.path.basename(port.path)})",
                "fw": port.fw}

    def type(self, req):
        pw = str(req.get("pw") or "").strip()
        user = str(req.get("user") or "").strip()
        if pw:
            validate(pw, allow_space=True, what="Heslo")
        if user:
            validate_user(user)
        sep, end = str(req.get("sep", "tab")), str(req.get("end", "enter"))
        chunks = plan_chunks(user, pw, sep, end)
        layout = str(req.get("layout", "MACSK")).upper()
        if layout not in LAYOUTS:
            raise PwkeyError(tr(f"Neznáme rozloženie {layout}.", f"Unknown layout {layout}."))
        delay = int(req.get("delay", 20))
        notes = self.send_chunks(chunks, layout, delay)
        return {"ok": True, "msg": describe(user, pw, sep, end, layout) + notes}

    def text(self, req):
        layout = str(req.get("layout", "MACSK")).upper()
        if layout not in LAYOUTS:
            raise PwkeyError(tr(f"Neznáme rozloženie {layout}.", f"Unknown layout {layout}."))
        text = str(req.get("text") or "")
        enter = bool(req.get("enter", True))
        chunks = text_chunks(text, enter)
        notes = self.send_chunks(chunks, layout, int(req.get("delay", 20)))
        n_lines = sum(1 for _, e in chunks if e) + (0 if enter else 1)
        n_chars = sum(len(t) for t, _ in chunks)
        detail = tr(f"{plural(n_lines, 'riadok', 'riadky', 'riadkov')}, {plural(n_chars, 'znak', 'znaky', 'znakov')}",
                    f"{plural(n_lines, 'line', 'lines', 'lines')}, {plural(n_chars, 'character', 'characters', 'characters')}")
        msg = tr("Napísané: ", "Typed: ") + f"text ({detail})" + (" + Enter" if enter else "") + "."
        return {"ok": True, "msg": msg + notes}

    def send_chunks(self, chunks, layout, delay):
        """Pošle kúsky jeden po druhom; vráti poznámky o Caps Lock z prvého."""
        if not 5 <= delay <= 200:
            raise PwkeyError(tr("Oneskorenie musí byť 5–200 ms.", "The delay must be 5–200 ms."))
        port = self.ensure()
        notes = ""
        for i, (text, enter) in enumerate(chunks):
            if i and chunks[i - 1][1]:
                time.sleep(0.4)  # po Enteri nech sa cieľ stihne prepnúť (ďalšie pole, príkaz)
            port.write_line(build_command(text, layout, enter, delay, False))
            try:
                res = port.expect(["OK"], type_timeout(text, None, layout, delay))
            except OSError:
                self.close()
                raise
            if not res:
                self.close()
                raise PwkeyError(tr("Arduino nepotvrdilo, že text napísalo.", "The Arduino did not confirm typing."))
            if i == 0:
                notes = lock_notes(res)
        return notes


def serve(port_path=None, stdin=None, stdout=None):
    """Jeden JSON objekt na riadok: {"op": "status"} alebo {"op": "type", "pw": ..., ...}."""
    global LANG
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    sess = Session(port_path)
    try:
        for line in iter(stdin.readline, ""):
            if not line.strip():
                continue
            req = {}
            try:
                req = json.loads(line)
                LANG = "en" if req.get("lang", "sk") == "en" else "sk"
                op = req.get("op")
                if op == "status":
                    resp = sess.status()
                elif op == "type":
                    resp = sess.type(req)
                elif op == "text":
                    resp = sess.text(req)
                elif op == "flash":
                    resp = sess.flash(req)
                else:
                    resp = {"ok": False, "error": tr(f"Neznámy príkaz {op!r}.", f"Unknown command {op!r}.")}
            except PwkeyError as exc:
                resp = {"ok": False, "error": str(exc)}
            except OSError as exc:
                sess.close()
                resp = {"ok": False, "error": tr("Chyba portu: ", "Port error: ") + str(exc)}
            except Exception as exc:  # okno musí dostať odpoveď vždy
                resp = {"ok": False, "error": tr("Interná chyba: ", "Internal error: ") + repr(exc)}
            resp["connected"] = sess.port is not None
            if isinstance(req, dict) and "id" in req:
                resp["id"] = req["id"]
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()
    finally:
        sess.close()
        LANG = "sk"


# --------------------------------------------------------------------------- main

def parse_args(argv):
    env = os.environ
    p = argparse.ArgumentParser(description="Napíše heslo zo schránky cez Arduino Due (USB klávesnica).")
    p.add_argument("-l", "--layout", type=str.upper, choices=LAYOUTS,
                   default=env.get("PWKEY_LAYOUT", "MACSK").upper(),
                   help="rozloženie na CIEĽOVOM počítači: MACSK = Mac slovenská (predvolené), "
                        "SK/CZ/US = Windows, ALT = Windows Alt+Numpad kódy")
    p.add_argument("-e", "--enter", action="store_true", default=env.get("PWKEY_ENTER") == "1",
                   help="po hesle stlačiť Enter")
    p.add_argument("-d", "--delay", type=int, default=int(env.get("PWKEY_DELAY", "20")),
                   help="oneskorenie medzi stlačeniami v ms (5–200, predvolené 20)")
    p.add_argument("-u", "--user", default=env.get("PWKEY_USER") or None,
                   help="pred heslo napísať meno používateľa a Tab (napr. admin)")
    p.add_argument("--no-user", action="store_true", help="ignorovať PWKEY_USER a písať len heslo")
    p.add_argument("-p", "--port", default=env.get("PWKEY_PORT"), help="napr. /dev/cu.usbmodem14101")
    p.add_argument("--arm", action="store_true", help="napísať až po stlačení tlačidla na Arduine (pin 2)")
    p.add_argument("--keep", action="store_true", help="nemazať heslo zo schránky po odoslaní")
    p.add_argument("--allow-space", action="store_true", help="povoliť medzeru v hesle")
    p.add_argument("--stdin", action="store_true", help="čítať heslo zo stdin namiesto schránky")
    p.add_argument("--notify", action="store_true", help="zobraziť macOS notifikáciu (pre klávesovú skratku)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--spell", action="store_true", help="len vypísať heslo po znakoch s názvami")
    g.add_argument("--test", action="store_true", help="napísať všetky ASCII znaky (test rozloženia)")
    g.add_argument("--ping", action="store_true", help="len overiť spojenie s Arduinom")
    g.add_argument("--flash", action="store_true", help="skompilovať a nahrať firmvér do Arduina (arduino-cli)")
    g.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)  # pre pwkey.app
    a = p.parse_args(argv)
    if not 5 <= a.delay <= 200:
        p.error("--delay musí byť 5–200 ms")
    return a


def run(a):
    if a.serve:
        serve(a.port)
        return

    if a.flash:
        port, fw = flash_firmware(hint=a.port, log=print)
        print(f"Hotovo: firmvér {fw} nahratý ({port}).")
        return

    if a.ping:
        with find_port(a.port) as port:
            print(f"OK – pwkey firmware na {port.path}")
        return

    if a.test:
        print("Na cieľovom PC otvor Poznámkový blok a klikni doň. Má sa objaviť presne toto:")
        print("".join(chr(c) for c in range(0x20, 0x7F)))
        with find_port(a.port) as port:
            port.write_line(f"TEST {a.layout} {a.delay}")
            res = port.expect(["OK"], 30)
            if not res:
                raise PwkeyError("Arduino neodpovedalo.")
        print(f"Hotovo (rozloženie {a.layout}). Porovnaj text znak po znaku." + lock_notes(res))
        return

    raw = sys.stdin.read() if a.stdin else read_clipboard()
    pw = raw.strip()
    validate(pw, a.allow_space)

    if a.spell:
        print(spell(pw))
        return

    user = None if a.no_user else a.user
    if user:
        validate_user(user)
    line = build_command(pw, a.layout, a.enter, a.delay, a.arm, user)
    timeout = type_timeout(pw, user, a.layout, a.delay)

    with find_port(a.port) as port:
        port.write_line(line)
        del line
        if a.arm:
            if not port.expect(["ARMED"], 3):
                raise PwkeyError("Arduino neodpovedalo.")
            print("Pripravené: stlač tlačidlo na Arduine (max 60 s, Ctrl+C zruší)…")
            notify("Pripravené: stlač tlačidlo na Arduine", a.notify)
            try:
                res = port.expect(["OK", "TIMEOUT", "CANCELLED"], 65 + timeout)
            except KeyboardInterrupt:
                port.write_line("CANCEL")
                port.expect(["CANCELLED", "OK"], 2)
                raise PwkeyError("Zrušené.")
            if res is None or not res.startswith("OK"):
                raise PwkeyError("Heslo nebolo napísané (" + (res or "bez odpovede") + ").")
        else:
            res = port.expect(["OK"], timeout)
            if not res:
                raise PwkeyError("Arduino nepotvrdilo, že heslo napísalo.")

    if not a.keep and not a.stdin:
        clear_clipboard_if(raw)
    msg = done_message(pw, user, a.layout, a.enter, res)
    print(msg)
    notify(msg, a.notify)


def main(argv=None):
    a = parse_args(argv)
    try:
        run(a)
        return 0
    except PwkeyError as exc:
        print("CHYBA: " + str(exc), file=sys.stderr)
        notify("CHYBA: " + str(exc).splitlines()[0], a.notify)
        return 1
    except OSError as exc:
        print(f"CHYBA portu: {exc}", file=sys.stderr)
        notify(f"CHYBA portu: {exc}", a.notify)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
