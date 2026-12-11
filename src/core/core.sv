/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * Single mini-core for GF180 1x2 utilization prototype.
 * Uses unmodified leaf modules (core_fetch, core_decode, core_opnd, core_wb,
 * core_alu, core_flags, core_fw, core_fifos, core_status) with parameterized
 * regfile and tiny DFF imem; cmd_table is dropped to fit 1x2.
 */

`default_nettype none

`include "common/defs.svh"

module core #(
    parameter bit CORE_ID     = 1'b0,
    parameter int IMEM_ADDR_W = 5,
    parameter int IMEM_DEPTH  = 20,
    parameter int NUM_GP      = 3
) (
    input  logic                   clk,
    input  logic                   rst_n,

    input  logic                   run,
    input  logic                   start,
    input  logic                   stop,
    output addr_t                  pc,

    input  logic                   imem_re,
    input  logic                   imem_we,
    input  logic [IMEM_ADDR_W-1:0] imem_addr,
    input  word_t                  imem_wdata,
    output word_t                  imem_rdata,

    output logic                   lane_cmd_push,
    output word_t                  lane_cmd_wdata,
    input  logic                   lane_cmd_full,
    output logic                   lane_resp_pop,
    input  word_t                  lane_resp_rdata,
    input  logic                   lane_resp_empty,
    input  logic                   lane_idle,
    input  logic                   lane_err,
    output logic                   lane_flush,

    output logic                   link_tx_push,
    output word_t                  link_tx_wdata,
    input  logic                   link_tx_full,
    output logic                   link_tx_flush,

    output logic                   link_rx_pop,
    input  word_t                  link_rx_rdata,
    input  logic                   link_rx_empty,
    output logic                   link_rx_flush,

    output logic                   host_tx_push,
    output word_t                  host_tx_wdata,
    input  logic                   host_tx_full,
    output logic                   host_tx_flush,

    output logic                   host_rx_pop,
    input  word_t                  host_rx_rdata,
    input  logic                   host_rx_empty,
    output logic                   host_rx_flush
);

  logic       fetch_en;
  addr_t      fetch_pc_ns;
  word_t      fetch_insn;

  word_t      exec_insn;
  logic       exec_insn_vld;
  addr_t      exec_pc;
  logic       exec;
  logic       stall;

  decoded_t   dec;

  word_t      a_rf_data, b_rf_data, ra;
  logic       rf_we;

  word_t      status;
  word_t      ff_rdata;
  word_t      ff_wdata;

  word_t      op_a, op_b;
  word_t      alu_out;
  flags_t     alu_flags;
  word_t      wb_data;

  flags_t     flags;
  flags_t     flags_ns;
  word_t      ra_ns;

  fifos_ctl_t tx_ctl, rx_ctl;
  fifos_sts_t tx_sts, rx_sts;
  logic       _unused;

  assign exec     = exec_insn_vld & run & ~start;
  assign pc       = exec_pc;
  // cmd_table dropped in 1x2 mini-core: PUSHT pushes 0
  assign ff_wdata = dec.psht ? 16'h0000 : op_b;

  always_comb begin
    tx_sts            = '0;
    tx_sts.io.full    = lane_cmd_full;
    tx_sts.link.full  = link_tx_full;
    tx_sts.host.full  = host_tx_full;

    rx_sts            = '0;
    rx_sts.io.rdata   = lane_resp_rdata;
    rx_sts.io.empty   = lane_resp_empty;
    rx_sts.link.rdata = link_rx_rdata;
    rx_sts.link.empty = link_rx_empty;
    rx_sts.host.rdata = host_rx_rdata;
    rx_sts.host.empty = host_rx_empty;
  end

  assign lane_cmd_push  = tx_ctl.io.push;
  assign lane_cmd_wdata = tx_ctl.io.wdata;
  assign lane_resp_pop  = rx_ctl.io.pop;
  assign lane_flush     = tx_ctl.io.flush | rx_ctl.io.flush;

  assign link_tx_push   = tx_ctl.link.push;
  assign link_tx_wdata  = tx_ctl.link.wdata;
  assign link_tx_flush  = tx_ctl.link.flush | stop;

  assign link_rx_pop    = rx_ctl.link.pop;
  assign link_rx_flush  = rx_ctl.link.flush | stop;

  assign host_tx_push   = tx_ctl.host.push;
  assign host_tx_wdata  = tx_ctl.host.wdata;
  assign host_tx_flush  = tx_ctl.host.flush;

  assign host_rx_pop    = rx_ctl.host.pop;
  assign host_rx_flush  = rx_ctl.host.flush;

  assign _unused = &{1'b0,
                     dec.psht_tab, dec.psht_msb,
                     tx_ctl.io.pop, tx_ctl.link.pop, tx_ctl.host.pop,
                     rx_ctl.io.push, rx_ctl.io.wdata,
                     rx_ctl.link.push, rx_ctl.link.wdata,
                     rx_ctl.host.push, rx_ctl.host.wdata};

  imem #(
      .IMEM_ADDR_W(IMEM_ADDR_W),
      .IMEM_DEPTH (IMEM_DEPTH)
  ) u_imem (
      .clk        (clk),
      .fetch_en   (fetch_en),
      .fetch_addr (fetch_pc_ns),
      .fetch_rdata(fetch_insn),
      .host_re    (imem_re),
      .host_we    (imem_we),
      .host_addr  (imem_addr),
      .host_wdata (imem_wdata),
      .host_rdata (imem_rdata)
  );

  core_fetch #(
      .PC_W(IMEM_ADDR_W)
  ) u_fetch (
      .clk          (clk),
      .rst_n        (rst_n),
      .run          (run),
      .start        (start),
      .stall        (stall),
      .fetch_en     (fetch_en),
      .fetch_pc_ns  (fetch_pc_ns),
      .fetch_insn   (fetch_insn),
      .flags_ns     (flags_ns),
      .ra_ns        (ra_ns),
      .exec_insn    (exec_insn),
      .exec_insn_vld(exec_insn_vld),
      .exec_pc      (exec_pc)
  );

  core_decode u_decode (
      .exec_insn(exec_insn),
      .dec      (dec)
  );

  core_opnd u_opnd (
      .a_sel (dec.a_sel),
      .a_reg (a_rf_data),
      .b_sel (dec.b_sel),
      .b_reg (b_rf_data),
      .b_imm (dec.b_imm),
      .b_ff  (ff_rdata),
      .status(status),
      .a     (op_a),
      .b     (op_b)
  );

  core_wb u_wb (
      .exec   (exec),
      .stall  (stall),
      .wb_en  (dec.wb_en),
      .wb_sel (dec.wb_sel),
      .alu_out(alu_out),
      .exec_pc(exec_pc),
      .wb_data(wb_data),
      .rf_we  (rf_we)
  );

  core_regfile #(
      .NUM_GP(NUM_GP)
  ) u_regfile (
      .clk    (clk),
      .rst_n  (rst_n),
      .clear  (start),
      .rd_addr(dec.a_idx),
      .rd_data(a_rf_data),
      .rs_addr(dec.b_idx),
      .rs_data(b_rf_data),
      .we     (rf_we),
      .waddr  (dec.wb_idx),
      .wdata  (wb_data),
      .ra     (ra)
  );

  core_alu u_alu (
      .op   (dec.alu_op),
      .a    (op_a),
      .b    (op_b),
      .n    (dec.b_bit_idx),
      .out  (alu_out),
      .flags(alu_flags)
  );

  core_flags u_flags (
      .clk     (clk),
      .rst_n   (rst_n),
      .start   (start),
      .stall   (stall),
      .flags_ns(flags_ns),
      .flags   (flags)
  );

  core_fw u_fw (
      .exec        (exec),
      .alu_flags   (alu_flags),
      .alu_flags_we(dec.alu_flags_we),
      .flags       (flags),
      .wb_en       (dec.wb_en),
      .wb_idx      (dec.wb_idx),
      .wb_data     (wb_data),
      .ra          (ra),
      .flags_ns    (flags_ns),
      .ra_ns       (ra_ns)
  );

  core_fifos u_fifos (
      .exec    (exec),
      .ff_pop  (dec.ff_pop),
      .ff_push (dec.ff_push),
      .ff_idx  (dec.ff_idx),
      .ff_wdata(ff_wdata),
      .wb_en   (dec.wb_en),
      .wb_idx  (dec.wb_idx),
      .wb_data (wb_data),
      .ff_rdata(ff_rdata),
      .stall   (stall),
      .tx_ctl  (tx_ctl),
      .tx_sts  (tx_sts),
      .rx_ctl  (rx_ctl),
      .rx_sts  (rx_sts)
  );

  core_status #(
      .CORE_ID(CORE_ID)
  ) u_status (
      .tx_sts   (tx_sts),
      .rx_sts   (rx_sts),
      .lane_idle(lane_idle),
      .lane_err (lane_err),
      .status   (status)
  );

endmodule
