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

## Tests

`python3 tests/test_packets.py` checks packet bytes on the host (no board needed).

## Credits

- Codes and protocol notes: [emcot.world MagicBand+ Bluetooth Codes](https://emcot.world/Disney_MagicBand%2B_Bluetooth_Codes)
- Packet builders and fast-mode logic ported from
  [Haw8411/magic-band-plus-lights](https://github.com/Haw8411/magic-band-plus-lights) (MIT)
