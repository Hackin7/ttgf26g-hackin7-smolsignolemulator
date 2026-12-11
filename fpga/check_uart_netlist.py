"""Reject a UART test image whose GP15 output is constant or undriven."""
import json
import sys
from pathlib import Path


def check(path):
    top = json.loads(Path(path).read_text(encoding="utf-8"))["modules"]["top"]
    bit = top["ports"]["host_aux"]["bits"][2]
    if not isinstance(bit, int):
        raise RuntimeError("GP15/host_aux[2] is constant %r; UART TX path was lost" % bit)
    drivers = [name for name, cell in top["cells"].items()
               for port, bits in cell.get("connections", {}).items()
               if cell.get("port_directions", {}).get(port) == "output" and bit in bits]
    if not drivers:
        raise RuntimeError("GP15/host_aux[2] has no synthesized driver")
    print("UART netlist: GP15 output driven by %d cell(s)" % len(drivers))


if __name__ == "__main__":
    check(sys.argv[1])
