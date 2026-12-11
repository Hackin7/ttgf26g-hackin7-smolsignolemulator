# SPDX-FileCopyrightText: © 2026 Hackin7 / nuslayschips
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer


def _pack_ui(sclk=0, cs_n=1, mosi=0):
    return (sclk & 1) | ((cs_n & 1) << 1) | ((mosi & 1) << 2)


async def spi_xfer(dut, tx_words, sclk_half_ns=200):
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
            miso = (int(dut.uo_out.value) >> 0) & 1
            dut.ui_in.value = _pack_ui(sclk=1, cs_n=0, mosi=mosi)
            rx = (rx << 1) | miso
            await Timer(sclk_half_ns, unit="ns")
        rx_words.append(rx)

    # Deassert CS_N high and wait >= 10 clk cycles between transactions
    dut.ui_in.value = _pack_ui(sclk=0, cs_n=1, mosi=0)
    await ClockCycles(dut.clk, 12)
    return rx_words


async def lane_loopback(dut):
    """Feed driven lane outputs back into lane inputs (uio_in[3:0])."""
    while True:
        await Timer(5, unit="ns")
        try:
            out_val = int(dut.uio_out.value)
            oe_val = int(dut.uio_oe.value)
            dut.uio_in.value = out_val & oe_val
        except ValueError:
            dut.uio_in.value = 0


@cocotb.test()
async def test_spi_minicore_and_lane(dut):
    """Verify SPI heartbeat/echo, IMEM, mini-core ALU, and Lane 0 drive+sample."""
    # 20 MHz system clock (50 ns period, safe for #1 unit-delay GL sim)
    clock = Clock(dut.clk, 50, unit="ns")
    cocotb.start_soon(clock.start())
    cocotb.start_soon(lane_loopback(dut))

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

    # 3. Write 4-word ALU program to IMEM at addr 0:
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

    # 4. Push 0x1234 to Core 0 H2C FIFO, run core, pop 0x1239 from C2H FIFO
    await spi_xfer(dut, [0x001A, 0x0001, 0x1234])
    await spi_xfer(dut, [0x0020])
    await ClockCycles(dut.clk, 20)
    await spi_xfer(dut, [0x0021])

    rx = await spi_xfer(dut, [0x001B, 0x0001, 0x0000, 0x0000])
    dut._log.info(f"C2H pop rx: {[hex(x) for x in rx]}")
    assert rx[3] == 0x1239, f"Expected 0x1239 (0x1234 + 5), got {hex(rx[3])}"

    # 5. Lane 0 test: configure divider (CMD_L0_CLKDIV=0x0014, int=2, frac=128)
    await spi_xfer(dut, [0x0014, 0x0002, 0x0080])

    # Load 5-word lane loopback program into IMEM at addr 0:
    #    0: POP  r1, f2  (0xC108)  -- read lane cmd from host H2C
    #    1: PUSH f0, r1  (0xD010)  -- drive lane 0
    #    2: POP  r2, f0  (0xC200)  -- read lane 0 sample response
    #    3: PUSH f2, r2  (0xD028)  -- send sample back to host C2H
    #    4: JMP  4       (0xA004)  -- halt
    lane_prog = [0xC108, 0xD010, 0xC200, 0xD028, 0xA004]
    await spi_xfer(dut, [0x0011, 0x0000, len(lane_prog)] + lane_prog)

    # Push lane command 0xC0F5 (SD=3, W=0, hold=0->1, OE=0xF, OUT=0x5)
    await spi_xfer(dut, [0x001A, 0x0001, 0xC0F5])
    await spi_xfer(dut, [0x0020])
    await ClockCycles(dut.clk, 30)
    await spi_xfer(dut, [0x0021])

    # Verify lane pins driven and sample returned via C2H FIFO
    assert (int(dut.uio_out.value) & 0xF) == 0x5, f"Expected lane out 0x5, got {hex(int(dut.uio_out.value))}"
    assert (int(dut.uio_oe.value) & 0xF) == 0xF, f"Expected lane oe 0xF, got {hex(int(dut.uio_oe.value))}"
    rx = await spi_xfer(dut, [0x001B, 0x0001, 0x0000, 0x0000])
    dut._log.info(f"Lane sample rx: {[hex(x) for x in rx]}")
    assert rx[3] == 0x0005, f"Expected lane sample 0x0005, got {hex(rx[3])}"
