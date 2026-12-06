# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge


@cocotb.test()
async def test_project(dut):
    dut._log.info("Start")

    # The original player is designed for a 12 kHz clock.
    clock = Clock(dut.clk, 83.333, unit="us")
    cocotb.start_soon(clock.start())

    # Reset (the wrapper converts the active-low TT reset to the original
    # active-high reset).
    dut._log.info("Reset")
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1

    dut._log.info("Test project behavior")

    # The first phrase of the song is silent, so run long enough to reach the
    # first audible note and check the differential speaker outputs.
    toggles = 0
    previous = None
    for _ in range(30000):
        await RisingEdge(dut.clk)
        value = int(dut.uo_out.value)
        assert (value & 0xFC) == 0, f"unused uo_out bits driven: {value:#04x}"
        assert ((value >> 1) & 1) == ((value & 1) ^ 1), (
            f"uo_out[1] is not ~uo_out[0]: {value:#04x}"
        )
        speaker = value & 1
        if previous is not None and speaker != previous:
            toggles += 1
        previous = speaker

    assert toggles >= 1, "speaker output never toggled"
    dut._log.info(f"Observed {toggles} speaker toggles")
