# examples/midi_gateway.py - USB MIDI -> MagicBand+ gateway (no Wi-Fi)
#
# The Pico W shows up as a USB MIDI device, "MagicBand+ Gateway", for QLC+'s
# MIDI plugin. The REPL stays on the USB serial port next to it.
#
# Install (MicroPython 1.23+ on a Pico W / Pico 2 W):
#   mpremote cp magicband_pico.py show.py gwconfig.py usb_midi_in.py :
#   mpremote mip install usb-device-midi
#   mpremote cp examples/midi_gateway.py :main.py
#   mpremote reset
#
# QLC+: Inputs/Outputs -> MIDI -> "MagicBand+ Gateway" as Output, wrench ->
# mode Control Change, channel 1. Add the pcs3rd "MagicBand+ Gateway (USB MIDI)"
# fixture at address 1 (its first channel is a spacer: CC 0 never arrives).
#
# Optional settings (Ctrl-C in the REPL stops the gateway):
#   >>> import gwconfig as cfg
#   >>> cfg.set(midi_channel=1)     # 0 = any channel
#   >>> cfg.set(midi_cc_base=1)     # CC number of the Red channel
#   >>> cfg.set(min_hold_ms=2500)   # shortest time between band changes
#   >>> cfg.set(debug=True)         # print CCs and band states
#   >>> import machine; machine.reset()

import time
import gwconfig
import show
import usb_midi_in


def main():
    cfg = gwconfig.load()
    try:
        midi = usb_midi_in.start(cfg)   # USB re-enumerates: serial drops briefly
        if midi is None:
            return                      # BOOTSEL escape
    except ImportError as e:
        print("USB MIDI unavailable (%s): needs MicroPython 1.23+ and "
              "'mpremote mip install usb-device-midi'" % e)
        return

    bands = show.Bands(cfg["min_hold_ms"])
    if cfg["prewarm_s"]:
        bands.prewarm(cfg["prewarm_s"])

    t0 = time.ticks_ms()
    print("running (Ctrl-C for REPL)")
    try:
        while True:
            if cfg["debug"]:
                for c, n, v in midi.drain_log():
                    print("CC ch%d #%d = %d" % (c, n, v))
            st = midi.take()
            if st is not None:
                if cfg["debug"]:
                    print("state", st)
                bands.set(st)
            bands.tick(time.ticks_diff(time.ticks_ms(), t0))
            time.sleep_ms(2)
    finally:
        bands.stop()


main()
