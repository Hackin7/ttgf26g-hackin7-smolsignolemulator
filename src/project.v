/*
 * Copyright (c) 2026 Hackin7
 * SPDX-License-Identifier: Apache-2.0
 *
 * Tiny Tapeout VGA Playground starter project (640x480 @ 60 Hz, TinyVGA PMOD).
 */

`default_nettype none

module tt_um_hackin7_smolsignolemulator (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs (TinyVGA PMOD)
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered
    input  wire       clk,      // 25.175 MHz pixel clock
    input  wire       rst_n     // active-low reset
);

  // VGA signals
  wire       hsync;
  wire       vsync;
  wire       video_active;
  wire [9:0] pix_x;
  wire [9:0] pix_y;
  reg  [1:0] R;
  reg  [1:0] G;
  reg  [1:0] B;

  // TinyVGA PMOD pinout: {hsync, B0, G0, R0, vsync, B1, G1, R1}
  assign uo_out  = {hsync, B[0], G[0], R[0], vsync, B[1], G[1], R[1]};
  assign uio_out = 8'b0;
  assign uio_oe  = 8'b0;

  hvsync_generator u_hvsync (
      .clk       (clk),
      .reset     (~rst_n),
      .hsync     (hsync),
      .vsync     (vsync),
      .display_on(video_active),
      .hpos      (pix_x),
      .vpos      (pix_y)
  );

  // Frame counter incremented once per frame on falling edge of vsync
  reg [9:0] frame_cnt;
  reg       vsync_d;
  wire      frame_tick = vsync_d & ~vsync;

  always @(posedge clk) begin
    if (!rst_n) begin
      frame_cnt <= 10'd0;
      vsync_d   <= 1'b1;
    end else begin
      vsync_d <= vsync;
      if (frame_tick && !ui_in[2]) begin
        frame_cnt <= frame_cnt + 10'd1;
      end
    end
  end

  // Animated coordinates
  wire [9:0] mov_x = pix_x + frame_cnt;
  wire [9:0] mov_y = pix_y + frame_cnt;

  // Suppress unused signals
  wire _unused_ok = &{ena, ui_in[7:3], uio_in, mov_x, mov_y, pix_x, pix_y, frame_cnt, 1'b0};

  // Selectable demo patterns (ui_in[1:0])
  always @(*) begin
    if (!video_active) begin
      R = 2'b00;
      G = 2'b00;
      B = 2'b00;
    end else begin
      case (ui_in[1:0])
        // Mode 0: Animated XOR interference pattern
        2'b00: begin
          R = mov_x[6:5] ^ mov_y[6:5];
          G = mov_x[7:6] ^ mov_y[5:4];
          B = pix_x[8:7] ^ frame_cnt[5:4];
        end
        // Mode 1: Scrolling color bars
        2'b01: begin
          R = mov_x[8:7];
          G = mov_x[7:6];
          B = mov_x[6:5];
        end
        // Mode 2: Moving checkerboard / grid
        2'b10: begin
          R = {2{mov_x[5] ^ mov_y[5]}};
          G = {2{mov_x[6] ^ mov_y[6]}};
          B = {2{!(mov_x[5] ^ mov_y[5])}};
        end
        // Mode 3: 64-color RGB palette test
        default: begin
          R = pix_x[8:7];
          G = pix_y[7:6];
          B = pix_x[6:5];
        end
      endcase
    end
  end

endmodule
