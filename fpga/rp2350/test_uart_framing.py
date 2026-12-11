"""16-word IMEM builds only: run.py --design chip-uart --src-ref <latch branch> --run <this file>."""
chip.uart_tx_test()
chip.uart_rx_test()
chip.uart_rx_framing_test()
