/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

// Forwarding into fetch: flags and ra as the execute insn leaves them.
module core_fw (
    input  logic   exec,          // execute insn runs this clock
    input  flags_t alu_flags,     // flags computed by the ALU
    input  flags_t alu_flags_we,  // which flags the execute insn writes
    input  flags_t flags,         // registered flags (core_flags)
    input  logic   wb_en,         // execute insn writes back
    input  reg_t   wb_idx,        // ... to this register
    input  word_t  wb_data,       // ... this value
    input  word_t  ra,            // registered ra (r0)

    output flags_t flags_ns,      // flags after the execute insn
    output word_t  ra_ns          // ra after the execute insn
);

// wires
logic   ra_wr;

// --- ASSUMPTIONS ---
// -: any insn may write ra, so wb_data can come from the ALU or a FIFO pop
// -: a stalled insn's values are only used once it completes

assign flags_ns.z   = (exec & alu_flags_we.z)   ? alu_flags.z   : flags.z;
assign flags_ns.lt  = (exec & alu_flags_we.lt)  ? alu_flags.lt  : flags.lt;
assign flags_ns.ltu = (exec & alu_flags_we.ltu) ? alu_flags.ltu : flags.ltu;

assign ra_wr = exec & wb_en & (wb_idx == REG_RA);
assign ra_ns = ra_wr ? wb_data : ra;

endmodule
