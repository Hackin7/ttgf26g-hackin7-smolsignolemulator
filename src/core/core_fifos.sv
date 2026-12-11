/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

`include "common/defs.svh"

module core_fifos (
    input  logic       exec,        // execute insn runs this clock
    input  logic       ff_pop,      // pop FIFO ff_idx
    input  logic       ff_push,     // push ff_wdata to FIFO ff_idx
    input  ff_t        ff_idx,      // f0 io, f1 link, f2 host
    input  word_t      ff_wdata,    // PUSH: rs; PUSHT: table entry
    input  logic       wb_en,
    input  reg_t       wb_idx,
    input  word_t      wb_data,     // r15 write is a ctrl write

    output word_t      ff_rdata,    // popped word
    output logic       stall,       // FIFO access must wait

    output fifos_ctl_t tx_ctl,      // push side of f0-f2
    input  fifos_sts_t tx_sts,
    output fifos_ctl_t rx_ctl,      // pop side of f0-f2
    input  fifos_sts_t rx_sts
);

// wires: selected FIFO
ff_sts_t      tx_cur;
ff_sts_t      rx_cur;
logic         go;         // insn completes this clock
logic         push;
logic         pop;
logic         _unused;

// wires: ctrl write
logic         ctrl_we;    // r15 write: flush bits

// --- ASSUMPTIONS ---
// -: at most one of ff_pop / ff_push (core_decode)
// -: f3 never stalls; pops read 0; pushes dropped
// -: lane in error reports not full, not empty (§6.6)
// -: lane FLUSH reaches lane via tx_ctl.io.flush
// -: STOP's flushes are ORed in at top

// FIFO the insn names; f3 looks never full, never empty
always_comb begin
  case (ff_idx)
    FF_IO:    tx_cur = tx_sts.io;
    FF_LINK:  tx_cur = tx_sts.link;
    FF_HOST:  tx_cur = tx_sts.host;
    default:  tx_cur = '0;
  endcase

  case (ff_idx)
    FF_IO:    rx_cur = rx_sts.io;
    FF_LINK:  rx_cur = rx_sts.link;
    FF_HOST:  rx_cur = rx_sts.host;
    default:  rx_cur = '0;
  endcase
end

assign stall    = exec & ((ff_push & tx_cur.full) | (ff_pop & rx_cur.empty));
assign go       = exec & ~stall;
assign push     = go & ff_push;
assign pop      = go & ff_pop;
assign ff_rdata = rx_cur.rdata;

assign _unused  = &{1'b0, tx_cur.rdata, tx_cur.empty, rx_cur.full};

// ctrl write
assign ctrl_we  = go & wb_en & (wb_idx == REG_CTRL);

// push
always_comb begin
  tx_ctl                = '0;

  tx_ctl.io.push        = push & (ff_idx == FF_IO);
  tx_ctl.link.push      = push & (ff_idx == FF_LINK);
  tx_ctl.host.push      = push & (ff_idx == FF_HOST);

  tx_ctl.io.flush       = ctrl_we & wb_data[CTRL_FLUSH];
  tx_ctl.link.flush     = ctrl_we & wb_data[CTRL_LKTXF];
  tx_ctl.host.flush     = ctrl_we & wb_data[CTRL_HTXF];

  tx_ctl.io.wdata       = ff_wdata;
  tx_ctl.link.wdata     = ff_wdata;
  tx_ctl.host.wdata     = ff_wdata;
end

// pop
always_comb begin
  rx_ctl                = '0;

  rx_ctl.io.pop         = pop & (ff_idx == FF_IO);
  rx_ctl.link.pop       = pop & (ff_idx == FF_LINK);
  rx_ctl.host.pop       = pop & (ff_idx == FF_HOST);

  rx_ctl.io.flush       = ctrl_we & wb_data[CTRL_FLUSH];
  rx_ctl.link.flush     = ctrl_we & wb_data[CTRL_LKRXF];
  rx_ctl.host.flush     = ctrl_we & wb_data[CTRL_HRXF];
end

endmodule
