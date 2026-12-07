// Switch timing check for the checkerboard interlace (real 2098 divider).
// Runs the chip from reset through half-frame N (argument, default the last)
// and, for every VGA frame, records which half-frame the frame shows (rom_kf
// latched at vy == 522).  For each half-frame h it reports when its first frame starts
// on screen relative to the nominal boundary tick floor(h * 20067 / 2), and
// checks that every half-frame appears in order and that the frame on screen
// at each nominal boundary already shows the new half-frame.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include "Vtt_um_pcider_bad_apple_vga.h"
#include "Vtt_um_pcider_bad_apple_vga___024root.h"
#include "verilated.h"

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    const long TPK = 20067, NH = 262, DIV = 2098;
    const long END_H = argc > 1 ? std::atol(argv[1]) : NH - 1;  // optional: stop after this half-frame
    auto top = std::make_unique<Vtt_um_pcider_bad_apple_vga>();
    auto* r = top->rootp;
    top->ena = 1; top->ui_in = 0; top->uio_in = 0; top->rst_n = 0;
    for (int i = 0; i < 10; i++) { top->clk = 1; top->eval(); top->clk = 0; top->eval(); }
    top->rst_n = 1;

    auto start_tick = [&](long h) { return (h * TPK) / 2; };
    const long end_tick = start_tick(END_H) + 2000;
    long ticks = 0;
    uint64_t clk = 0;
    long latched = -1, shown = -1;
    long errors = 0, switches = 0;
    double dmin = 1e9, dmax = -1e9;
    long next_h = 1;
    while (ticks < end_tick) {
        bool tick = r->tt_um_pcider_bad_apple_vga__DOT__song_div == DIV - 1;
        top->clk = 1; top->eval();
        clk++;
        if (tick) ticks++;
        unsigned vy = r->tt_um_pcider_bad_apple_vga__DOT__vga_sync_i__DOT__vy;
        unsigned hx = r->tt_um_pcider_bad_apple_vga__DOT__vga_sync_i__DOT__hx;
        if (vy == 522 && hx == 1) latched = r->tt_um_pcider_bad_apple_vga__DOT__video_core_i__DOT__rom_kf;
        if (vy == 0 && hx == 1 && latched >= 0) {
            // the frame now starting shows half-frame `latched`
            double t = (double)clk / DIV;  // song ticks since reset (fractional)
            if (latched != shown) {
                if (latched != next_h && !(shown < 0 && latched == 0)) {
                    std::printf("ERROR: frame at tick %.1f shows half-frame %ld after %ld\n", t, latched, shown);
                    errors++;
                }
                if (shown >= 0) {
                    double d = t - start_tick(latched);
                    if (d < dmin) dmin = d;
                    if (d > dmax) dmax = d;
                    switches++;
                    if (latched <= 3 || latched % 20 == 1 || latched == NH - 1)
                        std::printf("half-frame %3ld: on screen at tick %10.1f, boundary %8ld, %+7.1f ticks (%+6.1f ms)\n",
                                    latched, t, start_tick(latched), d, d / 12.0);
                    std::fflush(stdout);
                    // the frame being scanned out at the nominal boundary must show the new half-frame
                    if (d > 0) { std::printf("ERROR: half-frame %ld late by %.1f ticks\n", latched, d); errors++; }
                    if (d < -(double)TPK / 2 + 400) { std::printf("ERROR: half-frame %ld far too early\n", latched); errors++; }
                }
                next_h = latched + 1;
                shown = latched;
            }
        }
        top->clk = 0; top->eval();
    }
    if (shown != END_H) { std::printf("ERROR: last half-frame shown %ld, expected %ld\n", shown, END_H); errors++; }
    std::printf("TIMING: %ld switches, new half-frame on screen %+.1f to %+.1f ticks (%+.1f to %+.1f ms) from its boundary\n",
                switches, dmin, dmax, dmin / 12.0, dmax / 12.0);
    std::printf("TIMING: %s (%ld errors)\n", errors ? "FAIL" : "PASS", errors);
    top->final();
    return errors ? 1 : 0;
}
