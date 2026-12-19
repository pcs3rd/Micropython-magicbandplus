# synth/code.py - CircuitPython synthio MIDI synth for a second Pico
#
# Flash CircuitPython (not MicroPython) on this Pico and save this as code.py.
# Wiring from the show Pico W:  GP0 (TX) -> GP1 (RX) here, and GND <-> GND.
# Audio: PWM on GP10 through an RC low-pass into an amp, or swap in an
# I2S DAC (PCM5102) with audiobusio.I2SOut.

import board
import busio
import audiopwmio
import synthio

uart = busio.UART(rx=board.GP1, baudrate=31250, timeout=0.001)
audio = audiopwmio.PWMAudioOut(board.GP10)
synth = synthio.Synthesizer(
    sample_rate=22050,
    envelope=synthio.Envelope(attack_time=0.01, release_time=0.2))
audio.play(synth)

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
