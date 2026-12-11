/*
 * Copyright (c) 2026 Hackin7 / nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * GF180 1x2 utilization prototype: host SPI + single shrunk mini-core + 1 lane.
 */

`default_nettype none

// cs_n is both async reset and synchronised input, by design
/* verilator lint_off SYNCASYNCNET */
module tt_um_hackin7_smolsignolemulator (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

  localparam CDC_ADDR_W       = 1;  // 2 x 16-bit CDC RX/TX FIFOs
  localparam HOST_FIFO_ADDR_W = 0;  // 1 x 16-bit host<->core FIFOs
  localparam LANE_FIFO_ADDR_W = 0;  // 1 x 16-bit lane cmd/resp FIFOs (+ empty bypass)
  localparam IMEM_ADDR_W      = 3;  // 8 x 16-bit DFF IMEM
  localparam REGFILE_NUM_GP   = 4;  // 4 x 16-bit GP registers (r0-r3)
  localparam BURST_CNT_W      = 5;

  // SPI pins
  wire host_spi_sclk = ui_in[0];
  wire host_spi_cs   = ui_in[1];
  wire host_spi_mosi = ui_in[2];
  wire host_spi_miso;

  // SPI <-> CDC FIFO wires
  wire [15:0] rx_data, rx_rdat, tx_data, tx_rdat;
  wire        rx_wen, rx_ren, rx_empty, rx_full;
  wire        tx_wen, tx_ren, tx_empty, tx_full, tx_rst_n;

  // SPI interface <-> core / host FIFO wires
  wire                   imem_re, imem_we;
  wire [IMEM_ADDR_W-1:0] imem_addr;
  wire [15:0]            imem_wdata, imem_rdata;

  wire        spi_fifo_flush;
  wire [4:0]  h2c_free, c2h_free;
  wire        h2c_full, h2c_empty, h2c_push, h2c_pop;
  wire [15:0] h2c_wdata, h2c_rdata;
  wire        c2h_full, c2h_empty, c2h_push, c2h_pop;
  wire [15:0] c2h_wdata, c2h_rdata;
  wire        core_h2c_flush, core_c2h_flush;

  wire        core_run, core_start, core_stop;
  wire [8:0]  core_pc;

  // Lane 0 wires
  wire        lane_cmd_push, lane_cmd_full, lane_resp_pop, lane_resp_empty, lane_flush;
  wire        lane0_idle, lane0_err;
  wire [15:0] lane_cmd_wdata, lane_resp_rdata;
  wire [15:0] lane0_div_int;
  wire [7:0]  lane0_div_frac;
  wire [3:0]  lane0_pin_out, lane0_pin_oe;

  wire        link_tx_push, link_tx_flush, link_rx_pop, link_rx_flush;
  wire [15:0] link_tx_wdata;

  // Outputs
  assign uo_out  = {core_pc[3:0], lane0_err, lane0_idle, core_run, host_spi_miso};
  assign uio_out = {4'b0, lane0_pin_out};
  assign uio_oe  = {4'b0, lane0_pin_oe};

  spi_slave u_spi_slave (
      .sclk    (host_spi_sclk),
      .cs_n    (host_spi_cs),
      .mosi    (host_spi_mosi),
      .miso    (host_spi_miso),
      .rst_n   (rst_n),
      .rx_data (rx_data),
      .rx_wen  (rx_wen),
      .rx_full (rx_full),
      .tx_data (tx_rdat),
      .tx_ren  (tx_ren),
      .tx_empty(tx_empty)
  );

  cdc_fifo #(
      .DATA_WIDTH(16),
      .ADDR_WIDTH(CDC_ADDR_W)
  ) u_rx_fifo (
      .wclk  (host_spi_sclk),
      .wrst_n(rst_n),
      .wen   (rx_wen),
      .wdata (rx_data),
      .wfull (rx_full),
      .rclk  (clk),
      .rrst_n(rst_n),
      .ren   (rx_ren),
      .rdata (rx_rdat),
      .rempty(rx_empty)
  );

  cdc_fifo #(
      .DATA_WIDTH(16),
      .ADDR_WIDTH(CDC_ADDR_W)
  ) u_tx_fifo (
      .wclk  (clk),
      .wrst_n(tx_rst_n),
      .wen   (tx_wen),
      .wdata (tx_data),
      .wfull (tx_full),
      .rclk  (host_spi_sclk),
      .rrst_n(tx_rst_n),
      .ren   (tx_ren),
      .rdata (tx_rdat),
      .rempty(tx_empty)
  );

  spi_interface #(
      .IMEM_ADDR_W(IMEM_ADDR_W),
      .BURST_CNT_W(BURST_CNT_W)
  ) u_spi_interface (
      .clk             (clk),
      .rst_n           (rst_n),
      .cs_n            (host_spi_cs),
      .rx_data         (rx_rdat),
      .rx_empty        (rx_empty),
      .rx_ren          (rx_ren),
      .tx_data         (tx_data),
      .tx_wen          (tx_wen),
      .tx_full         (tx_full),
      .tx_rst_n        (tx_rst_n),
      .imem_re         (imem_re),
      .imem_we         (imem_we),
      .imem_addr       (imem_addr),
      .imem_wdata      (imem_wdata),
      .imem_rdata      (imem_rdata),
      .core0_fifo_flush(spi_fifo_flush),
      .core0_h2c_free  (h2c_free),
      .core0_h2c_full  (h2c_full),
      .core0_h2c_push  (h2c_push),
      .core0_h2c_wdata (h2c_wdata),
      .core0_c2h_free  (c2h_free),
      .core0_c2h_empty (c2h_empty),
      .core0_c2h_pop   (c2h_pop),
      .core0_c2h_rdata (c2h_rdata),
      .core0_run       (core_run),
      .core0_start     (core_start),
      .core0_stop      (core_stop),
      .lane0_idle      (lane0_idle),
      .lane0_div_int   (lane0_div_int),
      .lane0_div_frac  (lane0_div_frac)
  );

  sync_fifo #(
      .DATA_WIDTH(16),
      .ADDR_WIDTH(HOST_FIFO_ADDR_W)
  ) u_h2c_fifo (
      .clk  (clk),
      .rst_n(rst_n),
      .flush(spi_fifo_flush | core_h2c_flush),
      .push (h2c_push),
      .wdata(h2c_wdata),
      .full (h2c_full),
      .pop  (h2c_pop),
      .rdata(h2c_rdata),
      .empty(h2c_empty),
      .free (h2c_free)
  );

  sync_fifo #(
      .DATA_WIDTH(16),
      .ADDR_WIDTH(HOST_FIFO_ADDR_W)
  ) u_c2h_fifo (
      .clk  (clk),
      .rst_n(rst_n),
      .flush(spi_fifo_flush | core_c2h_flush),
      .push (c2h_push),
      .wdata(c2h_wdata),
      .full (c2h_full),
      .pop  (c2h_pop),
      .rdata(c2h_rdata),
      .empty(c2h_empty),
      .free (c2h_free)
  );

  lane #(
      .FIFO_ADDR_W(LANE_FIFO_ADDR_W)
  ) u_lane0 (
      .clk       (clk),
      .rst_n     (rst_n),
      .enable    (core_run),
      .flush     (lane_flush),
      .div_int   (lane0_div_int),
      .div_frac  (lane0_div_frac),
      .cmd_push  (lane_cmd_push),
      .cmd_wdata (lane_cmd_wdata),
      .cmd_full  (lane_cmd_full),
      .resp_pop  (lane_resp_pop),
      .resp_rdata(lane_resp_rdata),
      .resp_empty(lane_resp_empty),
      .idle      (lane0_idle),
      .err       (lane0_err),
      .pin_in    (uio_in[3:0]),
      .pin_out   (lane0_pin_out),
      .pin_oe    (lane0_pin_oe)
  );

  core #(
      .CORE_ID    (1'b0),
      .IMEM_ADDR_W(IMEM_ADDR_W),
      .NUM_GP     (REGFILE_NUM_GP)
  ) u_core (
      .clk            (clk),
      .rst_n          (rst_n),
      .run            (core_run),
      .start          (core_start),
      .stop           (core_stop),
      .pc             (core_pc),
      .imem_re        (imem_re),
      .imem_we        (imem_we),
      .imem_addr      (imem_addr),
      .imem_wdata     (imem_wdata),
      .imem_rdata     (imem_rdata),
      .lane_cmd_push  (lane_cmd_push),
      .lane_cmd_wdata (lane_cmd_wdata),
      .lane_cmd_full  (lane_cmd_full),
      .lane_resp_pop  (lane_resp_pop),
      .lane_resp_rdata(lane_resp_rdata),
      .lane_resp_empty(lane_resp_empty),
      .lane_idle      (lane0_idle),
      .lane_err       (lane0_err),
      .lane_flush     (lane_flush),
      .link_tx_push   (link_tx_push),
      .link_tx_wdata  (link_tx_wdata),
      .link_tx_full   (1'b0),
      .link_tx_flush  (link_tx_flush),
      .link_rx_pop    (link_rx_pop),
      .link_rx_rdata  (16'h0000),
      .link_rx_empty  (1'b1),
      .link_rx_flush  (link_rx_flush),
      .host_tx_push   (c2h_push),
      .host_tx_wdata  (c2h_wdata),
      .host_tx_full   (c2h_full),
      .host_tx_flush  (core_c2h_flush),
      .host_rx_pop    (h2c_pop),
      .host_rx_rdata  (h2c_rdata),
      .host_rx_empty  (h2c_empty),
      .host_rx_flush  (core_h2c_flush)
  );

  // List all unused inputs/outputs to prevent warnings
  wire _unused = &{
      ena, ui_in[7:3], uio_in[7:4],
      core_pc[8:4],
      link_tx_push, link_tx_wdata, link_tx_flush,
      link_rx_pop, link_rx_flush,
      1'b0
  };

endmodule
