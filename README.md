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
| +3 | vibration pattern: 0-15, or ×16 ranges (16-31 = 1, …, 176-191 = 11) |
| +4 | preset: 0 = use RGB, 1-9 (or ×16 ranges) = `show.PRESET_ORDER` (circle, blink_white, orange_blink, color_cycle, rainbow, alternating, crossfade_1, crossfade_3, circle_vibe_1) |

All-zero turns the bands off. Only changes are sent; hold each look at least
`min_hold_ms` (2.5 s) since bands take ~2 s to react. Changes that come faster
are merged (latest wins), and `load_cues` warns about them. Cues are sent
`lead_ms` (1 s) early, after a 15 s fast-mode pre-warm.

- **fseq:** v1 or v2 **uncompressed** (zstd/zlib can't be decoded on the Pico).
  Sparse v2 files are fine, so you can export just the band model's channels.
- **OLA:** `ola_recorder` show files; pick the universe with `universe=`.
- Copy to the board: `mpremote cp magicband_pico.py show.py song.mid song.fseq :`
  and `mpremote mip install github:bixb922/umidiparser`.

Synth: CircuitPython on a second Pico with a Waveshare Pico-Audio (PCM5101A,
I2S on GP26/27/28) stacked on it; a PWM output on GP10 is in the code as an
alternative.

### Touch to start

A capacitive touch wire on the synth Pico starts the show. Touching it sends a
MIDI Start byte back to the Pico W, which is waiting in `show.run_on_touch()`.

| From | To | Purpose |
|---|---|---|
| Pico W GP0 (TX) | synth GP1 (RX) | MIDI notes |
| synth GP0 (TX) | Pico W GP1 (RX) | Start on touch |
| GND | GND | |
| touch wire | synth GP2, plus **1 MΩ from GP2 to GND** | touch sensor |

```sh
mpremote cp examples/show_on_touch.py :main.py    # on the Pico W
```

While idle it keeps the bands in fast mode, so the show starts the instant
you touch (`keepalive=False` saves band battery but adds the 15 s pre-warm
after the touch). Touches during a show are ignored. Don't touch the wire
while the synth Pico boots; `touchio` calibrates at startup.

## MIDI gateway (QLC+ over USB)

`examples/midi_gateway.py` makes the Pico W a USB MIDI device,
**MagicBand+ Gateway**, that QLC+'s MIDI plugin can output to. No Wi-Fi.

```sh
mpremote cp magicband_pico.py show.py gwconfig.py usb_midi_in.py :
mpremote mip install usb-device-midi      # needs MicroPython 1.23+
mpremote cp examples/midi_gateway.py :main.py
mpremote reset
```

In QLC+: Inputs/Outputs → MIDI → *MagicBand+ Gateway* as Output, wrench →
mode *Control Change*, channel 1; add the *pcs3rd → MagicBand+ Gateway (USB
MIDI)* fixture at address 1. QLC+ sends channel N as CC N-1 and CC 0 never
reaches the Pico, so that fixture starts with an unused spacer channel and the
gateway expects Red on CC 1 (`midi_cc_base=1`, the default). Settings
(`midi_channel`, `midi_cc_base`, `min_hold_ms`,
`debug`) are set from the REPL with `gwconfig`, as below. With `debug=True`,
watch the serial port (`picocom /dev/cu.usbmodem*` or `/dev/ttyACM*`) for
`CC …` and `state …` lines.

## sACN gateway (Wi-Fi, plus USB MIDI)

`examples/sacn_gateway.py` drives the bands from the 5-channel map above. Out
of the box it shows up as a USB MIDI device, **MagicBand+ Gateway**, for
QLC+'s MIDI plugin. Add Wi-Fi settings and it also listens for E1.31/sACN. The
REPL stays on USB serial either way.

```sh
mpremote cp magicband_pico.py show.py sacn.py gwconfig.py usb_midi_in.py :
mpremote mip install usb-device-midi      # needs MicroPython 1.23+
mpremote cp examples/sacn_gateway.py :main.py
```

Replug and it's ready; no configuration needed for MIDI. Ctrl-C in the REPL
stops the gateway if you want to change settings:

```python
>>> import gwconfig as cfg
>>> cfg.set(midi_channel=1, start_channel=1)
>>> cfg.wifi("MyNetwork", "secret")       # optional sACN; stored in plain text
>>> cfg.set(universe=1)
>>> cfg.show()
>>> import machine; machine.reset()
```

**QLC+ fixtures:** `qlcplus/pcs3rd-MagicBand-Gateway-USB-MIDI.qxf` is for the
USB MIDI gateway: a spacer channel (CC 0) then Red, Green, Blue, Vibration,
Preset. `qlcplus/pcs3rd-MagicBand-Gateway.qxf` is the plain 5-channel model for
sACN, fseq and OLA. Both label the ×16 vibration/preset ranges.
Copy it to your QLC+ user fixtures folder (`~/.qlcplus/fixtures` on Linux,
`~/Library/Application Support/QLC+/Fixtures` on macOS,
`%USERPROFILE%\QLC+\Fixtures` on Windows), restart QLC+, then add
*pcs3rd → MagicBand+ Gateway (USB MIDI)* at address 1 (or the plain one at
the sACN `start_channel`).

**QLC+ with USB MIDI:** Inputs/Outputs → MIDI plugin output *MagicBand+
Gateway*, mode *Control Change*, channel = `midi_channel` (default 1; 0 in
gwconfig = any). QLC+ channel 1 maps to CC N-1 and CC 0 never arrives, so use the
*MagicBand+ Gateway (USB MIDI)* fixture at address 1 (Red = CC 1, the default
`midi_cc_base`). QLC+ halves values to 7 bits, so use the ×16
ranges for vibration and preset (e.g. 176 for pattern 11).

**QLC+ with sACN:** enable the E1.31 output on your network interface for the
matching universe. The Pico joins multicast group `239.255.<hi>.<lo>`. If it
doesn't see the packets, set QLC+'s E1.31 output to unicast at the IP printed
on startup and run `cfg.set(multicast=False)`. With multiple sources, the
highest priority wins. If MIDI and sACN are both active, the most recent change
wins. `cfg.set(usb_midi=False)` makes it sACN-only.

## USB DMX gateway (Enttec USB Pro protocol, for OLA)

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

`python3 tests/test_packets.py`, `tests/test_show.py` and `tests/test_gateway.py` run on the host
(no board needed; the second needs `pip install umidiparser`). The show test runs
on a virtual clock and checks MIDI timing, cue timing, fseq/OLA parsing and the
DMX gateway protocol; the gateway test covers sACN parsing, sequence and
priority handling, a real UDP round trip, USB MIDI value mapping and config.

## Credits

- Codes and protocol notes: [emcot.world MagicBand+ Bluetooth Codes](https://emcot.world/Disney_MagicBand%2B_Bluetooth_Codes)
- Packet builders and fast-mode logic ported from
  [Haw8411/magic-band-plus-lights](https://github.com/Haw8411/magic-band-plus-lights) (MIT)
