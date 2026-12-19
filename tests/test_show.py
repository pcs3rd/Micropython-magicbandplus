"""Host tests for show.py and the DMX gateway, on a virtual clock.
Run: python3 tests/test_show.py   (needs: pip install umidiparser)
"""
import os, sys, struct, time, tempfile, io
here = os.path.dirname(__file__)
sys.path[:0] = [os.path.join(here, "stub"), os.path.join(here, ".."),
                os.path.join(here, "..", "examples")]

# ── virtual clock ──
CLK = [0]  # microseconds
time.ticks_us = lambda: CLK[0]
time.ticks_ms = lambda: CLK[0] // 1000
time.ticks_diff = lambda a, b: a - b
time.sleep_ms = lambda ms: CLK.__setitem__(0, CLK[0] + ms * 1000)

import magicband_pico as mb
import show

ADV = []
mb._adv = lambda pkt, interval_us=20000: ADV.append((CLK[0] // 1000, pkt))
mb._stop = lambda: None

TMP = tempfile.mkdtemp()
def path(n): return os.path.join(TMP, n)

def state_at(ms):
    """Band packet being broadcast at time ms (ignoring fast pings)."""
    last = None
    for t, p in ADV:
        if t > ms: break
        if p != mb.FAST_PING: last = p
    return last

RED = (255, 0, 0, 0, 0)
GREEN_BUZZ = (0, 255, 0, 11, 0)
RAINBOW = (0, 0, 0, 0, 5)
OFF = (0, 0, 0, 0, 0)

# ── build light files: 50 ms frames, red 0-4s, green+buzz 4-8s, rainbow 8-10s ──
def frames_seq():
    for i in range(200):  # 10 s
        t = i * 50
        yield (RED if t < 4000 else GREEN_BUZZ if t < 8000 else RAINBOW)

def write_fseq_v1(fn, start=1, total=16):
    hdr = b"PSEQ" + struct.pack("<HBBHIIBB HHBBH".replace(" ", ""),
                                28, 0, 1, 28, total, 200, 50, 0, 1, total, 1, 1, 0)
    assert len(hdr) == 28
    data = b""
    for st in frames_seq():
        fr = bytearray(total)
        fr[start - 1:start - 1 + 5] = bytes(st)
        data += fr
    open(fn, "wb").write(hdr + data)

def write_fseq_v2(fn, comp=0, sparse_start=99):
    # sparse: only channels sparse_start..+4 (0-based 99 = channel 100) stored
    ranges = struct.pack("<I", sparse_start)[:3] + struct.pack("<I", 5)[:3]
    off = 32 + len(ranges)
    hdr = b"PSEQ" + struct.pack("<HBBHIIBBBBBB", off, 0, 2, off, 5, 200, 50, 0,
                                comp, 0, 1, 0) + b"\0" * 8
    assert len(hdr) == 32
    open(fn, "wb").write(hdr + ranges + b"".join(bytes(s) for s in frames_seq()))

def write_ola(fn):
    lines = ["OLA Show"]
    for st in frames_seq():
        lines += ["1 " + ",".join(map(str, st + (7, 7))), "50"]
        lines += ["2 9,9,9,9,9", "0"]  # other universe, must be ignored
    open(fn, "w").write("\n".join(lines) + "\n")

def check_cues(cues, dur):
    assert [c[1] for c in cues] == [RED, GREEN_BUZZ, RAINBOW], cues
    assert [c[0] for c in cues] == [0, 4000, 8000], cues
    assert dur == 10000, dur

write_fseq_v1(path("a.fseq"))
check_cues(*show.load_cues(path("a.fseq")))
write_fseq_v1(path("b.fseq"), start=10)
check_cues(*show.load_cues(path("b.fseq"), start_channel=10))
write_fseq_v2(path("c.fseq"))
check_cues(*show.load_cues(path("c.fseq"), start_channel=100))
write_ola(path("d.ola"))
check_cues(*show.load_cues(path("d.ola"), universe=1))
write_fseq_v2(path("z.fseq"), comp=1)
try:
    show.load_cues(path("z.fseq"), start_channel=100)
    raise AssertionError("compressed fseq should be rejected")
except ValueError as e:
    assert "zstd" in str(e)
print("readers ok")

# ── payload mapping ──
assert show.state_payload(RED) == mb.rgb(63, 0, 0)
assert show.state_payload(GREEN_BUZZ)[-1] == 0xBB
assert show.state_payload((0, 255, 0, 0xB0, 0))[-1] == 0xBB  # high-nibble form
assert show.state_payload(RAINBOW) == mb.PRESETS["rainbow"]
assert show.state_payload(OFF) == mb.single(color=mb.color("Off"))

# ── MIDI file: 120 bpm, 480 tpq. C4 on at 0, off at 500ms; E4 on 1000, off 9000 ──
def vlq(n):
    out = [n & 0x7F]
    while n > 0x7F:
        n >>= 7; out.insert(0, (n & 0x7F) | 0x80)
    return bytes(out)
trk = (vlq(0) + b"\xff\x51\x03\x07\xa1\x20" +
       vlq(0) + b"\x90\x3c\x64" + vlq(480) + b"\x80\x3c\x00" +
       vlq(480) + b"\x90\x40\x64" + vlq(480 * 16) + b"\x80\x40\x00" +
       vlq(0) + b"\xff\x2f\x00")
open(path("s.mid"), "wb").write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, 480) +
                                b"MTrk" + struct.pack(">I", len(trk)) + trk)

# ── full show on the virtual clock ──
class LogUART:
    def __init__(self): self.log = []
    def write(self, b): self.log.append((CLK[0] // 1000, bytes(b)))

uart = LogUART()
CLK[0] = 0; ADV.clear()
show.play(path("s.mid"), path("a.fseq"), uart=uart, prewarm_s=15, lead_ms=1000)
T0 = 15000  # music starts after pre-warm

notes = [(t - T0, b) for t, b in uart.log if b[0] & 0xF0 in (0x80, 0x90)]
expect = [(0, b"\x90\x3c\x64"), (500, b"\x80\x3c\x00"),
          (1000, b"\x90\x40\x64"), (9000, b"\x80\x40\x00")]
for (t, b), (et, eb) in zip(notes, expect):
    assert b == eb and abs(t - et) <= 2, (t, b, et, eb)
assert len(notes) == 4, notes
assert any(b[1] == 123 for _, b in uart.log[-16:]), "all-notes-off at end"
print("midi timing ok:", [t for t, _ in notes])

# pre-warm is fast pings only
assert all(p == mb.FAST_PING for t, p in ADV if t < T0)
# cues land lead_ms early
assert state_at(T0 + 500) == mb.packet(mb.rgb(63, 0, 0))
assert state_at(T0 + 3100) == mb.packet(mb.rgb(0, 63, 0, vibe=11))   # cue 4000 - 1000
assert state_at(T0 + 7100) == mb.packet(mb.PRESETS["rainbow"])       # cue 8000 - 1000
# fast ping still interleaved during the show
mid = [p for t, p in ADV if T0 + 4000 <= t < T0 + 6000]
assert 0.1 < mid.count(mb.FAST_PING) / len(mid) < 0.3
print("show sync ok")

# ── min-hold merge: rapid changes collapse to latest ──
b = show.Bands(min_hold_ms=2500)
ADV.clear()
b.set(RED); b.tick(0)
b.set(GREEN_BUZZ); b.tick(100)
b.set(RAINBOW); b.tick(200)
assert b.state == RED and b.pending == RAINBOW
b.tick(2500)
assert b.state == RAINBOW
b.set(RAINBOW); assert b.pending is None  # duplicate ignored
print("min-hold ok")

# ── DMX gateway with fake USB serial ──
import dmx_usb_gateway as gw
gw.PREWARM_S = 0
def pkt(label, data):
    return bytes((0x7E, label, len(data) & 0xFF, len(data) >> 8)) + data + b"\xe7"
dmx = bytearray(513)               # start code + 512 channels
dmx[1:6] = bytes((255, 0, 255, 0, 0))
stream = (b"\x00junk" + pkt(3, b"\x00\x00") + pkt(10, b"") + pkt(6, bytes(dmx))
          + pkt(6, bytes(dmx)))
inp, out = io.BytesIO(stream), io.BytesIO()
class Poll:
    def poll(self, ms):
        CLK[0] += ms * 1000
        return inp.tell() < len(stream)
CLK[0] = 0; ADV.clear()
gw.run(inp, out, Poll(), clock=time.ticks_ms, max_loops=200)
resp = out.getvalue()
assert resp.startswith(b"\x7e\x03\x05\x00") and b"\x7e\x0a\x04\x00\x01\x00\x00\x00\xe7" in resp
assert state_at(10**9) == mb.packet(mb.rgb(63, 0, 63))
print("dmx gateway ok")
print("all ok")

# ── touch-to-start: waits for 0xFA, ignores triggers during the show ──
class TrigUART:
    def __init__(self, script):  # script: [(time_ms, bytes)]
        self.script = list(script); self.rx = b""; self.log = []
    def _feed(self):
        while self.script and CLK[0] // 1000 >= self.script[0][0]:
            self.rx += self.script.pop(0)[1]
    def any(self):
        self._feed(); return len(self.rx)
    def read(self, n=None):
        self._feed(); d = self.rx if n is None else self.rx[:n]
        self.rx = self.rx[len(d):]; return d
    def write(self, b): self.log.append((CLK[0] // 1000, bytes(b)))

CLK[0] = 0; ADV.clear()
tu = TrigUART([(500, b"\x00\x13"),          # noise, not a start
               (3000, b"\xfa"),             # touch -> show 1
               (6000, b"\xfa"),             # touch during show 1: ignored
               (40000, b"\xfa")])           # touch -> show 2
show.run_on_touch(path("s.mid"), path("a.fseq"), shows=2, uart=tu, lead_ms=1000)
ons = [t for t, b in tu.log if b == b"\x90\x3c\x64"]
assert len(ons) == 2, ons
assert 3000 <= ons[0] <= 3030, ons      # starts right away (keepalive, no pre-warm)
assert 40000 <= ons[1] <= 40030, ons
assert all(p == mb.FAST_PING for t, p in ADV if t < 3000)   # idle keepalive
print("touch start ok:", ons)
print("all ok")
