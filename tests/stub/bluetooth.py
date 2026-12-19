"""Fake bluetooth module so the packet builders can be tested on a PC."""
class BLE:
    def active(self, *a): pass
    def gap_advertise(self, *a, **k): pass
