# usb_midi_in.py - optional USB MIDI input for the gateway (QLC+ MIDI plugin)
#
# Needs MicroPython 1.23+ and:  mpremote mip install usb-device-midi
# The REPL stays available on the USB serial port next to the MIDI device.
#
# QLC+ setup: MIDI plugin output -> "MagicBand+ Gateway", mode Control Change,
# MIDI channel to match gwconfig midi_channel. QLC+ channel N sends CC N-1, and
# CC 0 (bank select) never reaches the gateway, so Red sits on CC 1 by default:
# use the "MagicBand+ Gateway (USB MIDI)" fixture, whose channel 1 is a spacer.
# QLC+ halves DMX values to 7 bits; they're doubled back here. Use the x16
# ranges for vibration/preset (e.g. 176 = pattern 11) so they survive.

NCH = 5


class CCState:
    """Collects the 5 band channels from Control Change messages."""

    def __init__(self, midi_channel=1, cc_base=0, debug=False):
        self.debug = debug
        self.log = []   # debug CCs, printed from the main loop (not the USB callback)
        self.channel = midi_channel - 1 if midi_channel else None
        self.base = cc_base
        self.vals = bytearray(NCH)
        self.dirty = False

    def cc(self, channel, controller, value):
        if self.debug and len(self.log) < 64:
            # Don't print here: this runs inside the USB stack's callback, and
            # writing to USB serial from it can stall or reset the board.
            self.log.append((channel + 1, controller, value))
        if self.channel is not None and channel != self.channel:
            return
        i = controller - self.base
        if 0 <= i < NCH:
            v = 255 if value >= 127 else value * 2
            if self.vals[i] != v:
                self.vals[i] = v
                self.dirty = True

    def drain_log(self):
        log, self.log = self.log, []
        return log

    def take(self):
        if not self.dirty:
            return None
        self.dirty = False
        return tuple(self.vals)


BOOT_SETTLE_MS = 3000


def start(cfg):
    import time
    import usb.device
    # Re-enumerating right after power-up, while the host is still setting up
    # the serial-only device, can leave macOS with a MIDI device that apps
    # can't open. Give the first enumeration time to finish.
    # Pressing BOOTSEL during this window skips the gateway (returns None) so
    # the REPL stays reachable even if Ctrl-C doesn't get through later.
    try:
        from rp2 import bootsel_button
    except ImportError:
        bootsel_button = lambda: 0
    while time.ticks_ms() < BOOT_SETTLE_MS:
        if bootsel_button():
            print("BOOTSEL pressed: gateway skipped, REPL available")
            return None
        time.sleep_ms(20)
    from usb.device.midi import MIDIInterface

    state = CCState(cfg.get("midi_channel", 1), cfg.get("midi_cc_base", 0),
                    cfg.get("debug", False))

    class _Gateway(MIDIInterface):
        def on_control_change(self, channel, controller, value):
            state.cc(channel, controller, value)

    itf = _Gateway()
    # USB re-enumerates here: the serial port drops and comes back.
    usb.device.get().init(itf, builtin_driver=True,
                          manufacturer_str="pcs3rd",
                          product_str="MagicBand+ Gateway")
    state.itf = itf
    return state
