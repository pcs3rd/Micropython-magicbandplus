class Pin:
    OUT = IN = PULL_UP = 0
    def __init__(self, *a, **k): self.v = 0
    def on(self): self.v = 1
    def off(self): self.v = 0
    def toggle(self): self.v ^= 1
    def value(self, *a): return self.v

class UART:
    def __init__(self, *a, **k): self.log = []
    def write(self, b): self.log.append(bytes(b))
