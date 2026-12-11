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
