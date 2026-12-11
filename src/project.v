/*
 * Copyright (c) 2026 Hackin7 / nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * GF180 1x2 utilization prototype:
 *   Oversampled clk-domain SPI + single mini-core (16x16 DFF IMEM, 4x16 regfile)
 *   + single timed 4-pin Lane 0 (depth-1 cmd/resp FIFOs, 12-bit divider).
 */

`default_nettype none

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

  // Config 6b sizing for GF180 1x2 (16x16 latch-based IMEM + 3 GP + Metal4 GDS art):
  // - clk-domain spi_slave (shared 16-bit shift reg, no CDC FIFOs)
  // - 16x16 latch-based IMEM (IMEM_ADDR_W = 4, gf180mcu_fd_sc_mcu7t5v0__latq_1)
  // - 3x16 regfile (NUM_GP = 3: r0..r2), 4-bit core PC
  // - 1x16 host FIFOs (HOST_FIFO_ADDR_W = 0)
  // - 1x16 lane cmd FIFO + 1x4 lane resp FIFO (LANE_FIFO_ADDR_W = 0) + 8-bit divider
  localparam IMEM_ADDR_W      = 4;
  localparam IMEM_DEPTH       = 16;
  localparam NUM_GP           = 3;
  localparam HOST_FIFO_ADDR_W = 0;
  localparam LANE_FIFO_ADDR_W = 0;
  localparam DIV_W            = 8;

  // SPI pins
  wire host_spi_sclk = ui_in[0];
  wire host_spi_cs_n = ui_in[1];
  wire host_spi_mosi = ui_in[2];
  wire host_spi_miso;

  // SPI <-> spi_interface single-word buffers (clk domain)
  wire [15:0] spi_rx_data, spi_tx_data;
  wire        spi_rx_empty, spi_rx_ren;
  wire        spi_tx_wen, spi_tx_full, spi_tx_rst_n;

  // IMEM interface
  wire                   imem_re, imem_we;
  wire [IMEM_ADDR_W-1:0] imem_addr;
  wire [15:0]            imem_wdata, imem_rdata;

  // Core 0 control
  wire       core_run, core_start, core_stop;
  wire [8:0] core_pc;

  // Core 0 host FIFOs
  wire        core_fifo_flush;
  wire [4:0]  h2c_free, c2h_free;
  wire        h2c_full, h2c_empty, h2c_push, h2c_pop, h2c_flush;
  wire        c2h_full, c2h_empty, c2h_push, c2h_pop, c2h_flush;
  wire [15:0] h2c_wdata, h2c_rdata, c2h_wdata, c2h_rdata;

  // Lane 0 interface
  wire             lane_cmd_push, lane_cmd_full, lane_resp_pop, lane_resp_empty, lane_flush;
  wire             lane0_idle, lane0_err;
  wire [15:0]      lane_cmd_wdata, lane_resp_rdata;
  wire [DIV_W-1:0] lane0_div_int;
  wire [3:0]       lane0_pin_out, lane0_pin_oe;

  // Unused link outputs
  wire        link_tx_push, link_tx_flush, link_rx_pop, link_rx_flush;
  wire [15:0] link_tx_wdata;

  spi_slave u_spi_slave (
      .clk     (clk),
      .rst_n   (rst_n),
      .sclk    (host_spi_sclk),
      .cs_n    (host_spi_cs_n),
      .mosi    (host_spi_mosi),
      .miso    (host_spi_miso),
      .rx_data (spi_rx_data),
      .rx_empty(spi_rx_empty),
      .rx_ren  (spi_rx_ren),
      .tx_data (spi_tx_data),
      .tx_wen  (spi_tx_wen),
      .tx_full (spi_tx_full),
      .tx_rst_n(spi_tx_rst_n)
  );

  spi_interface #(
      .IMEM_ADDR_W(IMEM_ADDR_W),
      .BURST_CNT_W(5),
      .DIV_W      (DIV_W)
  ) u_spi_if (
      .clk             (clk),
      .rst_n           (rst_n),
      .cs_n            (host_spi_cs_n),
      .rx_data         (spi_rx_data),
      .rx_empty        (spi_rx_empty),
      .rx_ren          (spi_rx_ren),
      .tx_data         (spi_tx_data),
      .tx_wen          (spi_tx_wen),
      .tx_full         (spi_tx_full),
      .tx_rst_n        (spi_tx_rst_n),
      .imem_re         (imem_re),
      .imem_we         (imem_we),
      .imem_addr       (imem_addr),
      .imem_wdata      (imem_wdata),
      .imem_rdata      (imem_rdata),
      .core0_fifo_flush(core_fifo_flush),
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
      .lane0_div_int   (lane0_div_int)
  );

  sync_fifo #(
      .DATA_WIDTH(16),
      .ADDR_WIDTH(HOST_FIFO_ADDR_W)
  ) u_h2c_fifo (
      .clk  (clk),
      .rst_n(rst_n),
      .flush(core_fifo_flush | h2c_flush),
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
      .flush(core_fifo_flush | c2h_flush),
      .push (c2h_push),
      .wdata(c2h_wdata),
      .full (c2h_full),
      .pop  (c2h_pop),
      .rdata(c2h_rdata),
      .empty(c2h_empty),
      .free (c2h_free)
  );

  lane #(
      .FIFO_ADDR_W(LANE_FIFO_ADDR_W),
      .DIV_W      (DIV_W)
  ) u_lane0 (
      .clk       (clk),
      .rst_n     (rst_n),
      .enable    (core_run),
      .flush     (lane_flush),
      .div_int   (lane0_div_int),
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
      .CORE_ID    (0),
      .IMEM_ADDR_W(IMEM_ADDR_W),
      .IMEM_DEPTH (IMEM_DEPTH),
      .NUM_GP     (NUM_GP)
  ) u_core0 (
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
      .host_tx_flush  (c2h_flush),
      .host_rx_pop    (h2c_pop),
      .host_rx_rdata  (h2c_rdata),
      .host_rx_empty  (h2c_empty),
      .host_rx_flush  (h2c_flush)
  );

  // Outputs: MISO on uo_out[0], core_run/lane status/PC on uo_out[7:1]
  // Lane 0 4-pin bidirectional I/O on uio[3:0]
  assign uo_out  = {core_pc[3:0], lane0_err, lane0_idle, core_run, host_spi_miso};
  assign uio_out = {4'b0, lane0_pin_out};
  assign uio_oe  = {4'b0, lane0_pin_oe};

  (* keep *)
  gds_art u_gds_art ();

  wire _unused = &{ena, ui_in[7:3], uio_in[7:4], core_pc[8:4],
                   link_tx_push, link_tx_wdata, link_tx_flush,
                   link_rx_pop, link_rx_flush, 1'b0};

endmodule
