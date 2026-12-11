# GreyMecha/Army ECP5 bring-up for smolsignolemulator

Runs `tt_um_hackin7_smolsignolemulator` (the RTL in `../src`, unchanged) on the
GreyMecha/Army badge's ECP5-25F, driven over SPI by the badge's RP2350 running
CircuitPython. Ported from the nuslayschips `fpga/greymechaarmy` workflow.

## Layout

| Path | Purpose |
|---|---|
| `run.py` | Build, copy bitstream + client to CIRCUITPY, program, run a test over the USB REPL |
| `Makefile`, `chip_sources.f`, `pinout.lpf` | Yosys / nextpnr-ecp5 / ecppack build |
| `rtl/top.v`, `rtl/dut_adapter.v` | Board wrapper: OSCG clock, SPI, LEDs, J1, RP2350 traces |
| `rtl/demo_*.v` | Board-only demo image (no chip RTL) |
| `check_uart_netlist.py` | Rejects a `chip-uart` netlist without a GP15 driver or a GP14 input |
| `rtl/fpga_stubs.v` | FPGA stand-ins for ASIC-only parts: the `gds_art` macro and the GF180 latch cell |
| `export_src.py` | Exports another git ref's `src/` read-only for `--src-ref` builds |
| `check_latch_timing.py` | Timing gate for builds that contain latches (see below) |
| `rp2350/tt_chip_test.py` | CircuitPython client: protocol helpers and hardware tests |
| `rp2350/test_*.py` | `--run` scripts |
| `sim/` | cocotb board simulations that run the real client against the RTL |
| `tests/test_runner.py` | Runner unit tests |

## Images

| `--design` | What it is |
|---|---|
| `demo` | Board-only SPI register demo; checks the badge and SPI wiring |
| `chip` | The chip; lane 0 P0..P3 on J1 pins 0..3 |
| `chip-uart` | As `chip`, plus lane 0 P0 also drives RP2350 GP15 (UART0 RX) and RP2350 GP14 (UART0 TX) replaces J1 pin 1 as lane 0 P1. No jumpers |

Board mapping (all images): RP2350 SPI1 GP10 SCLK / GP11 MOSI / GP8 MISO /
GP9 CS to `ui_in[0..2]` and `uo_out[0]`; GP12 drives `rst_n`; `uo_out[7:0]`
shows on the eight LEDs (MISO, CORE_RUN, LANE0_IDLE, LANE0_ERR, PC[3:0]).
The clock is the ECP5 internal oscillator, nominal 310 MHz / `OSC_DIV`
(default 12 = 25.83 MHz; the ASIC target is 12.5 MHz).

## Running

Needs the badge's CircuitPython drive and USB console, plus Yosys,
nextpnr-ecp5 and ecppack (in WSL on Windows). Leave J1 disconnected.

```powershell
py -3.11 -m pip install -r fpga/requirements.txt
py -3.11 fpga/run.py --wsl-distro kali-linux --design demo --port COM14 --drive E:/
py -3.11 fpga/run.py --wsl-distro kali-linux --design chip --port COM14 --drive E:/ --run fpga/rp2350/test_production.py
py -3.11 fpga/run.py --wsl-distro kali-linux --design chip-uart --port COM14 --drive E:/ --run fpga/rp2350/test_uart_rp2350.py
```

`--repl` opens an interactive REPL with `chip` already loaded and bound
(for example `chip.Production().heartbeat()`). `--osc-div N`, `--pnr-seed N`
and `--allow-timing-fail` select and isolate other clock builds under
`build/<design>/osc-N/...`. Each run writes `build/<design>/runs/<UTC>/`
with `transcript.log` and `run.json` (hashes, stage, result). The FPGA image
is volatile: configuration flash and `code.py` are not touched.

Build or simulate on their own, in `fpga/` (WSL):

```bash
make DESIGN=chip-uart            # bitstream in build/chip-uart/
make -C sim DESIGN=chip          # or demo / chip-uart
python3 -m unittest discover -s sim -p 'test*client.py'
python3 -m unittest discover -s tests -p 'test_*.py'
```

### Building another branch (`--src-ref`)

`--src-ref <git ref>` (or `make SRC_REF=<ref>`, also in `sim/`) builds that
ref's `src/` without touching the working tree or switching branches:
`export_src.py` runs `git archive` into `build/ref-<ref>/src-export/`, takes the
source list from that ref's `info.yaml`, and records the commit and
`IMEM_DEPTH`. Builds, simulations and run logs go under `build/ref-<ref>/`,
`run.json` records `src_ref`/`src_commit`, and the runner sets the client's
`IMEM_DEPTH` (13 or 16) from the built design. Fetch first so the ref is current.

```powershell
py -3.11 fpga/run.py --wsl-distro kali-linux --design chip --src-ref origin/devin/1797005522-16w-latch-imem --port COM14 --drive E:/ --run fpga/rp2350/test_production.py
py -3.11 fpga/run.py --wsl-distro kali-linux --design chip-uart --src-ref origin/devin/1797005522-16w-latch-imem --port COM14 --drive E:/ --run fpga/rp2350/test_uart_framing.py
```

**Latch IMEM on the ECP5.** Yosys defines `SYNTHESIS`, so the latch IMEM
instantiates `gf180mcu_fd_sc_mcu7t5v0__latq_1`; `rtl/fpga_stubs.v` models it
as a transparent latch. The ECP5 build makes each latch a self-looping LUT,
which nextpnr can't time, so builds with inferred latches (and only those) run
nextpnr with `--ignore-loops --timing-allow-fail`. `check_latch_timing.py`
then fails the build unless setup timing passes and every hold report starts
at a latch output. Those hold reports are false: a latch output only changes
while it is written (core stopped), mid clock-low phase. The FPGA checks the
16-word behaviour and the write sequencing, not the GF180 latch circuit.

## Hardware tests

- `production_test()`: heartbeat; echo patterns; all 13 IMEM words with two
  patterns and an offset write; ALU program `POP/ADDI 5/PUSH/JMP` round trip
  for four values; a stopped core keeps a pushed word queued until flush.
- `lane_test()`: lane 0 drives eight patterns on J1 pins 0..3 (OE on, hold 1
  tick of 4 clocks) and samples them back 3 clocks later.
- `uart_tx_test()`: measures the oscillator with 16 lane pulses of 31 x 256
  clocks on GP15, then runs the 13-word 8N1 transmitter from `test/test.py`
  with the bit time split into `hold x divider` (within 1%). It sends all 256
  byte values plus a text tail, 282 bytes, at 115200 and 9600 baud.
- `uart_rx_test()`: the RP2350 sends the same 282 bytes on GP14, one at a
  time, at 115200 and 9600 baud. The 13-word receiver (`uart_rx_program`)
  returns each as `(byte << 8) | 0x01`, and the client pops and checks each
  one before sending the next.
- `uart_rx_framing_test()` (16-word builds): the 16-word receiver
  (`uart_rx_framed_program`) also samples the stop bit; result bit 1 is the
  stop level. It checks 264 good bytes, then 0x00 sent at half the baud rate
  (still low at the stop sample) must be flagged 4 times, then a good byte.

### The UART receiver

The lane does the timing; the core only queues commands and collects bits.
With one tick = half a bit (`half x divider` clocks), per byte it queues:

1. a wait for a falling edge on P1 (`0x2D00`, the start bit);
2. a 1.5-bit delay (hold `3 x half`), reaching the middle of data bit 0;
3. eight one-bit commands (hold `2 x half`) that each sample P1 one clock
   after they launch, so each samples the middle of a data bit.

`POPSR r1, f0, 1` shifts each sample in at bit 15. Instead of a counter,
`LIH r1, 1` plants a sentinel at bit 8 that reaches bit 0 after exactly eight
shifts, leaving the byte in bits 15..8. The eighth sample command ends in the
middle of the stop bit, so the next wait catches the next start edge. The
stop bit is not checked.

The core-to-host FIFO holds one word: if the host has not popped a byte when
the next one completes, the core stalls and misses the following start bit.
Back-to-back bytes therefore need a host that polls faster than one byte time.

The client paces the depth-1 host FIFO by polling `free` before each push and
before each pop; pushing to a full FIFO would drop the word.

## Design limits

- 13-word program memory and three registers: one program at a time, so no
  UART echo. The nuslayschips I2C program (66 words, command tables) does not
  fit; UART TX and RX each fit in exactly 13 words.
- 8-bit lane divider (1..256 clocks per tick, no fraction) and up to 31 ticks
  per command. One UART bit is at most 31 x 256 = 7936 clocks, so the slowest
  baud is about 3.3 kbaud for TX at 25.83 MHz. RX needs a 1.5-bit delay in
  one command (3 x 10 half-bit ticks of up to 256 clocks), so about 5 kbaud.
- Program memory reads share the fetch port: read it only while stopped.

## Results (2026-12-11, COM14 badge)

| Check | Result |
|---|---|
| `demo` on hardware | PASS |
| `chip`: `production_test`, `lane_test` | PASS |
| `chip-uart`: UART TX at 115200 (hold 1 x div 226) and 9600 (hold 21 x div 129), 282 bytes each | PASS; measured clock 25.993 MHz |
| Routed timing at 25.83 MHz | `chip` 65.92 MHz max, `chip-uart` (with GP14 input) 64.43 MHz max |
| `chip-uart`: UART TX again, then RX at 115200 (half-bit 1 x div 113) and 9600 (half-bit 8 x div 169), 282 bytes each | PASS; measured clock 25.96 MHz (2026-12-12) |
| Simulations: `demo`, `chip`, `chip-uart` (TX and RX at both rates) | PASS |
| Client unit tests (10), runner unit tests (23), `test/` cocotb | PASS |

### 16x16 latch IMEM, 3 registers (2026-12-12)

`origin/devin/1797005522-16w-latch-imem` at `9552f8b533`, via `--src-ref`.

| Check | Result |
|---|---|
| `chip`: `production_test` (all 16 words), `lane_test` | PASS |
| `chip-uart`: UART TX and RX at 115200 and 9600, 282 bytes each | PASS; clock 25.93 MHz |
| `chip-uart`: 16-word framed UART RX at 115200 and 9600, 264 good bytes, 4 framing errors flagged, recovery | PASS |
| Timing (latch gate) | setup PASS: `chip` 64.27 MHz, `chip-uart` 66.96 MHz; 36 hold reports, all from latch outputs |
| Simulations: `chip`, `chip-uart` (TX, RX, framed RX) | PASS |
| `main` regression after the runner change: `chip` on hardware, `chip`/`chip-uart` sims | PASS |
| Client unit tests (11), runner unit tests (26) | PASS |
