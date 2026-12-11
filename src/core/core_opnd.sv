/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

module core_opnd (
    input  a_sel_t a_sel,         // operand a: rd, or status
    input  word_t  a_reg,         // regfile value of operand a (r15 reads 0 there)

    input  b_sel_t b_sel,         // operand b: rs, immediate, popped word, or status
    input  word_t  b_reg,         // regfile value of operand b
    input  word_t  b_imm,         // immediate
    input  word_t  b_ff,          // word popped from the FIFO the insn names

    input  word_t  status,        // status word

    output word_t  a,
    output word_t  b
);

always_comb begin
  case (a_sel)
    A_STAT:   a = status;
    default:  a = a_reg;
  endcase
end

always_comb begin
  case (b_sel)
    B_IMM:    b = b_imm;
    B_FF:     b = b_ff;
    B_STAT:   b = status;
    default:  b = b_reg;
  endcase
end

endmodule
