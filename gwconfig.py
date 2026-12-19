# gwconfig.py - gateway settings, edited from the REPL and kept in /gateway.json
#
#   >>> import gwconfig as cfg
#   >>> cfg.set(midi_channel=1)          # USB MIDI is on by default
#   >>> cfg.wifi("MyNetwork", "secret")  # optional: also accept sACN over Wi-Fi
#   >>> cfg.set(universe=3, start_channel=101)
#   >>> cfg.show()
#   >>> import machine; machine.reset()  # restart the gateway with new settings
#
# The Wi-Fi password is stored in plain text on the board's flash.

import json

PATH = "/gateway.json"

DEFAULTS = {
    "ssid": "",
    "password": "",
    "hostname": "magicband-gw",
    "universe": 1,          # sACN universe (1-63999)
    "start_channel": 1,     # first DMX channel of the 5-channel band model
    "multicast": True,      # join 239.255.x.y; False = unicast to this IP only
    "min_hold_ms": 2500,    # shortest time between band effect changes
    "prewarm_s": 15,        # fast-mode ping at startup
    "usb_midi": True,       # show up as a USB MIDI device (QLC+ MIDI plugin)
    "midi_channel": 1,      # 1-16, or 0 = any channel
    "midi_cc_base": 1,      # CC of Red; QLC+ ch N = CC N-1 and CC 0 never arrives
    "debug": False,         # print incoming MIDI CCs and band states
}


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(PATH) as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def _save(cfg):
    with open(PATH, "w") as f:
        json.dump(cfg, f)


def set(**kw):
    cfg = load()
    for k, v in kw.items():
        if k not in DEFAULTS:
            raise KeyError("unknown setting %r; one of: %s" % (k, ", ".join(sorted(DEFAULTS))))
        if type(v) is not type(DEFAULTS[k]):
            raise TypeError("%s should be %s" % (k, type(DEFAULTS[k]).__name__))
    if not 1 <= kw.get("universe", 1) <= 63999:
        raise ValueError("universe must be 1-63999")
    if not 1 <= kw.get("start_channel", 1) <= 508:
        raise ValueError("start_channel must be 1-508")
    if not 0 <= kw.get("midi_channel", 1) <= 16:
        raise ValueError("midi_channel must be 0-16")
    cfg.update(kw)
    _save(cfg)
    show()


def wifi(ssid, password):
    set(ssid=ssid, password=password)


def show():
    for k, v in sorted(load().items()):
        if k == "password" and v:
            v = "********"
        print("%-14s %r" % (k, v))


def reset():
    import os
    try:
        os.remove(PATH)
    except OSError:
        pass
    show()
