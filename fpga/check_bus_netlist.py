"""Reject a chip-bus image whose display-bus lane pins lost a direction."""
import json
import sys
from pathlib import Path

PORTS = ("oled_scl", "oled_sda", "oled_dc", "oled_cs")  # lane P0..P3, RP2350 GP2..GP5


def _cells_on(top, bit, direction):
    return [name for name, cell in top["cells"].items()
            for port, bits in cell.get("connections", {}).items()
            if cell.get("port_directions", {}).get(port) == direction and bit in bits]


def check(path):
    top = json.loads(Path(path).read_text(encoding="utf-8"))["modules"]["top"]
    for lane_pin, name in enumerate(PORTS):
        bit = top["ports"][name]["bits"][0]
        if not isinstance(bit, int):
            raise RuntimeError("%s (lane P%d) is constant %r" % (name, lane_pin, bit))
        if not _cells_on(top, bit, "output"):
            raise RuntimeError("%s (lane P%d) has no synthesized driver" % (name, lane_pin))
        if not _cells_on(top, bit, "input"):
            raise RuntimeError("%s (lane P%d) has no synthesized input consumer" % (name, lane_pin))
    print("Bus netlist: lane P0..P3 drive and read GP2..GP5 (%s)" % ", ".join(PORTS))


if __name__ == "__main__":
    check(sys.argv[1])
