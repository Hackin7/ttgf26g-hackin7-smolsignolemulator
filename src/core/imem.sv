/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * Latch-based program memory for GF180 1x2 (24x16 = 384 latches).
 * Write address/data are registered on posedge clk (only updated on host_we),
 * and latches open during clk==0 while we_r is high for glitch-free writes
 * with huge hold margin (waddr_r/wdata_r remain static when latch closes).
 */

`default_nettype none

`include "common/defs.svh"

module imem #(
    parameter int IMEM_ADDR_W = 5,
    parameter int IMEM_DEPTH  = 20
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

logic                   we_r;
logic [IMEM_ADDR_W-1:0] waddr_r;
word_t                  wdata_r;

word_t                  mem_l [0:IMEM_DEPTH-1];
logic [IMEM_DEPTH-1:0]  word_en;

logic [IMEM_ADDR_W-1:0] raddr;
word_t                  rdata;
logic                   _unused;

// Stage write controls on posedge clk; waddr_r/wdata_r hold steady on latch close
always_ff @(posedge clk) begin
  we_r <= host_we;
  if (host_we) begin
    waddr_r <= host_addr;
    wdata_r <= host_wdata;
  end
end

genvar i, b;
generate
  for (i = 0; i < IMEM_DEPTH; i = i + 1) begin : gen_word
    assign word_en[i] = (~clk) & we_r & (waddr_r == i[IMEM_ADDR_W-1:0]);
`ifdef SYNTHESIS
    for (b = 0; b < WORD_W; b = b + 1) begin : gen_bit
      gf180mcu_fd_sc_mcu7t5v0__latq_1 u_lat (
          .E(word_en[i]),
          .D(wdata_r[b]),
          .Q(mem_l[i][b])
      );
    end
`else
    always_latch begin
      if (word_en[i]) begin
        mem_l[i] = wdata_r;
      end
    end
`endif
  end
endgenerate

assign raddr       = fetch_en ? fetch_addr[IMEM_ADDR_W-1:0] : host_addr;
assign rdata       = (int'(raddr) < IMEM_DEPTH) ? mem_l[raddr] : 16'h0000;
assign fetch_rdata = rdata;
assign host_rdata  = rdata;
assign _unused     = &{1'b0, host_re, fetch_addr[ADDR_W-1:IMEM_ADDR_W]};

endmodule
