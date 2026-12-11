SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c

DESIGN ?= demo
CHIP_TOP ?= tt_um_hackin7_smolsignolemulator
CHIP_SOURCES ?= chip_sources.f
PYTHON ?= python3
OSC_DIV ?= 12
PNR_SEED ?= 1
ALLOW_TIMING_FAIL ?= 0
CLOCK_SUFFIX := $(if $(filter 12,$(OSC_DIV)),,/osc-$(OSC_DIV))$(if $(filter 1,$(PNR_SEED)),,/seed-$(PNR_SEED))$(if $(filter 1,$(ALLOW_TIMING_FAIL)),/experimental,)
CLOCK_DEFINE := -DOSC_DIV=$(OSC_DIV)
PNR_TIMING := $(if $(filter 1,$(ALLOW_TIMING_FAIL)),--timing-allow-fail,)

BUILD := build/$(DESIGN)$(CLOCK_SUFFIX)
BITSTREAM := $(BUILD)/tt_chip_$(DESIGN).bit
RTL := rtl/top.v rtl/dut_adapter.v
LPF := pinout.lpf

ifeq ($(DESIGN),demo)
RTL += rtl/demo_chip.v rtl/demo_spi_slave.v
DEFINES :=
else ifneq ($(filter chip chip-uart,$(DESIGN)),)
DEFINES := -DFPGA -DDESIGN_CHIP -DCHIP_TOP=$(CHIP_TOP)
ifeq ($(DESIGN),chip-uart)
DEFINES += -DUART_RP2350
endif
# src/ is the include root for `include "common/defs.svh"`.
CHIP_READ := verilog_defaults -push; verilog_defaults -add -DFPGA -I../src; read -F $(CHIP_SOURCES); verilog_defaults -pop;
else
$(error DESIGN must be demo, chip or chip-uart)
endif

.PHONY: all test client-test clean
all:
	mkdir -p "$(BUILD)"
	rm -f -- "$(BITSTREAM)"
	yosys -p 'read_verilog -lib +/ecp5/cells_sim.v +/ecp5/cells_bb.v; read_verilog $(CLOCK_DEFINE) $(DEFINES) $(RTL); $(CHIP_READ) hierarchy -check -top top; proc; check -assert; synth_ecp5 -top top -json $(BUILD)/top.json; check -assert' > "$(BUILD)/yosys.log" 2>&1
ifeq ($(DESIGN),chip-uart)
	$(PYTHON) check_uart_netlist.py "$(BUILD)/top.json"
endif
	nextpnr-ecp5 $(PNR_TIMING) --seed $(PNR_SEED) --25k --package CABGA256 --json "$(BUILD)/top.json" --lpf "$(LPF)" --textcfg "$(BUILD)/top.config" > "$(BUILD)/nextpnr.log" 2>&1
	ecppack --compress "$(BUILD)/top.config" "$(BITSTREAM)" > "$(BUILD)/ecppack.log" 2>&1

test:
	$(MAKE) -C sim DESIGN=$(DESIGN) OSC_DIV=$(OSC_DIV)
	$(PYTHON) -m cocotb_tools.check_results sim/results.xml
	$(MAKE) client-test
	$(PYTHON) -m unittest discover -s tests -p 'test_*.py' -v

client-test:
	$(PYTHON) -m unittest discover -s sim -p 'test*client.py' -v

clean:
	rm -rf -- build
