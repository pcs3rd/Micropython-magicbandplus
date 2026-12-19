# MicroPython dev shell for Pico W / Pico 2 W
#   nix-shell            # enter
#   nix-shell --arg withGui true   # also pull in Thonny
{ pkgs ? import <nixpkgs> { }, withGui ? false }:

let
  py = pkgs.python3.withPackages (ps: with ps; [
    pyserial        # scripting serial ports directly
  ]);
in
pkgs.mkShell {
  name = "micropython";

  packages = with pkgs; [
    mpremote        # official tool: REPL, cp, run, mount, mip install
    micropython     # unix port, test pure-Python logic on the host
    picotool        # inspect / flash .uf2 on RP2040 / RP2350 in BOOTSEL
    rshell          # alternate file shell
    adafruit-ampy   # simple put/get/run
    picocom         # bare serial terminal
    py
  ] ++ pkgs.lib.optionals withGui [ thonny ];

  shellHook = ''
    echo "MicroPython shell ready"
    echo "  mpremote connect list           # find the Pico"
    echo "  mpremote cp magicband_pico.py :  # copy to the board"
    echo "  mpremote repl                    # REPL (Ctrl-] to exit)"
    echo "  picotool info -a                 # board info (hold BOOTSEL)"
    echo
    echo "Serial access needs the 'dialout' group; picotool needs a udev"
    echo "rule (services.udev.packages = [ pkgs.picotool ]) on NixOS."
  '';
}
