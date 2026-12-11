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
| `check_uart_netlist.py` | Rejects a `chip-uart` netlist without a GP15 driver |
| `rp2350/tt_chip_test.py` | CircuitPython client: protocol helpers and hardware tests |
| `rp2350/test_*.py` | `--run` scripts |
| `sim/` | cocotb board simulations that run the real client against the RTL |
| `tests/test_runner.py` | Runner unit tests |

## Images

| `--design` | What it is |
|---|---|
| `demo` | Board-only SPI register demo; checks the badge and SPI wiring |
| `chip` | The chip; lane 0 P0..P3 on J1 pins 0..3 |
| `chip-uart` | As `chip`, plus lane 0 P0 also drives RP2350 GP15 (UART0 RX). No jumpers |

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

The client paces the depth-1 host FIFO by polling `free` before each push and
before each pop; pushing to a full FIFO would drop the word.

## Design limits

- 13-word program memory and three registers. UART RX and I2C programs from
  the nuslayschips repo (27 and 66 words, command tables) do not fit, so only
  UART TX is tested.
- 8-bit lane divider (1..256 clocks per tick, no fraction) and up to 31 ticks
  per command. One UART bit is at most 31 x 256 = 7936 clocks, so the slowest
  baud is about 3.3 kbaud at 25.83 MHz.
- Program memory reads share the fetch port: read it only while stopped.

## Results (2026-12-11, COM14 badge)

| Check | Result |
|---|---|
| `demo` on hardware | PASS |
| `chip`: `production_test`, `lane_test` | PASS |
| `chip-uart`: UART TX at 115200 (hold 1 x div 226) and 9600 (hold 21 x div 129), 282 bytes each | PASS; measured clock 25.993 MHz |
| Routed timing at 25.83 MHz | `chip` 65.92 MHz max, `chip-uart` 65.99 MHz max |
| Simulations: `demo`, `chip`, `chip-uart` | PASS |
| Client unit tests (8), runner unit tests (23), `test/` cocotb | PASS |
