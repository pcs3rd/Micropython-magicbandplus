# sacn.py - minimal E1.31 (sACN) receiver for MicroPython
#
# Handles one universe: multicast (239.255.hi.lo) or unicast, sequence-number
# filtering, preview-data skipping and simple priority (highest active source
# wins; a source counts as active for 2.5 s after its last packet).

import time

PORT = 5568
ACN_ID = b"ASC-E1.17\x00\x00\x00"
SOURCE_TIMEOUT_MS = 2500


def parse(pkt, universe):
    """Return (cid, priority, seq, terminated, dmx) for a DMX data packet on
    `universe`, else None. dmx[0] is channel 1."""
    if len(pkt) < 126 or pkt[4:16] != ACN_ID:
        return None
    if pkt[18:22] != b"\x00\x00\x00\x04":        # root: E1.31 data
        return None
    if pkt[40:44] != b"\x00\x00\x00\x02":        # framing: DMP data
        return None
    opts = pkt[112]
    if opts & 0x20:                               # preview data
        return None
    if (pkt[113] << 8 | pkt[114]) != universe:
        return None
    if pkt[117] != 0x02 or pkt[118] != 0xA1 or pkt[125] != 0:  # set prop, start code 0
        return None
    count = (pkt[123] << 8 | pkt[124]) - 1
    return (bytes(pkt[22:38]), pkt[108], pkt[111], bool(opts & 0x40),
            pkt[126:126 + count])


def group(universe):
    return "%d.%d.%d.%d" % (239, 255, universe >> 8, universe & 0xFF)


def _ip_bytes(ip):
    return bytes(int(x) for x in ip.split("."))


class Filter:
    """Sequence and priority handling, separate from the socket for testing."""

    def __init__(self, universe, clock=time.ticks_ms):
        self.universe = universe
        self.clock = clock
        self.seq = {}            # cid -> last sequence number
        self.prio = -1
        self.prio_t = 0

    def accept(self, pkt):
        r = parse(pkt, self.universe)
        if r is None:
            return None
        cid, prio, seq, terminated, dmx = r
        last = self.seq.get(cid)
        if last is not None:
            d = (seq - last) & 0xFF
            if d == 0 or d > 235:                 # -20..0 per E1.31: stale/dup
                return None
        self.seq[cid] = seq
        if terminated:
            self.seq.pop(cid, None)
            return None
        now = self.clock()
        if prio < self.prio and time.ticks_diff(now, self.prio_t) < SOURCE_TIMEOUT_MS:
            return None
        self.prio, self.prio_t = prio, now
        return dmx


class Receiver:
    def __init__(self, universe, multicast=True, local_ip="0.0.0.0"):
        import socket
        self.filter = Filter(universe)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        except (OSError, AttributeError):
            pass
        s.bind(socket.getaddrinfo("0.0.0.0", PORT)[0][-1])
        self.multicast = False
        if multicast:
            try:
                mreq = _ip_bytes(group(universe)) + _ip_bytes(local_ip)
                s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                self.multicast = True
            except (OSError, AttributeError) as e:
                print("multicast join failed (%s); set QLC+ to unicast to %s"
                      % (e, local_ip))
        s.setblocking(False)
        self.sock = s

    def poll(self):
        """Drain the socket; return the newest accepted DMX data or None."""
        latest = None
        while True:
            try:
                pkt = self.sock.recv(640)
            except OSError:
                break
            if not pkt:
                break
            dmx = self.filter.accept(pkt)
            if dmx is not None:
                latest = dmx
        return latest
