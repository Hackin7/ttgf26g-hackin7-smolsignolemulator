/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

module core_regfile #(
    parameter int NUM_GP = 8
) (
    input  logic  clk,
    input  logic  rst_n,
    input  logic  clear,     // START: all registers to 0

    // read ports
    input  reg_t  rd_addr,
    output word_t rd_data,
    input  reg_t  rs_addr,
    output word_t rs_data,

    // write port
    input  logic  we,
    input  reg_t  waddr,
    input  word_t wdata,

    // r0 (ra), always visible for RET
    output word_t ra
);

localparam int IDX_W = $clog2(NUM_GP);

// wires
logic  rd_ok;
logic  rs_ok;

// registers
word_t [NUM_GP-1:0] regs_r;

// --- ASSUMPTIONS ---
// -: only r0..r(NUM_GP-1) are stored; r14 (status) and r15 (ctrl) read 0 here
// -: writes to unimplemented registers match no register
// -: clear wins over a write in the same clock

assign rd_ok   = (rd_addr < 4'(NUM_GP));
assign rs_ok   = (rs_addr < 4'(NUM_GP));

assign rd_data = rd_ok ? regs_r[rd_addr[IDX_W-1:0]] : '0;
assign rs_data = rs_ok ? regs_r[rs_addr[IDX_W-1:0]] : '0;
assign ra      = regs_r[REG_RA[IDX_W-1:0]];

always_ff @(posedge clk or negedge rst_n) begin
  if (~rst_n)
    regs_r <= '0;
  else begin
    if (clear)
      regs_r <= '0;
    else
      for (int i = 0; i < NUM_GP; i++)
        if (we & (waddr == i[3:0]))
          regs_r[i] <= wdata;
  end
end

endmodule
