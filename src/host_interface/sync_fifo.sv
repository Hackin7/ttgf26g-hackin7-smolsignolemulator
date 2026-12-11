/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * Tiny synchronous FWFT FIFO for host <-> core communication.
 */

`default_nettype none

module sync_fifo #(
    parameter int DATA_WIDTH = 16,
    parameter int ADDR_WIDTH = 1
) (
    input  logic                  clk,
    input  logic                  rst_n,
    input  logic                  flush,

    input  logic                  push,
    input  logic [DATA_WIDTH-1:0] wdata,
    output logic                  full,

    input  logic                  pop,
    output logic [DATA_WIDTH-1:0] rdata,
    output logic                  empty,

    output logic [4:0]            free
);

localparam int DEPTH = 1 << ADDR_WIDTH;

logic [DATA_WIDTH-1:0] mem_r [0:DEPTH-1];
logic [ADDR_WIDTH:0]   wptr_r;
logic [ADDR_WIDTH:0]   rptr_r;

logic                  do_push;
logic                  do_pop;
logic [ADDR_WIDTH:0]   used;
logic [ADDR_WIDTH:0]   free_raw;

assign empty   = (wptr_r == rptr_r);
assign full    = (wptr_r[ADDR_WIDTH] != rptr_r[ADDR_WIDTH]) &&
                 (wptr_r[ADDR_WIDTH-1:0] == rptr_r[ADDR_WIDTH-1:0]);
assign do_push = push & ~full;
assign do_pop  = pop  & ~empty;

assign rdata   = mem_r[rptr_r[ADDR_WIDTH-1:0]];
assign used     = wptr_r - rptr_r;
assign free_raw = DEPTH[ADDR_WIDTH:0] - used;
assign free     = {{(5-(ADDR_WIDTH+1)){1'b0}}, free_raw};

always_ff @(posedge clk or negedge rst_n) begin
  if (~rst_n) begin
    wptr_r <= '0;
    rptr_r <= '0;
  end else if (flush) begin
    wptr_r <= '0;
    rptr_r <= '0;
  end else begin
    if (do_push) wptr_r <= wptr_r + {{ADDR_WIDTH{1'b0}}, 1'b1};
    if (do_pop)  rptr_r <= rptr_r + {{ADDR_WIDTH{1'b0}}, 1'b1};
  end
end

always_ff @(posedge clk) begin
  if (do_push) mem_r[wptr_r[ADDR_WIDTH-1:0]] <= wdata;
end

endmodule
