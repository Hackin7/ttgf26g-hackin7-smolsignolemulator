# SPDX-FileCopyrightText: © 2026 Hackin7 / nuslayschips
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer


def _pack_ui(sclk=0, cs_n=1, mosi=0, lane_resp_empty=1, lane_idle=1, lane_err=0):
    return (
        (sclk & 1)
        | ((cs_n & 1) << 1)
        | ((mosi & 1) << 2)
        | ((lane_resp_empty & 1) << 3)
        | ((lane_idle & 1) << 4)
        | ((lane_err & 1) << 5)
    )


async def spi_xfer(dut, tx_words, sclk_half_ns=100):
    """Send 16-bit words over SPI mode 0 (MSB first) and return MISO words."""
    rx_words = []
    # Assert CS_N low
    dut.ui_in.value = _pack_ui(sclk=0, cs_n=0, mosi=0)
    await Timer(sclk_half_ns, unit="ns")

    for w in tx_words:
        rx = 0
        for bit in range(15, -1, -1):
            mosi = (w >> bit) & 1
            dut.ui_in.value = _pack_ui(sclk=0, cs_n=0, mosi=mosi)
            await Timer(sclk_half_ns, unit="ns")
            # Sample MISO on rising edge of SCLK
            dut.ui_in.value = _pack_ui(sclk=1, cs_n=0, mosi=mosi)
            miso = (int(dut.uo_out.value) >> 0) & 1
            rx = (rx << 1) | miso
            await Timer(sclk_half_ns, unit="ns")
        rx_words.append(rx)

    # Deassert CS_N high and wait >= 10 clk cycles between transactions
    dut.ui_in.value = _pack_ui(sclk=0, cs_n=1, mosi=0)
    await ClockCycles(dut.clk, 12)
    return rx_words


@cocotb.test()
async def test_spi_and_minicore(dut):
    """Verify SPI heartbeat/echo, IMEM write+readback, and core execution."""
    # 50 MHz system clock (20 ns period)
    clock = Clock(dut.clk, 20, unit="ns")
    cocotb.start_soon(clock.start())

    dut.ena.value = 1
    dut.uio_in.value = 0
    dut.ui_in.value = _pack_ui(sclk=0, cs_n=1, mosi=0)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)

    # 1. Heartbeat: 0x0001 -> word 2 is 0xFFFF
    rx = await spi_xfer(dut, [0x0001, 0x0000, 0x0000])
    dut._log.info(f"Heartbeat rx: {[hex(x) for x in rx]}")
    assert rx[2] == 0xFFFF, f"Expected 0xFFFF, got {hex(rx[2])}"

    # 2. Echo: 0x0002, 0xA55A -> word 2 is 0x0000, word 3 is 0xA55A
    rx = await spi_xfer(dut, [0x0002, 0xA55A, 0x0000, 0x0000])
    dut._log.info(f"Echo rx: {[hex(x) for x in rx]}")
    assert rx[2] == 0x0000 and rx[3] == 0xA55A, f"Bad echo: {[hex(x) for x in rx]}"

    # 3. Write 4-word program to IMEM at addr 0:
    #    0: POP r1, f2   (0xC108)
    #    1: ADDI r1, 5   (0x2105)
    #    2: PUSH f2, r1  (0xD018)
    #    3: JMP 0        (0xA000)
    prog = [0xC108, 0x2105, 0xD018, 0xA000]
    await spi_xfer(dut, [0x0011, 0x0000, len(prog)] + prog)

    # Read back IMEM from addr 0 (reply starts at word 4)
    rx = await spi_xfer(dut, [0x0010, 0x0000, len(prog)] + [0x0000] * (len(prog) + 1))
    dut._log.info(f"IMEM readback: {[hex(x) for x in rx[4:4+len(prog)]]}")
    assert rx[4 : 4 + len(prog)] == prog, f"IMEM mismatch: {rx[4:4+len(prog)]}"

    # 4. Push 0x1234 to Core 0 H2C FIFO (0x001A, size=1, data=0x1234)
    await spi_xfer(dut, [0x001A, 0x0001, 0x1234])

    # 5. Start Core 0 (0x0020), let it execute, then stop (0x0021)
    await spi_xfer(dut, [0x0020])
    await ClockCycles(dut.clk, 20)
    await spi_xfer(dut, [0x0021])

    # 6. Pop 1 word from Core 0 C2H FIFO (0x001B, size=1 -> reply at word 3)
    rx = await spi_xfer(dut, [0x001B, 0x0001, 0x0000, 0x0000])
    dut._log.info(f"C2H pop rx: {[hex(x) for x in rx]}")
    assert rx[3] == 0x1239, f"Expected 0x1239 (0x1234 + 5), got {hex(rx[3])}"
