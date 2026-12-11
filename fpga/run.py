#!/usr/bin/env python3
"""Build the ECP5 image, deploy via CIRCUITPY, program and test via USB REPL."""
import argparse
import codecs
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import re
from pathlib import Path
import shlex
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
FPGA = ROOT
CLIENT = ROOT / "rp2350" / "tt_chip_test.py"

PREPARE = """import sys, supervisor
print('_TT_AUTORELOAD=' + str(supervisor.runtime.autoreload))
supervisor.runtime.autoreload = False
_tt_old = sys.modules.get('tt_chip_test')
if _tt_old is not None:
    _tt_old.deinit()
if 'tt_chip_test' in sys.modules:
    del sys.modules['tt_chip_test']
"""

CLEANUP = """import sys, supervisor
try:
    _tt_client = sys.modules.get('tt_chip_test')
    if _tt_client is not None:
        _tt_client.deinit()
finally:
    supervisor.runtime.autoreload = __AUTORELOAD__
"""


class RunnerError(RuntimeError):
    pass


class DeviceError(RunnerError):
    pass


def console_write(text):
    # A redirected Windows console may use cp1252, while CircuitPython's
    # friendly-REPL banner contains Unicode. Preserve UTF-8 in the log even
    # when the host terminal can only display escaped characters.
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        encoding = sys.stdout.encoding or "utf-8"
        sys.stdout.write(text.encode(encoding, "backslashreplace").decode(encoding))
    sys.stdout.flush()


class Log:
    def __init__(self, path):
        self.file = path.open("w", encoding="utf-8", newline="\n")
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")

    def event(self, text):
        console_write(text + "\n")
        self.file.write(text + "\n")
        self.file.flush()

    def receive(self, data):
        text = self.decoder.decode(data)
        console_write(text)
        self.file.write(text)
        self.file.flush()

    def sent(self, data):
        # Record host input separately; the device also echoes it in friendly REPL.
        self.file.write("\n[HOST INPUT] " + repr(data) + "\n")
        self.file.flush()

    def close(self):
        self.file.close()


def sha256(path):
    result = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(65536), b""):
            result.update(chunk)
    return result.hexdigest()


def variant_directory(args):
    """build/ for the working tree, or build/ref-<ref>/ for --src-ref."""
    if getattr(args, "src_ref", None):
        return FPGA / "build" / ("ref-" + args.src_ref.replace("/", "-"))
    return FPGA / "build"


def imem_depth(args):
    """Program words of the built design, from its project.v."""
    if getattr(args, "src_ref", None):
        return int((variant_directory(args) / "src-export" / "imem_depth").read_text().strip())
    text = (FPGA.parent / "src" / "project.v").read_text(encoding="utf-8")
    match = re.search(r"localparam\s+IMEM_DEPTH\s*=\s*(\d+)", text)
    if not match:
        raise RunnerError("src/project.v has no IMEM_DEPTH localparam")
    return int(match.group(1))


def build_directory(args):
    directory = variant_directory(args) / args.design
    if args.osc_div != 12:
        directory /= "osc-" + str(args.osc_div)
    if args.pnr_seed != 1:
        directory /= "seed-" + str(args.pnr_seed)
    if args.allow_timing_fail:
        directory /= "experimental"
    return directory


def build_command(args, windows=None):
    windows = os.name == "nt" if windows is None else windows
    sources = "chip_sources.f"
    if args.chip_sources:
        manifest = Path(args.chip_sources).resolve()
        try:
            sources = os.path.relpath(manifest, FPGA).replace("\\", "/")
        except ValueError:  # Windows paths on different drives need WSL translation.
            wsl = ["wsl"] + (["-d", args.wsl_distro] if args.wsl_distro else [])
            sources = subprocess.check_output(
                wsl + ["--", "wslpath", "-a", "-u", str(manifest)], text=True).strip()
        if any(char.isspace() for char in sources):
            raise RunnerError("Yosys read -F requires a manifest path without spaces")
    options = ["DESIGN=" + args.design, "CHIP_TOP=" + args.chip_top,
               "OSC_DIV=" + str(args.osc_div),
               "PNR_SEED=" + str(args.pnr_seed),
               "ALLOW_TIMING_FAIL=" + str(int(args.allow_timing_fail))]
    # Pass a manifest only when asked: a command-line CHIP_SOURCES would
    # override the manifest exported for --src-ref.
    if args.chip_sources:
        options.append("CHIP_SOURCES=" + sources)
    if getattr(args, "src_ref", None):
        options.append("SRC_REF=" + args.src_ref)
    if windows:
        wsl = ["wsl"] + (["-d", args.wsl_distro] if args.wsl_distro else [])
        # shlex.join quotes every user argument before passing it to the Linux shell.
        return wsl + ["--cd", str(FPGA), "--", "sh", "-lc",
                      "exec " + shlex.join(["make", "PYTHON=python3"] + options)]
    return ["make", "PYTHON=" + sys.executable] + options


def build(args, log):
    command = build_command(args)
    result = subprocess.run(command, cwd=FPGA, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace")
    log.event(result.stdout)
    if result.returncode:
        raise RunnerError("FPGA build failed; no files were deployed")
    bitstream = build_directory(args) / ("tt_chip_" + args.design + ".bit")
    if not bitstream.is_file() or not bitstream.stat().st_size:
        raise RunnerError("Builder did not produce a nonempty bitstream")
    return bitstream


def find_port():
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    matches = [p.device for p in ports if any(term in " ".join(
        str(v).lower() for v in (p.description, p.product, p.manufacturer))
        for term in ("circuitpython", "rp2350", "raspberry pi", "pico", "greymecha"))]
    # Some CircuitPython firmware appears only as generic USB CDC on Windows.
    if not matches:
        matches = [p.device for p in ports if p.vid is not None and
                   "usb serial" in p.description.lower()]
    if len(matches) != 1:
        raise RunnerError("Specify --port; candidate serial ports: " + repr(matches))
    return matches[0]


def drive_candidates():
    if os.name == "nt":
        import ctypes
        candidates = []
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            root = letter + ":/"
            label = ctypes.create_unicode_buffer(261)
            if ctypes.windll.kernel32.GetVolumeInformationW(
                    ctypes.c_wchar_p(root), label, len(label), None, None, None, None, 0):
                if label.value.upper() in ("CIRCUITPY", "CIRCUITPYTHON"):
                    candidates.append(Path(root))
        return candidates
    candidates = []
    for base in map(Path, ("/Volumes", "/media", "/run/media", "/mnt")):
        if not base.is_dir():
            continue
        try:
            for child in base.iterdir():
                if child.name.upper() in ("CIRCUITPY", "CIRCUITPYTHON") and child.is_dir():
                    candidates.append(child)
                elif base.name != "Volumes" and child.is_dir():
                    for label in ("CIRCUITPY", "CIRCUITPYTHON"):
                        if (child / label).is_dir():
                            candidates.append(child / label)
        except OSError:
            continue
    return list(dict.fromkeys(p.resolve() for p in candidates))


def find_drive():
    candidates = drive_candidates()
    if len(candidates) != 1:
        raise RunnerError("Specify --drive; candidate CIRCUITPY drives: " + repr(candidates))
    return candidates[0]


def validate_drive(drive):
    if not drive.is_dir():
        raise RunnerError("CIRCUITPY drive not mounted: " + str(drive))
    boot = drive / "boot_out.txt"
    if not boot.is_file() or "CircuitPython" not in boot.read_text(errors="replace"):
        raise RunnerError("Drive has no CircuitPython boot_out.txt: " + str(drive))


def copy_verified(source, destination):
    if destination.is_symlink():
        raise RunnerError("Refusing to overwrite a symlink: " + str(destination))
    with source.open("rb") as incoming, destination.open("wb") as outgoing:
        for chunk in iter(lambda: incoming.read(65536), b""):
            outgoing.write(chunk)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    if sha256(source) != sha256(destination):
        raise RunnerError("Copy verification failed: " + str(destination))


class RawRepl:
    def __init__(self, console, log):
        self.console = console
        self.log = log
        self.mode = None
        self.ready = False

    def send(self, data):
        written = self.console.write(data)
        if written != len(data):
            raise RunnerError("Incomplete serial write")

    def until(self, marker, timeout, display=False):
        data = bytearray()
        deadline = time.monotonic() + timeout
        pending = bytearray()
        while time.monotonic() < deadline:
            part = self.console.read(1)
            if not part:
                continue
            data.extend(part)
            if display and part != marker:
                pending.extend(part)
                if part == b"\n" or len(pending) >= 128:
                    self.log.receive(bytes(pending))
                    pending.clear()
            if data.endswith(marker):
                if display and pending:
                    self.log.receive(bytes(pending))
                return bytes(data[:-len(marker)])
        if display and pending:
            self.log.receive(bytes(pending))
        raise RunnerError("REPL timeout waiting for " + repr(marker) +
                          "; received tail: " + repr(bytes(data[-160:])))

    def enter(self):
        self.send(b"\r\x03\x03")
        time.sleep(0.2)
        self.send(b"\x02")
        time.sleep(0.1)
        self.console.reset_input_buffer()
        self.send(b"\x01")
        self.until(b"raw REPL; CTRL-B to exit\r\n>", 5)
        self.mode = "raw"
        self.ready = True

    def execute(self, source, timeout):
        self.ready = False
        source = source.replace("\r\n", "\n").replace("\r", "\n")
        data = (source.rstrip() + "\n").encode("utf-8")
        for offset in range(0, len(data), 128):
            self.send(data[offset:offset + 128])
            time.sleep(0.005)
        self.send(b"\x04")
        if self.until(b"OK", 5):
            raise RunnerError("Invalid raw REPL acknowledgement")
        output = self.until(b"\x04", timeout, display=True)
        errors = self.until(b"\x04", 5, display=True)
        if self.until(b">", 5):
            raise RunnerError("Invalid raw REPL completion")
        self.ready = True
        return output, errors

    def checked(self, source, timeout):
        output, errors = self.execute(source, timeout)
        if errors:
            raise DeviceError(errors.decode("utf-8", "replace").strip())
        return output

    def friendly(self):
        self.send(b"\x02")
        self.mode = "friendly"


class Keyboard:
    """Nonblocking console keyboard, with POSIX terminal restoration."""
    def __enter__(self):
        self.saved = None
        if os.name != "nt":
            import termios
            import tty
            self.fd = sys.stdin.fileno()
            self.saved = termios.tcgetattr(self.fd)
            tty.setraw(self.fd)
        return self

    def read(self):
        if os.name == "nt":
            import msvcrt
            if not msvcrt.kbhit():
                return b""
            key = msvcrt.getwch()
            if key in ("\x00", "\xe0"):
                return {"H": b"\x1b[A", "P": b"\x1b[B", "K": b"\x1b[D",
                        "M": b"\x1b[C", "S": b"\x1b[3~"}.get(msvcrt.getwch(), b"")
            return key.encode("utf-8")
        import select
        if select.select([sys.stdin], [], [], 0)[0]:
            return os.read(self.fd, 1024) or None
        return b""

    def __exit__(self, *exc):
        if self.saved is not None:
            import termios
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)


def interactive(repl, log, clock_hz=310_000_000 / 12, depth=None):
    log.event("Interactive REPL: chip is ready. Ctrl-C interrupts Python; Ctrl-] exits.")
    repl.friendly()
    repl.until(b">>> ", 5, display=True)
    # CircuitPython reinitializes the interpreter on this transition. The FPGA
    # image persists, but Python modules and pin handles must be reclaimed.
    repl.send(("import supervisor; supervisor.runtime.autoreload = False; import tt_chip_test as chip; chip.init(); chip.FPGA_CLOCK_HZ = " + repr(clock_hz) + ("; chip.IMEM_DEPTH = " + repr(depth) if depth else "") + "\r").encode("utf-8"))
    response = repl.until(b">>> ", 5, display=True)
    if b"Traceback" in response:
        raise RunnerError("Could not bind chip in the friendly REPL")
    with Keyboard() as keyboard:
        while True:
            try:
                waiting = repl.console.in_waiting
                if waiting:
                    log.receive(repl.console.read(waiting))
                keys = keyboard.read()
                if keys is None:
                    return
                before, separator, after = keys.partition(b"\x1d")
                if before:
                    repl.send(before)
                    log.sent(before)
                if separator:
                    return
                time.sleep(0.01)
            except KeyboardInterrupt:
                repl.send(b"\x03")
                log.sent(b"\x03")


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design", choices=("demo", "chip", "chip-uart", "chip-bus"), default="demo")
    parser.add_argument("--osc-div", type=int, default=12, help="OSCG divider 2..128; nominal clock = 310 MHz / divider")
    parser.add_argument("--pnr-seed", type=int, default=1, help="Positive place-and-route seed")
    parser.add_argument("--allow-timing-fail", action="store_true", help="Experimental hardware test even if routed timing fails")
    parser.add_argument("--chip-top", default="tt_um_hackin7_smolsignolemulator")
    parser.add_argument("--chip-sources", help="Manifest path relative to the host working directory")
    parser.add_argument("--src-ref", help="Build src/ from this git ref (exported read-only), e.g. origin/devin/1797005522-16w-latch-imem")
    parser.add_argument("--wsl-distro", help="Windows build distro; defaults to WSL's default")
    parser.add_argument("--port", help="USB console, e.g. COM5 or /dev/ttyACM0")
    parser.add_argument("--drive", type=Path, help="Mounted CIRCUITPY root, e.g. D:/")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--run", type=Path, help="Custom CircuitPython test; initialized chip is in scope")
    parser.add_argument("--repl", action="store_true", help="Enter interactive REPL; chip mode needs no test file")
    args = parser.parse_args(argv)
    if args.design in ("chip", "chip-uart", "chip-bus") and args.run is None and not args.repl:
        parser.error("--design chip/chip-uart/chip-bus requires --run or --repl; there is no default chip test")
    if not 2 <= args.osc_div <= 128:
        parser.error("--osc-div must be 2..128")
    if not 1 <= args.pnr_seed <= 2147483647:
        parser.error("--pnr-seed must be 1..2147483647")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")
    if args.run is not None and not args.run.is_file():
        parser.error("--run file does not exist")
    if args.src_ref is not None and (not args.src_ref or args.src_ref.startswith("-")
                                     or any(c.isspace() for c in args.src_ref)):
        parser.error("--src-ref must be a git ref without spaces")
    if args.src_ref and args.design == "demo":
        parser.error("--src-ref applies to chip designs only")
    if args.src_ref and args.chip_sources:
        parser.error("--src-ref and --chip-sources are mutually exclusive")
    if args.chip_sources and not Path(args.chip_sources).is_file():
        parser.error("--chip-sources manifest does not exist")
    if args.repl and not sys.stdin.isatty():
        parser.error("--repl requires an interactive terminal")
    return args


def run(args):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    directory = build_directory(args) / "runs" / stamp
    directory.mkdir(parents=True)
    log = Log(directory / "transcript.log")
    metadata = {"design": args.design, "osc_div": args.osc_div,
                "nominal_clock_hz": 310_000_000 / args.osc_div,
                "pnr_seed": args.pnr_seed, "allow_timing_fail": args.allow_timing_fail, "started_utc": stamp, "repl": args.repl,
                "stage": "build", "test_passed": None, "status": "failed"}
    console = None
    repl = None
    device_touched = False
    autoreload = None
    exit_code = 1
    try:
        custom = (args.run.read_text(encoding="utf-8-sig") if args.run else
                  "chip.test()" if args.design == "demo" else None)
        log.event("Building " + args.design)
        bitstream = build(args, log)
        metadata.update(bitstream=str(bitstream), bitstream_sha256=sha256(bitstream),
                        client_sha256=sha256(CLIENT))
        depth = imem_depth(args) if args.design != "demo" else None
        metadata["imem_depth"] = depth
        if getattr(args, "src_ref", None):
            metadata["src_ref"] = args.src_ref
            metadata["src_commit"] = (variant_directory(args) / "src-export" / "commit").read_text().strip()
        metadata["stage"] = "discover"
        import serial
        port = args.port or find_port()
        drive = (args.drive or find_drive()).resolve()
        validate_drive(drive)
        metadata.update(port=port, drive=str(drive))
        log.event("Connecting to " + port + "; CIRCUITPY=" + str(drive))
        metadata["stage"] = "prepare"
        console = serial.Serial(port, 115200, timeout=0.1, write_timeout=5)
        repl = RawRepl(console, log)
        repl.enter()
        device_touched = True
        prepared = repl.checked(PREPARE, args.timeout)
        for line in prepared.decode("utf-8", "replace").splitlines():
            if line.strip() in ("_TT_AUTORELOAD=True", "_TT_AUTORELOAD=False"):
                autoreload = line.strip().endswith("True")
        if autoreload is None:
            raise RunnerError("Device did not report its original autoreload setting")
        metadata["original_autoreload"] = autoreload
        metadata["stage"] = "copy"
        for source in (CLIENT, bitstream):
            copy_verified(source, drive / source.name)
            log.event("Copied and verified " + source.name)
        metadata["stage"] = "program"
        repl.checked("import tt_chip_test as chip\nchip.load(" +
                     repr("/" + bitstream.name) + ")\nchip.FPGA_CLOCK_HZ = "
                     + repr(310_000_000 / args.osc_div)
                     + ("\nchip.IMEM_DEPTH = " + repr(depth) if depth else ""), args.timeout)
        exit_code = 0
        if custom is not None:
            metadata["stage"] = "test"
            output, errors = repl.execute(custom, args.timeout)
            metadata["test_passed"] = not bool(errors)
            exit_code = 1 if errors else 0
            log.event("TEST FAIL" if errors else "TEST PASS")
        else:
            log.event("TEST SKIPPED: chip mode without --run; opening REPL")
        if args.repl:
            metadata["stage"] = "interactive"
            interactive(repl, log, 310_000_000 / args.osc_div, depth)
        metadata["stage"] = "cleanup"
    except (Exception, KeyboardInterrupt) as error:
        metadata["error"] = str(error) or type(error).__name__
        log.event("ERROR during " + metadata["stage"] + ": " + metadata["error"])
        exit_code = 1
    finally:
        if repl is not None and device_touched:
            try:
                if autoreload is None:
                    raise RunnerError("Original autoreload setting unavailable")
                cleanup = CLEANUP.replace("__AUTORELOAD__", repr(autoreload))
                if repl.mode == "friendly":
                    # Stay in this interpreter so live client handles are released.
                    console.reset_input_buffer()
                    repl.send(b"\r\x03\x03")
                    repl.until(b">>> ", 5)
                    console.reset_input_buffer()
                    repl.send(("exec(" + repr(cleanup) + ")\r").encode("utf-8"))
                    response = repl.until(b">>> ", 10, display=True)
                    if b"Traceback" in response:
                        raise DeviceError("Friendly REPL cleanup failed")
                else:
                    if not repl.ready:
                        repl.enter()
                    repl.checked(cleanup, 10)
                    repl.friendly()
            except (Exception, KeyboardInterrupt) as error:
                metadata["cleanup_error"] = str(error) or type(error).__name__
                log.event("CLEANUP FAILED: " + metadata["cleanup_error"])
                exit_code = 1
        if console is not None:
            try:
                console.close()
            except Exception as error:
                metadata["close_error"] = str(error)
                log.event("SERIAL CLOSE FAILED: " + str(error))
                exit_code = 1
        metadata["status"] = "passed" if exit_code == 0 else "failed"
        metadata["finished_utc"] = datetime.now(timezone.utc).isoformat()
        (directory / "run.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        log.event("Result: " + metadata["status"] + "; logs: " + str(directory))
        log.close()
    return exit_code


def main(argv=None):
    return run(arguments(argv))


if __name__ == "__main__":
    sys.exit(main())
