"""GreyMecha REPL helper for tt_um_hackin7_smolsignolemulator. Import is inert; call load() or init() explicitly.

Copy this file and tt_chip_demo.bit to CIRCUITPY's root. Stop the badge menu:
    import tt_chip_test as chip
    chip.load('/tt_chip_demo.bit')
    chip.test()
    chip.deinit()
"""
import sys
import time

SPI_HZ = 1_000_000
FPGA_CLOCK_HZ = 310_000_000 / 12
LOCK_TIMEOUT = 2.0
CS_MARGIN = 0.00001
DEVICE_ID = 0x4754
VERSION = 0x0100
# RP2350 hardware SPI1; the FPGA wrapper maps these to the chip's SPI pins.
SCLK_PIN = "GP10"
MOSI_PIN = "GP11"
MISO_PIN = "GP8"
CS_PIN = "GP9"
RESET_PIN = "GP12"

_spi = None
_cs = None
_rst = None


def _release(obj):
    if obj is not None:
        obj.deinit()


def release_badge_resources():
    """Release known stopped-menu handles without importing hardware.main."""
    for name in ("hardware.main", "hardware"):
        module = sys.modules.get(name)
        state = getattr(module, "hw_state", None)
        if not isinstance(state, dict):
            continue
        overlay = state.get("fpga_overlay")
        if overlay is not None:
            existing = getattr(overlay, "existing_state", None)
            if isinstance(existing, (list, tuple)):
                for pin in existing:
                    _release(pin)
            else:
                _release(existing)  # UART mode owns a bus rather than pins.
            overlay.existing_state = None
            _release(getattr(overlay, "jtag_rst", None))
            overlay.jtag_rst = None
            overlay.deinit()
            state["fpga_overlay"] = None
        _release(state.get("jtag_rst"))
        state["jtag_rst"] = None
    import displayio
    displayio.release_displays()


def init(baudrate=SPI_HZ):
    """Claim hardware SPI and reset pins; release reset after startup."""
    global _spi, _cs, _rst
    if not isinstance(baudrate, int) or not 1_000 <= baudrate <= 1_000_000:
        raise ValueError("Initial harness SPI supports 1000..1000000 Hz")
    deinit()
    import board
    import digitalio
    import busio
    try:
        _rst = digitalio.DigitalInOut(getattr(board, RESET_PIN))
        _rst.switch_to_output(value=False)
        _cs = digitalio.DigitalInOut(getattr(board, CS_PIN))
        _cs.switch_to_output(value=True)
        _spi = busio.SPI(clock=getattr(board, SCLK_PIN),
                         MOSI=getattr(board, MOSI_PIN), MISO=getattr(board, MISO_PIN))
        # configure() belongs under the SPI lock, including during setup.
        _configure(baudrate)
        reset()
    except BaseException:
        deinit()
        raise


def _lock():
    if _spi is None:
        raise RuntimeError("Call load() or init() first")
    deadline = time.monotonic() + LOCK_TIMEOUT
    while not _spi.try_lock():
        if time.monotonic() >= deadline:
            raise RuntimeError("SPI lock timed out; release the other SPI owner")
        time.sleep(0.001)


def _configure(baudrate):
    _lock()
    try:
        _spi.configure(baudrate=baudrate, polarity=0, phase=0, bits=8)
    finally:
        _spi.unlock()


def load(path="/tt_chip_demo.bit", baudrate=SPI_HZ):
    """Volatile FPGA programming using the badge's installed loader.

    Works with demo or production bitstreams; only test()/register helpers
    assume the demo protocol. Does not modify code.py or configuration flash.
    """
    # Reject missing files before tearing down the stopped badge menu.
    with open(path, "rb"):
        pass
    deinit()
    release_badge_resources()
    import hardware.fpga
    handle = hardware.fpga.upload_bitstream(path)
    try:
        time.sleep(0.05)
    finally:
        _release(handle)
    init(baudrate)
    print("Loaded:", path)


def reset():
    """Reset the selected chip, leaving SPI pins claimed for further tests."""
    if _rst is None:
        raise RuntimeError("Call load() or init() first")
    _cs.value = True
    _rst.value = False
    time.sleep(0.001)
    _rst.value = True
    time.sleep(0.001)


def transfer(payload):
    """Raw, full-duplex SPI bytes under a single CS assertion."""
    outgoing = bytes(payload)
    incoming = bytearray(len(outgoing))
    _lock()
    try:
        _cs.value = False
        time.sleep(CS_MARGIN)
        _spi.write_readinto(outgoing, incoming)
        time.sleep(CS_MARGIN)
    finally:
        _cs.value = True
        _spi.unlock()
        time.sleep(CS_MARGIN)
    return incoming


def _word(value, name):
    if not isinstance(value, int) or not 0 <= value <= 0xFFFF:
        raise ValueError(name + " must be a 16-bit unsigned integer")


def read_reg(address):
    """Demo protocol: header, two dummy bytes, two response bytes."""
    _word(address, "address")
    reply = transfer(bytes((1, address >> 8, address & 255, 0, 0, 0, 0)))
    return (reply[5] << 8) | reply[6]


def write_reg(address, value):
    """Demo protocol: one complete 16-bit register write."""
    _word(address, "address")
    _word(value, "value")
    transfer(bytes((2, address >> 8, address & 255, value >> 8, value & 255)))


def test():
    """Demo smoke test. Resets scratch/GPIO controls; leaves pins claimed."""
    assert read_reg(0) == DEVICE_ID, "Wrong device ID; check bitstream and SPI pins"
    assert read_reg(1) == VERSION, "Unexpected demo version"
    for value in (0, 0xFFFF, 0x5555, 0xAAAA, 1, 0x8000, 0x1234):
        write_reg(2, value)
        assert read_reg(2) == value, "Scratch mismatch at 0x%04x" % value
    reset()
    assert read_reg(2) == 0, "Scratch did not reset"
    assert read_reg(3) == 0 and read_reg(4) == 0, "GPIO controls did not reset"
    print("PASS: demo identity, scratch patterns, and reset")
    return True


IMEM_DEPTH = 13      # program words: 13 (DFF IMEM) or 16 (latch IMEM); run.py sets it
FIFO_DEPTH = 1       # host FIFOs and lane FIFOs hold one word
DIV_MAX = 256        # 8-bit lane divider; 0 encodes 256 clocks/tick
HOLD_MAX = 31        # lane command hold field


class Production:
    """Single-core smolsignolemulator word protocol over a byte transport."""

    def __init__(self, transport=None):
        self.transport = transfer if transport is None else transport

    def exchange(self, words):
        payload = bytearray()
        for word in words:
            _word(word, "word")
            payload.extend((word >> 8, word & 255))
        reply = self.transport(payload)
        if len(reply) != len(payload):
            raise RuntimeError("Short SPI response")
        return [(reply[i] << 8) | reply[i + 1]
                for i in range(0, len(reply), 2)]

    def heartbeat(self):
        return self.exchange([0x0001, 0, 0])[2]

    def echo(self, value):
        return self.exchange([0x0002, value, 0, 0])[3]

    def start(self):
        self.exchange([0x0020])

    def stop(self):
        self.exchange([0x0021])

    def flush(self):
        self.exchange([0x0016])

    @staticmethod
    def _range(address, count):
        if (not isinstance(address, int) or not isinstance(count, int)
                or count < 1 or address < 0 or address + count > IMEM_DEPTH):
            raise ValueError("Burst exceeds the %d-word program memory" % IMEM_DEPTH)

    def write_program(self, words, address=0):
        """Write while the core is stopped; the IMEM has one shared read port."""
        words = list(words)
        self._range(address, len(words))
        self.exchange([0x0011, address, len(words)] + words)

    def read_program(self, count, address=0):
        self._range(address, count)
        # Memory reads have one dummy word after the length.
        return self.exchange([0x0010, address, count] + [0] * (count + 1))[4:]

    def set_divider(self, clocks):
        """Lane tick length in clocks (1..256). Ignored unless the lane is idle."""
        if not isinstance(clocks, int) or not 1 <= clocks <= DIV_MAX:
            raise ValueError("lane divider must be 1..256 clocks")
        self.exchange([0x0014, clocks & 0xFF, 0])

    def free(self, output=False):
        return self.exchange([0x0018 + int(output), 0, 0])[2]

    def _wait(self, ready, message, timeout):
        deadline = time.monotonic() + timeout
        while not ready():
            if time.monotonic() >= deadline:
                raise RuntimeError(message)
            time.sleep(0.0005)

    def push(self, words, timeout=1.0):
        """Push words one at a time; a full depth-1 FIFO would drop extras."""
        for word in words:
            _word(word, "word")
            self._wait(lambda: self.free() >= 1, "Input FIFO stayed full", timeout)
            self.exchange([0x001A, 1, word])

    def wait_output(self, timeout=1.0):
        self._wait(lambda: self.free(output=True) < FIFO_DEPTH,
                   "Timed out waiting for core output", timeout)

    def pop(self, count, timeout=1.0):
        """Pop words one at a time, waiting for each to arrive."""
        if not isinstance(count, int) or count < 1:
            raise ValueError("count must be positive")
        result = []
        for _ in range(count):
            self.wait_output(timeout)
            result.append(self.exchange([0x001B, 1, 0, 0])[3])
        return result


# POP r1,f2; ADDI r1,5; PUSH f2,r1; JMP 0.
ALU_PROGRAM = [0xC108, 0x2105, 0xD018, 0xA000]
# POP r1,f2; PUSH f0,r1; POP r2,f0; PUSH f2,r2; JMP 0.
LANE_PROGRAM = [0xC108, 0xD010, 0xC200, 0xD028, 0xA000]


def uart_tx_program(hold=1):
    """13-word 8N1 transmitter from test/test.py; one bit = hold lane ticks."""
    if not isinstance(hold, int) or not 1 <= hold <= HOLD_MAX:
        raise ValueError("hold must be 1..31")
    return [
        0x7010,         # LI   r0, 0x10      ; OE=1, TX=0
        0x8000 | hold,  # LIH  r0, hold      ; hold ticks per bit
        0xC108,         # POP  r1, f2        ; byte from host
        0x8101,         # LIH  r1, 0x01      ; stop bit
        0x1110,         # SLLI r1, 1         ; start bit
        0x021A,         # MV   r2, r1
        0x3201,         # ANDI r2, 1
        0x0203,         # OR   r2, r0
        0xD020,         # PUSH f0, r2        ; emit one bit
        0x1111,         # SRLI r1, 1
        0x6100,         # CMPI r1, 0
        0x9205,         # BNE  5
        0xA002,         # JMP  2             ; TX remains high
    ]


def uart_timing(clock_hz, baud):
    """Return (hold, divider) closest to clock_hz/baud, within 1%."""
    target = clock_hz / baud
    best = None
    for hold in range(1, HOLD_MAX + 1):
        divider = int(target / hold + 0.5)
        if not 1 <= divider <= DIV_MAX:
            continue
        error = abs(hold * divider - target) / target
        if best is None or error < best[0] - 1e-12:
            best = (error, hold, divider)
    if best is None or best[0] > 0.01:
        raise ValueError("%d baud is not reachable from %.0f Hz" % (baud, clock_hz))
    return best[1], best[2]


RX_HALF_MAX = 10     # delay command holds 3 half-bits: 3 x 10 <= 31


def uart_rx_program(half=1):
    """13-word 8N1 receiver on lane P1; one tick = 1/(2*half) of a bit.

    Each received byte reaches the host as (byte << 8) | 0x01. The lane
    times everything: wait for the start edge, wait 1.5 bits, then eight
    one-bit commands that each sample P1 one clock after they launch.
    """
    if not isinstance(half, int) or not 1 <= half <= RX_HALF_MAX:
        raise ValueError("half must be 1..10")
    return [
        0x7000,                    # LI    r0, 0        ; commands drive nothing
        0x802D,                    # LIH   r0, 0x2D     ; wait: falling edge on P1
        0xD000,                    # PUSH  f0, r0
        0x8000 | (3 * half),       # LIH   r0, 3*half   ; delay 1.5 bits
        0xD000,                    # PUSH  f0, r0
        0x8040 | (2 * half),       # LIH   r0, 0x40|2*half ; sample, hold 1 bit
        0x8101,                    # LIH   r1, 0x01     ; sentinel at bit 8
        0xD000,                    # PUSH  f0, r0       ; loop: one sample
        0xC113,                    # POPSR r1, f0, 1    ; shift in P1 at bit 15
        0x1103,                    # BTST  r1, 0        ; sentinel reached bit 0?
        0x9007,                    # BEQ   7
        0xD018,                    # PUSH  f2, r1       ; (byte << 8) | 0x01
        0xA001,                    # JMP   1            ; re-arm the wait
    ]


def uart_rx_timing(clock_hz, baud):
    """Return (half, divider): half x divider clocks = half a bit, within 1%."""
    target = clock_hz / (2 * baud)
    best = None
    for half in range(1, RX_HALF_MAX + 1):
        divider = int(target / half + 0.5)
        if not 1 <= divider <= DIV_MAX:
            continue
        error = abs(half * divider - target) / target
        if best is None or error < best[0] - 1e-12:
            best = (error, half, divider)
    if best is None or best[0] > 0.01:
        raise ValueError("%d baud is not reachable from %.0f Hz" % (baud, clock_hz))
    return best[1], best[2]


def uart_rx_framed_program(half=1):
    """16-word 8N1 receiver with a stop-bit check (needs a 16-word IMEM).

    Like uart_rx_program, then samples the middle of the stop bit with a
    1-clock command, so the next start-edge wait is armed in time for
    back-to-back bytes. The host gets (byte << 8) | 0x01 | pins: bit 1 is the
    stop level, 1 = good frame, 0 = framing error. START clears r0, so the
    commands' low byte (no outputs) needs no LI.
    """
    if not isinstance(half, int) or not 1 <= half <= RX_HALF_MAX:
        raise ValueError("half must be 1..10")
    return [
        0x802D,                    # 0  LIH   r0, 0x2D     ; wait: falling edge on P1
        0xD000,                    # 1  PUSH  f0, r0
        0x8000 | (3 * half),       # 2  LIH   r0, 3*half   ; delay 1.5 bits
        0xD000,                    # 3  PUSH  f0, r0
        0x8040 | (2 * half),       # 4  LIH   r0, 0x40|2*half ; sample, hold 1 bit
        0x8101,                    # 5  LIH   r1, 0x01     ; sentinel at bit 8
        0xD000,                    # 6  PUSH  f0, r0       ; loop: one sample
        0xC113,                    # 7  POPSR r1, f0, 1
        0x1103,                    # 8  BTST  r1, 0
        0x9006,                    # 9  BEQ   6
        0x8040,                    # 10 LIH   r0, 0x40     ; stop sample, 1 clock
        0xD000,                    # 11 PUSH  f0, r0
        0xC200,                    # 12 POP   r2, f0       ; pins mid-stop
        0x0213,                    # 13 OR    r2, r1       ; r1 keeps its 0x01 low byte
        0xD028,                    # 14 PUSH  f2, r2
        0xA000,                    # 15 JMP   0
    ]


def bitrev8(value):
    """Reverse 8 bits, so LSB-first shifting puts the MSB on the wire first."""
    return int("{:08b}".format(value & 0xFF)[::-1], 2)


def spi_write_program(hold=1):
    """13-word SPI controller, write-only, mode 0, MSB first.

    Pins: P0 MOSI, P1 SCK, P2 CS (held low). Each phase lasts `hold` ticks.
    The host pushes bitrev8(byte) | 0x100; the sentinel ends the byte.
    """
    if not isinstance(hold, int) or not 0 <= hold <= HOLD_MAX:
        raise ValueError("hold must be 0..31")
    return [
        0x7070,          # 0  LI   r0, 0x70     ; OE P0..P2, CS low
        0x8000 | hold,   # 1  LIH  r0, hold
        0xC108,          # 2  POP  r1, f2
        0x021A,          # 3  MV   r2, r1       ; bit:
        0x3201,          # 4  ANDI r2, 1
        0x0203,          # 5  OR   r2, r0       ; SCK low, MOSI = bit
        0xD020,          # 6  PUSH f0, r2
        0x4202,          # 7  ORI  r2, 2        ; SCK high: peer samples
        0xD020,          # 8  PUSH f0, r2
        0x1111,          # 9  SRLI r1, 1
        0x6101,          # 10 CMPI r1, 1        ; only the sentinel left?
        0x9203,          # 11 BNE  3
        0xA002,          # 12 JMP  2
    ]


def spi_read_program(hold=1):
    """12-word SPI controller, read-only, mode 0, MSB first.

    Pins: P0 MISO (input), P1 SCK, P2 CS (held low). Each phase lasts `hold`
    ticks; MISO is sampled 1 clock after SCK rises. The host pushes 0x0001
    (the sentinel) per byte and gets back 0x100 | byte.
    """
    if not isinstance(hold, int) or not 1 <= hold <= HOLD_MAX:
        raise ValueError("hold must be 1..31")
    return [
        0x7060,                  # 0  LI    r0, 0x60   ; SCK low, CS low
        0x8000 | hold,           # 1  LIH   r0, hold
        0x7262,                  # 2  LI    r2, 0x62   ; SCK high, CS low
        0x8240 | hold,           # 3  LIH   r2, 0x40|hold ; + sample 1 clock in
        0xC108,                  # 4  POP   r1, f2     ; request = sentinel 0x0001
        0xD000,                  # 5  PUSH  f0, r0     ; bit: SCK low
        0xD020,                  # 6  PUSH  f0, r2     ;      SCK high + sample
        0xC102,                  # 7  POPSL r1, f0, 0  ; MISO on P0
        0x1183,                  # 8  BTST  r1, 8
        0x9005,                  # 9  BEQ   5
        0xD018,                  # 10 PUSH  f2, r1     ; 0x100 | byte
        0xA004,                  # 11 JMP   4
    ]


def production_test():
    """Destructive smoke test of SPI, IMEM, host FIFOs and the mini-core."""
    device = Production()
    reset()
    try:
        assert device.heartbeat() == 0xFFFF, "Heartbeat mismatch"
        for value in (0, 0xFFFF, 0x5555, 0xAAAA, 0x1234):
            assert device.echo(value) == value, "Echo mismatch"
        assert device.free() == 1 and device.free(output=True) == 1, "FIFOs not empty after reset"
        for seed in (0x1D2B, 0xA5A5):
            words = [((seed * (i + 7)) ^ (i << 12)) & 0xFFFF for i in range(IMEM_DEPTH)]
            device.write_program(words)
            assert device.read_program(IMEM_DEPTH) == words, "IMEM mismatch"
        device.write_program([0xBEEF, 0x0F0F], address=IMEM_DEPTH - 2)
        assert device.read_program(2, address=IMEM_DEPTH - 2) == [0xBEEF, 0x0F0F], "IMEM offset mismatch"

        device.write_program(ALU_PROGRAM)
        assert device.read_program(len(ALU_PROGRAM)) == ALU_PROGRAM, "ALU program mismatch"
        device.start()
        for value in (0x0000, 0x1234, 0x7FFB, 0xFFFE):
            device.push([value])
            assert device.pop(1) == [(value + 5) & 0xFFFF], "ALU round-trip mismatch"
        device.stop()
        # A stopped core leaves pushed data queued until the host flushes it.
        device.push([0x4242])
        assert device.free() == 0, "Pushed word not queued"
        device.flush()
        assert device.free() == 1, "Input FIFO did not flush"
        print("PASS: heartbeat, echo, %d-word IMEM, ALU round trip, FIFO flush" % IMEM_DEPTH)
        return True
    finally:
        reset()


def lane_test():
    """Drive/read back the four J1 lane pads; requires J1 disconnected."""
    device = Production()
    reset()
    try:
        device.write_program(LANE_PROGRAM)
        assert device.read_program(len(LANE_PROGRAM)) == LANE_PROGRAM, "Lane program mismatch"
        device.set_divider(4)
        device.start()
        for pattern in (0x0, 0x5, 0xA, 0xF, 0x3, 0xC, 0x1, 0x8):
            # Sample after 3 clocks, hold 1 tick, OE on all pins, drive pattern.
            device.push([0xC1F0 | pattern])
            got = device.pop(1)[0]
            assert got == pattern, "Lane pad readback %x != %x" % (got, pattern)
        device.stop()
        print("PASS: lane 0 drove and read back all four J1 pads")
        return True
    finally:
        reset()


def _measure_fpga_clock(device):
    # Long lane pulses with a known clock count calibrate OSCG against RP2350.
    import board
    import pulseio
    capture = pulseio.PulseIn(board.GP15, maxlen=16, idle_state=True)
    try:
        cycles = HOLD_MAX * DIV_MAX
        low, high = (HOLD_MAX << 8) | 0x10, (HOLD_MAX << 8) | 0x11
        device.write_program([0x7000 | (low & 0xFF), 0x8000 | (low >> 8),
                              0x7100 | (high & 0xFF), 0x8100 | (high >> 8),
                              0xD000, 0xD010, 0xA004])
        device.set_divider(DIV_MAX)
        capture.clear()
        device.start()
        deadline = time.monotonic() + 2.0
        while len(capture) < 16:
            if time.monotonic() >= deadline:
                raise RuntimeError("No calibration pulses on GP15; use the chip-uart image")
            time.sleep(0.005)
        capture.pause()
        device.stop()
        widths = [capture.popleft() for _ in range(len(capture))]
        nominal = cycles * 1_000_000 / FPGA_CLOCK_HZ
        valid = sorted(w for w in widths if nominal * 0.5 <= w <= nominal * 1.5)
        if len(valid) < 10:
            raise RuntimeError("Invalid calibration pulse widths: " + repr(widths))
        center = valid[len(valid) // 2]
        stable = [w for w in valid if abs(w - center) <= max(2, center // 200)]
        if len(stable) < 10:
            raise RuntimeError("Unstable calibration pulses: " + repr(widths))
        frequency = cycles * 1_000_000 / (sum(stable) / len(stable))
        print("FPGA clock measured: %.0f Hz" % frequency)
        return frequency
    finally:
        capture.deinit()


def _uart_read_exact(uart, count, timeout=2.0):
    result = bytearray()
    deadline = time.monotonic() + timeout
    while len(result) < count:
        part = uart.read(count - len(result))
        if part:
            result.extend(part)
        elif time.monotonic() >= deadline:
            raise RuntimeError("UART timeout: got %d of %d bytes" % (len(result), count))
    return bytes(result)


def uart_tx_test(bauds=(115200, 9600)):
    """Core UART TX -> lane P0 -> RP2350 UART0 RX GP15 (chip-uart image).

    SPI feeds bytes through the depth-1 host FIFO; the RP2350 checks every
    byte value at each rate. Resets and releases the UART on every exit.
    """
    import board
    import busio
    device = Production()
    uart = None
    reset()
    try:
        assert device.heartbeat() == 0xFFFF, "Heartbeat mismatch"
        frequency = _measure_fpga_clock(device)
        payload = bytes(range(256)) + b"\x00\xff\x55\xaa\x81\x7esmolsignol UART TX\r\n"
        for baud in bauds:
            reset()
            hold, divider = uart_timing(frequency, baud)
            program = uart_tx_program(hold)
            device.write_program(program)
            assert device.read_program(len(program)) == program, "UART program mismatch"
            device.set_divider(divider)
            device.start()
            # The lane leaves P0 released until the first frame; send a
            # priming byte so GP15 idles high before the RP2350 UART opens.
            device.push([0xFF])
            time.sleep(0.005)
            uart = busio.UART(rx=board.GP15, baudrate=baud, bits=8, parity=None,
                              stop=1, timeout=0.05, receiver_buffer_size=512)
            uart.reset_input_buffer()
            for offset in range(0, len(payload), 16):
                block = payload[offset:offset + 16]
                device.push(block)
                got = _uart_read_exact(uart, len(block))
                assert got == block, "UART %d mismatch at %d: %r != %r" % (baud, offset, got, block)
            time.sleep(0.01)
            assert not uart.read(1), "Unexpected extra UART data"
            assert device.heartbeat() == 0xFFFF, "SPI stopped working during UART test"
            print("PASS: UART TX %d baud (hold %d x div %d), %d bytes, all 256 values"
                  % (baud, hold, divider, len(payload)))
            uart.deinit()
            uart = None
        return True
    finally:
        try:
            if uart is not None:
                uart.deinit()
        finally:
            reset()


def uart_rx_test(bauds=(115200, 9600), frequency=None):
    """RP2350 UART0 TX GP14 -> lane P1 -> core UART RX -> host FIFO (chip-uart).

    The core-to-host FIFO holds one word, so bytes are sent one at a time and
    each is popped before the next. Resets and releases the UART on every exit.
    """
    import board
    import busio
    device = Production()
    uart = None
    reset()
    try:
        assert device.heartbeat() == 0xFFFF, "Heartbeat mismatch"
        if frequency is None:
            frequency = _measure_fpga_clock(device)
        payload = bytes(range(256)) + b"\x00\xff\x55\xaa\x81\x7esmolsignol UART RX\r\n"
        for baud in bauds:
            reset()
            half, divider = uart_rx_timing(frequency, baud)
            program = uart_rx_program(half)
            device.write_program(program)
            assert device.read_program(len(program)) == program, "UART RX program mismatch"
            device.set_divider(divider)
            # Drive GP14 idle high before the core arms its start-edge wait.
            uart = busio.UART(tx=board.GP14, baudrate=baud, bits=8, parity=None, stop=1)
            time.sleep(0.002)
            device.start()
            for index, value in enumerate(payload):
                assert uart.write(bytes((value,))) == 1, "Short UART write"
                word = device.pop(1)[0]
                assert word & 0xFF == 0x01, "Bad RX sentinel %04x at %d" % (word, index)
                assert word >> 8 == value, "UART RX %d mismatch at %d: %02x != %02x" % (
                    baud, index, word >> 8, value)
            time.sleep(0.01)
            assert device.free(output=True) == 1, "Unexpected extra UART RX data"
            assert device.heartbeat() == 0xFFFF, "SPI stopped working during UART RX test"
            print("PASS: UART RX %d baud (half-bit %d x div %d), %d bytes, all 256 values"
                  % (baud, half, divider, len(payload)))
            uart.deinit()
            uart = None
        return True
    finally:
        try:
            if uart is not None:
                uart.deinit()
        finally:
            reset()


def uart_rx_framing_test(bauds=(115200, 9600), frequency=None):
    """16-word receiver with framing check (16-word IMEM, chip-uart image).

    Checks every byte value with a good stop bit, then forces framing errors:
    0x00 sent at half the baud rate holds the line low through the stop-bit
    sample. Resets and releases the UART on every exit.
    """
    import board
    import busio
    if IMEM_DEPTH < 16:
        raise RuntimeError("uart_rx_framing_test needs a 16-word IMEM build")
    device = Production()
    uart = None
    reset()
    try:
        assert device.heartbeat() == 0xFFFF, "Heartbeat mismatch"
        if frequency is None:
            frequency = _measure_fpga_clock(device)
        payload = bytes(range(256)) + b"framed\r\n"
        for baud in bauds:
            reset()
            half, divider = uart_rx_timing(frequency, baud)
            program = uart_rx_framed_program(half)
            device.write_program(program)
            assert device.read_program(len(program)) == program, "Framed RX program mismatch"
            device.set_divider(divider)
            uart = busio.UART(tx=board.GP14, baudrate=baud, bits=8, parity=None, stop=1)
            time.sleep(0.002)
            device.start()
            for index, value in enumerate(payload):
                assert uart.write(bytes((value,))) == 1, "Short UART write"
                word = device.pop(1)[0]
                assert word >> 8 == value, "Framed RX %d mismatch at %d: %02x != %02x" % (
                    baud, index, word >> 8, value)
                assert word & 0x03 == 0x03, "False framing error %04x at %d" % (word, index)
            uart.deinit()
            # A break-like frame: 0x00 at half rate is still low at the stop sample.
            uart = busio.UART(tx=board.GP14, baudrate=baud // 2, bits=8, parity=None, stop=1)
            time.sleep(0.002)
            for _ in range(4):
                assert uart.write(b"\x00") == 1, "Short UART write"
                word = device.pop(1)[0]
                assert word >> 8 == 0 and word & 0x02 == 0, "Framing error not flagged: %04x" % word
                time.sleep(0.005)
            uart.deinit()
            uart = busio.UART(tx=board.GP14, baudrate=baud, bits=8, parity=None, stop=1)
            time.sleep(0.002)
            assert uart.write(b"\x5a") == 1, "Short UART write"
            word = device.pop(1)[0]
            assert word >> 8 == 0x5A and word & 0x03 == 0x03, "No recovery after framing errors: %04x" % word
            time.sleep(0.01)
            assert device.free(output=True) == 1, "Unexpected extra framed RX data"
            print("PASS: framed UART RX %d baud (half-bit %d x div %d), %d bytes, "
                  "4 framing errors flagged, recovered" % (baud, half, divider, len(payload)))
            uart.deinit()
            uart = None
        return True
    finally:
        try:
            if uart is not None:
                uart.deinit()
        finally:
            reset()


BUS_PINS = ("GP2", "GP3", "GP4", "GP5")   # chip-bus image: lane P0..P3


def bus_wiring_test():
    """chip-bus image: check lane P0..P3 <-> RP2350 GP2..GP5 in both directions."""
    import board
    import digitalio
    device = Production()
    pins = []
    reset()
    try:
        for name in BUS_PINS:
            pin = digitalio.DigitalInOut(getattr(board, name))
            pin.switch_to_input()
            pins.append(pin)
        device.write_program(LANE_PROGRAM)
        device.set_divider(4)
        device.start()
        for pattern in (0x0, 0xF, 0x5, 0xA, 0x1, 0x2, 0x4, 0x8):
            # Lane drives all four pins and holds them; the RP2350 reads them.
            device.push([0xC1F0 | pattern])
            assert device.pop(1)[0] == pattern, "Lane readback %x" % pattern
            seen = sum(int(pin.value) << i for i, pin in enumerate(pins))
            assert seen == pattern, "RP2350 saw %x for lane pattern %x" % (seen, pattern)
        for pattern in (0x0, 0xF, 0x5, 0xA, 0x1, 0x2, 0x4, 0x8):
            # Lane releases its pins and samples; the RP2350 drives them.
            for i, pin in enumerate(pins):
                pin.switch_to_output(value=bool(pattern >> i & 1))
            device.push([0xC100])
            got = device.pop(1)[0]
            assert got == pattern, "Lane saw %x for RP2350 pattern %x" % (got, pattern)
        device.stop()
        print("PASS: lane P0..P3 <-> RP2350 GP2..GP5 wiring, both directions")
        return True
    finally:
        try:
            for pin in pins:
                pin.deinit()
        finally:
            reset()


def _pio(source, **kwargs):
    import adafruit_pioasm
    import rp2pio
    program = adafruit_pioasm.Program(source)
    options = dict(program.pio_kwargs)
    options.update(kwargs)
    return rp2pio.StateMachine(program.assembled, frequency=0, **options)


def _pio_read_exact(sm, count, timeout=1.0):
    result = bytearray()
    buffer = bytearray(1)
    deadline = time.monotonic() + timeout
    while len(result) < count:
        if sm.in_waiting:
            sm.readinto(buffer)
            result.extend(buffer)
        elif time.monotonic() >= deadline:
            raise RuntimeError("PIO timeout: got %d of %d bytes" % (len(result), count))
    return bytes(result)


def spi_write_test(holds=(1, 4)):
    """chip-bus: 13-word SPI write; an RP2350 PIO samples MOSI (GP2) on SCK (GP3) rising."""
    import board
    device = Production()
    sm = None
    payload = bytes(range(256)) + b"smolsignol SPI write"
    reset()
    try:
        for hold in holds:
            reset()
            program = spi_write_program(hold)
            device.write_program(program)
            assert device.read_program(len(program)) == program, "SPI write program mismatch"
            device.set_divider(4)
            sm = _pio("wait 0 gpio 3\nwait 1 gpio 3\nin pins, 1\n",
                      first_in_pin=board.GP2, in_pin_count=3,
                      pull_in_pin_down=0b010, pull_in_pin_up=0b100,
                      auto_push=True, push_threshold=8, in_shift_right=False)
            sm.clear_rxfifo()
            device.start()
            for offset in range(0, len(payload), 4):
                block = payload[offset:offset + 4]
                device.push([bitrev8(b) | 0x100 for b in block])
                got = _pio_read_exact(sm, len(block))
                assert got == block, "SPI write hold %d mismatch at %d: %r != %r" % (hold, offset, got, block)
            time.sleep(0.005)
            assert not sm.in_waiting, "Unexpected extra SPI bits"
            device.stop()
            sm.deinit()
            sm = None
            print("PASS: SPI write, hold %d x div 4, %d bytes, all 256 values" % (hold, len(payload)))
        return True
    finally:
        try:
            if sm is not None:
                sm.deinit()
        finally:
            reset()


def spi_read_test(holds=(1, 4)):
    """chip-bus: 12-word SPI read; an RP2350 PIO drives MISO (GP2) as an SPI target."""
    import board
    device = Production()
    sm = None
    payload = bytes(range(256)) + b"smolsignol SPI read"
    reset()
    try:
        for hold in holds:
            reset()
            program = spi_read_program(hold)
            device.write_program(program)
            assert device.read_program(len(program)) == program, "SPI read program mismatch"
            device.set_divider(4)
            # First bit when CS (GP4) falls, then the next bit after each SCK (GP3) fall.
            sm = _pio("wait 0 gpio 4\nout pins, 1\n.wrap_target\nwait 1 gpio 3\n"
                      "wait 0 gpio 3\nout pins, 1\n.wrap\n",
                      first_out_pin=board.GP2, out_pin_count=1, initial_out_pin_direction=1,
                      first_in_pin=board.GP3, in_pin_count=2,
                      pull_in_pin_down=0b01, pull_in_pin_up=0b10,
                      auto_pull=True, pull_threshold=8, out_shift_right=False)
            # DMA feeds the target as the core clocks bytes out (a blocking
            # write would wait forever: nothing clocks until the core runs).
            sm.background_write(once=payload)
            device.start()
            got = bytearray()
            for _ in payload:
                device.push([0x0001])
                word = device.pop(1)[0]
                assert word >> 8 == 1, "Bad SPI read sentinel %04x" % word
                got.append(word & 0xFF)
            assert bytes(got) == payload, "SPI read hold %d mismatch at %d" % (
                hold, next(i for i, (a, b) in enumerate(zip(got, payload)) if a != b))
            device.stop()
            sm.deinit()
            sm = None
            print("PASS: SPI read, hold %d x div 4, %d bytes, all 256 values" % (hold, len(payload)))
        return True
    finally:
        try:
            if sm is not None:
                sm.deinit()
        finally:
            reset()


def deinit():
    """Assert reset, leave CS inactive, and release every owned handle."""
    global _spi, _cs, _rst
    spi, cs, rst = _spi, _cs, _rst
    _spi = _cs = _rst = None
    try:
        if cs is not None:
            cs.value = True
        if rst is not None:
            rst.value = False
    finally:
        try:
            _release(spi)
        finally:
            try:
                _release(cs)
            finally:
                _release(rst)
