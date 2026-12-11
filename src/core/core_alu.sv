/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

module core_alu (
    input  alu_op_t    op,
    input  word_t      a,
    input  word_t      b,
    input  logic [3:0] n,        // bit number for BTST, POPSL, POPSR
    output word_t      out,
    output flags_t     flags     // Z / LT / LTU of a vs b (BTST: Z = !a[n])
);

// wires: shared adder
logic       sub;
word_t      b_add;
word_t      sum;
logic       cout;
logic       brw;
logic       lt_s;

// wires: shared shifter
logic [3:0] sh;
logic       sh_l;
logic       fill;
word_t      sh_in;
logic [31:0] sh_ext;
word_t      sh_out;
word_t      sh_res;

// wires: single bits
logic       b_bit;
logic       a_bit;
logic       _unused;

// --- ASSUMPTIONS ---
// -: shifts use b[3:0] (rs[3:0], imm4, or 1 for PUSHT)
// -: LIH gets b = {8'b0, imm8}
// -: POPSL / POPSR get the popped word as b
// -: BTST result is unused; only its Z flag matters
// -: flags are valid for ALU_SUB (CMP, CMPI) and BTST only

// Shared adder
always_comb begin
  case (op)
    ALU_SUB:    sub = 1'b1;
    ALU_SLT:    sub = 1'b1;
    ALU_SLTU:   sub = 1'b1;
    default:    sub = 1'b0;
  endcase
end

assign b_add       = b ^ {16{sub}};
assign {cout, sum} = {1'b0, a} + {1'b0, b_add} + {16'b0, sub};
assign brw         = ~cout;                                // a < b unsigned
assign lt_s        = (a[15] ^ b[15]) ? a[15] : sum[15];    // a < b signed

// Shared right shifter
function automatic word_t rev(input word_t v);
  for (int i = 0; i < 16; i++) rev[i] = v[15 - i];
endfunction

assign sh     = b[3:0];
assign sh_l   = (op == ALU_SLL);
assign fill   = (op == ALU_SRA) & a[15];
assign sh_in  = sh_l ? rev(a) : a;
assign sh_ext = {{16{fill}}, sh_in} >> sh;   // fill bits sit above the word
assign sh_out = sh_ext[15:0];
assign sh_res = sh_l ? rev(sh_out) : sh_out;

assign b_bit  = b[n];
assign a_bit  = a[n];
assign _unused = &{1'b0, sh_ext[31:16]};

// Result
always_comb begin
  case (op)
    ALU_ADD:    out = sum;
    ALU_SUB:    out = sum;
    ALU_AND:    out = a & b;
    ALU_OR:     out = a | b;
    ALU_XOR:    out = a ^ b;
    ALU_SLL:    out = sh_res;
    ALU_SRL:    out = sh_res;
    ALU_SRA:    out = sh_res;
    ALU_SLT:    out = {15'b0, lt_s};
    ALU_SLTU:   out = {15'b0, brw};
    ALU_B_OUT:  out = b;
    ALU_LIH:    out = {b[7:0], a[7:0]};
    ALU_POPSL:  out = {a[14:0], b_bit};
    ALU_POPSR:  out = {b_bit, a[15:1]};
    default:    out = '0;                         // BTST
  endcase
end

// Flags: compare of a vs b; BTST replaces Z
always_comb begin
  flags.lt  = lt_s;
  flags.ltu = brw;

  case (op)
    ALU_BTST:   flags.z = ~a_bit;
    default:    flags.z = ~|sum;
  endcase
end

endmodule
