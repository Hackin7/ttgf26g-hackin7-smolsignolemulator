# SPDX-License-Identifier: Apache-2.0
"""chip-bus image: lane P0..P3 on the display bus shared with RP2350 GP2..GP5.

cocotb models stand in for the RP2350 PIO programs used on hardware: an SPI
sniffer (MOSI sampled on SCK rising) and an SPI target (MISO changes on CS
falling and SCK falling).
"""
import cocotb
from cocotb.task import bridge
from cocotb.triggers import ClockCycles, Edge, FallingEdge, RisingEdge, Timer

from test_chip_harness import initialize, load_client


def bus_bit(tb, index):
    return str(tb.rp_bus_in.value)[::-1][index]


@cocotb.test()
async def bus_wiring_both_directions(tb):
    await initialize(tb)
    client = load_client(tb)
    device = client.Production()
    await bridge(device.write_program)(client.LANE_PROGRAM)
    await bridge(device.set_divider)(4)
    await bridge(device.start)()
    for pattern in (0x0, 0xF, 0x5, 0xA, 0x1, 0x2, 0x4, 0x8):
        await bridge(device.push)([0xC1F0 | pattern])
        assert (await bridge(device.pop)(1))[0] == pattern
        seen = sum((bus_bit(tb, i) == "1") << i for i in range(4))
        assert seen == pattern, "RP2350 side saw %x for %x" % (seen, pattern)
    tb.rp_oe.value = 0xF
    for pattern in (0x0, 0xF, 0x5, 0xA, 0x1, 0x2, 0x4, 0x8):
        tb.rp_out.value = pattern
        await bridge(device.push)([0xC100])
        got = (await bridge(device.pop)(1))[0]
        assert got == pattern, "Lane saw %x for %x" % (got, pattern)
    tb.rp_oe.value = 0
    await bridge(client.reset)()


async def sniff(tb, count):
    """MOSI (GP2) sampled on SCK (GP3) rising, MSB first."""
    result = []
    for _ in range(count):
        value = 0
        for _ in range(8):
            while bus_bit(tb, 1) != "0":
                await Edge(tb.rp_bus_in)
            while bus_bit(tb, 1) != "1":
                await Edge(tb.rp_bus_in)
            value = value << 1 | (bus_bit(tb, 0) == "1")
        result.append(value)
    return bytes(result)


@cocotb.test()
async def spi_write_13_words(tb):
    await initialize(tb)
    client = load_client(tb)
    device = client.Production()
    payload = bytes([0x00, 0xFF, 0xA5, 0x5A, 0x81, 0x7E, 0x01, 0x80])
    for hold in (0, 1):
        await bridge(client.reset)()
        program = client.spi_write_program(hold)
        assert len(program) == 13
        await bridge(device.write_program)(program)
        await bridge(device.set_divider)(4)
        await bridge(device.start)()
        task = cocotb.start_soon(sniff(tb, len(payload)))
        await bridge(device.push)([client.bitrev8(b) | 0x100 for b in payload])
        got = await task
        assert got == payload, "hold %d: %s" % (hold, got.hex())
        assert bus_bit(tb, 2) == "0", "CS should stay asserted"
        tb._log.info("SPI write hold %d: %s", hold, got.hex())
    await bridge(client.reset)()


async def target(tb, payload):
    """Drive MISO (GP2): first bit when CS (GP4) falls, next bit after each SCK fall."""
    bits = [b >> (7 - i) & 1 for b in payload for i in range(8)]
    while bus_bit(tb, 2) != "0":
        await Edge(tb.rp_bus_in)
    tb.rp_oe.value = 0x1
    for index, bit in enumerate(bits):
        if index:
            while bus_bit(tb, 1) != "1":
                await Edge(tb.rp_bus_in)
            while bus_bit(tb, 1) != "0":
                await Edge(tb.rp_bus_in)
        await Timer(20, unit="ns")  # PIO + pad delay after the edge
        tb.rp_out.value = bit


@cocotb.test()
async def spi_read_12_words(tb):
    await initialize(tb)
    client = load_client(tb)
    device = client.Production()
    payload = bytes([0x00, 0xFF, 0xA5, 0x5A, 0x81, 0x7E, 0x01, 0x80])
    for hold in (1, 4):
        tb.rp_oe.value = 0
        await bridge(client.reset)()
        program = client.spi_read_program(hold)
        assert len(program) == 12
        await bridge(device.write_program)(program)
        await bridge(device.set_divider)(4)
        task = cocotb.start_soon(target(tb, payload))
        await bridge(device.start)()
        got = bytearray()
        for _ in payload:
            await bridge(device.push)([0x0001])
            word = (await bridge(device.pop)(1))[0]
            assert word >> 8 == 1, hex(word)
            got.append(word & 0xFF)
        assert bytes(got) == payload, "hold %d: %s" % (hold, bytes(got).hex())
        task.cancel()
        tb._log.info("SPI read hold %d: %s", hold, bytes(got).hex())
    tb.rp_oe.value = 0
    await bridge(client.reset)()
