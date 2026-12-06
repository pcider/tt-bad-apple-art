/*
 * Copyright (c) 2023 shadow1229, 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Bad Apple!! song player adapted from shadow1229/tt03-bad-apple with a
 * single-clock enable input (ce) and song-wrap pulse so it runs on a
 * 25.175 MHz system clock at its original 12 kHz time base.
 * note_start, env_tick, tone_count and tone_period expose the note timing
 * and the tone divider to audio_synth.v (no new state).
 */

`default_nettype none

module shadow1229_player (
    input  wire [7:0] io_in,
    input  wire       ce,
    output wire [7:0] io_out,
    output wire       song_wrap,
    output wire       note_start,
    output wire       env_tick,
    output wire [7:0] tone_count,
    output wire [7:0] tone_period
);

  wire clk   = io_in[0];
  wire reset = io_in[1];

  wire [4:0]  phrase_id_wire;
  wire [31:0] phrase_wire;
  wire [31:0] phrase_wire_2;
  wire [7:0]  freq_wire;
  wire [7:0]  freq_wire_2;
  wire [7:0]  length_wire;
  wire [7:0]  length_wire_2;
  wire [2:0]  n_wire;
  wire [2:0]  n_wire_2;

  reg        length_note;
  reg [7:0]  length_entry;
  reg [2:0]  n_note;
  reg [7:0]  phrase_address;
  reg [4:0]  phrase_id_total;
  reg [3:0]  phrase_id;
  reg        phrase_type;
  reg [31:0] phrase;
  reg [3:0]  freq_address;
  reg [7:0]  freq;
  reg        speaker;
  reg        is_highkey;
  reg [1:0]  counter_cycle;
  reg [2:0]  counter_note;
  reg [11:0] ticks;
  reg [7:0]  counter;

  localparam [7:0] HIGHKEY_COUNT = 8'd129;
  localparam [7:0] MAX_COUNT     = 8'd255;

  assign io_out[0]   = speaker;
  assign io_out[1]   = ~speaker;
  assign io_out[7:2] = 6'b0;

  assign song_wrap = ce && (counter_cycle == 2'd0) && (n_note == 3'd0) &&
                     (ticks == 12'd0) && (phrase_address == MAX_COUNT);

  // Next note loaded on this tick; envelope tick every 128 * 4 song ticks
  assign note_start  = ce && (counter_cycle == 2'd3) && (ticks == 12'd0);
  assign env_tick    = ce && (counter_cycle == 2'd3) && (ticks[6:0] == 7'd0);
  assign tone_count  = counter;
  assign tone_period = freq;

  wire [2:0] prev_note_idx = counter_note - 3'd1;

  always @(posedge clk) begin
    if (reset) begin
      phrase_address  <= 8'd0;
      phrase_id_total <= 5'd0;
      phrase_id       <= 4'd0;
      phrase_type     <= 1'b0;
      phrase          <= 32'd0;
      freq_address    <= 4'd0;
      freq            <= 8'd0;
      speaker         <= 1'b0;
      is_highkey      <= 1'b0;
      counter_cycle   <= 2'd0;
      counter_note    <= 3'd0;
      ticks           <= 12'd0;
      counter         <= 8'd0;
      length_entry    <= 8'd0;
      length_note     <= 1'b0;
      n_note          <= 3'd0;
    end else if (ce) begin
      counter_cycle <= counter_cycle + 2'd1;
      case (counter_cycle)
        2'd1: begin
          if (phrase_address < HIGHKEY_COUNT) begin
            is_highkey <= 1'b0;
          end else begin
            is_highkey <= 1'b1;
          end
          phrase_id_total <= phrase_id_wire[4:0];
          phrase_id       <= phrase_id_wire[3:0];
          phrase_type     <= phrase_id_wire[4];
        end

        2'd2: begin
          if (ticks == 12'd0) begin
            if (n_note == 3'd0) begin
              counter_note <= 3'b111;
              if (phrase_type == 1'b0) begin
                phrase       <= phrase_wire[31:0];
                freq_address <= phrase_wire[31:28];
                length_entry <= length_wire[7:0];
                length_note  <= length_wire[7];
                n_note       <= n_wire;
              end else begin
                phrase       <= phrase_wire_2[31:0];
                freq_address <= phrase_wire_2[31:28];
                length_entry <= length_wire_2[7:0];
                length_note  <= length_wire_2[7];
                n_note       <= n_wire_2;
              end
            end else begin
              counter_note <= prev_note_idx;
              n_note       <= n_note - 3'd1;
              freq_address <= phrase[{prev_note_idx, 2'b00} +: 4];
              length_note  <= length_entry[prev_note_idx];
            end
          end
        end

        2'd3: begin
          if (ticks == 12'd0) begin
            if (phrase_type == 1'b0) begin
              counter <= freq_wire;
              freq    <= freq_wire;
              if (length_note == 1'b0) begin
                ticks <= 12'd652;
              end else begin
                ticks <= 12'd1304;
              end
            end else begin
              counter <= freq_wire_2;
              freq    <= freq_wire_2;
              if (phrase_id_total == 5'b10111) begin
                ticks <= 12'd435;
              end else begin
                if (length_note == 1'b0) begin
                  ticks <= 12'd326;
                end else begin
                  ticks <= 12'd652;
                end
              end
            end
          end else begin
            ticks <= ticks - 12'd1;
          end
        end

        default: begin
          if (n_note == 3'd0) begin
            if (ticks == 12'd0) begin
              if (phrase_address < MAX_COUNT) begin
                phrase_address <= phrase_address + 8'd1;
              end else begin
                phrase_address <= 8'd0;
              end
            end
          end
        end
      endcase

      if (ticks == 12'd0) begin
        speaker <= 1'b0;
      end else begin
        if (counter > 8'd0) begin
          counter <= counter - 8'd1;
          speaker <= (counter >= {1'b0, freq[7:1]});
        end else begin
          counter <= freq;
          speaker <= 1'b0;
        end
      end
    end
  end

  phrase_id_db phrase_id_db_i (
      .address (phrase_address),
      .db_entry(phrase_id_wire)
  );
  phrase_db phrase_db_i (
      .address     (phrase_id),
      .db_entry    (phrase_wire),
      .length_entry(length_wire),
      .n_note      (n_wire)
  );
  phrase_db_2 phrase_db_2_i (
      .address     (phrase_id),
      .db_entry    (phrase_wire_2),
      .length_entry(length_wire_2),
      .n_note      (n_wire_2)
  );
  freq_db freq_db_i (
      .address   (freq_address),
      .is_highkey(is_highkey),
      .db_entry  (freq_wire)
  );
  freq_db_2 freq_db_2_i (
      .address (freq_address),
      .db_entry(freq_wire_2)
  );

  wire _unused = &{io_in[7:2], 1'b0};

endmodule

`default_nettype wire
