"""Host-side checks of packet bytes. Run: python3 tests/test_packets.py"""
import os, sys, time
here = os.path.dirname(__file__)
sys.path[:0] = [os.path.join(here, "stub"), os.path.join(here, "..")]
time.ticks_ms = lambda: int(time.time() * 1000)
time.ticks_diff = lambda a, b: a - b
time.sleep_ms = lambda ms: None
import magicband_pico as mb

# Presets must match the Flipper app byte-for-byte
REF = {
    "ping": "E100CC03000000", "fast_ping": "E100CC03000100", "rrc": "E100CC03132000",
    "circle": "E100E90B0B0F0F5C5D48A5D1453205",
    "rainbow": "E100E90C000F0F5D465BF005323748B0",
    "circle_vibe_1": "E100E91200010FBCBDBDBDBD30D037F4D2460000FCBB",
}
for k, v in REF.items():
    assert mb.PRESETS[k].hex().upper() == v, k
for k, p in mb.PRESETS.items():
    assert len(mb.packet(p)) <= 31, k

# Vibration: high nibble 0xB = enable, low nibble = pattern (verified on hardware)
assert mb.single(color=21).hex() == "e100e905008f0e15b0"
assert mb.single(color=21, vibe=0xB).hex() == "e100e905008f0e15bb"
assert mb.rgb(0, 63, 0, vibe=7)[-1] == 0xB7

assert mb.packet(mb.single()).hex().startswith("0201060cff8301")
print("ok")
