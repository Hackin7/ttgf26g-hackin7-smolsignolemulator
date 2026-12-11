/*
 * Copyright (c) 2026 Hackin7
 * SPDX-License-Identifier: Apache-2.0
 *
 * Standard 640x480 @ 60 Hz (25.175 MHz) VGA timing generator
 * compatible with TinyVGA PMOD and vga-playground.com.
 */

`default_nettype none

module hvsync_generator (
    input  wire       clk,
    input  wire       reset,
    output reg        hsync,
    output reg        vsync,
    output wire       display_on,
    output reg  [9:0] hpos,
    output reg  [9:0] vpos
);

  // Horizontal timing (pixels)
  localparam [9:0] H_DISPLAY    = 10'd640;
  localparam [9:0] H_FRONT      = 10'd16;
  localparam [9:0] H_SYNC       = 10'd96;
  localparam [9:0] H_BACK       = 10'd48;
  localparam [9:0] H_SYNC_START = H_DISPLAY + H_FRONT;              // 656
  localparam [9:0] H_SYNC_END   = H_DISPLAY + H_FRONT + H_SYNC - 1; // 751
  localparam [9:0] H_MAX        = H_DISPLAY + H_FRONT + H_SYNC + H_BACK - 1; // 799

  // Vertical timing (lines)
  localparam [9:0] V_DISPLAY    = 10'd480;
  localparam [9:0] V_BOTTOM     = 10'd10;
  localparam [9:0] V_SYNC       = 10'd2;
  localparam [9:0] V_TOP        = 10'd33;
  localparam [9:0] V_SYNC_START = V_DISPLAY + V_BOTTOM;             // 490
  localparam [9:0] V_SYNC_END   = V_DISPLAY + V_BOTTOM + V_SYNC - 1; // 491
  localparam [9:0] V_MAX        = V_DISPLAY + V_BOTTOM + V_SYNC + V_TOP - 1; // 524

  wire hmaxxed = (hpos == H_MAX);
  wire vmaxxed = (vpos == V_MAX);

  always @(posedge clk) begin
    if (reset) begin
      hpos  <= 10'd0;
      vpos  <= 10'd0;
      hsync <= 1'b1;
      vsync <= 1'b1;
    end else begin
      hsync <= ~((hpos >= H_SYNC_START) && (hpos <= H_SYNC_END));
      vsync <= ~((vpos >= V_SYNC_START) && (vpos <= V_SYNC_END));

      if (hmaxxed) begin
        hpos <= 10'd0;
        if (vmaxxed) begin
          vpos <= 10'd0;
        end else begin
          vpos <= vpos + 10'd1;
        end
      end else begin
        hpos <= hpos + 10'd1;
      end
    end
  end

  assign display_on = (hpos < H_DISPLAY) && (vpos < V_DISPLAY);

endmodule
