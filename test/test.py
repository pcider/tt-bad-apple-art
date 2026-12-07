# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge


@cocotb.test()
async def test_project(dut):
    dut._log.info('Start')

    # 25.175 MHz VGA pixel clock (~39.72 ns period; use 40 ns in sim)
    clock = Clock(dut.clk, 40, unit='ns')
    cocotb.start_soon(clock.start())

    # Reset
    dut._log.info('Reset')
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    assert int(dut.uio_oe.value) == 0xC0, f'unexpected uio_oe: {int(dut.uio_oe.value):#04x}'
    dut.rst_n.value = 1
    dut.ui_in.value = 2  # Dithered grey during the full-frame RGB check

    dut._log.info('Verify 800x525 VGA sync timing and audio toggling')

    # Measure one full VGA frame (800 * 525 = 420,000 cycles) + margin
    hsync_fall = []
    vsync_fall = []
    hsync_low = 0
    vsync_low = 0
    prev_hs = 1
    prev_vs = 1
    prev_spk = None
    audio_toggles = 0

    total_cycles = 800 * 526
    for cyc in range(total_cycles):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        uio = int(dut.uio_out.value)

        # Tiny VGA PMOD bits: [7]=HSYNC, [6]=B0, [5]=G0, [4]=R0, [3]=VSYNC, [2]=B1, [1]=G1, [0]=R1
        hs = (uo >> 7) & 1
        vs = (uo >> 3) & 1
        rgb_mask = uo & 0x77
        assert rgb_mask in (0x00, 0x70, 0x07, 0x77), f'non-greyscale RGB bits at cyc {cyc}: {uo:#04x}'

        if hs == 0:
            hsync_low += 1
        if vs == 0:
            vsync_low += 1
        if prev_hs == 1 and hs == 0:
            hsync_fall.append(cyc)
        if prev_vs == 1 and vs == 0:
            vsync_fall.append(cyc)
        prev_hs = hs
        prev_vs = vs

        # Differential audio check on uio[7:6]
        spk_p = (uio >> 7) & 1
        spk_n = (uio >> 6) & 1
        assert spk_n == (spk_p ^ 1), f'uio[6] != ~uio[7]: {uio:#04x}'
        assert (uio & 0x3F) == 0, f'unused uio bits driven: {uio:#04x}'
        if prev_spk is not None and spk_p != prev_spk:
            audio_toggles += 1
        prev_spk = spk_p

    # Verify horizontal period = 800 clocks across captured lines
    assert len(hsync_fall) >= 525, f'expected >=525 hsync pulses, got {len(hsync_fall)}'
    h_period = hsync_fall[1] - hsync_fall[0]
    assert h_period == 800, f'expected 800 clocks/line, got {h_period}'

    # Verify vertical period = 525 lines (420,000 clocks)
    # Check VSYNC pulse width = 2 * 800 = 1600 clocks
    assert len(vsync_fall) >= 1, 'no VSYNC pulse observed'
    assert vsync_low == 1600, f'expected 1600 VSYNC-low clocks (2 lines), got {vsync_low}'
    # Check HSYNC pulse width per line: 96 clocks/line * 526 lines = 50496
    assert hsync_low == 96 * 526, f'expected {96 * 526} HSYNC-low clocks, got {hsync_low}'

    # Check vertical period by running until the next VSYNC falling edge
    # (already checked 526 lines; check second VSYNC if within 800 cycles)
    if len(vsync_fall) < 2:
        for extra in range(800 * 525):
            await RisingEdge(dut.clk)
            uo = int(dut.uo_out.value)
            vs = (uo >> 3) & 1
            if prev_vs == 1 and vs == 0:
                vsync_fall.append(total_cycles + extra)
                break
            prev_vs = vs
    v_period = vsync_fall[1] - vsync_fall[0]
    assert v_period == 800 * 525, f'expected 420000 clocks/frame (800x525), got {v_period}'
    dut._log.info(f'VGA sync OK: h_period={h_period}, v_period={v_period} (800x525)')

    # Verify audio toggled (if not yet reached, advance up to 200k cycles)
    if audio_toggles == 0:
        for _ in range(250000):
            await RisingEdge(dut.clk)
            spk_p = (int(dut.uio_out.value) >> 7) & 1
            if spk_p != prev_spk:
                audio_toggles += 1
            prev_spk = spk_p
    assert audio_toggles >= 1, 'audio output never toggled'
    dut._log.info(f'Observed {audio_toggles} audio toggles')

    # Verify pause (ui_in[0] = 1) freezes audio while VGA sync keeps running
    dut._log.info('Verify pause holds audio while VGA sync continues')
    dut.ui_in.value = 1
    await ClockCycles(dut.clk, 2)
    held_spk = (int(dut.uio_out.value) >> 7) & 1
    pause_hsync_falls = 0
    prev_hs = (int(dut.uo_out.value) >> 7) & 1
    for _ in range(800 * 150):
        await RisingEdge(dut.clk)
        spk_p = (int(dut.uio_out.value) >> 7) & 1
        assert spk_p == held_spk, 'audio changed while paused'
        hs = (int(dut.uo_out.value) >> 7) & 1
        if prev_hs == 1 and hs == 0:
            pause_hsync_falls += 1
        prev_hs = hs
    assert pause_hsync_falls >= 149, f'VGA HSYNC stopped during pause: {pause_hsync_falls}'

    # Verify hard-edge mode (ui_in[1] = 0) outputs only pure black/white RGB levels
    dut._log.info('Verify hard-edge mode (ui_in[1]=0) produces binary black/white')
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 2)
    for _ in range(800 * 10):
        await RisingEdge(dut.clk)
        rgb_mask = int(dut.uo_out.value) & 0x77
        assert rgb_mask in (0x00, 0x77), f'non-binary RGB in hard mode: {rgb_mask:#04x}'
    dut.ui_in.value = 0
    dut._log.info('Pause and hard-edge checks OK')
