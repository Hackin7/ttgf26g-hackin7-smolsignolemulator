/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * Tiny DFF-based program memory for GF180 1x2 utilization prototype.
 * Combinational single-mux read (core fetch when running, host SPI when stopped).
 */

`default_nettype none

`include "common/defs.svh"

module imem #(
    parameter int IMEM_ADDR_W = 4,
    parameter int IMEM_DEPTH  = 13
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

word_t                  mem_r [0:IMEM_DEPTH-1];
logic [IMEM_ADDR_W-1:0] raddr;
word_t                  rdata;
logic                   _unused;

assign raddr       = fetch_en ? fetch_addr[IMEM_ADDR_W-1:0] : host_addr;
assign rdata       = (int'(raddr) < IMEM_DEPTH) ? mem_r[raddr] : 16'h0000;
assign fetch_rdata = rdata;
assign host_rdata  = rdata;
assign _unused     = &{1'b0, host_re, fetch_addr[ADDR_W-1:IMEM_ADDR_W]};

always_ff @(posedge clk) begin
  if (host_we && (int'(host_addr) < IMEM_DEPTH)) begin
    mem_r[host_addr] <= host_wdata;
  end
end

endmodule
