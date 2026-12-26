# Makefile
# See https://docs.cocotb.org/en/stable/quickstart.html for more info
# Every test is listed in README.md. CURDIR (not PWD) keeps `make -C test` working from the repository root.

# defaults
SIM ?= icarus
FST ?= -fst # Use more efficient FST format
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(CURDIR)/../src
PROJECT_SOURCES = project.v player.v song_rom.v vga_sync.v video_core.v video_rom.v

ifneq ($(GATES),yes)

# RTL simulation:
SIM_BUILD				= sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))

else

# Gate level simulation:
SIM_BUILD				= sim_build/gl
COMPILE_ARGS    += -DGL_TEST
COMPILE_ARGS    += -DFUNCTIONAL
COMPILE_ARGS    += -DUSE_POWER_PINS
COMPILE_ARGS    += -DSIM
COMPILE_ARGS    += -DUNIT_DELAY=\#1
VERILOG_SOURCES += $(PDK_ROOT)/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/verilog/primitives.v
VERILOG_SOURCES += $(PDK_ROOT)/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/verilog/gf180mcu_fd_sc_mcu7t5v0.v

# The netlist of the submitted layout in gl/; a gate_level_netlist.v copied in here takes precedence
GATE_LEVEL_NETLIST ?= $(firstword $(wildcard $(CURDIR)/gate_level_netlist.v) $(CURDIR)/../gl/tt_um_pcider_bad_apple_vga.v)
VERILOG_SOURCES += $(GATE_LEVEL_NETLIST)

endif

# Allow sharing configuration between design and testbench via `include`:
COMPILE_ARGS 		+= -I$(SRC_DIR)

# Include the testbench sources:
VERILOG_SOURCES += $(CURDIR)/tb.v
TOPLEVEL = tb

# List test modules to run, separated by commas and without the .py suffix:
COCOTB_TEST_MODULES = test

# The other tests need only iverilog and Python 3, not cocotb
OTHER_TESTS = song song-compare song-loop video audio generated

# include cocotb's make rules to take care of the simulator setup
ifeq ($(filter $(OTHER_TESTS),$(MAKECMDGOALS)),)
include $(shell cocotb-config --makefiles)/Makefile.sim
endif

.PHONY: $(OTHER_TESTS)
song:
	./run_song.sh all
song-compare:
	./run_song.sh compare
song-loop:
	./run_song.sh loop
video:
	./run_video.sh
audio:
	./audio/run.sh
generated:
	./check_generated.sh
