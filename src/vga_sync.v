/*
 * Copyright (c) 2026 cider
 * SPDX-License-Identifier: Apache-2.0
 *
 * Standard 640x480 @ 60 Hz VGA timing generator (25.175 MHz pixel clock).
 * Horizontal: 640 active, 16 front porch, 96 sync (low), 48 back porch (800 total).
 * Vertical:   480 active, 10 front porch,  2 sync (low), 33 back porch (525 total).
 */

`default_nettype none

module vga_sync (
    input  wire       clk,
    input  wire       rst_n,
    output reg  [9:0] hx,
    output reg  [9:0] vy,
    output wire       hsync,
    output wire       vsync,
    output wire       active
);

  localparam [9:0] H_ACTIVE = 10'd640;
  localparam [9:0] H_SYNC_S = 10'd656;
  localparam [9:0] H_SYNC_E = 10'd752;
  localparam [9:0] H_TOTAL  = 10'd800;

  localparam [9:0] V_ACTIVE = 10'd480;
  localparam [9:0] V_SYNC_S = 10'd490;
  localparam [9:0] V_SYNC_E = 10'd492;
  localparam [9:0] V_TOTAL  = 10'd525;

  assign hsync  = ~((hx >= H_SYNC_S) && (hx < H_SYNC_E));
  assign vsync  = ~((vy >= V_SYNC_S) && (vy < V_SYNC_E));
  assign active = (hx < H_ACTIVE) && (vy < V_ACTIVE);

  always @(posedge clk) begin
    if (!rst_n) begin
      hx <= 10'd0;
      vy <= 10'd0;
    end else begin
      if (hx == (H_TOTAL - 10'd1)) begin
        hx <= 10'd0;
        if (vy == (V_TOTAL - 10'd1)) begin
          vy <= 10'd0;
        end else begin
          vy <= vy + 10'd1;
        end
      end else begin
        hx <= hx + 10'd1;
      end
    end
  end

endmodule

`default_nettype wire
