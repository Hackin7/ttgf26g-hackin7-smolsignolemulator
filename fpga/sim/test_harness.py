"""Exercise SPI through the real board wrapper, clock/reset, and adapter."""
import cocotb
from cocotb.triggers import Timer


async def wait(ns):
    await Timer(ns, unit="ns")


async def reset(dut):
    dut.host_cs_n.value = 1
    dut.host_sck.value = 0
    dut.host_rst_n.value = 0
    await wait(1000)
    assert int(dut.led.value) == 0
    dut.host_rst_n.value = 1
    await wait(1000)


async def transfer(dut, data, half=500, bits=None):
    dut.host_cs_n.value = 0
    await wait(1103)  # Deliberately unrelated to the core clock phase.
    incoming = []
    count = 0
    for value in data:
        received = 0
        for bit in range(7, -1, -1):
            if bits is not None and count == bits:
                dut.host_cs_n.value = 1
                await wait(1201)
                return incoming
            dut.host_mosi.value = (value >> bit) & 1
            await wait(half)
            dut.host_sck.value = 1
            await wait(1)
            received = (received << 1) | int(dut.host_miso.value)
            await wait(half - 1)
            dut.host_sck.value = 0
            count += 1
        incoming.append(received)
    await wait(1109)
    dut.host_cs_n.value = 1
    await wait(1201)
    return incoming


async def read(dut, address, half=500):
    result = await transfer(dut, [1, address >> 8, address & 255, 0, 0, 0, 0], half)
    return result[5] * 256 + result[6]


async def write(dut, address, value, half=500):
    await transfer(dut, [2, address >> 8, address & 255, value >> 8, value & 255], half)


@cocotb.test()
async def demo_and_board_wiring(dut):
    await reset(dut)
    # Unused board buses are released, and configuration flash is deselected.
    for bus in (dut.host_aux, dut.pmod_j2, dut.shared_io, dut.flash_dq):
        assert all(c.lower() == "z" for c in str(bus.value))
    assert int(dut.flash_cs_n.value) == 1
    for half in (500, 733, 1109):
        assert await read(dut, 0, half) == 0x4754
        assert await read(dut, 1, half) == 0x0100
        for value in (0, 0xFFFF, 0x5555, 0xAAAA, 1, 0x8000, 0x1234):
            await write(dut, 2, value, half)
            assert await read(dut, 2, half) == value
        assert (int(dut.led.value) & 0xFE) == 0x34
        assert (int(dut.led.value) & 1) == int(dut.host_miso.value)

    # Every incomplete write boundary must preserve the last complete word.
    for length in (1, 7, 8, 15, 23, 24, 31, 39):
        await transfer(dut, [2, 0, 2, 0xDE, 0xAD], bits=length)
        assert await read(dut, 2) == 0x1234
    await write(dut, 0, 0)
    await write(dut, 1, 0)
    await write(dut, 5, 0xFFFF)
    await write(dut, 0xFFFF, 0xDEAD)
    assert await read(dut, 0) == 0x4754
    assert await read(dut, 1) == 0x0100
    assert await read(dut, 0xFFFF) == 0
    await transfer(dut, [0xFE, 0, 2, 0xDE, 0xAD])
    assert await read(dut, 2) == 0x1234

    # Chip input path and each physical wrapper tri-state path.
    assert all(c.lower() == "z" for c in str(dut.pmod_j1.value))
    dut.external_oe.value = 0xFF
    for value in (0, 0xFF, 0xA5, 0x5A):
        dut.external_data.value = value
        await wait(100)
        assert await read(dut, 5) == value
    dut.external_oe.value = 0
    for bit in range(8):
        await write(dut, 3, 1 << bit)
        await write(dut, 4, 1 << bit)
        assert await read(dut, 3) == 1 << bit
        assert await read(dut, 4) == 1 << bit
        pins = str(dut.pmod_j1.value).lower()[::-1]
        assert pins[bit] == "1"
        assert all(pins[n] == "z" for n in range(8) if n != bit)
    await write(dut, 3, 0xA5)
    await write(dut, 4, 0xFF)
    assert int(dut.pmod_j1.value) == 0xA5
    assert await read(dut, 5) == 0xA5

    # Reset clears the DUT even if the host was partway through a transaction.
    dut.host_cs_n.value = 0
    await wait(1500)
    dut.host_mosi.value = 1
    dut.host_sck.value = 1
    await wait(600)
    dut.host_rst_n.value = 0
    await wait(1000)
    assert int(dut.led.value) == 0
    await reset(dut)
    assert await read(dut, 2) == 0
    assert await read(dut, 3) == 0
    assert await read(dut, 4) == 0
    assert all(c.lower() == "z" for c in str(dut.pmod_j1.value))
    await write(dut, 2, 0xBEEF)
    # Exposing physical buttons must not add reset or other logic to top.
    dut.btn.value = 0
    dut.btn_grey_n.value = 0
    dut.btn_rst_n.value = 0
    assert await read(dut, 2) == 0xBEEF
    await reset(dut)
    assert await read(dut, 2) == 0
    assert await read(dut, 0) == 0x4754
