/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

module core_decode (
    input  word_t    exec_insn,
    output decoded_t dec
);

// wires: insn fields
logic [3:0] op;
reg_t       rd;
reg_t       rs;
logic [3:0] fn;
logic [3:0] imm4;
logic [7:0] imm8;
word_t      sext8;
logic [3:0] tab;
ff_t        ff;
logic [1:0] kind;
logic       msb;
logic       keep;

// helper wires
logic       is_cmp;
logic       is_cmpi;
logic       is_btst;
logic       is_jal;
logic       is_psht;
b_sel_t     rs_sel;     // rs as operand b: status or regfile

// --- ASSUMPTIONS ---
// -: reserved encodings are unchecked: undefined, but harmless
//    (format PP kind 01 acts as POP)
// -: f3 is passed on as ff_idx = 3; core_fifos ignores it
// -: any insn may write any register; regfile drops r14 (status) and r15 (ctrl),
//    core_fifos takes r15 writes as ctrl
// -: only formats PT, PP and PH touch FIFOs; only they set ff_pop / ff_push
// -: PUSH (format PH) pushes operand b, its rs in bits 7-4

assign op      = exec_insn[15:12];
assign rd      = exec_insn[11:8];
assign rs      = exec_insn[7:4];
assign fn      = exec_insn[3:0];
assign imm4    = exec_insn[7:4];
assign imm8    = exec_insn[7:0];
assign sext8   = {{8{imm8[7]}}, imm8};
assign tab     = exec_insn[7:4];
assign ff      = exec_insn[3:2];
assign kind    = exec_insn[1:0];
assign keep    = exec_insn[1];
assign msb     = exec_insn[0];

assign is_cmp  = (op == OP_R)  & (fn == FN_CMP);
assign is_cmpi = (op == OP_CMPI);
assign is_btst = (op == OP_SI) & (fn == FN_BTST);
assign is_jal  = (op == OP_J)  & exec_insn[11] & ~exec_insn[10];
assign is_psht = (op == OP_PT);

// ALU operation
always_comb begin
  case (op)
    OP_R:
      case (fn)
        FN_ADD:   dec.alu_op = ALU_ADD;
        FN_SUB:   dec.alu_op = ALU_SUB;
        FN_AND:   dec.alu_op = ALU_AND;
        FN_OR:    dec.alu_op = ALU_OR;
        FN_XOR:   dec.alu_op = ALU_XOR;
        FN_SLL:   dec.alu_op = ALU_SLL;
        FN_SRL:   dec.alu_op = ALU_SRL;
        FN_SRA:   dec.alu_op = ALU_SRA;
        FN_SLT:   dec.alu_op = ALU_SLT;
        FN_SLTU:  dec.alu_op = ALU_SLTU;
        FN_MV:    dec.alu_op = ALU_B_OUT;
        FN_CMP:   dec.alu_op = ALU_SUB;
        default:  dec.alu_op = ALU_SUB;
      endcase

    OP_ADDI:      dec.alu_op = ALU_ADD;
    OP_ANDI:      dec.alu_op = ALU_AND;
    OP_ORI:       dec.alu_op = ALU_OR;
    OP_XORI:      dec.alu_op = ALU_XOR;
    OP_CMPI:      dec.alu_op = ALU_SUB;
    OP_LI:        dec.alu_op = ALU_B_OUT;
    OP_LIH:       dec.alu_op = ALU_LIH;

    OP_SI:
      case (fn)
        FN_SLLI:  dec.alu_op = ALU_SLL;
        FN_SRLI:  dec.alu_op = ALU_SRL;
        FN_SRAI:  dec.alu_op = ALU_SRA;
        FN_BTST:  dec.alu_op = ALU_BTST;
        default:  dec.alu_op = ALU_BTST;
      endcase

    OP_PT:        dec.alu_op = alu_op_t'(msb ? ALU_SLL : ALU_SRL);

    OP_PP:
      case (kind)
        PK_POP:   dec.alu_op = ALU_B_OUT;
        PK_POPSL: dec.alu_op = ALU_POPSL;
        PK_POPSR: dec.alu_op = ALU_POPSR;
        default:  dec.alu_op = ALU_B_OUT;   // reserved kind: as POP
      endcase

    default:      dec.alu_op = ALU_ADD;
  endcase
end

// Operand registers: r14 reads status; r15 reads 0 from the regfile
assign rs_sel = b_sel_t'((rs == REG_STATUS) ? B_STAT : B_RS);

always_comb begin
  dec.a_idx = rd;
  dec.b_idx = rs;
  dec.a_sel = a_sel_t'((rd == REG_STATUS) ? A_STAT : A_RD);
end

always_comb begin
  // operand B mux select
  case (op)
    OP_R:     dec.b_sel = rs_sel;
    OP_PP:    dec.b_sel = B_FF;    // the popped word
    OP_PH:    dec.b_sel = rs_sel;  // PUSH: rs
    default:  dec.b_sel = B_IMM;
  endcase

  // operand B immediate values
  case (op)
    OP_SI:    dec.b_imm = {12'b0, imm4};
    OP_ADDI:  dec.b_imm = sext8;
    OP_ANDI:  dec.b_imm = sext8;
    OP_ORI:   dec.b_imm = sext8;
    OP_XORI:  dec.b_imm = sext8;
    OP_CMPI:  dec.b_imm = sext8;
    OP_LI:    dec.b_imm = sext8;
    OP_LIH:   dec.b_imm = {8'b0, imm8};
    OP_PT:    dec.b_imm = 16'd1;
    default:  dec.b_imm = '0;
  endcase

  // bit number for BTST and POPSL / POPSR: both in bits 7-4
  dec.b_bit_idx = imm4;
end

// flags write enable | CMP/CMPI: set all flags | BTST: only set Z
always_comb begin
  dec.alu_flags_we = '0;
  if (is_cmp)    dec.alu_flags_we   = '1;
  if (is_cmpi)   dec.alu_flags_we   = '1;
  if (is_btst)   dec.alu_flags_we.z = '1;
end

// write-back
always_comb begin
  case (op)
    OP_J:     dec.wb_idx = REG_RA;    // write to r0 (ra)
    default:  dec.wb_idx = rd;        // write to rd
  endcase

  case (op)
    OP_J:     dec.wb_sel = WB_LINK;   // write back exec_pc + 1
    default:  dec.wb_sel = WB_ALU;    // write back ALU result
  endcase

  case (op)
    OP_R:     dec.wb_en = ~is_cmp;    // CMP: flags only
    OP_SI:    dec.wb_en = ~is_btst;   // BTST: flags only
    OP_ADDI:  dec.wb_en = 1'b1;
    OP_ANDI:  dec.wb_en = 1'b1;
    OP_ORI:   dec.wb_en = 1'b1;
    OP_XORI:  dec.wb_en = 1'b1;
    OP_LI:    dec.wb_en = 1'b1;
    OP_LIH:   dec.wb_en = 1'b1;
    OP_J:     dec.wb_en = is_jal;     // JAL: ra = this address + 1
    OP_PT:    dec.wb_en = ~keep;      // PUSHT: shift rd unless keep
    OP_PP:    dec.wb_en = 1'b1;       // POP, POPSL, POPSR write rd
    default:  dec.wb_en = 1'b0;       // CMPI, branches, PUSH, reserved
  endcase
end

// FIFO access
always_comb begin
  case (op)
    OP_PP:    dec.ff_pop = 1'b1;
    default:  dec.ff_pop = 1'b0;
  endcase

  case (op)
    OP_PT:    dec.ff_push = 1'b1;
    OP_PH:    dec.ff_push = 1'b1;
    default:  dec.ff_push = 1'b0;
  endcase

  dec.ff_idx = ff;
end

// PUSHT: command table push
always_comb begin
  dec.psht      = is_psht;
  dec.psht_tab  = tab;
  dec.psht_msb  = msb;
end

endmodule
