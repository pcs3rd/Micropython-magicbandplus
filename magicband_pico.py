# MagicBand+ light codes for Raspberry Pi Pico W / Pico 2 W (MicroPython)
#
# Port of the packet logic from the Flipper Zero app
#   https://github.com/Haw8411/magic-band-plus-lights  (protocols/magicband.c, ble_spam.c)
# Codes originally from https://emcot.world/Disney_MagicBand%2B_Bluetooth_Codes
#
# Packet = [02 01 06 flags] [len FF 83 01 <payload>]
#   0x0183 = Disney's Bluetooth SIG company ID, little-endian on the air.
#   <payload> starts with E1 00 / E2 00, then the command (CC 03 ... or E9 xx ...).
#
# Usage from the REPL:
#   import magicband_pico as mb
#   mb.play(mb.single(color=21))                 # red, all LEDs
#   mb.play(mb.rgb(63, 20, 0), vibe=0xA)          # custom orange, short buzz
#   mb.play(mb.PRESETS["rainbow"], seconds=10)
#   mb.play(mb.five_led([0, 21, 25, 2, 17]))      # per-LED colors
#   mb.play_hex("E100E90500090EEDB0")             # any raw code from the wiki
#     (raw hex = everything AFTER the 8301 prefix)

import bluetooth
import binascii
import time

# ─── Palettes (from the Flipper app) ────────────────────────────────────────

COLORS = [
    "Cyan", "Purple", "Blue", "Midnight", "Blue II", "Violet", "Lavender",
    "Purple II", "Pink", "Pink II", "Pink III", "Pink IV", "Pink V", "Pink VI",
    "Pink VII", "Yel-Orange", "Off-Yellow", "Yellow", "Lime", "Orange",
    "Red-Orange", "Red", "Cyan II", "Cyan III", "Cyan IV", "Green",
    "Lime Green", "White", "White II", "Off", "Unique", "Random",
]

def color(name):
    """Look up a 5-bit palette index by name, e.g. color('Green') -> 25."""
    return COLORS.index(name)

# Vibration nibble values (upper nibble of the last byte)
VIBE = {"off": 0x0, "pulse_1s": 0xB, "short_0.5s": 0xA, "long_2s": 0x7,
        "fast": 0x5, "complex": 0x6, "rapid": 0x8}

# LED masks for single-color mode
MASK = {"all": 0, "top_right": 1, "bot_right": 2, "bot_left": 3, "top_left": 4}

# Timing byte presets. Layout: bit7 always-on, bit6 scaler, bits5-4 fade, bits3-0 value
TIMING = {"always_on": 0x8F, "20s": 0x09, "10s": 0x06, "5s": 0x04, "3s": 0x03}

def timing_byte(value, fade_s=0, scaler=0, always_on=False):
    return ((1 if always_on else 0) << 7) | ((scaler & 1) << 6) | \
           ((fade_s & 3) << 4) | (value & 0x0F)

def _vibe_byte(vibe, off_value=0xB0):
    # Last byte: high nibble 0xB = "vibration + color enable", low nibble = pattern.
    # (The Flipper app has these nibbles swapped, which is why its vibration
    #  didn't fire. Wiki example with vibe on: circle+vibe ends in 0xBB.)
    return 0xB0 | (vibe & 0x0F)

# ─── Configurable builders (return payload bytes after the 83 01 header) ────

def single(color=0, mask=0, timing=0x8F, vibe=0):
    """E9-05: one palette color, optional LED mask."""
    return bytes([0xE1, 0x00, 0xE9, 0x05, 0x00, timing & 0xFF, 0x0E,
                  ((mask & 7) << 5) | (color & 0x1F),
                  _vibe_byte(vibe)])

def dual(inner=0, outer=1, vibe=0):
    """E9-06: center color + outer ring color."""
    return bytes([0xE2, 0x00, 0xE9, 0x06, 0x00, 0x22, 0x0F,
                  0x40 | (inner & 0x1F), 0x40 | (outer & 0x1F),
                  _vibe_byte(vibe)])

def rgb(r, g, b, vibe=0):
    """E9-08: arbitrary 6-bit RGB (each 0-63)."""
    return bytes([0xE1, 0x00, 0xE9, 0x08, 0x00, 0x0E, 0xD2, 0x55,
                  (r & 0x3F) << 1, (g & 0x3F) << 1, (b & 0x3F) << 1,
                  _vibe_byte(vibe)])

def five_led(colors, vibe=0):
    """E9-09: per-LED palette colors [center, top-R, bot-R, bot-L, top-L]."""
    assert len(colors) == 5
    return bytes([0xE1, 0x00, 0xE9, 0x09, 0x00, 0x0E, 0x0F] +
                 [0xA0 | (c & 0x1F) for c in colors] +
                 [_vibe_byte(vibe)])

# ─── Fixed presets (copied from the Flipper app) ────────────────────────────

def _h(s):
    return binascii.unhexlify(s.replace(" ", ""))

PRESETS = {
    "ping":           _h("E100 CC03 000000"),
    "fast_ping":      _h("E100 CC03 000100"),
    "rrc":            _h("E100 CC03 132000"),
    "circle":         _h("E100 E90B 0B0F0F5C5D48A5D1453205"),
    "blink_white":    _h("E100 E90C 000F0F5D465BF005323748 95"),
    "orange_blink":   _h("E100 E90C 00EF0F4F4F5BF0FB143748 95"),
    "color_cycle":    _h("E100 E90C 000F0FB1B9B5B1A2307B7D B0"),
    "rainbow":        _h("E100 E90C 000F0F5D465BF005323748 B0"),
    "alternating":    _h("E100 E910 001348 97D00EA0D146060F30D04E07B0"),
    "crossfade_1":    _h("E100 E911 006F0F564858F44882D1460208D06500B0"),
    "crossfade_3":    _h("E100 E911 000F0F485958F44882D146020DD06505B0"),
    "circle_vibe_1":  _h("E100 E912 00010FBCBDBDBDBD30D037F4D2460000FCBB"),
    "unknown_e907_1": _h("E200 E907 00220F434341B0"),
}

# ─── Radio ─────────────────────────────────────────────────────────────────

_ble = bluetooth.BLE()
_ble.active(True)

def packet(payload):
    """Full 31-byte-max advertising packet: flags + manufacturer data."""
    if len(payload) > 24:
        raise ValueError("payload is %d bytes; max 24 fits legacy adv" % len(payload))
    return bytes([0x02, 0x01, 0x06, len(payload) + 3, 0xFF, 0x83, 0x01]) + payload

def _adv(pkt, interval_us=20_000):
    try:
        _ble.gap_advertise(interval_us, adv_data=pkt, connectable=False)
    except TypeError:  # older firmware without the connectable kwarg
        _ble.gap_advertise(interval_us, adv_data=pkt)

def _stop():
    _ble.gap_advertise(None)

FAST_PING = packet(PRESETS["fast_ping"])

def play(payload, seconds=5, fast_mode=True, prewarm_s=15, vibe=None):
    """Broadcast a payload the way the Flipper app does.

    fast_mode: first send the CC 'fast ping' for prewarm_s seconds, which moves
    the band from its slow (~15 s) scan into continuous listening, then send the
    effect while slipping a fast ping in 2 of every 10 cycles to keep it awake.
    Without fast mode, expect up to ~15 s before the band reacts.
    """
    if vibe is not None:
        raise TypeError("pass vibe= to the builder, e.g. single(..., vibe=0xA)")
    pkt = packet(bytes(payload))

    if fast_mode and prewarm_s:
        print("pre-warm: fast ping for", prewarm_s, "s")
        t0 = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t0) < prewarm_s * 1000:
            _adv(FAST_PING)
            time.sleep_ms(20)
            _stop()

    print("effect for", seconds, "s")
    n = 0
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < seconds * 1000:
        use_fp = fast_mode and (n % 10) < 2
        _adv(FAST_PING if use_fp else pkt)
        time.sleep_ms(20)
        _stop()  # stop/restart each cycle, like the Flipper's beacon loop
        n += 1
    _stop()

def play_hex(hexstr, **kw):
    """Raw code from the wiki, WITHOUT the leading 8301."""
    h = hexstr.replace(" ", "").upper()
    if h.startswith("0X"):
        h = h[2:]
    if h.startswith("8301"):
        h = h[4:]
    play(_h(h), **kw)


if __name__ == "__main__":
    play(single(color=color("Green"), vibe=VIBE["short_0.5s"]))
