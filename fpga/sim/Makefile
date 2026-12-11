SIM ?= icarus
DESIGN ?= demo
OSC_DIV ?= 12
export OSC_DIV
COMPILE_ARGS += -DOSC_DIV=$(OSC_DIV)
TOPLEVEL_LANG := verilog
TOPLEVEL := tb
ROOT := ../..
VERILOG_SOURCES := ../rtl/top.v ../rtl/dut_adapter.v tb.v
SIM_BUILD := ../build/sim/$(DESIGN)/osc-$(OSC_DIV)
ifeq ($(DESIGN),demo)
COCOTB_TEST_MODULES := test_harness
VERILOG_SOURCES += ../rtl/demo_chip.v ../rtl/demo_spi_slave.v
else ifneq ($(filter chip chip-uart,$(DESIGN)),)
COCOTB_TEST_MODULES := test_chip_harness
# The FPGA manifest is also the source of truth for this board simulation.
VERILOG_SOURCES += $(addprefix ../,$(shell cat ../chip_sources.f))
COMPILE_ARGS += -DFPGA -DDESIGN_CHIP -I$(ROOT)/src
ifeq ($(DESIGN),chip-uart)
COCOTB_TEST_MODULES := test_uart_rp2350
COMPILE_ARGS += -DUART_RP2350
endif
export PYTHONPATH := $(CURDIR):$(PYTHONPATH)
else
$(error DESIGN must be demo, chip or chip-uart)
endif
ifeq ($(SIM),icarus)
COMPILE_ARGS += -g2012
endif
include $(shell cocotb-config --makefiles)/Makefile.sim
