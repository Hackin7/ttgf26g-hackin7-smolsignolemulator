# SPDX-FileCopyrightText: © 2026 Hackin7 / nuslayschips
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer


def _pack_ui(sclk=0, cs_n=1, mosi=0):
    return (sclk & 1) | ((cs_n & 1) << 1) | ((mosi & 1) << 2)


async def spi_xfer(dut, tx_words, sclk_half_ns=320):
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
        await Timer(10, unit="ns")
        try:
            out_val = int(dut.uio_out.value)
            oe_val = int(dut.uio_oe.value)
            dut.uio_in.value = out_val & oe_val
        except ValueError:
            dut.uio_in.value = 0


async def uart_rx_byte(dut, bit_clks):
    """Receive one 8N1 UART byte from uio_out[0] (TX) at bit_clks system clocks/bit."""
    # Wait for TX idle high
    for _ in range(bit_clks * 4):
        await ClockCycles(dut.clk, 1)
        if (int(dut.uio_out.value) & 1) == 1 and (int(dut.uio_oe.value) & 1) == 1:
            break
    else:
        raise AssertionError("UART TX never went idle high")

    # Wait for start bit falling edge (TX == 0)
    for _ in range(bit_clks * 40):
        await ClockCycles(dut.clk, 1)
        if (int(dut.uio_out.value) & 1) == 0:
            break
    else:
        raise AssertionError("UART TX start bit not seen")

    # Sample at mid-bit of start bit
    await ClockCycles(dut.clk, bit_clks // 2)
    assert (int(dut.uio_out.value) & 1) == 0, "UART start bit glitch"

    # Sample 8 data bits LSB first
    byte_val = 0
    for i in range(8):
        await ClockCycles(dut.clk, bit_clks)
        bit = int(dut.uio_out.value) & 1
        byte_val |= bit << i

    # Sample stop bit (must be 1)
    await ClockCycles(dut.clk, bit_clks)
    stop_bit = int(dut.uio_out.value) & 1
    assert stop_bit == 1, f"UART stop bit was {stop_bit}, expected 1"
    return byte_val


@cocotb.test()
async def test_spi_minicore_lane_and_uart_tx(dut):
    """Verify SPI, 16x16 IMEM, mini-core ALU, Lane 0 drive+sample, and 8N1 UART TX."""
    # 12.5 MHz system clock (80 ns period, matches CLOCK_PERIOD=80 in config.json)
    clock = Clock(dut.clk, 80, unit="ns")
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

    # 3. Full 20-word latch IMEM write/readback (addresses 0..19), then load ALU prog
    mem_pat = [(0xA500 | i) for i in range(20)]
    await spi_xfer(dut, [0x0011, 0x0000, len(mem_pat)] + mem_pat)
    rx = await spi_xfer(dut, [0x0010, 0x0000, len(mem_pat)] + [0x0000] * (len(mem_pat) + 1))
    assert rx[4 : 4 + len(mem_pat)] == mem_pat, f"20-word IMEM mismatch: {[hex(x) for x in rx[4:4+len(mem_pat)]]}"

    prog = [0xC108, 0x2105, 0xD018, 0xA000]
    await spi_xfer(dut, [0x0011, 0x0000, len(prog)] + prog)
    rx = await spi_xfer(dut, [0x0010, 0x0000, len(prog)] + [0x0000] * (len(prog) + 1))
    dut._log.info(f"IMEM readback: {[hex(x) for x in rx[4:4+len(prog)]]}")
    assert rx[4 : 4 + len(prog)] == prog, f"IMEM mismatch: {rx[4:4+len(prog)]}"

    # 4. Mini-core ALU: 0x1234 + 5 -> 0x1239
    await spi_xfer(dut, [0x001A, 0x0001, 0x1234])
    await spi_xfer(dut, [0x0020])
    await ClockCycles(dut.clk, 20)
    await spi_xfer(dut, [0x0021])
    rx = await spi_xfer(dut, [0x001B, 0x0001, 0x0000, 0x0000])
    dut._log.info(f"C2H pop rx: {[hex(x) for x in rx]}")
    assert rx[3] == 0x1239, f"Expected 0x1239, got {hex(rx[3])}"

    # 5. Lane 0 drive + loopback sample (and STOP pauses lane without clearing pins)
    await spi_xfer(dut, [0x0014, 0x0002, 0x0000])
    lane_prog = [0xC108, 0xD010, 0xC200, 0xD028, 0xA004]
    await spi_xfer(dut, [0x0011, 0x0000, len(lane_prog)] + lane_prog)
    await spi_xfer(dut, [0x001A, 0x0001, 0xC0F5])
    await spi_xfer(dut, [0x0020])
    await ClockCycles(dut.clk, 30)
    await spi_xfer(dut, [0x0021])
    assert (int(dut.uio_out.value) & 0xF) == 0x5, f"Expected lane out 0x5, got {hex(int(dut.uio_out.value))}"
    assert (int(dut.uio_oe.value) & 0xF) == 0xF, f"Expected lane oe 0xF, got {hex(int(dut.uio_oe.value))}"
    rx = await spi_xfer(dut, [0x001B, 0x0001, 0x0000, 0x0000])
    dut._log.info(f"Lane sample rx: {[hex(x) for x in rx]}")
    assert rx[3] == 0x0005, f"Expected lane sample 0x0005, got {hex(rx[3])}"

    # 6. 13-instruction 8N1 UART TX program on Lane 0 Pin 0 (uio_out[0])
    #    Uses only r0..r2, div_int = 16 clocks per baud bit
    bit_clks = 16
    await spi_xfer(dut, [0x0014, bit_clks, 0x0000])
    uart_tx_prog = [
        0x7010,  # 0:  LI   r0, 0x10    ; r0 = 0x0010 (OE=1, TX=0)
        0x8001,  # 1:  LIH  r0, 0x01    ; r0 = 0x0110 (hold=1, OE=1, TX=0)
        0xC108,  # 2:  POP  r1, f2      ; r1 = 0x00BB (byte from host H2C FIFO)
        0x8101,  # 3:  LIH  r1, 0x01    ; r1 = 0x01BB (bit 8 = 1 -> stop bit)
        0x1110,  # 4:  SLLI r1, 1       ; r1 = {stop=1, byte[7:0], start=0}
        0x021A,  # 5:  MV   r2, r1      ; r2 = r1
        0x3201,  # 6:  ANDI r2, 1       ; r2 = current TX bit (0 or 1)
        0x0203,  # 7:  OR   r2, r0      ; r2 = 0x0110 | bit (hold=1, OE=1, TX=bit)
        0xD020,  # 8:  PUSH f0, r2      ; emit bit for 1 tick
        0x1111,  # 9:  SRLI r1, 1       ; next bit
        0x6100,  # 10: CMPI r1, 0       ; Z = (r1 == 0)
        0x9205,  # 11: BNE  5           ; loop for all 10 bits (start+8 data+stop)
        0xA002,  # 12: JMP  2           ; wait for next byte (TX stays HIGH)
    ]
    assert len(uart_tx_prog) == 13
    await spi_xfer(dut, [0x0011, 0x0000, len(uart_tx_prog)] + uart_tx_prog)
    await spi_xfer(dut, [0x0020])
    await ClockCycles(dut.clk, 20)

    for tx_byte in [0x55, 0xA3]:
        rx_task = cocotb.start_soon(uart_rx_byte(dut, bit_clks))
        await spi_xfer(dut, [0x001A, 0x0001, tx_byte])
        got_byte = await rx_task
        dut._log.info(f"UART TX sent {hex(tx_byte)}, decoded {hex(got_byte)}")
        assert got_byte == tx_byte, f"UART mismatch: expected {hex(tx_byte)}, got {hex(got_byte)}"

    await spi_xfer(dut, [0x0021])
