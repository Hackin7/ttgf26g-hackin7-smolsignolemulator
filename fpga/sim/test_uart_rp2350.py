# SPDX-License-Identifier: Apache-2.0
"""Core UART TX over lane P0 to the RP2350 GP15 trace (chip-uart image)."""
import cocotb
from cocotb.task import bridge
from cocotb.triggers import Edge, Timer, with_timeout

from test_chip_harness import CLOCK_HZ, initialize, load_client


async def receive(tb, count, bit_ns):
    """Decode count 8N1 frames from host_aux[2], as the RP2350 UART would."""
    result = []
    for _ in range(count):
        while str(tb.uart_rx.value) != "1":
            await Edge(tb.uart_rx)
        while str(tb.uart_rx.value) != "0":
            await Edge(tb.uart_rx)
        await Timer(bit_ns * 1.5, unit="ns", round_mode="round")
        value = 0
        for bit in range(8):
            value |= int(str(tb.uart_rx.value) == "1") << bit
            await Timer(bit_ns, unit="ns", round_mode="round")
        assert str(tb.uart_rx.value) == "1", "Missing stop bit"
        result.append(value)
    return bytes(result)


@cocotb.test()
async def uart_tx_to_rp2350_gp15(tb):
    await initialize(tb)
    assert str(tb.uart_rx.value) == "1", "GP15 must idle high"
    client = load_client(tb)
    device = client.Production()
    payload = bytes([0x00, 0xFF, 0x55, 0xAA, 0x81, 0x3C, 0x0D, 0x0A])
    for baud in (115200, 9600):
        await bridge(client.reset)()
        hold, divider = client.uart_timing(CLOCK_HZ, baud)
        program = client.uart_tx_program(hold)
        await bridge(device.write_program)(program)
        assert await bridge(device.read_program)(len(program)) == program
        await bridge(device.set_divider)(divider)
        await bridge(device.start)()
        bit_ns = hold * divider * 1e9 / CLOCK_HZ
        # The client's priming byte (0xFF) precedes the payload.
        frames = cocotb.start_soon(with_timeout(
            receive(tb, len(payload) + 1, bit_ns), int(20 * bit_ns * (len(payload) + 4)), "ns"))
        await bridge(device.push)([0xFF] + list(payload))
        got = await frames
        assert got == bytes([0xFF]) + payload, "%d baud: %r" % (baud, got)
        tb._log.info("UART TX %d baud (hold %d x div %d): %s", baud, hold, divider, got.hex())
    await bridge(client.reset)()


async def send(tb, value, bit_ns):
    """Transmit one 8N1 frame on GP14, as the RP2350 UART would."""
    for level in [0] + [(value >> bit) & 1 for bit in range(8)] + [1]:
        tb.rp_uart_tx.value = level
        await Timer(bit_ns, unit="ns", round_mode="round")


@cocotb.test()
async def uart_rx_from_rp2350_gp14(tb):
    tb.rp_uart_tx.value = 1
    await initialize(tb)
    client = load_client(tb)
    device = client.Production()
    payload = bytes([0x00, 0xFF, 0x55, 0xAA, 0x81, 0x3C, 0x0D, 0x0A])
    for baud in (115200, 9600):
        await bridge(client.reset)()
        half, divider = client.uart_rx_timing(CLOCK_HZ, baud)
        program = client.uart_rx_program(half)
        await bridge(device.write_program)(program)
        assert await bridge(device.read_program)(len(program)) == program
        await bridge(device.set_divider)(divider)
        await bridge(device.start)()
        # Real UART bit time (not the rounded lane timing) checks tolerance.
        bit_ns = 1e9 / baud
        words = []
        for value in payload:
            await send(tb, value, bit_ns)
            words += await bridge(device.pop)(1)
        assert words == [(v << 8) | 1 for v in payload], "%d baud: %s" % (
            baud, [hex(w) for w in words])
        assert await bridge(device.free)(True) == 1, "Unexpected extra RX word"
        tb._log.info("UART RX %d baud (half %d x div %d): %s", baud, half, divider,
                     bytes(w >> 8 for w in words).hex())
    await bridge(client.reset)()


@cocotb.test()
async def uart_rx_framing_check_16_words(tb):
    """16-word receiver: good frames, a forced framing error, then recovery."""
    client = load_client(tb)
    if client.IMEM_DEPTH < 16:
        tb._log.info("Skipped: needs a 16-word IMEM (simulating %d)", client.IMEM_DEPTH)
        return
    tb.rp_uart_tx.value = 1
    await initialize(tb)
    device = client.Production()
    for baud in (115200, 9600):
        await bridge(client.reset)()
        half, divider = client.uart_rx_timing(CLOCK_HZ, baud)
        program = client.uart_rx_framed_program(half)
        assert len(program) == 16
        await bridge(device.write_program)(program)
        assert await bridge(device.read_program)(16) == program
        await bridge(device.set_divider)(divider)
        await bridge(device.start)()
        bit_ns = 1e9 / baud
        for value in (0x00, 0xFF, 0xA5):
            await send(tb, value, bit_ns)
            word = (await bridge(device.pop)(1))[0]
            assert word >> 8 == value and word & 0x03 == 0x03, hex(word)
        # 0x00 at half rate: still low at the stop-bit sample -> framing error.
        await send(tb, 0x00, 2 * bit_ns)
        word = (await bridge(device.pop)(1))[0]
        assert word >> 8 == 0 and word & 0x02 == 0, "Framing error not flagged: %s" % hex(word)
        await send(tb, 0x5A, bit_ns)
        word = (await bridge(device.pop)(1))[0]
        assert word >> 8 == 0x5A and word & 0x03 == 0x03, "No recovery: %s" % hex(word)
        tb._log.info("Framed UART RX %d baud: good frames, framing error flagged, recovered", baud)
    await bridge(client.reset)()
