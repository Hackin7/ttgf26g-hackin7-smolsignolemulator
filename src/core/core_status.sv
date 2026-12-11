/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

// The r14 status value (§3.2.1): FIFO and lane state.
module core_status #(
    parameter bit CORE_ID = 1'b0
) (
    input  fifos_sts_t tx_sts,      // push side of f0-f2: full
    input  fifos_sts_t rx_sts,      // pop side of f0-f2: empty
    input  logic       lane_idle,   // status IOIDLE
    input  logic       lane_err,    // status IOERR
    output word_t      status       // r14
);

// wires: one level per FIFO
ff_sts_t      tx_io, tx_link, tx_host;
ff_sts_t      rx_io, rx_link, rx_host;
logic         _unused;

// --- ASSUMPTIONS ---
// -: lane in error reports not full, not empty (§6.6)

assign {tx_io, tx_link, tx_host} = tx_sts;
assign {rx_io, rx_link, rx_host} = rx_sts;

assign _unused = &{1'b0, tx_io.rdata, tx_io.empty, tx_link.rdata,
                   tx_link.empty, tx_host.rdata, tx_host.empty,
                   rx_io.rdata, rx_io.full, rx_link.rdata, rx_link.full,
                   rx_host.rdata, rx_host.full};

// bits 2-0 and 15-12 reserved
always_comb begin
  status            = '0;
  status[ST_CORE]   = CORE_ID;
  status[ST_HRX]    = ~rx_host.empty;
  status[ST_HTX]    = ~tx_host.full;
  status[ST_LKRX]   = ~rx_link.empty;
  status[ST_LKTX]   = ~tx_link.full;
  status[ST_IOCMD]  = ~tx_io.full;
  status[ST_IORESP] = ~rx_io.empty;
  status[ST_IOIDLE] = lane_idle;
  status[ST_IOERR]  = lane_err;
end

endmodule
