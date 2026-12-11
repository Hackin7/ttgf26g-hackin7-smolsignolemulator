"""Reject a UART test image whose GP15 output or GP14 input was lost."""
import json
import sys
from pathlib import Path


def _cells_on(top, bit, direction):
    return [name for name, cell in top["cells"].items()
            for port, bits in cell.get("connections", {}).items()
            if cell.get("port_directions", {}).get(port) == direction and bit in bits]


def check(path):
    top = json.loads(Path(path).read_text(encoding="utf-8"))["modules"]["top"]
    bits = top["ports"]["host_aux"]["bits"]
    tx, rx = bits[2], bits[1]
    if not isinstance(tx, int):
        raise RuntimeError("GP15/host_aux[2] is constant %r; UART TX path was lost" % tx)
    if not _cells_on(top, tx, "output"):
        raise RuntimeError("GP15/host_aux[2] has no synthesized driver")
    if not isinstance(rx, int):
        raise RuntimeError("GP14/host_aux[1] is constant %r; UART RX input was lost" % rx)
    consumers = _cells_on(top, rx, "input")
    if not consumers:
        raise RuntimeError("GP14/host_aux[1] has no synthesized input consumer")
    print("UART netlist: GP15 output driven; GP14 input has %d consumer(s)" % len(consumers))


if __name__ == "__main__":
    check(sys.argv[1])
