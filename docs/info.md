## How it works

SmolSignolEmulator is a GF180 1x2 utilization prototype combining a shrunk host SPI interface (`spi_slave`, `cdc_fifo`, `spi_interface`), synchronous host-core FIFOs, and a single shrunk `nuslayschips` mini-core with a DFF-based instruction memory and reduced general-purpose register file.

## How to test

Connect an SPI Mode 0 host to `ui[0]` (SCLK), `ui[1]` (CS_N), `ui[2]` (MOSI), and `uo[0]` (MISO). Send `0x0001` for heartbeat (`0xFFFF`), `0x0011` to load a program into IMEM, `0x001A` to push words to the host-to-core FIFO, `0x0020`/`0x0021` to start/stop the core, and `0x001B` to pop results from the core-to-host FIFO.

## External hardware

None required; an external SPI Mode 0 controller (e.g., microcontroller or RP2040 on the Tiny Tapeout demo board) is used to program and drive the core.
