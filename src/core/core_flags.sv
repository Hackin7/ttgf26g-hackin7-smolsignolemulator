/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

// Flags register (Z / LT / LTU).
module core_flags (
    input  logic   clk,
    input  logic   rst_n,
    input  logic   start,         // START: flags to 0
    input  logic   stall,         // execute insn waits: flags hold
    input  flags_t flags_ns,      // flags after execute stage insn executes
    output flags_t flags          // registered flags
);

// registers
flags_t flags_r;

// --- ASSUMPTIONS ---
// -: a stalled insn's flags are only taken once it completes

assign flags = flags_r;

// Flags take the forwarded value when the insn completes
always_ff @(posedge clk or negedge rst_n) begin
  if (~rst_n)
    flags_r <= '0;
  else if (start)
    flags_r <= '0;
  else if (~stall)
    flags_r <= flags_ns;
end

endmodule
