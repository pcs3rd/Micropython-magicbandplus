# examples/sacn_gateway.py - sACN (E1.31) over Wi-Fi -> MagicBand+, with
# optional USB MIDI input. Settings come from gwconfig (/gateway.json).
#
# Install (MicroPython on a Pico W / Pico 2 W):
#   mpremote cp magicband_pico.py show.py sacn.py gwconfig.py usb_midi_in.py :
#   mpremote mip install usb-device-midi        # only if using usb_midi
#   mpremote cp examples/sacn_gateway.py :main.py
#
# Configure from the REPL (Ctrl-C stops the gateway and drops you there):
#   >>> import gwconfig as cfg
#   >>> cfg.wifi("MyNetwork", "secret")
#   >>> cfg.set(universe=1, start_channel=1)
#   >>> import machine; machine.reset()
#
# In QLC+: Inputs/Outputs -> E1.31 on the network interface, universe to match.
# Multicast works out of the box; if the Pico misses it, set the E1.31 output
# to unicast with the IP printed at startup and gwconfig multicast=False.

import time
import network
import gwconfig
import show
import sacn

NCH = show.NCH


def connect(cfg, timeout_s=20):
    try:
        network.hostname(cfg["hostname"])
    except (AttributeError, ValueError, OSError):
        pass
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    try:  # power saving adds latency; turn it off
        wlan.config(pm=getattr(network.WLAN, "PM_NONE", 0xA11140))
    except (ValueError, OSError, AttributeError):
        pass
    if not wlan.isconnected():
        print("connecting to %r ..." % cfg["ssid"])
        wlan.connect(cfg["ssid"], cfg["password"])
        t = time.ticks_ms()
        while not wlan.isconnected():
            if time.ticks_diff(time.ticks_ms(), t) > timeout_s * 1000:
                raise OSError("Wi-Fi connect timed out (status %d)" % wlan.status())
            time.sleep_ms(200)
    ip = wlan.ifconfig()[0]
    print("Wi-Fi up:", ip)
    return wlan, ip


def main():
    cfg = gwconfig.load()
    use_wifi = bool(cfg["ssid"])
    if not use_wifi and not cfg["usb_midi"]:
        print("No input configured. From the REPL:")
        print('  import gwconfig as cfg; cfg.wifi("ssid", "password")')
        print("  # and/or cfg.set(usb_midi=True), then machine.reset()")
        return

    rx = wlan = None
    if use_wifi:
        wlan, ip = connect(cfg)
        rx = sacn.Receiver(cfg["universe"], cfg["multicast"], ip)
        print("sACN universe %d, channels %d-%d, %s" % (
            cfg["universe"], cfg["start_channel"], cfg["start_channel"] + NCH - 1,
            "multicast " + sacn.group(cfg["universe"]) if rx.multicast
            else "unicast to " + ip))

    midi = None
    if cfg["usb_midi"]:
        import usb_midi_in
        midi = usb_midi_in.start(cfg)   # serial port re-enumerates here

    bands = show.Bands(cfg["min_hold_ms"])
    if cfg["prewarm_s"]:
        bands.prewarm(cfg["prewarm_s"])

    s = cfg["start_channel"] - 1
    t0 = time.ticks_ms()
    last_wifi_check = t0
    print("running (Ctrl-C for REPL)")
    try:
        while True:
            now = time.ticks_ms()
            if rx:
                dmx = rx.poll()
                if dmx is not None:
                    ch = bytes(dmx[s:s + NCH])
                    bands.set(tuple(ch + bytes(NCH - len(ch))))
                if time.ticks_diff(now, last_wifi_check) > 5000:
                    last_wifi_check = now
                    if not wlan.isconnected():
                        print("Wi-Fi lost, reconnecting")
                        wlan.connect(cfg["ssid"], cfg["password"])
            if midi:
                st = midi.take()
                if st is not None:
                    bands.set(st)
            bands.tick(time.ticks_diff(now, t0))
            time.sleep_ms(2)
    finally:
        bands.stop()


main()
