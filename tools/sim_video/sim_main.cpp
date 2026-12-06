#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

#include "Vtt_um_pcider_bad_apple_vga.h"
#include "verilated.h"

namespace {

constexpr uint64_t F_CLK = 25175000ULL;
constexpr uint64_t F_AUD = 48000ULL;
constexpr int WIDTH = 640;
constexpr int HEIGHT = 480;
constexpr int FRAME_PIXELS = WIDTH * HEIGHT;
constexpr size_t AUD_BUF_SIZE = 65536;

struct DumpTarget {
    double target_sec = 0.0;
    uint64_t target_cyc = 0;
    std::string path;
    bool dumped = false;
    uint64_t actual_cyc = 0;
    uint64_t frame_idx = 0;
};

struct WavWriter {
    FILE* fp = nullptr;
    std::vector<int16_t> buf;
    uint64_t total_samples = 0;

    bool open(const std::string& path) {
        fp = std::fopen(path.c_str(), "wb");
        if (!fp) return false;
        buf.reserve(AUD_BUF_SIZE);
        uint8_t hdr[44] = {};
        std::fwrite(hdr, 1, sizeof(hdr), fp);
        return true;
    }

    inline void push(int16_t s) {
        buf.push_back(s);
        total_samples++;
        if (__builtin_expect(buf.size() == AUD_BUF_SIZE, 0)) {
            flush();
        }
    }

    void flush() {
        if (!fp || buf.empty()) return;
        std::fwrite(buf.data(), sizeof(int16_t), buf.size(), fp);
        buf.clear();
    }

    void close() {
        if (!fp) return;
        flush();
        uint32_t data_bytes = static_cast<uint32_t>(total_samples * sizeof(int16_t));
        uint32_t riff_size = 36u + data_bytes;
        uint16_t fmt_pcm = 1;
        uint16_t channels = 1;
        uint32_t sample_rate = static_cast<uint32_t>(F_AUD);
        uint32_t byte_rate = sample_rate * channels * 2u;
        uint16_t block_align = channels * 2u;
        uint16_t bits_per_sample = 16;
        uint32_t fmt_size = 16;

        std::fseek(fp, 0, SEEK_SET);
        std::fwrite("RIFF", 1, 4, fp);
        std::fwrite(&riff_size, 4, 1, fp);
        std::fwrite("WAVEfmt ", 1, 8, fp);
        std::fwrite(&fmt_size, 4, 1, fp);
        std::fwrite(&fmt_pcm, 2, 1, fp);
        std::fwrite(&channels, 2, 1, fp);
        std::fwrite(&sample_rate, 4, 1, fp);
        std::fwrite(&byte_rate, 4, 1, fp);
        std::fwrite(&block_align, 2, 1, fp);
        std::fwrite(&bits_per_sample, 2, 1, fp);
        std::fwrite("data", 1, 4, fp);
        std::fwrite(&data_bytes, 4, 1, fp);
        std::fclose(fp);
        fp = nullptr;
    }
};

struct ColorLut {
    uint8_t rgb[256][3];
    ColorLut() {
        for (int uo = 0; uo < 256; uo++) {
            uint8_t r2 = static_cast<uint8_t>((((uo >> 0) & 1) << 1) | ((uo >> 4) & 1));
            uint8_t g2 = static_cast<uint8_t>((((uo >> 1) & 1) << 1) | ((uo >> 5) & 1));
            uint8_t b2 = static_cast<uint8_t>((((uo >> 2) & 1) << 1) | ((uo >> 6) & 1));
            rgb[uo][0] = static_cast<uint8_t>(r2 * 85u);
            rgb[uo][1] = static_cast<uint8_t>(g2 * 85u);
            rgb[uo][2] = static_cast<uint8_t>(b2 * 85u);
        }
    }
};

void decode_uo_to_rgb24(const uint8_t* src, uint8_t* dst, const ColorLut& lut) {
    for (int i = 0; i < FRAME_PIXELS; i++) {
        const uint8_t* c = lut.rgb[src[i]];
        dst[3 * i + 0] = c[0];
        dst[3 * i + 1] = c[1];
        dst[3 * i + 2] = c[2];
    }
}

bool parse_dump_arg(const std::string& arg, DumpTarget& out) {
    size_t pos = arg.find(':');
    if (pos == std::string::npos) return false;
    out.target_sec = std::stod(arg.substr(0, pos));
    out.path = arg.substr(pos + 1);
    out.target_cyc = static_cast<uint64_t>(out.target_sec * static_cast<double>(F_CLK) + 0.5);
    return !out.path.empty();
}

struct SimConfig {
    double sim_seconds = 220.07;
    std::string video_cmd;
    std::string wav_path;
    int frame_stride = 1;
    std::vector<DumpTarget> dumps;
    bool pause_test = false;
    double pause_start_s = 14.0;
    double pause_dur_s = 2.0;
    double pause_resume_s = 2.0;
    uint8_t ui_in = 0;
    bool quiet = false;
};

template <bool PauseMode>
int run_simulation(SimConfig& cfg) {
    const uint64_t total_cycles =
        static_cast<uint64_t>(cfg.sim_seconds * static_cast<double>(F_CLK) + 0.5);
    const uint64_t pause_start_cyc =
        static_cast<uint64_t>(cfg.pause_start_s * static_cast<double>(F_CLK) + 0.5);
    const uint64_t pause_end_cyc = static_cast<uint64_t>(
        (cfg.pause_start_s + cfg.pause_dur_s) * static_cast<double>(F_CLK) + 0.5);

    auto contextp = std::make_unique<VerilatedContext>();
    auto top = std::make_unique<Vtt_um_pcider_bad_apple_vga>(contextp.get());

    FILE* video_pipe = nullptr;
    if (!cfg.video_cmd.empty()) {
        video_pipe = popen(cfg.video_cmd.c_str(), "w");
        if (!video_pipe) {
            std::perror("popen video_cmd");
            return 1;
        }
    }

    WavWriter wav;
    const bool write_wav = !cfg.wav_path.empty();
    if (write_wav && !wav.open(cfg.wav_path)) {
        std::perror("open wav");
        return 1;
    }

    const ColorLut lut;
    std::vector<uint8_t> frame_uo(FRAME_PIXELS, 0);
    std::vector<uint8_t> frame_rgb(static_cast<size_t>(FRAME_PIXELS) * 3u, 0);

    std::vector<uint8_t> pause_ref_frame;
    bool pause_ref_valid = false;
    uint64_t pause_frames_checked = 0;
    uint64_t pause_pixel_diffs = 0;
    uint64_t resume_pixel_diffs = 0;
    bool resume_frame_changed = false;
    uint64_t aud_toggles_before = 0;
    uint64_t aud_toggles_during = 0;
    uint64_t aud_toggles_after = 0;
    uint8_t prev_aud_bit = 0;
    bool have_prev_aud = false;
    int16_t pause_pcm_min = 32767;
    int16_t pause_pcm_max = -32768;
    uint64_t pause_pcm_samples = 0;

    top->ena = 1;
    top->ui_in = cfg.ui_in;
    top->uio_in = 0;
    top->rst_n = 0;
    top->clk = 0;
    top->eval();
    for (int i = 0; i < 10; i++) {
        top->clk = 1;
        top->eval();
        top->clk = 0;
        top->eval();
    }
    top->rst_n = 1;

    uint8_t prev_sync_bits = top->uo_out & 0x88;
    bool seen_h_rise = false;
    bool vsync_locked = false;
    bool frame_bad_timing = false;

    uint32_t h_cnt = 0;
    uint32_t h_low_cnt = 0;
    uint32_t v_cnt = 0;
    uint32_t v_low_cnt = 0;
    int v_line = 0;
    uint8_t* active_row = nullptr;

    uint64_t total_lines = 0;
    uint64_t total_line_clks = 0;
    uint64_t bad_h_lines = 0;
    uint64_t total_frames = 0;
    uint64_t total_frame_clks = 0;
    uint64_t bad_timing_frames = 0;
    uint64_t emitted_frames = 0;

    uint64_t aud_phase = 0;
    uint32_t aud_sum = 0;
    uint32_t aud_cnt = 0;
    uint64_t aud_samples_total = 0;
    uint64_t diff_audio_errors = 0;

    const auto t0 = std::chrono::steady_clock::now();

    auto on_frame_complete = [&](uint64_t cyc) {
        bool need_rgb = false;
        bool emit_video =
            (video_pipe != nullptr) && ((total_frames - 1) % cfg.frame_stride == 0);
        if (emit_video) need_rgb = true;

        for (auto& dt : cfg.dumps) {
            if (!dt.dumped && cyc >= dt.target_cyc + 420000ULL) {
                need_rgb = true;
            }
        }

        if (need_rgb) {
            decode_uo_to_rgb24(frame_uo.data(), frame_rgb.data(), lut);
        }

        if (emit_video) {
            size_t wrote = std::fwrite(frame_rgb.data(), 1, frame_rgb.size(), video_pipe);
            if (wrote != frame_rgb.size()) {
                std::fprintf(stderr, "short write to video pipe at frame %llu\n",
                             static_cast<unsigned long long>(total_frames));
            }
            emitted_frames++;
        }

        for (auto& dt : cfg.dumps) {
            if (!dt.dumped && cyc >= dt.target_cyc + 420000ULL) {
                FILE* df = std::fopen(dt.path.c_str(), "wb");
                if (df) {
                    std::fwrite(frame_rgb.data(), 1, frame_rgb.size(), df);
                    std::fclose(df);
                }
                dt.dumped = true;
                dt.actual_cyc = cyc;
                dt.frame_idx = total_frames;
            }
        }

        if (!cfg.quiet && (total_frames % 1200ULL == 0ULL)) {
            double wall = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
            std::fprintf(stderr, "[progress] sim=%.1fs/%.1fs frames=%llu wall=%.1fs (%.2f Mcyc/s)\n",
                         static_cast<double>(cyc) / static_cast<double>(F_CLK), cfg.sim_seconds,
                         static_cast<unsigned long long>(total_frames), wall,
                         (static_cast<double>(cyc) / wall) / 1e6);
        }

        if constexpr (PauseMode) {
            if (cyc >= pause_start_cyc + 840000ULL && cyc <= pause_end_cyc) {
                if (!pause_ref_valid) {
                    pause_ref_frame = frame_uo;
                    pause_ref_valid = true;
                } else {
                    pause_frames_checked++;
                    for (int i = 0; i < FRAME_PIXELS; i++) {
                        if ((frame_uo[i] & 0x77) != (pause_ref_frame[i] & 0x77)) {
                            pause_pixel_diffs++;
                        }
                    }
                }
            } else if (pause_ref_valid && cyc > pause_end_cyc + 420000ULL) {
                uint64_t diffs = 0;
                for (int i = 0; i < FRAME_PIXELS; i++) {
                    if ((frame_uo[i] & 0x77) != (pause_ref_frame[i] & 0x77)) {
                        diffs++;
                    }
                }
                if (diffs > 0) {
                    resume_frame_changed = true;
                    resume_pixel_diffs = diffs;
                }
            }
        }
    };

    Vtt_um_pcider_bad_apple_vga* const dut = top.get();

    for (uint64_t cyc = 0; cyc < total_cycles; cyc++) {
        if constexpr (PauseMode) {
            if (__builtin_expect(cyc == pause_start_cyc, 0)) {
                dut->ui_in = cfg.ui_in | 1u;
            } else if (__builtin_expect(cyc == pause_end_cyc, 0)) {
                dut->ui_in = cfg.ui_in;
            }
        }

        dut->clk = 1;
        dut->eval();

        const uint8_t uo = dut->uo_out;
        const uint8_t uio_out = dut->uio_out;
        const uint8_t uio_oe = dut->uio_oe;

        dut->clk = 0;
        dut->eval();

        const uint8_t sync_bits = uo & 0x88u;
        if (__builtin_expect((sync_bits & prev_sync_bits) == 0x88u, 1)) {
            h_cnt++;
            v_cnt++;
        } else {
            const uint8_t hsync = sync_bits >> 7;
            const uint8_t prev_hsync = prev_sync_bits >> 7;
            const uint8_t vsync = (sync_bits >> 3) & 1u;
            const uint8_t prev_vsync = (prev_sync_bits >> 3) & 1u;
            prev_sync_bits = sync_bits;

            if (prev_hsync == 0 && hsync == 1) {
                if (seen_h_rise) {
                    const uint64_t line_clks = static_cast<uint64_t>(h_cnt) + 1ULL;
                    total_lines++;
                    total_line_clks += line_clks;
                    if (line_clks != 800ULL || h_low_cnt != 96u) {
                        frame_bad_timing = true;
                        bad_h_lines++;
                    }
                }
                seen_h_rise = true;
                h_cnt = 0;
                h_low_cnt = 0;
                if (vsync_locked) {
                    v_line++;
                    if (v_line >= 33 && v_line < 513) {
                        active_row = frame_uo.data() + static_cast<size_t>(v_line - 33) * WIDTH;
                    } else {
                        active_row = nullptr;
                    }
                }
            } else {
                h_cnt++;
                if (prev_hsync == 1 && hsync == 0) {
                    h_low_cnt = 1;
                } else if (hsync == 0) {
                    h_low_cnt++;
                }
            }

            if (prev_vsync == 0 && vsync == 1) {
                if (vsync_locked) {
                    const uint64_t frame_clks = static_cast<uint64_t>(v_cnt) + 1ULL;
                    total_frames++;
                    total_frame_clks += frame_clks;
                    if (frame_clks != 420000ULL || v_line != 525 || v_low_cnt != 1600u ||
                        frame_bad_timing) {
                        bad_timing_frames++;
                    }
                    on_frame_complete(cyc);
                }
                vsync_locked = true;
                v_cnt = 0;
                v_low_cnt = 0;
                v_line = 0;
                frame_bad_timing = false;
                active_row = nullptr;
            } else {
                v_cnt++;
                if (prev_vsync == 1 && vsync == 0) {
                    v_low_cnt = 1;
                } else if (vsync == 0) {
                    v_low_cnt++;
                }
            }
        }

        if (active_row != nullptr) {
            const uint32_t x = h_cnt - 48u;
            if (x < static_cast<uint32_t>(WIDTH)) {
                active_row[x] = uo;
            }
        }

        const uint8_t aud_bit = ((uio_out & uio_oe) >> 7) & 1u;
        if (__builtin_expect(
                ((uio_oe & 0xC0u) != 0xC0u) || (((uio_out ^ (uio_out << 1)) & 0x80u) == 0u), 0)) {
            diff_audio_errors++;
        }

        if constexpr (PauseMode) {
            if (have_prev_aud && aud_bit != prev_aud_bit) {
                if (cyc < pause_start_cyc) {
                    aud_toggles_before++;
                } else if (cyc >= pause_start_cyc + 2ULL && cyc < pause_end_cyc) {
                    aud_toggles_during++;
                } else if (cyc >= pause_end_cyc) {
                    aud_toggles_after++;
                }
            }
            prev_aud_bit = aud_bit;
            have_prev_aud = true;
        }

        aud_sum += aud_bit;
        aud_cnt++;
        aud_phase += F_AUD;
        if (__builtin_expect(aud_phase >= F_CLK, 0)) {
            aud_phase -= F_CLK;
            const int32_t pcm =
                static_cast<int32_t>((static_cast<int64_t>(aud_sum) * 32000LL) / aud_cnt) - 16000;
            const int16_t s16 = static_cast<int16_t>(pcm);
            if (write_wav) {
                wav.push(s16);
            }
            if constexpr (PauseMode) {
                if (cyc >= pause_start_cyc + 2000ULL && cyc < pause_end_cyc) {
                    if (s16 < pause_pcm_min) pause_pcm_min = s16;
                    if (s16 > pause_pcm_max) pause_pcm_max = s16;
                    pause_pcm_samples++;
                }
            }
            aud_sum = 0;
            aud_cnt = 0;
            aud_samples_total++;
        }
    }

    const auto t1 = std::chrono::steady_clock::now();
    const double wall_s = std::chrono::duration<double>(t1 - t0).count();

    if (write_wav) {
        wav.close();
    }
    if (video_pipe) {
        int rc = pclose(video_pipe);
        if (rc != 0) {
            std::fprintf(stderr, "video pipe exited with code %d\n", rc);
            return 1;
        }
    }

    const double cyc_per_s = static_cast<double>(total_cycles) / wall_s;
    const double line_hz =
        total_line_clks ? (static_cast<double>(F_CLK) * total_lines / total_line_clks) : 0.0;
    const double frame_hz =
        total_frame_clks ? (static_cast<double>(F_CLK) * total_frames / total_frame_clks) : 0.0;
    const double aud_sec = static_cast<double>(aud_samples_total) / static_cast<double>(F_AUD);
    const double vid_sec =
        frame_hz > 0.0 ? (static_cast<double>(total_frames) / frame_hz) : 0.0;

    std::printf("SIM_CYCLES: %llu\n", static_cast<unsigned long long>(total_cycles));
    std::printf("WALL_SECONDS: %.3f\n", wall_s);
    std::printf("SIM_SPEED_CPS: %.0f (%.2f Mcycles/s)\n", cyc_per_s, cyc_per_s / 1e6);
    std::printf("VGA_FRAMES: %llu (emitted=%llu, stride=%d)\n",
                static_cast<unsigned long long>(total_frames),
                static_cast<unsigned long long>(emitted_frames), cfg.frame_stride);
    std::printf("VGA_LINES: %llu\n", static_cast<unsigned long long>(total_lines));
    std::printf("MEASURED_LINE_HZ: %.2f (%.2f kHz)\n", line_hz, line_hz / 1000.0);
    std::printf("MEASURED_FRAME_HZ: %.4f\n", frame_hz);
    std::printf("BAD_TIMING_FRAMES: %llu (bad_h_lines=%llu)\n",
                static_cast<unsigned long long>(bad_timing_frames),
                static_cast<unsigned long long>(bad_h_lines));
    std::printf("AUDIO_SAMPLES: %llu (%.3f s)\n",
                static_cast<unsigned long long>(aud_samples_total), aud_sec);
    std::printf("VIDEO_DURATION_S: %.3f\n", vid_sec);
    std::printf("DIFF_AUDIO_ERRORS: %llu\n", static_cast<unsigned long long>(diff_audio_errors));

    for (const auto& dt : cfg.dumps) {
        std::printf("DUMP_FRAME: target=%.3fs actual=%.3fs frame=%llu dumped=%d path=%s\n",
                    dt.target_sec, static_cast<double>(dt.actual_cyc) / static_cast<double>(F_CLK),
                    static_cast<unsigned long long>(dt.frame_idx), dt.dumped ? 1 : 0,
                    dt.path.c_str());
    }

    if constexpr (PauseMode) {
        const bool pass = (bad_timing_frames == 0) && pause_ref_valid &&
                          (pause_frames_checked >= 100) && (pause_pixel_diffs == 0) &&
                          resume_frame_changed && (aud_toggles_before > 100) &&
                          (aud_toggles_during == 0) && (aud_toggles_after > 100) &&
                          (pause_pcm_samples > 90000) && (pause_pcm_min == pause_pcm_max);
        std::printf("PAUSE_TEST_AUDIO: toggles_before=%llu toggles_during=%llu toggles_after=%llu "
                    "pcm_samples=%llu pcm_min=%d pcm_max=%d\n",
                    static_cast<unsigned long long>(aud_toggles_before),
                    static_cast<unsigned long long>(aud_toggles_during),
                    static_cast<unsigned long long>(aud_toggles_after),
                    static_cast<unsigned long long>(pause_pcm_samples), pause_pcm_min,
                    pause_pcm_max);
        std::printf("PAUSE_TEST_VIDEO: frozen_frames_checked=%llu frozen_pixel_diffs=%llu "
                    "resume_changed=%d resume_diffs=%llu\n",
                    static_cast<unsigned long long>(pause_frames_checked),
                    static_cast<unsigned long long>(pause_pixel_diffs),
                    resume_frame_changed ? 1 : 0,
                    static_cast<unsigned long long>(resume_pixel_diffs));
        std::printf("PAUSE_TEST: %s\n", pass ? "PASS" : "FAIL");
        if (!pass) return 1;
    }

    return (bad_timing_frames == 0 && diff_audio_errors == 0) ? 0 : 1;
}

}  // namespace

int main(int argc, char** argv) {
    SimConfig cfg;

    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--seconds" && i + 1 < argc) {
            cfg.sim_seconds = std::stod(argv[++i]);
        } else if (a == "--video-cmd" && i + 1 < argc) {
            cfg.video_cmd = argv[++i];
        } else if (a == "--wav" && i + 1 < argc) {
            cfg.wav_path = argv[++i];
        } else if (a == "--frame-stride" && i + 1 < argc) {
            cfg.frame_stride = std::stoi(argv[++i]);
            if (cfg.frame_stride < 1) cfg.frame_stride = 1;
        } else if (a == "--dump-frame" && i + 1 < argc) {
            DumpTarget dt;
            if (!parse_dump_arg(argv[++i], dt)) {
                std::fprintf(stderr, "invalid --dump-frame argument\n");
                return 2;
            }
            cfg.dumps.push_back(dt);
        } else if (a == "--pause-test" && i + 3 < argc) {
            cfg.pause_test = true;
            cfg.pause_start_s = std::stod(argv[++i]);
            cfg.pause_dur_s = std::stod(argv[++i]);
            cfg.pause_resume_s = std::stod(argv[++i]);
            cfg.sim_seconds = cfg.pause_start_s + cfg.pause_dur_s + cfg.pause_resume_s;
        } else if (a == "--ui-in" && i + 1 < argc) {
            cfg.ui_in = static_cast<uint8_t>(std::stoi(argv[++i], nullptr, 0));
        } else if (a == "--quiet") {
            cfg.quiet = true;
        } else {
            std::fprintf(stderr, "unknown option: %s\n", a.c_str());
            return 2;
        }
    }

    if (cfg.pause_test) {
        return run_simulation<true>(cfg);
    }
    return run_simulation<false>(cfg);
}
