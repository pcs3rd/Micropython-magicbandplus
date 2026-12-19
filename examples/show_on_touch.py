# examples/show_on_touch.py - start the show when the touch wire on the
# synth Pico is touched. Save on the Pico W as main.py.
#
# Wiring (two UART wires + ground between the Picos):
#   Pico W GP0 (TX) -> synth GP1 (RX)    MIDI notes to the synth
#   synth GP0 (TX) -> Pico W GP1 (RX)    "Start" when the wire is touched
#   GND <-> GND
#
# Copy to the Pico W:
#   mpremote cp magicband_pico.py show.py song.mid song.fseq :
#   mpremote mip install github:bixb922/umidiparser
#   mpremote cp examples/show_on_touch.py :main.py

import show

show.run_on_touch("song.mid", "song.fseq")
