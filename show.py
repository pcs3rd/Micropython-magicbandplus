# show.py - play a MIDI file and a MagicBand+ light sequence in sync on a Pico W
#
#   import show
#   show.play("song.mid", "song.fseq")        # music + bands
#   show.play(None, "song.fseq")              # bands only
#   show.play("song.mid", "song.ola")         # OLA show file instead of fseq
#
# MIDI goes out UART0 TX (GP0) at 31250 baud to the synth Pico (synth/code.py).
# Band effects are broadcast with magicband_pico.
#
# Light-file channel map (start_channel = first channel of the band model):
#   +0 R  +1 G  +2 B        0-255, sent as 6-bit RGB (E9-08)
#   +3 vibration            0-15 = pattern (0 = none)
#   +4 preset               0 = use RGB; 1..N = PRESET_ORDER[N-1] (overrides RGB)
# Vibration and preset also accept value*16 (16-31 = 1, 32-47 = 2, ...), which
# suits DMX fixture ranges and survives 7-bit paths like QLC+ -> USB MIDI.
# R=G=B=0 with no preset turns the bands off.
#
# Only CHANGES are sent. Bands need ~2 s to pick up an effect, so hold each
# look for at least min_hold_ms; faster changes are merged (latest wins).

import time
import magicband_pico as mb

NCH = 5

PRESET_ORDER = [
    "circle", "blink_white", "orange_blink", "color_cycle", "rainbow",
    "alternating", "crossfade_1", "crossfade_3", "circle_vibe_1",
]


# ─── Light file readers: yield (time_ms, (r, g, b, vibe, preset)) per frame ──

def _u16(b, o):
    return b[o] | (b[o + 1] << 8)

def _u24(b, o):
    return b[o] | (b[o + 1] << 8) | (b[o + 2] << 16)

def _u32(b, o):
    return b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)


def fseq_frames(path, start_channel=1):
    """FPP/xLights .fseq, v1 or v2 *uncompressed* (sparse ranges supported)."""
    with open(path, "rb") as f:
        h = f.read(32)
        if h[:4] not in (b"PSEQ", b"FSEQ"):
            raise ValueError("not an fseq file")
        data_off = _u16(h, 4)
        major = h[7]
        frame_size = _u32(h, 10)
        nframes = _u32(h, 14)
        step_ms = h[18] or 50

        want = [start_channel - 1 + i for i in range(NCH)]  # absolute, 0-based
        pos = list(want)                                     # offset in frame

        if major >= 2:
            comp = h[20] & 0x0F
            if comp:
                raise ValueError("fseq is %s-compressed; export as V1 or V2 "
                                 "uncompressed" % ("zstd", "zlib")[comp - 1 if comp < 3 else 0])
            nblocks = ((h[20] >> 4) << 8) | h[21]
            nsparse = h[22]
            if nsparse:
                f.seek(32 + nblocks * 8)
                ranges = [f.read(6) for _ in range(nsparse)]
                pos = [None] * NCH
                acc = 0
                for r in ranges:
                    s, n = _u24(r, 0), _u24(r, 3)
                    for i, ch in enumerate(want):
                        if s <= ch < s + n:
                            pos[i] = acc + ch - s
                    acc += n

        valid = [p for p in pos if p is not None and p < frame_size]
        if not valid:
            raise ValueError("channels %d-%d are not in this fseq"
                             % (start_channel, start_channel + NCH - 1))
        lo, hi = min(valid), max(valid) + 1

        for i in range(nframes):
            f.seek(data_off + i * frame_size + lo)
            span = f.read(hi - lo)
            yield i * step_ms, tuple(
                span[p - lo] if (p is not None and lo <= p < hi) else 0 for p in pos)
        yield nframes * step_ms, None  # end marker carries total duration


def ola_frames(path, universe=1, start_channel=1):
    """OLA show file (ola_recorder): 'OLA Show', then <universe> <csv>\\n<delay ms>."""
    t = 0
    s = start_channel - 1
    with open(path) as f:
        if f.readline().strip() != "OLA Show":
            raise ValueError("not an OLA show file")
        while True:
            line = f.readline().strip()
            if not line:
                break
            u, data = line.split()
            if int(u) == universe:
                vals = [int(v) if v else 0 for v in data.split(",")[s:s + NCH]]
                vals += [0] * (NCH - len(vals))
                yield t, tuple(vals)
            delay = f.readline().strip()
            if not delay:
                break
            t += int(delay)
    yield t, None


def load_cues(path, start_channel=1, universe=1, min_hold_ms=2500):
    """Return (cues, duration_ms). cues = [(time_ms, state), ...] changes only."""
    with open(path, "rb") as f:
        magic = f.read(8)
    if magic[:4] in (b"PSEQ", b"FSEQ"):
        frames = fseq_frames(path, start_channel)
    elif magic.startswith(b"OLA Show"):
        frames = ola_frames(path, universe, start_channel)
    else:
        raise ValueError("unknown light file format: %r" % magic)

    cues, last, duration = [], None, 0
    for t, st in frames:
        if st is None:
            duration = t
            break
        if st != last:
            cues.append((t, st))
            last = st

    for (t1, _), (t2, _) in zip(cues, cues[1:]):
        if t2 - t1 < min_hold_ms:
            print("warning: cue at %.2fs only %d ms after previous; "
                  "bands may miss it" % (t2 / 1000, t2 - t1))
    return cues, duration


def state_payload(st):
    r, g, b, vibe, preset = st
    if vibe > 15:
        vibe >>= 4
    if preset > 15:
        preset >>= 4
    if 0 < preset <= len(PRESET_ORDER):
        return mb.PRESETS[PRESET_ORDER[preset - 1]]
    if not (r or g or b):
        return mb.single(color=mb.color("Off"), vibe=vibe)
    return mb.rgb(r >> 2, g >> 2, b >> 2, vibe=vibe)


# ─── Band output (shared by show.play and the DMX gateway) ──────────────────

class Bands:
    """Feed it channel states; it rate-limits changes and keeps the radio going.

    set(state)  - new (r, g, b, vibe, preset); duplicates are ignored
    tick(ms)    - call often (every few ms) with a monotonic ms counter
    """

    def __init__(self, min_hold_ms=2500, adv_period_ms=20):
        self.min_hold_ms = min_hold_ms
        self.adv_period_ms = adv_period_ms
        self.pending = None
        self.state = None
        self.current = None
        self.last_sent_ms = None
        self.last_adv_ms = None
        self.n_adv = 0

    def set(self, st):
        if st == self.state and self.pending is None:
            return
        self.pending = None if st == self.state else st

    def tick(self, ms):
        if self.pending is not None and (
                self.last_sent_ms is None
                or ms - self.last_sent_ms >= self.min_hold_ms):
            self.state = self.pending
            self.current = mb.packet(state_payload(self.pending))
            self.last_sent_ms = ms
            self.pending = None
        if self.last_adv_ms is None or ms - self.last_adv_ms >= self.adv_period_ms:
            pkt = mb.FAST_PING if (self.current is None
                                   or self.n_adv % 10 < 2) else self.current
            mb._stop()
            mb._adv(pkt)
            self.n_adv += 1
            self.last_adv_ms = ms

    def prewarm(self, seconds):
        t = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t) < seconds * 1000:
            mb._stop()
            mb._adv(mb.FAST_PING)
            time.sleep_ms(self.adv_period_ms)

    def stop(self):
        mb._stop()


# ─── Player ──────────────────────────────────────────────────────────────────

def _all_notes_off(uart):
    for ch in range(16):
        uart.write(bytes((0xB0 | ch, 123, 0)))


def play(midi_path=None, light_path=None, *, start_channel=1, universe=1,
         lead_ms=1000, min_hold_ms=2500, prewarm_s=15, tail_ms=3000,
         uart=None, adv_period_ms=20):
    cues, light_ms = ([], 0)
    bands = None
    if light_path:
        cues, light_ms = load_cues(light_path, start_channel, universe, min_hold_ms)
        print("%d cues, %.1fs of lights" % (len(cues), light_ms / 1000))
        bands = Bands(min_hold_ms, adv_period_ms)

    events = None
    if midi_path:
        import umidiparser
        events = iter(umidiparser.MidiFile(midi_path))
        if uart is None:
            from machine import UART, Pin
            uart = UART(0, baudrate=31250, tx=Pin(0))

    if bands and prewarm_s:
        print("pre-warm %ds" % prewarm_s)
        bands.prewarm(prewarm_s)

    # one clock for everything; accumulate deltas so ticks_us wrap can't bite
    elapsed_us = 0
    last_us = time.ticks_us()
    ev = next(events, None) if events else None
    next_midi_us = ev.delta_us if ev is not None else 0
    ci = 0
    print("go")

    try:
        while True:
            now = time.ticks_us()
            elapsed_us += time.ticks_diff(now, last_us)
            last_us = now
            ms = elapsed_us // 1000

            while ev is not None and elapsed_us >= next_midi_us:
                if ev.is_channel():
                    uart.write(ev.to_midi())
                ev = next(events, None)
                if ev is not None:
                    next_midi_us += ev.delta_us

            if bands:
                while ci < len(cues) and ms >= cues[ci][0] - lead_ms:
                    bands.set(cues[ci][1])   # latest due cue wins
                    ci += 1
                bands.tick(ms)

            done = (ev is None and ci >= len(cues)
                    and (bands is None or bands.pending is None))
            if done and ms >= max(light_ms, next_midi_us // 1000) + tail_ms:
                break
            time.sleep_ms(1)
    finally:
        if bands:
            bands.stop()
        if uart is not None:
            _all_notes_off(uart)
    print("done")


# ─── Touch-to-start (trigger from the synth Pico) ────────────────────────────

START = b"\xfa"   # MIDI realtime "Start", sent by synth/code.py on touch


def run_on_touch(midi_path=None, light_path=None, *, keepalive=True,
                 shows=None, uart=None, **kw):
    """Wait for a MIDI Start byte on UART0 RX (GP1), play the show, repeat.

    keepalive=True keeps broadcasting the fast-mode ping while idle, so the
    bands are already listening and the show starts the instant you touch.
    keepalive=False saves band battery but adds the 15 s pre-warm after the
    touch. Touches during a show are ignored.
    """
    if uart is None:
        from machine import UART, Pin
        uart = UART(0, baudrate=31250, tx=Pin(0), rx=Pin(1))
    kw.setdefault("prewarm_s", 0 if keepalive else 15)
    count = 0
    while shows is None or count < shows:
        print("waiting for touch")
        while uart.any():          # forget triggers from before we were ready
            uart.read()
        while True:
            if keepalive and light_path:
                mb._stop()
                mb._adv(mb.FAST_PING)
            n = uart.any()
            if n and START in uart.read(n):
                break
            time.sleep_ms(20)
        play(midi_path, light_path, uart=uart, **kw)
        count += 1
