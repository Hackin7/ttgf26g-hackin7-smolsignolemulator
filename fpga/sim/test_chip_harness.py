# SPDX-License-Identifier: Apache-2.0
"""smolsignolemulator RTL through the ECP5 oscillator, SPI wiring and J1 pads.

The real RP2350 client (rp2350/tt_chip_test.py) runs unchanged; only its SPI
transport, reset and clock are redirected into the simulation.
"""
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import cocotb
from cocotb.task import bridge, resume
from cocotb.triggers import ClockCycles, Timer
from cocotb.utils import get_sim_time

from test_harness import transfer

OSC_DIV = int(os.environ.get("OSC_DIV", "12"))
CLOCK_HZ = 310_000_000 / OSC_DIV


async def initialize(tb):
    tb.external_oe.value = 0
    tb.host_cs_n.value = 1
    tb.host_mosi.value = 0
    tb.host_rst_n.value = 0
    tb.host_sck.value = 1
    await ClockCycles(tb.harness.clk, 2)
    tb.host_sck.value = 0
    await ClockCycles(tb.harness.clk, 10)
    tb.host_rst_n.value = 1
    await ClockCycles(tb.harness.clk, 10)


def load_client(tb):
    """Import the board client with sim-backed transfer, reset and time."""
    path = Path(__file__).resolve().parents[1] / "rp2350/tt_chip_test.py"
    spec = importlib.util.spec_from_file_location("board_client", path)
    client = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(client)

    @resume
    async def exchange(payload):
        return bytes(await transfer(tb, payload))

    @resume
    async def reset():
        await initialize(tb)

    @resume
    async def sleep(seconds):
        await Timer(max(seconds, 1e-6), unit="sec", round_mode="round")

    client.transfer, client.reset = exchange, reset
    client.time = SimpleNamespace(monotonic=lambda: get_sim_time(unit="sec"), sleep=sleep)
    client.FPGA_CLOCK_HZ = CLOCK_HZ
    # Program-memory size of the simulated design (13, or 16 for latch IMEM).
    client.IMEM_DEPTH = int(os.environ.get("IMEM_DEPTH", client.IMEM_DEPTH))
    return client


@cocotb.test()
async def production_client_and_lane_pad_readback(tb):
    await initialize(tb)
    for bus in (tb.host_aux, tb.pmod_j2, tb.shared_io, tb.flash_dq):
        assert all(bit.lower() == "z" for bit in str(bus.value))
    assert int(tb.flash_cs_n.value) == 1
    assert int(tb.pmod_j1.value) == 255
    client = load_client(tb)
    assert await bridge(client.production_test)()
    assert await bridge(client.lane_test)()
    await ClockCycles(tb.harness.clk, 2)
    # Final reset releases every lane pad back to the pull-ups.
    assert int(tb.pmod_j1.value) == 255
    assert int(tb.harness.uio_oe.value) == 0
