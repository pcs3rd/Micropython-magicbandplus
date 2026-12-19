# synth/code.py - CircuitPython synthio MIDI synth for a second Pico, with a
# capacitive touch wire that starts the show on the Pico W.
#
# Flash CircuitPython (not MicroPython) on this Pico and save this as code.py.
#
# Wiring:
#   Pico W GP0 (TX) -> GP1 here (MIDI in)
#   GP0 here (TX)   -> Pico W GP1 (sends MIDI Start on touch)
#   GND <-> GND
#   Touch wire on GP2, with a 1 MOhm resistor from GP2 to GND (required).
#   Don't touch the wire while this Pico boots: it calibrates at startup.
#
# Audio: Waveshare Pico-Audio (PCM5101A) stacked on the Pico: DIN GP26,
# BCK GP27, LRCK GP28. For PWM instead, see the commented lines below.

import time
import board
import busio
import audiobusio
import synthio
import touchio

uart = busio.UART(tx=board.GP0, rx=board.GP1, baudrate=31250, timeout=0.001)

audio = audiobusio.I2SOut(bit_clock=board.GP27, word_select=board.GP28,
                          data=board.GP26)
# PWM alternative (RC low-pass into an amp):
# import audiopwmio
# audio = audiopwmio.PWMAudioOut(board.GP10)

synth = synthio.Synthesizer(
    sample_rate=22050,
    envelope=synthio.Envelope(attack_time=0.01, release_time=0.2))
audio.play(synth)

touch = touchio.TouchIn(board.GP2)
# touch.threshold = touch.raw_value + 200   # raise if a long wire false-triggers
touched = False
last_start = -10.0
START = bytes((0xFA,))          # MIDI realtime "Start"
START_LOCKOUT_S = 1.0           # ignore bounces

DATA_LEN = {0x80: 2, 0x90: 2, 0xA0: 2, 0xB0: 2, 0xC0: 1, 0xD0: 1, 0xE0: 2}
status, buf = 0, []


def handle(st, d):
    kind = st & 0xF0
    if kind == 0x90 and d[1]:
        synth.press(d[0])
    elif kind == 0x80 or kind == 0x90:
        synth.release(d[0])
    elif kind == 0xB0 and d[0] in (120, 123):  # all sound / notes off
        synth.release_all()


while True:
    now_touched = touch.value
    if now_touched and not touched:
        t = time.monotonic()
        if t - last_start > START_LOCKOUT_S:
            uart.write(START)
            last_start = t
    touched = now_touched

    data = uart.read(32)
    if not data:
        continue
    for b in data:
        if b >= 0xF8:          # realtime bytes can appear anywhere
            continue
        if b & 0x80:
            status, buf = (b if b < 0xF0 else 0), []
            continue
        if not status:
            continue
        buf.append(b)
        if len(buf) == DATA_LEN[status & 0xF0]:
            handle(status, buf)
            buf = []           # keep status for running status
