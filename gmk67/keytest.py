"""Live key state as Windows sees it (what games get): maps the virtual keyboard keys to virtual-key codes."""
import sys

_SPECIAL = {"esc": 0x1B, "backspace": 0x08, "tab": 0x09, "caps": 0x14, "enter": 0x0D, "space": 0x20,
            "page up": 0x21, "page down": 0x22, "del": 0x2E, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD,
            "\\|": 0xDC, ";": 0xBA, "'\"": 0xDE, "<": 0xBC, ">": 0xBE, "?": 0xBF, "win": 0x5B,
            "\u2191": 0x26, "\u2193": 0x28, "\u2190": 0x25, "\u2192": 0x27}
# keys that exist twice on the board: the left one comes first (smaller x)
_PAIRS = {"shift": (0xA0, 0xA1), "alt": (0xA4, 0xA5), "control": (0xA2, 0xA3)}

AVAILABLE = sys.platform == "win32"


def _vk(name):
    n = name.lower()
    if len(n) == 1 and n.isalpha():
        return ord(n.upper())
    if len(n) == 1 and n.isdigit():
        return ord(n)
    return _SPECIAL.get(n)


def build_map(keys):
    """{light_index: virtual-key code} for the keys that have one (the Fn key is handled by the firmware)."""
    out, seen = {}, {}
    for k in sorted(keys, key=lambda k: k["x"]):
        n = k["name"].lower()
        if n in _PAIRS:
            i = seen.get(n, 0)
            seen[n] = i + 1
            out[k["idx"]] = _PAIRS[n][min(i, 1)]
            continue
        vk = _vk(k["name"])
        if vk:
            out[k["idx"]] = vk
    return out


class KeyState:
    def __init__(self, keys):
        self.vk = build_map(keys)
        self.names = {k["idx"]: k["name"] for k in keys}
        if AVAILABLE:
            import ctypes
            self._get = ctypes.windll.user32.GetAsyncKeyState

    def pressed(self):
        """Light indexes of the keys held down right now."""
        if not AVAILABLE:
            return set()
        return {idx for idx, vk in self.vk.items() if self._get(vk) & 0x8000}
