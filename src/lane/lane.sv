/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * Timed 4-pin lane for GF180 1x2 prototype (adapted from mock/lane-concept-test):
 * - 12-bit integer clock divider (div_int=0 -> 4096 clocks/tick)
 * - 4-bit response FIFO (zero-extended to 16 bits on read)
 * - Depth-1 command/response FIFOs with empty bypass
 */
`default_nettype none

`include "common/defs.svh"

module lane #(
    parameter int FIFO_ADDR_W = 0,
    parameter int DIV_W       = 12
) (
    input  logic              clk,
    input  logic              rst_n,
    input  logic              enable,
    input  logic              flush,
    input  logic [DIV_W-1:0]  div_int,

    input  logic              cmd_push,
    input  logic [15:0]       cmd_wdata,
    output logic              cmd_full,

    input  logic              resp_pop,
    output logic [15:0]       resp_rdata,
    output logic              resp_empty,

    output logic              idle,
    output logic              err,

    input  logic [3:0]        pin_in,
    output logic [3:0]        pin_out,
    output logic [3:0]        pin_oe
);

    // Input synchroniser and one-clock edge history.
    logic [3:0] sync1_r, sync2_r, previous_r;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sync1_r <= '0;
            sync2_r <= '0;
            previous_r <= '0;
        end else begin
            sync1_r <= pin_in;
            sync2_r <= sync1_r;
            previous_r <= sync2_r;
        end
    end

    // Active command and timing state.
    logic busy_r, wait_r;
    logic [1:0] pin_r;
    logic [2:0] cond_r;
    logic [1:0] sd_r;
    logic [4:0] holds_r;
    logic [DIV_W:0] clocks_r;
    // Bit i reserves a response due i+1 clocks from now.
    logic [2:0] pending_r, pending_next;

    // Queue interfaces and combinational next-step signals.
    logic [15:0] cmd_head, command;
    logic [3:0]  resp_head;
    logic cmd_empty_i, cmd_full_i, resp_empty_i, resp_full_i;
    logic [4:0] cmd_free, resp_free;
    logic condition_met, wait_done, finished;
    logic sample_order_ok, can_start, command_ready, launch;
    logic due, overflow;
    logic direct_cmd, cmd_write, cmd_read, resp_write, resp_read;
    logic [DIV_W:0] tick_length;

    always_comb begin
        case (cond_r)
            3'd0: condition_met = ~sync2_r[pin_r];
            3'd1: condition_met = sync2_r[pin_r];
            3'd2: condition_met = ~previous_r[pin_r] & sync2_r[pin_r];
            3'd3: condition_met = previous_r[pin_r] & ~sync2_r[pin_r];
            3'd4: condition_met = previous_r[pin_r] ^ sync2_r[pin_r];
            default: condition_met = 1'b0;
        endcase
    end

    assign wait_done = busy_r & wait_r & condition_met;
    assign finished = busy_r & (wait_r ? condition_met :
                                      ((clocks_r == {{DIV_W{1'b0}}, 1'b1}) & (holds_r == 5'd1)));
    assign command = cmd_empty_i ? cmd_wdata : cmd_head;

    always_comb begin
        pending_next = {1'b0, pending_r[2:1]};
        if (wait_done && sd_r >= 2'd2) pending_next[sd_r - 2'd2] = 1'b1;
        case (command[15:14])
            2'd1: sample_order_ok = ~(|pending_next);
            2'd2: sample_order_ok = ~(|pending_next[2:1]);
            default: sample_order_ok = 1'b1;
        endcase
        can_start = (~busy_r | finished) & (command[CMD_W] | sample_order_ok);
        command_ready = ~cmd_empty_i | cmd_push;
        launch = enable & ~err & command_ready & can_start;
        if (launch && !command[CMD_W] && command[15:14] != 2'd0)
            pending_next[command[15:14] - 2'd1] = 1'b1;
    end

    assign due = enable & ~err &
                 (pending_r[0] | (wait_done & (sd_r == 2'd1)));
    assign overflow = due & resp_full_i;
    assign direct_cmd = launch & cmd_empty_i;
    assign cmd_write = enable & cmd_push & ~err & ~direct_cmd;
    assign cmd_read = launch & ~cmd_empty_i;
    assign cmd_full = ~err & cmd_full_i;
    assign resp_empty = resp_empty_i & ~due & ~err;
    assign resp_rdata = !resp_empty_i ? {12'b0, resp_head} :
                        err ? RESP_OVERFLOW_WORD : {12'b0, sync2_r};
    assign resp_write = due & ~resp_full_i & ~(resp_empty_i & resp_pop);
    assign resp_read = enable & resp_pop & ~resp_empty_i;
    assign idle = ~busy_r & cmd_empty_i & ~(|pending_r);

    sync_fifo #(
        .DATA_WIDTH(16),
        .ADDR_WIDTH(FIFO_ADDR_W)
    ) u_cmd (
        .clk(clk), .rst_n(rst_n), .flush(flush | overflow),
        .push(cmd_write), .wdata(cmd_wdata), .full(cmd_full_i),
        .pop(cmd_read), .rdata(cmd_head), .empty(cmd_empty_i), .free(cmd_free)
    );
    sync_fifo #(
        .DATA_WIDTH(4),
        .ADDR_WIDTH(FIFO_ADDR_W)
    ) u_resp (
        .clk(clk), .rst_n(rst_n), .flush(flush),
        .push(resp_write), .wdata(sync2_r), .full(resp_full_i),
        .pop(resp_read), .rdata(resp_head), .empty(resp_empty_i), .free(resp_free)
    );

    assign tick_length = (div_int == {DIV_W{1'b0}}) ? {1'b1, {DIV_W{1'b0}}} :
                         {1'b0, div_int};

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            busy_r <= 1'b0;
            wait_r <= 1'b0;
            pin_r <= '0;
            cond_r <= '0;
            sd_r <= '0;
            holds_r <= '0;
            clocks_r <= '0;
            pending_r <= '0;
            pin_out <= '0;
            pin_oe <= '0;
            err <= 1'b0;
        end else if (flush || overflow) begin
            busy_r <= 1'b0;
            wait_r <= 1'b0;
            pending_r <= '0;
            pin_out <= '0;
            pin_oe <= '0;
            err <= !flush;
        end else if (enable && !err) begin
            pending_r <= pending_next;
            if (finished) busy_r <= 1'b0;
            if (busy_r && !wait_r && !finished) begin
                if (clocks_r > {{DIV_W{1'b0}}, 1'b1}) clocks_r <= clocks_r - {{DIV_W{1'b0}}, 1'b1};
                else begin
                    holds_r <= holds_r - 5'd1;
                    clocks_r <= tick_length;
                end
            end
            if (launch) begin
                busy_r <= 1'b1;
                wait_r <= command[CMD_W];
                pin_r <= command[9:8];
                cond_r <= command[12:10];
                sd_r <= command[15:14];
                pin_out <= command[3:0];
                pin_oe <= command[7:4];
                holds_r <= (command[12:8] == 0) ? 5'd1 : command[12:8];
                clocks_r <= (command[12:8] == 0) ? {{DIV_W{1'b0}}, 1'b1} : tick_length;
            end
        end
    end

    wire _unused = &{1'b0, cmd_free, resp_free, command[13]};
endmodule
