/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * SPI mode 0 slave, 16-bit words, MSB first, oversampled in the clk domain.
 * Uses a single shared 16-bit full-duplex shift register for 1x2 GF180 area.
 * Preserves the exact 2-word reply latency of the original SPI protocol.
 */
`default_nettype none

module spi_slave (
    input  logic        clk,
    input  logic        rst_n,

    input  logic        sclk,
    input  logic        cs_n,       // active low
    input  logic        mosi,
    output logic        miso,

    // rx single-word buffer read side (clk domain)
    output logic [15:0] rx_data,
    output logic        rx_empty,
    input  logic        rx_ren,

    // tx single-word buffer write side (clk domain)
    input  logic [15:0] tx_data,
    input  logic        tx_wen,
    output logic        tx_full,
    input  logic        tx_rst_n    // active low flush when cs_n is high
);

// Input synchronizers
logic [2:0]  sclk_s_r;
logic [1:0]  cs_s_r;
logic [1:0]  mosi_s_r;

// Shared full-duplex SPI shifter state
logic [3:0]  bit_cnt_r;
logic [15:0] sh_r;
logic        miso_r;
logic [1:0]  wcnt_r;
logic        tx_ready_r;

// 1-word RX and TX holding buffers
logic [15:0] rx_buf_r;
logic        rx_valid_r;
logic [15:0] tx_buf_r;
logic        tx_valid_r;

logic        sclk_rise;
logic        sclk_fall;
logic        cs_active;
logic        mosi_sync;
logic        word_end;
logic        tx_slot;
logic        tx_pop;

assign sclk_rise = sclk_s_r[1] & ~sclk_s_r[2];
assign sclk_fall = ~sclk_s_r[1] & sclk_s_r[2];
assign cs_active = ~cs_s_r[1];
assign mosi_sync = mosi_s_r[1];

assign word_end  = (bit_cnt_r == 4'd15);
assign tx_slot   = |wcnt_r;
assign tx_pop    = cs_active & sclk_fall & (bit_cnt_r == 4'd0) & tx_ready_r;

assign miso      = miso_r;
assign rx_data   = rx_buf_r;
assign rx_empty  = ~rx_valid_r;
assign tx_full   = tx_valid_r;

always_ff @(posedge clk or negedge rst_n) begin
  if (~rst_n) begin
    sclk_s_r   <= 3'b000;
    cs_s_r     <= 2'b11;
    mosi_s_r   <= 2'b00;
    bit_cnt_r  <= 4'd0;
    sh_r       <= 16'd0;
    miso_r     <= 1'b0;
    wcnt_r     <= 2'd0;
    tx_ready_r <= 1'b0;
    rx_buf_r   <= 16'd0;
    rx_valid_r <= 1'b0;
    tx_buf_r   <= 16'd0;
    tx_valid_r <= 1'b0;
  end else begin
    sclk_s_r <= {sclk_s_r[1:0], sclk};
    cs_s_r   <= {cs_s_r[0], cs_n};
    mosi_s_r <= {mosi_s_r[0], mosi};

    // RX buffer drain
    if (rx_ren) begin
      rx_valid_r <= 1'b0;
    end

    // TX buffer flush / push / pop
    if (~tx_rst_n) begin
      tx_valid_r <= 1'b0;
    end else begin
      if (tx_pop) begin
        tx_valid_r <= 1'b0;
      end
      if (tx_wen & (~tx_valid_r | tx_pop)) begin
        tx_buf_r   <= tx_data;
        tx_valid_r <= 1'b1;
      end
    end

    if (~cs_active) begin
      bit_cnt_r  <= 4'd0;
      sh_r       <= 16'd0;
      miso_r     <= 1'b0;
      wcnt_r     <= 2'd0;
      tx_ready_r <= 1'b0;
    end else begin
      if (sclk_rise) begin
        bit_cnt_r <= bit_cnt_r + 4'd1;
        sh_r      <= {sh_r[14:0], mosi_sync};
        if (word_end) begin
          if (~rx_valid_r | rx_ren) begin
            rx_buf_r   <= {sh_r[14:0], mosi_sync};
            rx_valid_r <= 1'b1;
          end
          if (wcnt_r != 2'd3) begin
            wcnt_r <= wcnt_r + 2'd1;
          end
          tx_ready_r <= tx_slot & tx_valid_r;
        end
      end else if (sclk_fall) begin
        if (bit_cnt_r == 4'd0) begin
          sh_r       <= tx_ready_r ? tx_buf_r : 16'h0000;
          miso_r     <= tx_ready_r ? tx_buf_r[15] : 1'b0;
          tx_ready_r <= 1'b0;
        end else begin
          miso_r <= sh_r[15];
        end
      end
    end
  end
end

endmodule
