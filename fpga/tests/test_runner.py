import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shlex
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


spec = importlib.util.spec_from_file_location("badge_runner", Path(__file__).resolve().parents[1] / "run.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class Serial:
    def __init__(self, test_error=False, program_error=False, broken_ack=False, autoreload=True):
        self.buffer = bytearray()
        self.source = bytearray()
        self.commands = []
        self.writes = []
        self.closed = False
        self.test_error = test_error
        self.program_error = program_error
        self.broken_ack = broken_ack
        self.raw = False
        self.initialized = False
        self.autoreload = autoreload

    def write(self, data):
        self.writes.append(data)
        if data == b"\x01":
            self.raw = True
            self.source.clear()
            self.buffer.extend(b"raw REPL; CTRL-B to exit\r\n>")
        elif data == b"\x02":
            self.raw = False
            self.initialized = False  # CircuitPython clears modules/pin handles.
            self.buffer.extend(b">>> ")
        elif data == b"\x04":
            source = self.source.decode()
            self.commands.append(source)
            self.source.clear()
            error = b""
            if self.test_error and source.strip() == "chip.test()":
                error = b"Traceback:\nAssertionError: scratch mismatch\n"
            if self.program_error and "chip.load(" in source:
                error = b"RuntimeError: programming failed\n"
            ack = b"badOK" if self.broken_ack else b"OK"
            output = ("_TT_AUTORELOAD=" + str(self.autoreload) + "\n").encode() if "_TT_AUTORELOAD=" in source else b"device output\n"
            self.buffer.extend(ack + output + b"\x04" + error + b"\x04>")
        elif data in (b"\r\x03\x03", b"\x03"):
            if not self.raw:
                self.buffer.extend(b"\r\n>>> ")
        else:
            if self.raw:
                self.source.extend(data)
            else:
                if b"chip.init()" in data:
                    self.initialized = True
                if b"_tt_client.deinit()" in data:
                    self.initialized = False
                if b"chip.read_reg(" in data and not self.initialized:
                    self.buffer.extend(b"Traceback: client is uninitialized\n")
                self.buffer.extend(data + b"\n>>> ")
        return len(data)

    def read(self, size):
        result = bytes(self.buffer[:size])
        del self.buffer[:size]
        return result

    @property
    def in_waiting(self):
        return len(self.buffer)

    def reset_input_buffer(self):
        self.buffer.clear()

    def close(self):
        self.closed = True


class Keyboard:
    def __init__(self, keys):
        self.keys = iter(keys)

    def __enter__(self):
        return self

    def read(self):
        result = next(self.keys, b"\x1d")
        if isinstance(result, BaseException):
            raise result
        return result

    def __exit__(self, *args):
        pass


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.fpga = self.root / "fpga"
        self.fpga.mkdir()
        (self.root / "src").mkdir()
        (self.root / "src" / "project.v").write_text("  localparam IMEM_DEPTH       = 13;\n")
        self.drive = self.root / "CIRCUITPY"
        self.drive.mkdir()
        (self.drive / "boot_out.txt").write_text("Adafruit CircuitPython 9.2.8")
        self.bit = self.root / "tt_chip_demo.bit"
        self.bit.write_bytes(b"sample bitstream")
        self.client = self.root / "tt_chip_test.py"
        self.client.write_text("# client")
        self.patches = [patch.object(runner, "FPGA", self.fpga),
                        patch.object(runner, "CLIENT", self.client),
                        patch.object(runner.time, "sleep", return_value=None)]
        for p in self.patches:
            p.start()
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__()

    def tearDown(self):
        self.output.__exit__(None, None, None)
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def args(self):
        return runner.arguments(["--port", "COM5", "--drive", str(self.drive)])

    def metadata(self, design="demo"):
        return json.loads(next(self.fpga.glob("build/" + design + "/runs/*/run.json")).read_text())

    def exercise(self, console=None, interactive=False, keyboard=None, args=None):
        console = console or Serial()
        args = args or self.args()
        args.repl = interactive
        with patch.object(runner, "build", return_value=self.bit), \
             patch.dict(sys.modules, {"serial": SimpleNamespace(Serial=lambda *a, **k: console)}), \
             patch.object(runner, "Keyboard", return_value=keyboard or Keyboard([b"\x1d"])):
            status = runner.run(args)
        return status, console

    def test_native_and_windows_commands_quote_paths(self):
        args = self.args()
        args.chip_top = "tt_um_custom"
        native = runner.build_command(args, windows=False)
        self.assertEqual(native[0], "make")
        self.assertIn("CHIP_TOP=tt_um_custom", native)
        args.wsl_distro = "kali-linux"
        args.chip_sources = str(self.root / "sources.f")
        command = runner.build_command(args, windows=True)
        self.assertEqual(command[:3], ["wsl", "-d", "kali-linux"])
        self.assertIn("CHIP_SOURCES=../sources.f", shlex.split(command[-1]))
        args.chip_sources = str(self.root / "sources with spaces.f")
        with self.assertRaisesRegex(runner.RunnerError, "manifest path without spaces"):
            runner.build_command(args, windows=True)

    def test_clock_options_isolate_builds_and_reach_device(self):
        args = runner.arguments(["--osc-div", "6", "--pnr-seed", "2", "--allow-timing-fail",
                                 "--port", "COM5", "--drive", str(self.drive)])
        command = runner.build_command(args, windows=False)
        self.assertIn("OSC_DIV=6", command)
        self.assertIn("PNR_SEED=2", command)
        self.assertIn("ALLOW_TIMING_FAIL=1", command)
        expected = self.fpga / "build/demo/osc-6/seed-2/experimental"
        self.assertEqual(runner.build_directory(args), expected)
        status, console = self.exercise(args=args)
        self.assertEqual(status, 0)
        self.assertIn("chip.FPGA_CLOCK_HZ = " + repr(310_000_000 / 6), console.commands[1])
        metadata = json.loads(next((expected / "runs").glob("*/run.json")).read_text())
        self.assertEqual(metadata["osc_div"], 6)
        self.assertTrue(metadata["allow_timing_fail"])

    def test_invalid_options_fail_before_build(self):
        for options in (["--design", "chip"], ["--timeout", "nan"], ["--timeout", "0"],
                        ["--run", str(self.root / "missing.py")], ["--osc-div", "1"],
                        ["--osc-div", "129"], ["--pnr-seed", "0"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                runner.arguments(options)

    def test_chip_repl_accepts_no_test_file(self):
        with patch.object(sys.stdin, "isatty", return_value=True):
            args = runner.arguments(["--design", "chip", "--repl"])
        self.assertEqual(args.design, "chip")
        self.assertIsNone(args.run)
        self.assertTrue(args.repl)

    def test_chip_repl_skips_demo_test_and_cleans_up(self):
        args = self.args()
        args.design = "chip"
        status, console = self.exercise(interactive=True, args=args)
        self.assertEqual(status, 0)
        self.assertFalse(any("chip.test()" in command for command in console.commands))
        self.assertTrue(any(b"chip.init()" in data for data in console.writes))
        self.assertIsNone(self.metadata("chip")["test_passed"])
        self.assertEqual(self.metadata("chip")["status"], "passed")
        self.assertFalse(console.initialized)
        self.assertTrue(console.closed)

    def test_chip_repl_runs_supplied_custom_test(self):
        args = self.args()
        args.design = "chip"
        args.run = self.root / "custom.py"
        args.run.write_text("print('custom chip test')")
        status, console = self.exercise(interactive=True, args=args)
        self.assertEqual(status, 0)
        self.assertIn("print('custom chip test')", console.commands[2])
        self.assertTrue(self.metadata("chip")["test_passed"])

    def test_uart_image_uses_custom_test_and_separate_run_directory(self):
        script = self.root / "uart.py"
        script.write_text("chip.uart_tx_test()")
        args = runner.arguments(["--design", "chip-uart", "--run", str(script),
                                 "--port", "COM5", "--drive", str(self.drive)])
        self.assertIn("DESIGN=chip-uart", runner.build_command(args, windows=False))
        status, console = self.exercise(args=args)
        self.assertEqual(status, 0)
        self.assertIn("chip.uart_tx_test()", console.commands[2])
        self.assertTrue(self.metadata("chip-uart")["test_passed"])

    def test_unsupported_designs_are_rejected(self):
        for design in ("chip-i2c", "production"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                runner.arguments(["--design", design, "--repl"])

    def test_default_chip_top_is_smolsignolemulator(self):
        self.assertIn("CHIP_TOP=tt_um_hackin7_smolsignolemulator",
                      runner.build_command(runner.arguments([]), windows=False))
        # The runner, Makefile and client share the flattened fpga/ directory.
        self.assertTrue((runner.ROOT / "Makefile").is_file())
        self.assertTrue((runner.ROOT / "rp2350" / "tt_chip_test.py").is_file())

    def test_chip_runs_set_client_imem_depth_from_project(self):
        args = self.args()
        args.design = "chip"
        args.run = self.root / "custom.py"
        args.run.write_text("print('x')")
        status, console = self.exercise(args=args)
        self.assertEqual(status, 0)
        self.assertIn("chip.IMEM_DEPTH = 13", console.commands[1])
        self.assertEqual(self.metadata("chip")["imem_depth"], 13)

    def test_src_ref_builds_isolated_variant_and_records_commit(self):
        ref = "origin/devin/1797005522-16w-latch-imem"
        args = runner.arguments(["--design", "chip-uart", "--src-ref", ref, "--run", str(self.client),
                                 "--port", "COM5", "--drive", str(self.drive)])
        command = runner.build_command(args, windows=False)
        self.assertIn("SRC_REF=" + ref, command)
        # A command-line manifest would override the exported ref sources.
        self.assertFalse(any(option.startswith("CHIP_SOURCES=") for option in command))
        variant = self.fpga / "build" / "ref-origin-devin-1797005522-16w-latch-imem"
        self.assertEqual(runner.build_directory(args), variant / "chip-uart")
        (variant / "src-export").mkdir(parents=True)
        (variant / "src-export" / "imem_depth").write_text("16\n")
        (variant / "src-export" / "commit").write_text("9552f8b0\n")
        status, console = self.exercise(args=args)
        self.assertEqual(status, 0)
        self.assertIn("chip.IMEM_DEPTH = 16", console.commands[1])
        metadata = json.loads(next((variant / "chip-uart" / "runs").glob("*/run.json")).read_text())
        self.assertEqual((metadata["src_ref"], metadata["src_commit"], metadata["imem_depth"]),
                         (ref, "9552f8b0", 16))

    def test_src_ref_rejects_bad_combinations(self):
        for options in (["--src-ref", "x"], ["--design", "chip", "--repl", "--src-ref", "-x"],
                        ["--design", "chip", "--repl", "--src-ref", "a b"],
                        ["--design", "chip", "--repl", "--src-ref", "main",
                         "--chip-sources", str(self.client)]):
            with contextlib.redirect_stderr(io.StringIO()), \
                 patch.object(sys.stdin, "isatty", return_value=True), self.assertRaises(SystemExit):
                runner.arguments(options)

    def test_drive_and_port_discovery_reject_ambiguity(self):
        with patch.object(runner, "drive_candidates", return_value=[self.drive]):
            self.assertEqual(runner.find_drive(), self.drive)
        with patch.object(runner, "drive_candidates", return_value=[self.drive, self.root]):
            with self.assertRaises(runner.RunnerError):
                runner.find_drive()
        with self.assertRaises(runner.RunnerError):
            runner.validate_drive(self.root)
        port = SimpleNamespace(device="COM5", description="CircuitPython", product="Pico 2",
                               manufacturer="Raspberry Pi", vid=1)
        tools = SimpleNamespace(list_ports=SimpleNamespace(comports=lambda: [port]))
        with patch.dict(sys.modules, {"serial.tools": tools}):
            self.assertEqual(runner.find_port(), "COM5")
        tools.list_ports.comports = lambda: [port, port]
        with patch.dict(sys.modules, {"serial.tools": tools}), self.assertRaises(runner.RunnerError):
            runner.find_port()

    def test_copy_checks_written_bytes(self):
        destination = self.drive / self.bit.name
        runner.copy_verified(self.bit, destination)
        self.assertEqual(destination.read_bytes(), self.bit.read_bytes())
        with patch.object(runner, "sha256", side_effect=["good", "bad"]):
            with self.assertRaisesRegex(runner.RunnerError, "verification failed"):
                runner.copy_verified(self.bit, destination)

    def test_unicode_repl_banner_on_legacy_windows_stdout(self):
        path = self.root / "unicode.log"
        log = runner.Log(path)
        output = io.BytesIO()
        terminal = io.TextIOWrapper(output, encoding="ascii")
        with patch.object(sys, "stdout", terminal):
            log.receive("\U0001f40d CircuitPython\n".encode("utf-8"))
        log.close()
        self.assertIn(b"\\U0001f40d", output.getvalue())
        self.assertIn("\U0001f40d", path.read_text(encoding="utf-8"))

    def test_raw_repl_exception_and_bad_ack(self):
        log = Mock()
        console = Serial(test_error=True)
        repl = runner.RawRepl(console, log)
        repl.enter()
        with self.assertRaises(runner.DeviceError):
            repl.checked("chip.test()", 1)
        broken = runner.RawRepl(Serial(broken_ack=True), log)
        broken.enter()
        with self.assertRaisesRegex(runner.RunnerError, "acknowledgement"):
            broken.execute("pass", 1)

    def test_raw_timeout_and_incomplete_write(self):
        repl = runner.RawRepl(Serial(), Mock())
        with patch.object(runner.time, "monotonic", side_effect=[0, 2]):
            with self.assertRaisesRegex(runner.RunnerError, "timeout"):
                repl.until(b"never", 1)
        repl.console.write = lambda data: 0
        with self.assertRaisesRegex(runner.RunnerError, "Incomplete"):
            repl.send(b"test")

    def test_success_deploys_and_cleans_up(self):
        status, console = self.exercise()
        self.assertEqual(status, 0)
        self.assertTrue(console.closed)
        self.assertEqual((self.drive / self.bit.name).read_bytes(), self.bit.read_bytes())
        self.assertIn("supervisor.runtime.autoreload = False", console.commands[0])
        self.assertIn("chip.load('/tt_chip_demo.bit')", console.commands[1])
        self.assertEqual(console.commands[2].strip(), "chip.test()")
        self.assertIn("supervisor.runtime.autoreload = True", console.commands[-1])
        self.assertEqual(self.metadata()["status"], "passed")

    def test_failed_test_still_opens_repl_and_preserves_status(self):
        keys = Keyboard([b"chip.read_reg(2)\r", KeyboardInterrupt(), b"\x03", b"\x1d"])
        status, console = self.exercise(Serial(test_error=True), interactive=True, keyboard=keys)
        self.assertEqual(status, 1)
        self.assertIn(b"chip.read_reg(2)\r", console.writes)
        self.assertGreaterEqual(console.writes.count(b"\x03"), 2)
        self.assertTrue(console.closed)
        self.assertFalse(self.metadata()["test_passed"])
        self.assertNotIn("cleanup_error", self.metadata())
        self.assertFalse(console.initialized)
        self.assertTrue(any(b"_tt_client.deinit()" in data for data in console.writes))
        self.assertTrue(any(b"chip.init()" in data for data in console.writes))

    def test_successful_test_opens_repl_and_restores_disabled_autoreload(self):
        status, console = self.exercise(Serial(autoreload=False), interactive=True,
                                       keyboard=Keyboard([b"chip.read_reg(0)\r", b"\x1d"]))
        self.assertEqual(status, 0)
        self.assertTrue(self.metadata()["test_passed"])
        self.assertFalse(self.metadata()["original_autoreload"])
        self.assertTrue(any(b"supervisor.runtime.autoreload = False" in data
                            and b"_tt_client.deinit()" in data for data in console.writes))
        self.assertFalse(console.initialized)

    def test_programming_failure_does_not_open_repl(self):
        with patch.object(runner, "interactive") as terminal:
            status, console = self.exercise(Serial(program_error=True), interactive=True)
        self.assertEqual(status, 1)
        terminal.assert_not_called()
        self.assertTrue(console.closed)
        self.assertIn("program", self.metadata()["stage"])

    def test_build_failure_never_connects_or_deploys(self):
        with patch.object(runner, "build", side_effect=runner.RunnerError("build failed")), \
             patch.object(runner, "copy_verified") as copy:
            self.assertEqual(runner.run(self.args()), 1)
        copy.assert_not_called()
        self.assertFalse((self.drive / self.bit.name).exists())

    def test_occupied_port_reports_failure(self):
        serial = SimpleNamespace(Serial=Mock(side_effect=OSError("port occupied")))
        with patch.object(runner, "build", return_value=self.bit), patch.dict(sys.modules, {"serial": serial}):
            self.assertEqual(runner.run(self.args()), 1)
        self.assertIn("port occupied", self.metadata()["error"])

    def test_copy_failure_restores_autoreload(self):
        console = Serial()
        with patch.object(runner, "build", return_value=self.bit), \
             patch.object(runner, "copy_verified", side_effect=OSError("disk full")), \
             patch.dict(sys.modules, {"serial": SimpleNamespace(Serial=lambda *a, **k: console)}):
            self.assertEqual(runner.run(self.args()), 1)
        self.assertIn("supervisor.runtime.autoreload = True", console.commands[-1])

    def test_cleanup_failure_changes_success_to_failure(self):
        original = runner.RawRepl.checked
        def checked(self, source, timeout):
            if "_tt_client.deinit()" in source:
                raise OSError("disconnected")
            return original(self, source, timeout)
        with patch.object(runner.RawRepl, "checked", checked):
            status, console = self.exercise()
        self.assertEqual(status, 1)
        self.assertTrue(console.closed)
        self.assertIn("cleanup_error", self.metadata())

    def test_prepare_releases_stale_module_and_cleanup_restores_setting(self):
        old = SimpleNamespace(deinit=Mock())
        supervisor = SimpleNamespace(runtime=SimpleNamespace(autoreload=True))
        scope = {}
        with patch.dict(sys.modules, {"supervisor": supervisor, "tt_chip_test": old}):
            exec(runner.PREPARE, scope)
            self.assertFalse(supervisor.runtime.autoreload)
            self.assertNotIn("tt_chip_test", sys.modules)
            # Restore from the host value even when the interpreter lost modules.
            exec(runner.CLEANUP.replace("__AUTORELOAD__", "True"), {})
        old.deinit.assert_called_once()
        self.assertTrue(supervisor.runtime.autoreload)


if __name__ == "__main__":
    unittest.main()
