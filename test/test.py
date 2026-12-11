# SPDX-FileCopyrightText: © 2026 Hackin7
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles


def decode_tinyvga(val: int):
    r1 = (val >> 0) & 1
    g1 = (val >> 1) & 1
    b1 = (val >> 2) & 1
    vsync = (val >> 3) & 1
    r0 = (val >> 4) & 1
    g0 = (val >> 5) & 1
    b0 = (val >> 6) & 1
    hsync = (val >> 7) & 1
    r = (r1 << 1) | r0
    g = (g1 << 1) | g0
    b = (b1 << 1) | b0
    return hsync, vsync, r, g, b


async def reset_dut(dut, ui_in=0):
    dut.ena.value = 1
    dut.ui_in.value = ui_in
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 1)


@cocotb.test()
async def test_hsync_and_blanking(dut):
    """Verify 800-pixel line timing, 96-pixel active-low HSYNC, and zero RGB during blanking."""
    clock = Clock(dut.clk, 40, unit="ns")  # ~25 MHz
    cocotb.start_soon(clock.start())

    await reset_dut(dut, ui_in=0b11)

    hsync_low_count = 0
    active_nonzero = 0
    blank_nonzero = 0

    for px in range(800):
        val = int(dut.uo_out.value)
        hsync, vsync, r, g, b = decode_tinyvga(val)
        assert vsync == 1, f"Unexpected VSYNC low on line 0, pixel {px}"
        if hsync == 0:
            hsync_low_count += 1
        if px < 640:
            if r or g or b:
                active_nonzero += 1
        else:
            if r or g or b:
                blank_nonzero += 1
        await ClockCycles(dut.clk, 1)

    assert hsync_low_count == 96, f"Expected 96 HSYNC-low pixels, got {hsync_low_count}"
    assert active_nonzero > 0, "Expected non-zero RGB pixels during active display"
    assert blank_nonzero == 0, f"Expected black (0,0,0) during horizontal blanking, got {blank_nonzero} non-zero pixels"


@cocotb.test()
async def test_modes_and_uio(dut):
    """Verify all 4 pattern modes drive active pixels and uio_oe remains 0."""
    clock = Clock(dut.clk, 40, unit="ns")
    cocotb.start_soon(clock.start())

    seen_signatures = set()
    for mode in range(4):
        await reset_dut(dut, ui_in=mode)
        assert int(dut.uio_oe.value) == 0
        assert int(dut.uio_out.value) == 0

        # Sample across active region (x=128..191 where all 4 modes differ on line 0)
        await ClockCycles(dut.clk, 128)
        samples = []
        for _ in range(64):
            _, _, r, g, b = decode_tinyvga(int(dut.uo_out.value))
            samples.append((r, g, b))
            await ClockCycles(dut.clk, 1)
        assert any(s != (0, 0, 0) for s in samples), f"Mode {mode} produced all-black samples"
        seen_signatures.add(tuple(samples))

    assert len(seen_signatures) == 4, "Expected all 4 modes to produce distinct patterns"
