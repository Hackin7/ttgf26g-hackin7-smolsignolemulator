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

# SRC_REF=<git ref> builds that ref's src/ (exported read-only, sources from
# its info.yaml) instead of the working tree, isolated under build/ref-<ref>/.
SRC_REF ?=
ifneq ($(SRC_REF),)
VARIANT := ref-$(subst /,-,$(SRC_REF))
SRC_EXPORT := build/$(VARIANT)/src-export
# override: a ref build must never fall back to the working-tree manifest.
override CHIP_SOURCES := $(SRC_EXPORT)/chip_sources.f
override CHIP_INCLUDE := $(SRC_EXPORT)/src
BUILD := build/$(VARIANT)/$(DESIGN)$(CLOCK_SUFFIX)
else
CHIP_INCLUDE := ../src
BUILD := build/$(DESIGN)$(CLOCK_SUFFIX)
endif
BITSTREAM := $(BUILD)/tt_chip_$(DESIGN).bit
RTL := rtl/top.v rtl/dut_adapter.v
LPF := pinout.lpf

ifeq ($(DESIGN),demo)
RTL += rtl/demo_chip.v rtl/demo_spi_slave.v
DEFINES :=
else ifneq ($(filter chip chip-uart chip-bus,$(DESIGN)),)
DEFINES := -DFPGA -DDESIGN_CHIP -DCHIP_TOP=$(CHIP_TOP)
# FPGA stand-ins for ASIC-only cells/macros (gds_art, GF180 latch cell).
RTL += rtl/fpga_stubs.v
ifeq ($(DESIGN),chip-uart)
DEFINES += -DUART_RP2350
endif
ifeq ($(DESIGN),chip-bus)
DEFINES += -DBUS_RP2350
endif
# src/ is the include root for `include "common/defs.svh"`.
CHIP_READ := verilog_defaults -push; verilog_defaults -add -DFPGA -I$(CHIP_INCLUDE); read -F $(CHIP_SOURCES); verilog_defaults -pop;
else
$(error DESIGN must be demo, chip, chip-uart or chip-bus)
endif

.PHONY: all test client-test clean
all:
	mkdir -p "$(BUILD)"
	rm -f -- "$(BITSTREAM)"
ifneq ($(SRC_REF),)
	$(PYTHON) export_src.py "$(SRC_REF)" "$(SRC_EXPORT)"
endif
	yosys -p 'read_verilog -lib +/ecp5/cells_sim.v +/ecp5/cells_bb.v; read_verilog $(CLOCK_DEFINE) $(DEFINES) $(RTL); $(CHIP_READ) hierarchy -check -top top; proc; check -assert; synth_ecp5 -top top -json $(BUILD)/top.json; check -assert' > "$(BUILD)/yosys.log" 2>&1
ifeq ($(DESIGN),chip-uart)
	$(PYTHON) check_uart_netlist.py "$(BUILD)/top.json"
endif
ifeq ($(DESIGN),chip-bus)
	$(PYTHON) check_bus_netlist.py "$(BUILD)/top.json"
endif
	# ECP5 has no latch primitive here: Yosys builds latches (e.g. the latch IMEM)
	# as self-looping LUTs. Only those builds ignore loops and allow nextpnr's
	# false latch hold reports; check_latch_timing.py then re-gates setup timing
	# and requires every hold report to start at a latch output.
	latches=0; if grep -q "Latch inferred" "$(BUILD)/yosys.log"; then latches=1; fi; \
	pnr_flags="$(PNR_TIMING)"; if [ $$latches = 1 ]; then pnr_flags="--ignore-loops --timing-allow-fail"; fi; \
	nextpnr-ecp5 $$pnr_flags --seed $(PNR_SEED) --25k --package CABGA256 --json "$(BUILD)/top.json" --lpf "$(LPF)" --textcfg "$(BUILD)/top.config" > "$(BUILD)/nextpnr.log" 2>&1; \
	if [ $$latches = 1 ] && [ "$(ALLOW_TIMING_FAIL)" != 1 ]; then $(PYTHON) check_latch_timing.py "$(BUILD)/nextpnr.log"; fi
	ecppack --compress "$(BUILD)/top.config" "$(BITSTREAM)" > "$(BUILD)/ecppack.log" 2>&1

test:
	$(MAKE) -C sim DESIGN=$(DESIGN) OSC_DIV=$(OSC_DIV) SRC_REF=$(SRC_REF)
	$(PYTHON) -m cocotb_tools.check_results sim/results.xml
	$(MAKE) client-test
	$(PYTHON) -m unittest discover -s tests -p 'test_*.py' -v

client-test:
	$(PYTHON) -m unittest discover -s sim -p 'test*client.py' -v

clean:
	rm -rf -- build
