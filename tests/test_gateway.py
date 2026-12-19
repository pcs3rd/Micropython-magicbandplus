"""Host tests for sacn.py, gwconfig.py and usb_midi_in.CCState.
Run: python3 tests/test_gateway.py
"""
import os, sys, time, socket, struct, tempfile, py_compile
here = os.path.dirname(__file__)
root = os.path.join(here, "..")
sys.path[:0] = [os.path.join(here, "stub"), root]

CLK = [0]
time.ticks_ms = lambda: CLK[0]
time.ticks_diff = lambda a, b: a - b

import sacn, gwconfig, show
from usb_midi_in import CCState

CID_A = bytes(range(16))
CID_B = bytes(range(16, 32))


def e131(universe, dmx, seq=0, prio=100, cid=CID_A, opts=0, start=0):
    """Build an E1.31 data packet per ANSI E1.31-2018."""
    vals = bytes([start]) + bytes(dmx)
    dmp_len = 10 + len(vals)
    frm_len = 77 + dmp_len
    root_len = 22 + frm_len
    fl = lambda n: struct.pack(">H", 0x7000 | n)
    pkt = (struct.pack(">HH", 0x10, 0) + sacn.ACN_ID +
           fl(root_len) + struct.pack(">I", 4) + cid +
           fl(frm_len) + struct.pack(">I", 2) + b"QLC+".ljust(64, b"\0") +
           bytes([prio]) + struct.pack(">H", 0) + bytes([seq, opts]) +
           struct.pack(">H", universe) +
           fl(dmp_len) + bytes([2, 0xA1]) + struct.pack(">HHH", 0, 1, len(vals)) +
           vals)
    assert len(pkt) == 126 + len(dmx)
    return pkt

dmx = bytearray(512)
dmx[0:5] = bytes((255, 0, 128, 176, 0))

# parse
r = sacn.parse(e131(1, dmx), 1)
assert r and r[4][:5] == bytes((255, 0, 128, 176, 0)) and len(r[4]) == 512
assert sacn.parse(e131(2, dmx), 1) is None            # other universe
assert sacn.parse(e131(1, dmx, opts=0x20), 1) is None # preview
assert sacn.parse(e131(1, dmx, start=0xDD), 1) is None  # non-DMX start code
assert sacn.parse(b"junk" * 40, 1) is None
assert sacn.group(1) == "239.255.0.1" and sacn.group(300) == "239.255.1.44"
print("parse ok")

# filter: sequence numbers
f = sacn.Filter(1, clock=time.ticks_ms)
assert f.accept(e131(1, dmx, seq=10)) is not None
assert f.accept(e131(1, dmx, seq=10)) is None      # duplicate
assert f.accept(e131(1, dmx, seq=5)) is None       # stale (-5)
assert f.accept(e131(1, dmx, seq=11)) is not None
assert f.accept(e131(1, dmx, seq=200)) is not None # big jump forward = restart
assert f.accept(e131(1, dmx, seq=201, opts=0x40)) is None  # terminated
assert f.accept(e131(1, dmx, seq=3)) is not None   # fresh after terminate
# filter: priority
f = sacn.Filter(1, clock=time.ticks_ms)
CLK[0] = 0
assert f.accept(e131(1, dmx, prio=150, cid=CID_A)) is not None
assert f.accept(e131(1, dmx, prio=100, cid=CID_B)) is None   # lower, A active
CLK[0] = 3000
assert f.accept(e131(1, dmx, prio=100, cid=CID_B, seq=1)) is not None  # A timed out
print("filter ok")

# Receiver over a real UDP socket (unicast to localhost)
rx = sacn.Receiver(1, multicast=False, local_ip="127.0.0.1")
tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
assert rx.poll() is None
d2 = bytearray(dmx); d2[0] = 1
tx.sendto(e131(1, dmx, seq=1), ("127.0.0.1", sacn.PORT))
tx.sendto(e131(1, d2, seq=2), ("127.0.0.1", sacn.PORT))
time.sleep(0.05)
got = rx.poll()
assert got is not None and got[0] == 1, got   # newest wins
print("receiver ok")

# band state from DMX, incl. x16 vibe/preset forms
assert show.state_payload(tuple(dmx[0:5]))[-1] == 0xBB     # 176 >> 4 = 11
assert show.state_payload((0, 0, 0, 0, 80)) == show.mb.PRESETS["rainbow"]  # 80>>4 = 5
assert show.state_payload((0, 0, 0, 0, 5)) == show.mb.PRESETS["rainbow"]

# USB MIDI CC -> channels (QLC+ halves values)
s = CCState(midi_channel=1, cc_base=0)
assert s.take() is None
s.cc(0, 0, 127); s.cc(0, 3, 88); s.cc(1, 1, 99)  # last one wrong channel
st = s.take()
assert st == (255, 0, 0, 176, 0), st
assert show.state_payload(st)[-1] == 0xBB
assert s.take() is None
s2 = CCState(midi_channel=0, cc_base=1)          # omni, base 1
s2.cc(9, 2, 10)
assert s2.take() == (0, 20, 0, 0, 0)
print("usb midi mapping ok")

# config
gwconfig.PATH = os.path.join(tempfile.mkdtemp(), "gw.json")
assert gwconfig.load()["universe"] == 1
gwconfig.wifi("net", "pw")
gwconfig.set(universe=7, usb_midi=True)
c = gwconfig.load()
assert (c["ssid"], c["universe"], c["usb_midi"], c["start_channel"]) == ("net", 7, True, 1)
for bad in ({"nope": 1}, {"universe": "7"}, {"universe": 0}, {"midi_channel": 17}):
    try:
        gwconfig.set(**bad); raise AssertionError(bad)
    except (KeyError, TypeError, ValueError):
        pass
gwconfig.reset()
assert gwconfig.load()["ssid"] == ""
print("config ok")

for fn in ("examples/sacn_gateway.py", "examples/dmx_usb_gateway.py",
           "synth/code.py", "usb_midi_in.py"):
    py_compile.compile(os.path.join(root, fn), doraise=True)
print("all ok")
