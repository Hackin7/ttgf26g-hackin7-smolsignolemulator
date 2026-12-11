/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

// Write-back: the value written and the regfile write enable.
module core_wb (
    input  logic    exec,         // execute insn runs this clock
    input  logic    stall,        // execute insn waits: no write yet
    input  logic    wb_en,        // execute insn writes back
    input  wb_sel_t wb_sel,       // ALU result, or the link address (JAL)
    input  word_t   alu_out,
    input  addr_t   exec_pc,      // execute PC
    output word_t   wb_data,
    output logic    rf_we         // regfile itself drops r14 and r15
);

word_t jal_wb_data;

assign jal_wb_data = {7'b0, exec_pc} + 16'd1;
assign wb_data     = (wb_sel == WB_LINK) ? jal_wb_data : alu_out;
assign rf_we       = exec & ~stall & wb_en;

endmodule
