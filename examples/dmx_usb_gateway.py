# examples/dmx_usb_gateway.py - USB DMX -> MagicBand+ gateway for Pico W
#
# The Pico shows up as a USB serial port that speaks the Enttec DMX USB Pro
# protocol, so OLA (and anything else that can drive a "USB Pro" on a serial
# port) can send it DMX. The same channel map as show.py applies:
#
#   start_channel+0..2  R G B     start_channel+3  vibration
#   start_channel+4     preset (0 = use RGB)
#
# Install:
#   mpremote cp magicband_pico.py show.py :
#   mpremote cp examples/dmx_usb_gateway.py :main.py
#   (unplug/replug; the board now runs the gateway at power-up)
#
# The REPL is taken over while this runs (Ctrl-C is disabled because DMX data
# can contain 0x03). To get the REPL back: plug in USB, then press BOOTSEL
# while the onboard LED is lit (the first 1.5 s). The gateway is skipped and
# the REPL is left free. (Holding BOOTSEL *while* plugging in enters the UF2
# bootloader instead - harmless, just replug.)

import sys
import time
import select
import micropython
from machine import Pin

import show

START_CHANNEL = 1          # first DMX channel of the band model
MIN_HOLD_MS = 2500         # shortest time between band effect changes
PREWARM_S = 15             # fast-ping on startup so bands react quickly
SERIAL_NUMBER = b"\x01\x00\x00\x00"   # reported to the host (BCD, LSB first)

# Enttec DMX USB Pro labels
SOM, EOM = 0x7E, 0xE7
LBL_GET_PARAMS = 3
LBL_SEND_DMX = 6
LBL_GET_SERIAL = 10

led = Pin("LED", Pin.OUT)


def _bootsel():
    try:
        import rp2
        return rp2.bootsel_button()
    except (ImportError, AttributeError):
        return 0


def escape_requested():
    led.on()
    t = time.ticks_ms()
    hit = False
    while time.ticks_diff(time.ticks_ms(), t) < 1500:
        if _bootsel():
            hit = True
        time.sleep_ms(20)
    led.off()
    return hit


def reply(out, label, data):
    n = len(data)
    out.write(bytes((SOM, label, n & 0xFF, n >> 8)) + data + bytes((EOM,)))


def read_exact(inp, n):
    buf = b""
    while len(buf) < n:
        chunk = inp.read(n - len(buf))
        if chunk:
            buf += chunk
    return buf


def run(inp=None, out=None, poller=None, clock=None, max_loops=None):
    inp = inp or sys.stdin.buffer
    out = out or sys.stdout.buffer
    if poller is None:
        poller = select.poll()
        poller.register(sys.stdin, select.POLLIN)
    clock = clock or time.ticks_ms

    bands = show.Bands(MIN_HOLD_MS)
    if PREWARM_S:
        bands.prewarm(PREWARM_S)
    s = START_CHANNEL  # DMX data[0] is the start code, so channel N = data[N]
    t0 = clock()
    loops = 0

    while max_loops is None or loops < max_loops:
        loops += 1
        if poller.poll(5):
            b = inp.read(1)
            if b and b[0] == SOM:
                label, lo, hi = read_exact(inp, 3)
                body = read_exact(inp, lo | (hi << 8))
                if read_exact(inp, 1)[0] != EOM:
                    continue  # resync on next SOM
                if label == LBL_SEND_DMX and body and body[0] == 0:
                    ch = body[s:s + show.NCH]
                    ch += bytes(show.NCH - len(ch))
                    bands.set(tuple(ch))
                    led.toggle()
                elif label == LBL_GET_PARAMS:
                    # fw version 1.44, break 9 x 10.67us, MAB 1 x 10.67us, 40 fps
                    reply(out, LBL_GET_PARAMS, bytes((0x2C, 0x01, 9, 1, 40)))
                elif label == LBL_GET_SERIAL:
                    reply(out, LBL_GET_SERIAL, SERIAL_NUMBER)
                # other labels (receive mode, manufacturer, ...) are ignored
        bands.tick(time.ticks_diff(clock(), t0))


if __name__ == "__main__" or __name__ == "main":
    if escape_requested():
        print("gateway skipped, REPL available")
    else:
        micropython.kbd_intr(-1)
        try:
            run()
        finally:
            micropython.kbd_intr(3)
