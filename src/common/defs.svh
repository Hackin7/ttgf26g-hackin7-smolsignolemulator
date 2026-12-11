/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * Shared constants and types. Section numbers refer to docs/spec/arch_spec.md.
 * Files that use these names include it by a path relative to themselves
 * ("../common/defs.svh"; "common/defs.svh" from src/). Tools must resolve
 * includes relative to the including file: Verilator --relative-includes,
 * Icarus -grelative-include, Yosys by default. Not a package: Yosys's built-in
 * SystemVerilog parser, used by the Tiny Tapeout flow, ignores `import`.
 * The guard keeps one copy when several files are compiled together.
 */

`ifndef DEFS_SVH
`define DEFS_SVH

// ---------------------------------------------------------------------------
// Basic widths
// ---------------------------------------------------------------------------
localparam int WORD_W   = 16;  // registers, FIFO words, commands, responses
localparam int ADDR_W   = 9;   // program memory: 512 words (§3)
localparam int REG_W    = 4;   // register number r0-r15
localparam int FIFO_N   = 16;  // every FIFO holds 16 words (§4.4)
localparam int CNT_W    = 5;   // a FIFO count/space, 0-16
localparam int TAB_IDX_W = 5;  // command table entry index: 16 tables x 2 entries (§3.4.7)
localparam int FF_W     = 2;   // FIFO register number f0-f2 (f3 reserved)
localparam int NPINS    = 4;   // pins per lane (§6.1)

// Literal widths: older Icarus builds can't use localparams inside typedefs.
typedef logic [15:0] word_t;   // WORD_W
typedef logic [8:0]  addr_t;   // ADDR_W
typedef logic [3:0]  reg_t;    // REG_W
typedef logic [4:0]  cnt_t;    // CNT_W
typedef logic [1:0]  ff_t;     // FF_W

// ---------------------------------------------------------------------------
// Register map (§3.2): r1-r13 general purpose; no zero register
// ---------------------------------------------------------------------------
localparam reg_t REG_RA     = 4'd0;   // general purpose; return address
localparam reg_t REG_STATUS = 4'd14;  // read: status; writes ignored
localparam reg_t REG_CTRL   = 4'd15;  // write: ctrl; reads 0

// FIFO registers (§3.2), reached only by POP, PUSH, PUSHT, POPSL, POPSR
localparam ff_t FF_IO   = 2'd0;  // f0: pop lane response, push lane command
localparam ff_t FF_LINK = 2'd1;  // f1: pop incoming link, push outgoing link
localparam ff_t FF_HOST = 2'd2;  // f2: pop host->core, push core->host
// 2'd3 reserved

// status bits (§3.2.1); bits 2-0 reserved
localparam int ST_CORE   = 3;
localparam int ST_HRX    = 4;
localparam int ST_HTX    = 5;
localparam int ST_LKRX   = 6;
localparam int ST_LKTX   = 7;
localparam int ST_IOCMD  = 8;
localparam int ST_IORESP = 9;
localparam int ST_IOIDLE = 10;
localparam int ST_IOERR  = 11;

// ctrl bits (§3.2.2)
localparam int CTRL_FLUSH = 0;
localparam int CTRL_LKRXF = 1;
localparam int CTRL_LKTXF = 2;
localparam int CTRL_HRXF  = 3;
localparam int CTRL_HTXF  = 4;
// bits 15-5 reserved

// Flags Z / LT / LTU, kept as one 3-bit value
typedef struct packed {
  logic ltu;
  logic lt;
  logic z;
} flags_t;

// One physical FIFO as the core sees it (§4); unused fields tie to 0
typedef struct packed {
  logic   push;
  word_t  wdata;
  logic   pop;
  logic   flush;
} ff_ctl_t;           // core -> FIFO

typedef struct packed {
  word_t  rdata;      // head word, valid when !empty
  logic   full;
  logic   empty;
} ff_sts_t;           // FIFO -> core

// One side of f0-f2. Not arrays: Yosys can't select their members.
typedef struct packed {
  ff_ctl_t io;
  ff_ctl_t link;
  ff_ctl_t host;
} fifos_ctl_t;

typedef struct packed {
  ff_sts_t io;
  ff_sts_t link;
  ff_sts_t host;
} fifos_sts_t;

// ---------------------------------------------------------------------------
// Instruction encoding (§3.3, §3.4)
// ---------------------------------------------------------------------------
localparam logic [3:0] OP_R    = 4'h0;  // register ALU, funct in [3:0]
localparam logic [3:0] OP_SI   = 4'h1;  // shifts and BTST
localparam logic [3:0] OP_ADDI = 4'h2;
localparam logic [3:0] OP_ANDI = 4'h3;
localparam logic [3:0] OP_ORI  = 4'h4;
localparam logic [3:0] OP_XORI = 4'h5;
localparam logic [3:0] OP_CMPI = 4'h6;
localparam logic [3:0] OP_LI   = 4'h7;
localparam logic [3:0] OP_LIH  = 4'h8;
localparam logic [3:0] OP_B    = 4'h9;
localparam logic [3:0] OP_J    = 4'hA;
localparam logic [3:0] OP_PT   = 4'hB;  // PUSHT (format PT)
localparam logic [3:0] OP_PP   = 4'hC;  // POP, POPSL, POPSR (format PP)
localparam logic [3:0] OP_PH   = 4'hD;  // PUSH (format PH)
// 0xE-0xF reserved

// Format PP kind (bits 1-0); 01 reserved
localparam logic [1:0] PK_POP   = 2'd0;
localparam logic [1:0] PK_POPSL = 2'd2;
localparam logic [1:0] PK_POPSR = 2'd3;

localparam logic [3:0] FN_ADD  = 4'h0;
localparam logic [3:0] FN_SUB  = 4'h1;
localparam logic [3:0] FN_AND  = 4'h2;
localparam logic [3:0] FN_OR   = 4'h3;
localparam logic [3:0] FN_XOR  = 4'h4;
localparam logic [3:0] FN_SLL  = 4'h5;
localparam logic [3:0] FN_SRL  = 4'h6;
localparam logic [3:0] FN_SRA  = 4'h7;
localparam logic [3:0] FN_SLT  = 4'h8;
localparam logic [3:0] FN_SLTU = 4'h9;
localparam logic [3:0] FN_MV   = 4'hA;
localparam logic [3:0] FN_CMP  = 4'hB;

localparam logic [3:0] FN_SLLI = 4'h0;
localparam logic [3:0] FN_SRLI = 4'h1;
localparam logic [3:0] FN_SRAI = 4'h2;
localparam logic [3:0] FN_BTST = 4'h3;

// Branch conditions (format B, bits 11-9)
localparam logic [2:0] COND_EQ  = 3'b000;
localparam logic [2:0] COND_NE  = 3'b001;
localparam logic [2:0] COND_LT  = 3'b010;
localparam logic [2:0] COND_GE  = 3'b011;
localparam logic [2:0] COND_LTU = 3'b100;
localparam logic [2:0] COND_GEU = 3'b101;

// ALU operations, chosen by core_decode
typedef enum logic [3:0] {
  ALU_ADD,
  ALU_SUB,     // also CMP / CMPI (flags only)
  ALU_AND,
  ALU_OR,
  ALU_XOR,
  ALU_SLL,
  ALU_SRL,
  ALU_SRA,
  ALU_SLT,
  ALU_SLTU,
  ALU_B_OUT,   // MV, LI: result = b
  ALU_LIH,     // (b << 8) | (a & 0x00FF)
  ALU_BTST,    // Z = !a[n]
  ALU_POPSL,   // (a << 1) | b[n], b = popped word
  ALU_POPSR    // (a >> 1) | b[n] << 15, b = popped word
} alu_op_t;

// Where operand a comes from
typedef enum logic [0:0] {
  A_RD,   // the rd register (r15 reads 0)
  A_STAT  // rd is r14: the status word
} a_sel_t;

// Where operand b comes from
typedef enum logic [1:0] {
  B_RS,   // the rs register (r15 reads 0)
  B_IMM,  // the decoded immediate
  B_FF,   // the word popped from FIFO ff_idx
  B_STAT  // rs is r14: the status word
} b_sel_t;

// What gets written back
typedef enum logic [0:0] {
  WB_ALU,   // the ALU result
  WB_LINK   // this address + 1 (JAL into ra)
} wb_sel_t;

// Output of core_decode: everything the execute side needs from one instruction.
// Control flow (branch / JMP / JAL / RET targets) is NOT here: core_fetch reads
// those bits straight from the SRAM output, to keep the next-address path short.
typedef struct packed {
  alu_op_t    alu_op;
  reg_t       a_idx;       // operand a register (IR bits 11-8): rd
  reg_t       b_idx;       // operand b register (IR bits 7-4): rs, also PUSH's
  a_sel_t     a_sel;
  b_sel_t     b_sel;
  word_t      b_imm;       // operand b immediate: sext(imm8), imm8, imm4 or 1
  logic [3:0] b_bit_idx;   // bit number: BTST imm4 (of a), POPSL/POPSR imm4 (of b)
  flags_t     alu_flags_we;// which flags this insn writes
  logic       wb_en;       // write back at all (r14 and r15 are handled past the regfile)
  reg_t       wb_idx;      // rd, or r0 (ra) for JAL
  wb_sel_t    wb_sel;
  logic       ff_pop;      // POP, POPSL, POPSR: pop FIFO ff_idx
  logic       ff_push;     // PUSH, PUSHT: push FIFO ff_idx
  ff_t        ff_idx;      // FIFO register f0-f2 (IR bits 3-2)
  logic       psht;        // PUSHT: the pushed word is a command table entry, not operand b
  logic [3:0] psht_tab;    // table 0-15
  logic       psht_msb;    // index from bit 15 and shift left (else bit 0, shift right)
} decoded_t;

// ---------------------------------------------------------------------------
// Lane command and response formats (§6.2, §6.3)
// ---------------------------------------------------------------------------
localparam int CMD_OUT_LSB  = 0;   // [3:0]
localparam int CMD_OE_LSB   = 4;   // [7:4]
localparam int CMD_HOLD_LSB = 8;   // [12:8] when W = 0
localparam int CMD_PIN_LSB  = 8;   // [9:8]  when W = 1
localparam int CMD_COND_LSB = 10;  // [12:10] when W = 1
localparam int CMD_W        = 13;
localparam int CMD_SD_LSB   = 14;  // [15:14]

typedef enum logic [2:0] {
  WAIT_RISE = 3'd0,
  WAIT_FALL = 3'd1,
  WAIT_HIGH = 3'd2,
  WAIT_LOW  = 3'd3,
  WAIT_EDGE = 3'd4
} wait_cond_t;

localparam int RESP_ERR      = 15;
localparam int RESP_CODE_LSB = 12;  // [14:12]
localparam logic [2:0] RESP_CODE_OVERFLOW = 3'd1;
localparam word_t RESP_OVERFLOW_WORD = 16'h9000;  // ERR = 1, CODE = OVERFLOW

// ---------------------------------------------------------------------------
// Host SPI commands (§5.2)
// ---------------------------------------------------------------------------
localparam logic [3:0] HCMD_NOP     = 4'h0;
localparam logic [3:0] HCMD_START   = 4'h1;
localparam logic [3:0] HCMD_STOP    = 4'h2;
localparam logic [3:0] HCMD_PROGRAM = 4'h3;
localparam logic [3:0] HCMD_TABLE   = 4'h4;
localparam logic [3:0] HCMD_CLKDIV  = 4'h5;
localparam logic [3:0] HCMD_STATUS  = 4'h6;
localparam logic [3:0] HCMD_PUSH    = 4'h7;
localparam logic [3:0] HCMD_PULL    = 4'h8;

`endif // DEFS_SVH
