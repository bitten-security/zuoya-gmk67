"""GMK67 (HFD801, VID 05AC / PID 024F) lighting protocol over 64-byte HID feature reports (wired USB)."""
import time
import hid

VID, PID = 0x05AC, 0x024F

# Effect ids as sent by the vendor app (1..8 confirmed from captures; order follows the vendor list, rest provisional).
EFFECTS = {
    0x01: "Static", 0x02: "SingleOn", 0x03: "SingleOff", 0x04: "Glittering", 0x05: "Falling",
    0x06: "Colourful", 0x07: "Breath", 0x08: "Spectrum", 0x09: "Outward", 0x0A: "Scrolling",
    0x0B: "Rolling", 0x0C: "Rotating", 0x0D: "Explode", 0x0E: "Launch", 0x0F: "Ripples",
    0x10: "Flowing", 0x11: "Pulsating", 0x12: "Tilt", 0x13: "Shuttle", 0x14: "LED Off",
}


MIN_DELAY_MS = 10
MACRO_BASE, MACRO_END = 400, 574     # macro bodies live in bytes 400..573 of the 576-byte area
_LETTERS = {c: 0x04 + i for i, c in enumerate("abcdefghijklmnopqrstuvwxyz")}
_DIGITS = {c: 0x1E + i for i, c in enumerate("1234567890")}
_PUNCT = {" ": 0x2C, "-": 0x2D, "=": 0x2E, "[": 0x2F, "]": 0x30, "\\": 0x31, ";": 0x33, "'": 0x34,
          "`": 0x35, ",": 0x36, ".": 0x37, "/": 0x38, "\n": 0x28, "\t": 0x2B}
_SHIFTED = {c: _DIGITS[d] for c, d in zip("!@#$%^&*()", "1234567890")}
_SHIFTED.update({"_": 0x2D, "+": 0x2E, "{": 0x2F, "}": 0x30, "|": 0x31, ":": 0x33, '"': 0x34, "~": 0x35,
                 "<": 0x36, ">": 0x37, "?": 0x38})
SPECIAL = {"ENTER": 0x28, "TAB": 0x2B, "ESC": 0x29, "BACKSPACE": 0x2A, "SPACE": 0x2C, "DEL": 0x4C,
           "UP": 0x52, "DOWN": 0x51, "LEFT": 0x50, "RIGHT": 0x4F, "CTRL": 0xE0, "SHIFT": 0xE1, "ALT": 0xE2,
           "WIN": 0xE3}


# Remap table entries (4 bytes per key, verified on the keyboard): [2, 0, usage, 0] = normal key,
# [3, lo, hi, 0] = consumer/media usage (16 bit), [6, 0, slot, 0] = macro.
MEDIA = {  # same icons as the vendor app
    "Volume +": 0xE9, "Volume -": 0xEA, "Mute": 0xE2, "Play / Pause": 0xCD, "Stop": 0xB7,
    "Previous track": 0xB6, "Next track": 0xB5, "Calculator": 0x192, "My Computer": 0x194, "E-mail": 0x18A,
    "Media player": 0x183, "Browser home": 0x223, "Browser refresh": 0x227, "Browser stop": 0x226,
    "Browser back": 0x224, "Browser forward": 0x225, "Favorites": 0x22A, "Search": 0x221,
}
KEYS = {c.upper(): u for c, u in _LETTERS.items()}
KEYS.update({c: u for c, u in _DIGITS.items()})
KEYS.update({f"F{i + 1}": 0x3A + i for i in range(12)})
KEYS.update({"Esc": 0x29, "Tab": 0x2B, "Enter": 0x28, "Space": 0x2C, "Backspace": 0x2A, "Delete": 0x4C,
             "Insert": 0x49, "Home": 0x4A, "End": 0x4D, "Page Up": 0x4B, "Page Down": 0x4E, "Print Screen": 0x46,
             "Scroll Lock": 0x47, "Pause": 0x48, "Caps Lock": 0x39, "Up": 0x52, "Down": 0x51, "Left": 0x50,
             "Right": 0x4F, "Left Ctrl": 0xE0, "Left Shift": 0xE1, "Left Alt": 0xE2, "Left Win": 0xE3,
             "Right Ctrl": 0xE4, "Right Shift": 0xE5, "Right Alt": 0xE6, "Menu": 0x65})


def entry_key(usage):
    return bytes((2, 0, usage, 0))


def entry_media(usage):
    return bytes((3, usage & 0xFF, usage >> 8, 0))


def entry_macro(slot):
    return bytes((6, 0, slot, 0))


def text_to_events(text):
    """'Hello{ENTER}' -> [(usage, pressed)]. {NAME} inserts a special key; uppercase/symbols add Shift."""
    out, i = [], 0

    def tap(usage, shift=False):
        if shift:
            out.append((0xE1, True))
        out.extend([(usage, True), (usage, False)])
        if shift:
            out.append((0xE1, False))

    while i < len(text):
        ch = text[i]
        if ch == "{" and "}" in text[i:]:
            name = text[i + 1:text.index("}", i)].upper()
            if name in SPECIAL:
                tap(SPECIAL[name])
                i += len(name) + 2
                continue
        if ch.lower() in _LETTERS:
            tap(_LETTERS[ch.lower()], ch.isupper())
        elif ch in _DIGITS:
            tap(_DIGITS[ch])
        elif ch in _PUNCT:
            tap(_PUNCT[ch])
        elif ch in _SHIFTED:
            tap(_SHIFTED[ch], True)
        i += 1
    return out


def macro_body(events, delay_ms=0):
    """Header [n_items, 0*9]; items are events [usage, 0xB0 down / 0x30 up] and delays [lo, hi, 0, 0x50, 0, 0]
    placed between events."""
    # The firmware expects events and delays to alternate; without a delay item the next event is misread
    # (a key stays held and repeats), so there is always one, at least MIN_DELAY_MS.
    delay_ms = max(delay_ms, MIN_DELAY_MS)
    items = bytearray()
    n = 0
    for k, (usage, pressed) in enumerate(events):
        if k:
            items += bytes((delay_ms & 0xFF, delay_ms >> 8, 0, 0x50, 0, 0))
            n += 1
        items += bytes((usage, 0xB0 if pressed else 0x30))
        n += 1
    return bytes((n & 0xFF,)) + bytes(9) + bytes(items)


def build_macro_area(macros):
    """macros: [(events, delay_ms)] -> (576-byte area, bytes used). Raises ValueError when it does not fit."""
    area = bytearray(576)
    pos = MACRO_BASE
    for slot, (events, delay) in enumerate(macros):
        body = macro_body(events, delay)
        if pos + len(body) > MACRO_END:
            raise ValueError("macro space full")
        area[slot * 2:slot * 2 + 2] = pos.to_bytes(2, "little")
        area[pos:pos + len(body)] = body
        pos += len(body)
    area[574:576] = b"\xaa\x55"
    return bytes(area), pos - MACRO_BASE


class Keyboard:
    def __init__(self):
        self.dev = None

    @staticmethod
    def find():
        """Wired keyboard interface (keyboard collection that exposes the 64-byte feature report)."""
        found = {}
        for d in hid.enumerate(VID, PID):
            if d["usage_page"] == 1 and d["usage"] == 6 and d["interface_number"] == 0:
                found[d["product_string"]] = d
        # cable first, then the 2.4G dongle (it relays the same 64-byte feature reports)
        return found.get("USB DEVICE") or found.get("USB Dongle")

    @staticmethod
    def connections():
        """Which links are present: wired USB and/or the 2.4G dongle."""
        names = {d["product_string"] for d in hid.enumerate(VID, PID)}
        return {"usb": "USB DEVICE" in names, "dongle": "USB Dongle" in names}

    def open(self):
        d = self.find()
        if not d:
            raise OSError("Keyboard (USB) not found")
        self.dev = hid.device()
        self.dev.open_path(d["path"])

    def close(self):
        if self.dev:
            self.dev.close()
            self.dev = None

    def _send(self, payload):
        buf = bytearray(65)
        buf[1:1 + len(payload)] = bytes(payload)
        self.dev.send_feature_report(bytes(buf))
        time.sleep(0.03)
        self.dev.get_feature_report(0, 65)

    def _end(self):
        """Closes a write like the vendor app: 04 02 commits what was sent, 04 f0 ends the session. Without the
        commit the keyboard only picks the new setting up on the next transaction."""
        self._send([4, 0x02])
        self._send([4, 0xF0])

    def set_light(self, effect, rgb=(255, 255, 255), random_color=False, brightness=16, speed=11, direction=0):
        """brightness / speed are 1..16 (as observed from the vendor app)."""
        r, g, b = rgb
        self._send([4, 0x18])
        self._send([4, 0x13, 0, 0, 0, 0, 0, 0, 1])
        self._send([effect, r, g, b, 0, 0, 0, 0, 1 if random_color else 0,
                    max(1, min(16, brightness)), max(1, min(16, speed)), direction, 0, 0, 0xAA, 0x55])
        self._end()

    def write_macros(self, macros):
        """macros: [(events, delay_ms)] stored in slots 0..n-1 (command 0x19 / 0x15, same 9-page layout)."""
        area, _ = build_macro_area(macros)
        self._send([4, 0x19])
        self._send([4, 0x15, 0, 0, 0, 0, 0, 0, 9])
        for i in range(9):
            self._send(list(area[i * 64:(i + 1) * 64]))
        self._send([4, 0x02])

    def write_keymap(self, entries):
        """entries: {light_index: 4-byte entry} (see entry_key / entry_media / entry_macro). Rewrites the whole
        remap table (command 0x11 = top layer, 0x27 = Fn layer, 9 pages each), the entry living at index * 4.
        Every other key goes back to its default, and the Fn layer is cleared."""
        table = bytearray(576)
        for idx, entry in entries.items():
            table[idx * 4:idx * 4 + 4] = entry
        table[574:576] = b"\xaa\x55"
        empty = bytearray(576)
        empty[574:576] = b"\xaa\x55"
        for cmd, data in ((0x11, table), (0x27, empty)):
            self._send([4, 0x18])
            self._send([4, cmd, 0, 0, 0, 0, 0, 0, 9])
            for i in range(9):
                self._send(list(data[i * 64:(i + 1) * 64]))
            self._end()

    def set_custom(self, colors, brightness=15):
        """Per-key colors. colors: {light_index: (r, g, b)}. Data is 9 pages of 64 bytes, 4 bytes per key
        [index, r, g, b] stored at index * 4, ending with aa 55; then custom mode 0x80 is selected."""
        data = bytearray(576)
        for idx, (r, g, b) in colors.items():
            if 0 <= idx <= 142:
                data[idx * 4:idx * 4 + 4] = bytes((idx, r, g, b))
        data[574:576] = b"\xaa\x55"
        self._send([4, 0x18])
        self._send([4, 0x23, 0, 0, 0, 0, 0, 0, 9])
        for i in range(9):
            self._send(list(data[i * 64:(i + 1) * 64]))
        self._end()
        self._send([4, 0x18])
        self._send([4, 0x13, 0, 0, 0, 0, 0, 0, 1])
        self._send([0x80, 0xFF, 0, 0, 0, 0, 0, 0, 1, max(1, min(16, brightness)), 0x0F, 0, 0, 0, 0xAA, 0x55])
        self._end()
