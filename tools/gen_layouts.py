#!/usr/bin/env python3
"""Vygeneruje firmware/pwkey/layouts.h z definícií rozložení klávesnice nižšie.

Každé rozloženie popisuje, ako na CIEĽOVOM Windows PC napísať každý tlačiteľný
ASCII znak (0x20-0x7E): ktorú fyzickú klávesu stlačiť (pomenovanú podľa US
QWERTY popisu) a s akými modifikátormi.

Zdroj SK/CZ: Windows KBDSL.DLL / KBDCZ.DLL (kbdlayout.info).

Spustenie:  python3 tools/gen_layouts.py
"""
from pathlib import Path

SHIFT, ALTGR, DEAD, OPTION = 0x01, 0x02, 0x04, 0x08  # OPTION = ľavý Alt/Option (macOS)

# US popis fyzickej klávesy -> HID usage ID (USB HID Usage Tables, page 0x07)
US_KEY_USAGE = {
    **{c: 0x04 + i for i, c in enumerate("abcdefghijklmnopqrstuvwxyz")},
    **{c: 0x1E + i for i, c in enumerate("123456789")},
    "0": 0x27,
    "space": 0x2C, "-": 0x2D, "=": 0x2E, "[": 0x2F, "]": 0x30, "\\": 0x31,
    ";": 0x33, "'": 0x34, "`": 0x35, ",": 0x36, ".": 0x37, "/": 0x38,
    "ISO": 0x64,  # extra klávesa ISO klávesnice vľavo od Z/Y (scancode 0x56)
}

ASCII = [chr(c) for c in range(0x20, 0x7F)]


def us_layout():
    base = "`1234567890-=qwertyuiop[]\\asdfghjkl;'zxcvbnm,./"
    shifted = "~!@#$%^&*()_+QWERTYUIOP{}|ASDFGHJKL:\"ZXCVBNM<>?"
    m = {" ": ("space", 0)}
    for b, s in zip(base, shifted):
        m[b] = (b, 0)
        m[s] = (b, SHIFT)
    return m


def _qwertz_letters():
    """Písmená a číslice na SK/CZ QWERTZ (Y a Z prehodené oproti US)."""
    m = {}
    for c in "abcdefghijklmnopqrstuvwxyz":
        key = {"y": "z", "z": "y"}.get(c, c)
        m[c] = (key, 0)
        m[c.upper()] = (key, SHIFT)
    for d in "0123456789":
        m[d] = (d, SHIFT)  # na SK/CZ sú číslice cez Shift
    return m


def sk_layout():
    m = _qwertz_letters()
    m.update({
        " ": ("space", 0), "!": ("'", SHIFT), '"': (";", SHIFT),
        "#": ("x", ALTGR), "$": (";", ALTGR), "%": ("-", SHIFT),
        "&": ("ISO", 0), "'": ("p", ALTGR), "(": ("]", SHIFT),
        ")": ("\\", SHIFT), "*": ("ISO", SHIFT), "+": ("1", 0),
        ",": (",", 0), "-": ("/", 0), ".": (".", 0), "/": ("[", SHIFT),
        ":": (".", SHIFT), ";": ("`", 0), "<": (",", ALTGR), "=": ("-", 0),
        ">": (".", ALTGR), "?": (",", SHIFT), "@": ("v", ALTGR),
        "[": ("f", ALTGR), "\\": ("q", ALTGR), "]": ("g", ALTGR),
        "^": ("3", ALTGR | DEAD), "_": ("/", SHIFT), "`": ("7", ALTGR),
        "{": ("b", ALTGR), "|": ("w", ALTGR), "}": ("n", ALTGR),
        "~": ("1", ALTGR),
    })
    return m


def cz_layout():
    m = _qwertz_letters()
    m.update({
        " ": ("space", 0), "!": ("'", SHIFT), '"': (";", SHIFT),
        "#": ("x", ALTGR), "$": (";", ALTGR), "%": ("-", SHIFT),
        "&": ("c", ALTGR), "'": ("\\", SHIFT), "(": ("]", SHIFT),
        ")": ("]", 0), "*": ("/", ALTGR), "+": ("1", 0),
        ",": (",", 0), "-": ("/", 0), ".": (".", 0), "/": ("[", SHIFT),
        ":": (".", SHIFT), ";": ("`", 0), "<": (",", ALTGR), "=": ("-", 0),
        ">": ("z", ALTGR), "?": (",", SHIFT), "@": ("v", ALTGR),
        "[": ("f", ALTGR), "\\": ("ISO", 0), "]": ("g", ALTGR),
        "^": ("3", ALTGR | DEAD), "_": ("/", SHIFT), "`": ("7", ALTGR | DEAD),
        "{": ("b", ALTGR), "|": ("ISO", SHIFT), "}": ("n", ALTGR),
        "~": ("1", ALTGR),
    })
    return m


def macos_layout(json_name):
    """macOS rozloženie z výpisu tools/mac_layout_dump.py (zdroj: UCKeyTranslate).

    Pre každý znak vyberie najjednoduchšiu kombináciu: bez modifikátora < Shift
    < Option < Shift+Option. Mŕtvym klávesám a klávesám ISO / ` sa vyhne, ak sa
    dá. Tie dve macOS pri ISO klávesniciach niekedy vymieňa.
    """
    import json
    data = json.loads((Path(__file__).resolve().parent / json_name).read_text(encoding="utf-8"))
    cost_mods = {"none": (0, 0), "shift": (1, SHIFT), "opt": (2, OPTION), "shift+opt": (3, SHIFT | OPTION)}
    best = {}
    for key, row in data["keys"].items():
        for mname, (cost, flags) in cost_mods.items():
            kind, text = row[mname]
            if len(text) != 1 or not (0x20 <= ord(text) <= 0x7E):
                continue
            if key == "space" and mname != "none":
                continue
            c = cost + (10 if kind == "dead" else 0) + (5 if key in ("ISO", "`") else 0)
            if kind == "dead":
                flags |= DEAD
            if text not in best or c < best[text][0]:
                best[text] = (c, key, flags)
    return {ch: (key, flags) for ch, (_, key, flags) in best.items()}


LAYOUTS = {"US": us_layout(), "SK": sk_layout(), "CZ": cz_layout(),
           "MACSK": macos_layout("macos_slovak.json")}


def table(name, mapping):
    missing = [c for c in ASCII if c not in mapping]
    if missing:
        raise SystemExit(f"Rozloženie {name}: chýbajú znaky {missing!r}")
    rows = []
    for c in ASCII:
        key, flags = mapping[c]
        shown = "\\\\" if c == "\\" else c
        rows.append(f"  {{0x{US_KEY_USAGE[key]:02X}, 0x{flags:02X}}},  // '{shown}'")
    return (f"static const uint8_t LAYOUT_{name}[95][2] = {{\n"
            + "\n".join(rows) + "\n};\n")


def render():
    parts = [
        "// VYGENEROVANÉ súborom tools/gen_layouts.py - needitovať ručne.\n",
        "// Index = ASCII kód - 0x20. Hodnota = {HID usage, príznaky}.\n",
        "#pragma once\n#include <stdint.h>\n\n",
        f"#define KF_SHIFT 0x{SHIFT:02X}\n#define KF_ALTGR 0x{ALTGR:02X}\n"
        f"#define KF_DEAD  0x{DEAD:02X}\n#define KF_OPT   0x{OPTION:02X}\n\n",
    ]
    parts += [table(n, m) + "\n" for n, m in LAYOUTS.items()]
    return "".join(parts)


def main():
    out = Path(__file__).resolve().parent.parent / "firmware/pwkey/layouts.h"
    out.write_text(render(), encoding="utf-8")
    print(f"Zapísané: {out}")


if __name__ == "__main__":
    main()
