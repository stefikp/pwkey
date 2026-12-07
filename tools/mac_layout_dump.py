#!/usr/bin/env python3
"""Vypíše, čo píšu klávesy v macOS rozložení klávesnice (cez UCKeyTranslate).

Použitie:  python3 tools/mac_layout_dump.py [com.apple.keylayout.Slovak] [--json]

Výstup slúži ako zdroj pravdy pre macOS tabuľky v gen_layouts.py.
"""
import ctypes
import ctypes.util
import json
import sys

CF = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
HIT = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")

vp = ctypes.c_void_p
CF.CFStringCreateWithCString.restype = vp
CF.CFStringCreateWithCString.argtypes = [vp, ctypes.c_char_p, ctypes.c_uint32]
CF.CFDictionaryCreate.restype = vp
CF.CFDictionaryCreate.argtypes = [vp, ctypes.POINTER(vp), ctypes.POINTER(vp), ctypes.c_long, vp, vp]
CF.CFArrayGetCount.restype = ctypes.c_long
CF.CFArrayGetCount.argtypes = [vp]
CF.CFArrayGetValueAtIndex.restype = vp
CF.CFArrayGetValueAtIndex.argtypes = [vp, ctypes.c_long]
CF.CFDataGetBytePtr.restype = vp
CF.CFDataGetBytePtr.argtypes = [vp]
HIT.TISCreateInputSourceList.restype = vp
HIT.TISCreateInputSourceList.argtypes = [vp, ctypes.c_bool]
HIT.TISGetInputSourceProperty.restype = vp
HIT.TISGetInputSourceProperty.argtypes = [vp, vp]
HIT.LMGetKbdType.restype = ctypes.c_uint8
HIT.UCKeyTranslate.restype = ctypes.c_int32
HIT.UCKeyTranslate.argtypes = [vp, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32, ctypes.c_uint32,
                               ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_ulong,
                               ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_uint16)]

# macOS virtuálny kód klávesy -> popis klávesy na US klávesnici (ako v gen_layouts.US_KEY_USAGE)
VK_TO_KEY = {
    0x00: "a", 0x01: "s", 0x02: "d", 0x03: "f", 0x04: "h", 0x05: "g", 0x06: "z", 0x07: "x",
    0x08: "c", 0x09: "v", 0x0A: "ISO", 0x0B: "b", 0x0C: "q", 0x0D: "w", 0x0E: "e", 0x0F: "r",
    0x10: "y", 0x11: "t", 0x12: "1", 0x13: "2", 0x14: "3", 0x15: "4", 0x16: "6", 0x17: "5",
    0x18: "=", 0x19: "9", 0x1A: "7", 0x1B: "-", 0x1C: "8", 0x1D: "0", 0x1E: "]", 0x1F: "o",
    0x20: "u", 0x21: "[", 0x22: "i", 0x23: "p", 0x25: "l", 0x26: "j", 0x27: "'", 0x28: "k",
    0x29: ";", 0x2A: "\\", 0x2B: ",", 0x2C: "/", 0x2D: "n", 0x2E: "m", 0x2F: ".", 0x31: "space",
    0x32: "`",
}
# Carbon modifikátory >> 8
MODS = {"none": 0, "shift": 0x02, "caps": 0x04, "shift+caps": 0x06, "opt": 0x08, "shift+opt": 0x0A}


def cfstr(s):
    return CF.CFStringCreateWithCString(None, s.encode(), 0x08000100)


def layout_data(source_id):
    key = vp.in_dll(HIT, "kTISPropertyInputSourceID")
    keys = (vp * 1)(key)
    vals = (vp * 1)(cfstr(source_id))
    d = CF.CFDictionaryCreate(None, keys, vals, 1,
                              ctypes.addressof(ctypes.c_char.in_dll(CF, "kCFTypeDictionaryKeyCallBacks")),
                              ctypes.addressof(ctypes.c_char.in_dll(CF, "kCFTypeDictionaryValueCallBacks")))
    arr = HIT.TISCreateInputSourceList(d, True)
    if not arr or CF.CFArrayGetCount(arr) == 0:
        raise SystemExit(f"Rozloženie {source_id} sa nenašlo")
    src = CF.CFArrayGetValueAtIndex(arr, 0)
    data = HIT.TISGetInputSourceProperty(src, vp.in_dll(HIT, "kTISPropertyUnicodeKeyLayoutData"))
    return CF.CFDataGetBytePtr(data)


def translate(layout, vk, mods, kbd_type, dead=0):
    state = ctypes.c_uint32(dead)
    length = ctypes.c_ulong(0)
    buf = (ctypes.c_uint16 * 8)()
    HIT.UCKeyTranslate(layout, vk, 0, mods, kbd_type, 0, ctypes.byref(state), 8,
                       ctypes.byref(length), buf)
    text = "".join(chr(buf[i]) for i in range(length.value))
    return text, state.value


def dump(source_id, kbd_type):
    layout = layout_data(source_id)
    result = {}
    for vk, key in VK_TO_KEY.items():
        row = {}
        for mname, m in MODS.items():
            text, st = translate(layout, vk, m, kbd_type)
            if not text and st:
                text, _ = translate(layout, 0x31, 0, kbd_type, st)  # mŕtva klávesa + medzera
                row[mname] = ("dead", text)
            else:
                row[mname] = ("", text)
        result[key] = row
    return result


def main():
    source_id = next((a for a in sys.argv[1:] if not a.startswith("--")), "com.apple.keylayout.Slovak")
    kbd = HIT.LMGetKbdType()
    res = dump(source_id, kbd)
    if "--json" in sys.argv:
        print(json.dumps({"kbd_type": kbd, "keys": res}, ensure_ascii=False, indent=1))
        return
    print(f"{source_id}  (LMGetKbdType={kbd})")
    print(f"{'klávesa':8} " + " ".join(f"{m:>12}" for m in MODS))
    for key, row in res.items():
        cells = []
        for m in MODS:
            kind, t = row[m]
            cells.append(f"{(('†' if kind else '') + repr(t)):>12}")
        print(f"{key:8} " + " ".join(cells))


if __name__ == "__main__":
    main()
