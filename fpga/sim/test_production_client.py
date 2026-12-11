"""Client framing and helpers for the single-core protocol, without hardware."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest


spec = importlib.util.spec_from_file_location(
    "client", Path(__file__).resolve().parents[1] / "rp2350/tt_chip_test.py")
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)


def words_of(payload):
    return [int.from_bytes(payload[i:i + 2], "big") for i in range(0, len(payload), 2)]


def as_bytes(words):
    return b"".join(w.to_bytes(2, "big") for w in words)


class FakeChip:
    """Minimal model of the depth-1 host FIFOs behind spi_interface."""

    def __init__(self):
        self.frames = []
        self.h2c = []
        self.c2h = []
        self.full_polls = 0

    def __call__(self, payload):
        words = words_of(payload)
        self.frames.append(words)
        reply = [0] * len(words)
        command = words[0]
        if command == 0x18:
            if self.full_polls:
                self.full_polls -= 1
                reply[2] = 0
            else:
                reply[2] = 1 - len(self.h2c)
        elif command == 0x19:
            reply[2] = 1 - len(self.c2h)
        elif command == 0x1A:
            self.h2c.append(words[2])
            # The "core" consumes the word and answers with value + 5.
            self.c2h.append((self.h2c.pop() + 5) & 0xFFFF)
        elif command == 0x1B:
            reply[3] = self.c2h.pop(0)
        return as_bytes(reply)


class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.clock = [0.0]

        def sleep(seconds):
            self.clock[0] += seconds
        client.time = SimpleNamespace(monotonic=lambda: self.clock[0], sleep=sleep)

    def test_command_frames_and_response_offsets(self):
        cases = [
            (lambda d: d.heartbeat(), [1, 0, 0], [0, 0, 0xFFFF], 0xFFFF),
            (lambda d: d.echo(0xABCD), [2, 0xABCD, 0, 0], [0, 0, 0, 0xABCD], 0xABCD),
            (lambda d: d.read_program(2, 11), [0x10, 11, 2, 0, 0, 0],
             [0, 0, 0, 0, 7, 8], [7, 8]),
            (lambda d: d.write_program([7, 8], 3), [0x11, 3, 2, 7, 8], [0] * 5, None),
            (lambda d: d.start(), [0x20], [0], None),
            (lambda d: d.stop(), [0x21], [0], None),
            (lambda d: d.flush(), [0x16], [0], None),
            (lambda d: d.free(), [0x18, 0, 0], [0, 0, 1], 1),
            (lambda d: d.free(output=True), [0x19, 0, 0], [0, 0, 0], 0),
        ]
        for action, outgoing, incoming, expected in cases:
            def transport(payload):
                self.assertEqual(words_of(payload), outgoing)
                return as_bytes(incoming)
            self.assertEqual(action(client.Production(transport)), expected)

    def test_program_bounds_match_13_word_imem(self):
        device = client.Production(lambda payload: bytes(len(payload)))
        device.write_program([0] * 13)
        for action in (lambda: device.write_program([0] * 14),
                       lambda: device.write_program([1, 2], 12),
                       lambda: device.read_program(0),
                       lambda: device.read_program(1, 13),
                       lambda: device.write_program([0x10000])):
            with self.assertRaises(ValueError):
                action()

    def test_divider_encodes_256_as_zero(self):
        chip = FakeChip()
        device = client.Production(chip)
        device.set_divider(224)
        self.assertEqual(chip.frames[-1], [0x14, 224, 0])
        device.set_divider(256)
        self.assertEqual(chip.frames[-1], [0x14, 0, 0])
        for value in (0, 257, 1.5):
            with self.assertRaises(ValueError):
                device.set_divider(value)

    def test_push_and_pop_one_word_at_a_time(self):
        chip = FakeChip()
        chip.full_polls = 2
        device = client.Production(chip)
        device.push([0x10])
        self.assertEqual(device.pop(1), [0x15])
        pushes = [f for f in chip.frames if f[0] == 0x1A]
        self.assertEqual(pushes, [[0x1A, 1, 0x10]])
        # Two full polls were retried before the push went out.
        self.assertEqual(sum(1 for f in chip.frames if f[0] == 0x18), 3)

    def test_push_times_out_on_full_fifo(self):
        chip = FakeChip()
        chip.full_polls = 10 ** 9
        with self.assertRaisesRegex(RuntimeError, "stayed full"):
            client.Production(chip).push([1], timeout=0.01)

    def test_pop_times_out_without_output(self):
        chip = FakeChip()
        with self.assertRaisesRegex(RuntimeError, "core output"):
            client.Production(chip).pop(1, timeout=0.01)

    def test_uart_program_fits_and_patches_hold(self):
        program = client.uart_tx_program(12)
        self.assertEqual(len(program), client.IMEM_DEPTH)
        self.assertEqual(program[1], 0x800C)
        self.assertEqual(client.uart_tx_program()[1], 0x8001)
        for hold in (0, 32):
            with self.assertRaises(ValueError):
                client.uart_tx_program(hold)

    def test_uart_timing_at_nominal_clock(self):
        clock = 310e6 / 12
        self.assertEqual(client.uart_timing(clock, 115200), (1, 224))
        hold, divider = client.uart_timing(clock, 9600)
        self.assertLess(abs(hold * divider - clock / 9600) / (clock / 9600), 0.002)
        self.assertLessEqual(divider, 256)
        with self.assertRaises(ValueError):
            client.uart_timing(clock, 1200)  # needs > 31 x 256 clocks per bit


    def test_uart_rx_program_fits_and_patches_half_bit(self):
        program = client.uart_rx_program(6)
        self.assertEqual(len(program), client.IMEM_DEPTH)
        self.assertEqual(program[1], 0x802D)  # wait, falling edge (cond 3), P1
        self.assertEqual(program[3], 0x8012)  # delay 18 ticks = 1.5 bits
        self.assertEqual(program[5], 0x804C)  # sample after 1 clock, hold 12 = 1 bit
        for half in (0, 11):
            with self.assertRaises(ValueError):
                client.uart_rx_program(half)

    def test_uart_rx_framed_program_needs_16_words(self):
        program = client.uart_rx_framed_program(6)
        self.assertEqual(len(program), 16)
        self.assertEqual(program[0], 0x802D)   # no LI r0,0: START clears registers
        self.assertEqual(program[2], 0x8012)   # 1.5-bit delay
        self.assertEqual(program[4], 0x804C)   # one-bit sample commands
        self.assertEqual(program[9], 0x9006)   # BEQ back to the sample loop
        self.assertEqual(program[10], 0x8040)  # 1-clock stop-bit sample
        self.assertEqual(program[15], 0xA000)
        with self.assertRaises(ValueError):
            client.Production(lambda p: bytes(len(p))).write_program(program)  # 13-word IMEM
        saved = client.IMEM_DEPTH
        try:
            client.IMEM_DEPTH = 16
            client.Production(lambda p: bytes(len(p))).write_program(program)
        finally:
            client.IMEM_DEPTH = saved

    def test_uart_rx_timing_at_nominal_clock(self):
        clock = 310e6 / 12
        self.assertEqual(client.uart_rx_timing(clock, 115200), (1, 112))
        half, divider = client.uart_rx_timing(clock, 9600)
        target = clock / (2 * 9600)
        self.assertLess(abs(half * divider - target) / target, 0.002)
        self.assertLessEqual(half, client.RX_HALF_MAX)
        with self.assertRaises(ValueError):
            client.uart_rx_timing(clock, 2400)  # half-bit needs > 10 x 256 clocks


if __name__ == "__main__":
    unittest.main()
