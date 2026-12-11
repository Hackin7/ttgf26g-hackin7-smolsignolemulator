"""Timing gate for builds containing latches (e.g. the latch IMEM).

nextpnr has no latch timing model: Yosys builds each latch as a self-looping
LUT, timing runs with --ignore-loops and treats latch outputs as launching at
the clock edge. That yields hold "violations" from latch outputs to flops,
which are false: a latch output only changes while it is written (core
stopped), mid clock-low phase. Such builds run with --timing-allow-fail, so
this check restores a real gate:

- every clock's max frequency must PASS (setup), and
- every reported hold violation must start at a latch cell (`u_lat`).

Note nextpnr reports only the worst few paths of each kind.
"""
import re
import sys
from pathlib import Path


def check(path):
    log = Path(path).read_text(encoding="utf-8", errors="replace")
    freqs = re.findall(r"Max frequency for clock\s+'([^']+)':\s+([\d.]+) MHz \((PASS|FAIL)", log)
    if not freqs:
        raise RuntimeError("No clock frequency report in " + str(path))
    failed = [f for f in freqs if f[2] != "PASS"]
    if failed:
        raise RuntimeError("Setup timing failed: " + repr(failed))
    blocks = re.split(r"ERROR: ", log)[1:]
    holds = [b for b in blocks if b.startswith("Hold/min time violation")]
    other = [b.splitlines()[0] for b in blocks if not b.startswith("Hold/min time violation")]
    if other:
        raise RuntimeError("Unexpected nextpnr errors: " + repr(other[:3]))
    bad = []
    for block in holds:
        source = re.search(r"Source (\S+)", block)
        if not source or ".u_lat." not in source.group(1):
            bad.append(source.group(1) if source else block[:80])
    if bad:
        raise RuntimeError("Hold violations not sourced from latch cells: " + repr(bad))
    total = re.search(r"(\d+) Hold/min time violations", log)
    clk = [f for f in freqs if f[0].endswith("clk")]
    print("Latch timing: setup PASS (%s); %s hold reports, all from latch outputs (false paths)"
          % (", ".join("%s %s MHz" % (n, m) for n, m, _ in clk or freqs),
             total.group(1) if total else len(holds)))


if __name__ == "__main__":
    check(sys.argv[1])
