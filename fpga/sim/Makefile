SIM ?= icarus
DESIGN ?= demo
OSC_DIV ?= 12
export OSC_DIV
COMPILE_ARGS += -DOSC_DIV=$(OSC_DIV)
TOPLEVEL_LANG := verilog
TOPLEVEL := tb
ROOT := ../..
VERILOG_SOURCES := ../rtl/top.v ../rtl/dut_adapter.v tb.v
# SRC_REF=<git ref> simulates that ref's src/ (exported read-only to build/).
SRC_REF ?=
ifneq ($(SRC_REF),)
VARIANT := ref-$(subst /,-,$(SRC_REF))
SRC_EXPORT := build/$(VARIANT)/src-export
EXPORT_LOG := $(shell cd .. && python3 export_src.py "$(SRC_REF)" "$(SRC_EXPORT)" 1>&2 && echo ok)
ifneq ($(EXPORT_LOG),ok)
$(error Could not export $(SRC_REF))
endif
CHIP_MANIFEST := ../$(SRC_EXPORT)/chip_sources.f
CHIP_INCLUDE := ../$(SRC_EXPORT)/src
IMEM_DEPTH := $(shell cat ../$(SRC_EXPORT)/imem_depth)
SIM_BUILD := ../build/$(VARIANT)/sim/$(DESIGN)/osc-$(OSC_DIV)
else
CHIP_MANIFEST := ../chip_sources.f
CHIP_INCLUDE := $(ROOT)/src
IMEM_DEPTH := $(shell sed -nE 's/.*localparam +IMEM_DEPTH *= *([0-9]+).*/\1/p' $(ROOT)/src/project.v)
SIM_BUILD := ../build/sim/$(DESIGN)/osc-$(OSC_DIV)
endif
# The client sizes its program-memory checks from the simulated design.
export IMEM_DEPTH
ifeq ($(DESIGN),demo)
COCOTB_TEST_MODULES := test_harness
VERILOG_SOURCES += ../rtl/demo_chip.v ../rtl/demo_spi_slave.v
else ifneq ($(filter chip chip-uart chip-bus,$(DESIGN)),)
COCOTB_TEST_MODULES := test_chip_harness
# The FPGA manifest is also the source of truth for this board simulation.
VERILOG_SOURCES += ../rtl/fpga_stubs.v $(addprefix $(dir $(CHIP_MANIFEST)),$(shell cat $(CHIP_MANIFEST)))
COMPILE_ARGS += -DFPGA -DDESIGN_CHIP -I$(CHIP_INCLUDE)
ifeq ($(DESIGN),chip-uart)
COCOTB_TEST_MODULES := test_uart_rp2350
COMPILE_ARGS += -DUART_RP2350
endif
ifeq ($(DESIGN),chip-bus)
COCOTB_TEST_MODULES := test_bus_rp2350
COMPILE_ARGS += -DBUS_RP2350
endif
export PYTHONPATH := $(CURDIR):$(PYTHONPATH)
else
$(error DESIGN must be demo, chip, chip-uart or chip-bus)
endif
ifeq ($(SIM),icarus)
COMPILE_ARGS += -g2012
endif
include $(shell cocotb-config --makefiles)/Makefile.sim
