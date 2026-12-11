/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

module core_fetch #(
    parameter int PC_W = 4
) (
    input  logic   clk,
    input  logic   rst_n,

    input  logic   run,           // core running
    input  logic   start,         // 1-cycle pulse when core starts (next fetch addr = 0)
    input  logic   stall,         // stall both stages

    output logic   fetch_en,      // F-stage enable
    output addr_t  fetch_pc_ns,   // F-stage PC (combinational IMEM address = fetch_pc_r)
    input  word_t  fetch_insn,    // F-stage insn

    input  flags_t flags_ns,      // flags after executing E-stage insn
    input  word_t  ra_ns,         // ra after executing E-stage insn

    output word_t  exec_insn,     // E-stage insn
    output logic   exec_insn_vld, // E-stage insn vld (can be 1 while stall = 1)
    output addr_t  exec_pc        // E-stage PC (also PC that STATUS reports)
);

typedef logic [PC_W-1:0] pc_t;

// pre-decode/helper wires
pc_t    addr_p;
pc_t    seq_pc;
logic   is_br;
logic   is_jmp;
logic   is_ret;
logic   br_tk;

// next-state wires
pc_t    next_fetch_pc;
pc_t    exec_pc_ns;
word_t  exec_insn_ns;
logic   exec_insn_vld_ns;
logic   _unused;

// regs
pc_t    fetch_pc_r;       // F-stage PC
pc_t    exec_pc_r;        // E-stage PC
word_t  exec_insn_r;      // E-stage insn
logic   exec_insn_vld_r;  // E-stage insn vld

// output formatting (combinational IMEM reads at current fetch_pc_r)
assign fetch_en      = run;
assign fetch_pc_ns   = {{(ADDR_W-PC_W){1'b0}}, fetch_pc_r};
assign exec_insn     = exec_insn_r;
assign exec_insn_vld = exec_insn_vld_r;
assign exec_pc       = {{(ADDR_W-PC_W){1'b0}}, exec_pc_r};

// pre-decode
assign addr_p = fetch_insn[PC_W-1:0];
assign seq_pc = fetch_pc_r + pc_t'(1);
assign is_br  = (fetch_insn[15:12] == OP_B);
assign is_jmp = (fetch_insn[15:12] == OP_J) & ~fetch_insn[10];
assign is_ret = (fetch_insn[15:12] == OP_J) & fetch_insn[10] & ~fetch_insn[11];

assign _unused = &{1'b0, fetch_insn[8:PC_W], ra_ns[15:PC_W]};

// determine fetch cond br outcome using data fwded from exec stage
always_comb begin
  case (fetch_insn[11:9])
    COND_EQ:  br_tk = flags_ns.z;
    COND_NE:  br_tk = ~flags_ns.z;
    COND_LT:  br_tk = flags_ns.lt;
    COND_GE:  br_tk = ~flags_ns.lt;
    COND_LTU: br_tk = flags_ns.ltu;
    COND_GEU: br_tk = ~flags_ns.ltu;
    default:  br_tk = 1'b0;
  endcase
end

// next fetch PC
always_comb begin
  next_fetch_pc = seq_pc;
  if      (start)         next_fetch_pc = '0;
  else if (~run | stall)  next_fetch_pc = fetch_pc_r;
  else if (is_ret)        next_fetch_pc = ra_ns[PC_W-1:0];
  else if (is_jmp)        next_fetch_pc = addr_p;
  else if (is_br & br_tk) next_fetch_pc = addr_p;
end

// next exec PC/insn/vld
always_comb begin
  exec_pc_ns       = fetch_pc_r;
  exec_insn_ns     = fetch_insn;
  exec_insn_vld_ns = ~start;

  if (~run) begin
    exec_pc_ns       = exec_pc_r;
    exec_insn_ns     = exec_insn_r;
    exec_insn_vld_ns = '0;
  end
  else if (stall) begin
    exec_pc_ns       = exec_pc_r;
    exec_insn_ns     = exec_insn_r;
    exec_insn_vld_ns = exec_insn_vld_r;
  end
end

// register updates
always_ff @(posedge clk or negedge rst_n) begin
  if (~rst_n) begin
    fetch_pc_r      <= '0;
    exec_pc_r       <= '0;
    exec_insn_r     <= '0;
    exec_insn_vld_r <= '0;
  end
  else begin
    fetch_pc_r      <= next_fetch_pc;
    exec_pc_r       <= exec_pc_ns;
    exec_insn_r     <= exec_insn_ns;
    exec_insn_vld_r <= exec_insn_vld_ns;
  end
end

endmodule
