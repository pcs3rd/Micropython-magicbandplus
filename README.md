# magicband-pico

Trigger Disney MagicBand+ light and vibration effects at home from a
Raspberry Pi **Pico W / Pico 2 W** running MicroPython. (The original Pico has
no radio and won't work.)

Unofficial; not affiliated with Disney. Use it with your own bands at home, not
in the parks, where it would trigger every band nearby.

## How it works

Bands listen for BLE advertisements carrying manufacturer data with Disney's
company ID `0x0183` (`83 01` on the air). The packet is:

```
02 01 06              flags
LL FF 83 01 <payload> manufacturer data (payload up to 24 bytes)
```

`<payload>` starts with `E1 00` or `E2 00`, then a command (`CC 03 …` pings,
`E9 xx …` effects). These are one-way broadcasts with no band address, so every
band in range reacts.

**Last byte of E9 effects:** high nibble `0xB` = vibration/color enable, low
nibble = vibration pattern (`0` = none). The Flipper app has these swapped.

**Fast mode:** bands scan only every ~15 s. Broadcasting the fast ping
(`E1 00 CC 03 00 01 00`) for a while keeps them listening continuously;
`play()` pre-warms for 15 s and keeps interleaving the ping.

## Setup

```sh
nix-shell                          # mpremote, picotool, micropython, …
mpremote cp magicband_pico.py :    # or :main.py to run at boot
mpremote repl
```

## Usage

```python
import magicband_pico as mb

mb.play(mb.single(color=mb.color("Red")))               # E9-05 palette color
mb.play(mb.single(color=21, mask=mb.MASK["top_left"]))  # one quadrant
mb.play(mb.dual(inner=21, outer=25))                    # E9-06
mb.play(mb.rgb(63, 20, 0, vibe=mb.VIBE["long_2s"]))     # E9-08, 6-bit RGB
mb.play(mb.five_led([0, 21, 25, 2, 17]))                # E9-09 per-LED
mb.play(mb.PRESETS["rainbow"], seconds=10)
mb.play_hex("8301E100E90500090EEDB0")                   # raw wiki code
mb.play(..., fast_mode=False)                           # skip pre-warm
```

Vibration patterns: `pulse_1s` 0xB, `short_0.5s` 0xA, `long_2s` 0x7,
`fast` 0x5, `complex` 0x6, `rapid` 0x8.

## Shows: MIDI + light sequence

`show.py` plays a MIDI file and a light sequence on one clock. MIDI goes out
UART0 TX (GP0, 31250 baud) to a second Pico running the CircuitPython synth in
`synth/code.py`; band effects come from an xLights/FPP `.fseq` or an OLA show file.

```python
import show
show.play("song.mid", "song.fseq")       # or "song.ola", or None for either
```

Band channel map (5 channels starting at `start_channel`, default 1):

| Channel | Meaning |
|---|---|
| +0..+2 | R, G, B (0-255, sent as 6-bit RGB) |
| +3 | vibration pattern (0-15, or 16-255 = high nibble) |
| +4 | preset: 0 = use RGB, 1-9 = `show.PRESET_ORDER` (circle, blink_white, orange_blink, color_cycle, rainbow, alternating, crossfade_1, crossfade_3, circle_vibe_1) |

All-zero turns the bands off. Only changes are sent; hold each look at least
`min_hold_ms` (2.5 s) since bands take ~2 s to react. Changes that come faster
are merged (latest wins), and `load_cues` warns about them. Cues are sent
`lead_ms` (1 s) early, after a 15 s fast-mode pre-warm.

- **fseq:** v1 or v2 **uncompressed** (zstd/zlib can't be decoded on the Pico).
  Sparse v2 files are fine, so you can export just the band model's channels.
- **OLA:** `ola_recorder` show files; pick the universe with `universe=`.
- Copy to the board: `mpremote cp magicband_pico.py show.py song.mid song.fseq :`
  and `mpremote mip install github:bixb922/umidiparser`.

Synth wiring: show Pico W GP0 → synth Pico GP1, GND ↔ GND. Synth audio on GP10
(PWM, add an RC filter) or switch to a PCM5102 I2S DAC.

## USB DMX gateway

`examples/dmx_usb_gateway.py` turns the Pico W into a USB serial device that
speaks the Enttec DMX USB Pro protocol and drives the bands from the same 5
channels.

```sh
mpremote cp magicband_pico.py show.py :
mpremote cp examples/dmx_usb_gateway.py :main.py
```

Replug and point OLA's USB Pro / usbserial plugin at the Pico's port (on Linux
it's `/dev/ttyACM*`, so you may need to add `ttyACM` to the plugin's
`device_prefix` setting). While it runs, Ctrl-C is disabled; to get the REPL
back, press BOOTSEL while the LED is lit right after power-up.

## Tests

`python3 tests/test_packets.py` and `python3 tests/test_show.py` run on the host
(no board needed; the second needs `pip install umidiparser`). The show test runs
on a virtual clock and checks MIDI timing, cue timing, fseq/OLA parsing and the
DMX gateway protocol.

## Credits

- Codes and protocol notes: [emcot.world MagicBand+ Bluetooth Codes](https://emcot.world/Disney_MagicBand%2B_Bluetooth_Codes)
- Packet builders and fast-mode logic ported from
  [Haw8411/magic-band-plus-lights](https://github.com/Haw8411/magic-band-plus-lights) (MIT)
