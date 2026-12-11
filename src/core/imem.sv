/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * Tiny DFF-based program memory for GF180 1x2 utilization prototype.
 * Single shared port: host read/write has priority over core fetch.
 * 1-cycle synchronous read output shared between fetch and host SPI read.
 */

`default_nettype none

`include "common/defs.svh"

module imem #(
    parameter int IMEM_ADDR_W = 4
) (
    input  logic                   clk,

    // Core fetch
    input  logic                   fetch_en,
    input  addr_t                  fetch_addr,
    output word_t                  fetch_rdata,

    // Host SPI read/write
    input  logic                   host_re,
    input  logic                   host_we,
    input  logic [IMEM_ADDR_W-1:0] host_addr,
    input  word_t                  host_wdata,
    output word_t                  host_rdata
);

localparam int DEPTH = 1 << IMEM_ADDR_W;

word_t                  mem_r [0:DEPTH-1];
word_t                  rdata_r;
logic                   en;
logic [IMEM_ADDR_W-1:0] addr;
logic                   _unused;

assign en          = host_we | host_re | fetch_en;
assign addr        = (host_we | host_re) ? host_addr : fetch_addr[IMEM_ADDR_W-1:0];
assign fetch_rdata = rdata_r;
assign host_rdata  = rdata_r;
assign _unused     = &{1'b0, fetch_addr[ADDR_W-1:IMEM_ADDR_W]};

always_ff @(posedge clk) begin
  if (en) begin
    if (host_we) begin
      mem_r[addr] <= host_wdata;
    end else begin
      rdata_r <= mem_r[addr];
    end
  end
end

endmodule
