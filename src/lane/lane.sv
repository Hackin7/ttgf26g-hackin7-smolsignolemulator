/* Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 * Four-pin sequencer, architecture spec section 6. All state is on clk.
 * A transfer asserted before an edge starts its command after that edge.
 * Samples are available during their due clock, including empty-FIFO bypass.
 * Adapted from mock/lane-concept-test with parameterized FIFO_ADDR_W for GF180 1x2.
 */
`default_nettype none
`include "common/defs.svh"

module lane #(
    parameter int FIFO_ADDR_W = 0
) (
    input logic clk, rst_n, enable, flush,
    input logic [15:0] div_int,
    input logic [7:0] div_frac,
    input logic cmd_push,
    input logic [15:0] cmd_wdata,
    output logic cmd_full,
    input logic resp_pop,
    output logic [15:0] resp_rdata,
    output logic resp_empty,
    output logic idle, err,
    input logic [3:0] pin_in,
    output logic [3:0] pin_out, pin_oe
);
    logic [3:0] sync1_r, sync2_r, previous_r;
    logic busy_r, wait_r;
    logic [1:0] pin_r, sd_r;
    logic [2:0] cond_r;
    logic [4:0] holds_r;
    logic [16:0] clocks_r;
    logic [7:0] frac_r;
    // Bit i reserves a response i enabled clocks from the current clock.
    logic [2:0] pending_r, pending_next;
    logic condition_met, wait_done, finished, launch, direct_cmd;
    logic due, overflow, cmd_empty_i, cmd_full_i, resp_empty_i, resp_full_i;
    logic cmd_write, cmd_read, resp_write, resp_read;
    logic [15:0] cmd_head, command, resp_head;
    logic [4:0] cmd_free, resp_free;
    logic [8:0] tick_sum;
    logic [16:0] tick_length;
    logic [7:0] phase;
    logic sample_order_ok;

    // This history deliberately continues while the lane is paused.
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

    always_comb begin
        case (cond_r)
            WAIT_RISE: condition_met = sync2_r[pin_r] & ~previous_r[pin_r];
            WAIT_FALL: condition_met = ~sync2_r[pin_r] & previous_r[pin_r];
            WAIT_HIGH: condition_met = sync2_r[pin_r];
            WAIT_LOW:  condition_met = ~sync2_r[pin_r];
            WAIT_EDGE: condition_met = sync2_r[pin_r] ^ previous_r[pin_r];
            default:   condition_met = 1'b0;
        endcase
    end

    assign wait_done = busy_r & wait_r & condition_met;
    assign finished = busy_r & (wait_r ? condition_met :
                                      ((clocks_r == 17'd1) & (holds_r == 5'd1)));
    assign command = cmd_empty_i ? cmd_wdata : cmd_head;

    always_comb begin
        pending_next = {1'b0, pending_r[2:1]};
        if (wait_done) begin
            if (sd_r == 2'd2) pending_next[0] = 1'b1;
            if (sd_r == 2'd3) pending_next[1] = 1'b1;
        end
        // A new command's earliest response must follow every reservation.
        case (command[15:14])
            2'd1: sample_order_ok = ~(|pending_next);
            2'd2: sample_order_ok = ~(|pending_next[2:1]);
            default: sample_order_ok = 1'b1;
        endcase
        launch = enable & ~flush & ~err & (~busy_r | finished)
                 & (~cmd_empty_i | cmd_push) & sample_order_ok;
        if (launch && !command[CMD_W]) begin
            case (command[15:14])
                2'd1: pending_next[0] = 1'b1;
                2'd2: pending_next[1] = 1'b1;
                2'd3: pending_next[2] = 1'b1;
                default: ;
            endcase
        end
    end

    assign due = enable & ~err &
                 (pending_r[0] | (wait_done & (sd_r == 2'd1)));
    // Full at the start of this clock is overflow even with a concurrent pop.
    assign overflow = due & resp_full_i;
    assign direct_cmd = launch & cmd_empty_i;
    assign cmd_write = enable & cmd_push & ~err & ~direct_cmd;
    assign cmd_read = launch & ~cmd_empty_i;
    assign cmd_full = ~err & cmd_full_i;
    assign resp_empty = resp_empty_i & ~due & ~err;
    assign resp_rdata = !resp_empty_i ? resp_head :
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
        .DATA_WIDTH(16),
        .ADDR_WIDTH(FIFO_ADDR_W)
    ) u_resp (
        .clk(clk), .rst_n(rst_n), .flush(flush),
        .push(resp_write), .wdata({12'b0, sync2_r}), .full(resp_full_i),
        .pop(resp_read), .rdata(resp_head), .empty(resp_empty_i), .free(resp_free)
    );

    assign phase = (!busy_r | wait_done) ? 8'd0 : frac_r;
    assign tick_sum = {1'b0, phase} + {1'b0, div_frac};
    assign tick_length = (div_int == 16'd0) ? 17'd65536 :
                         {1'b0, div_int} + {16'd0, tick_sum[8]};

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            busy_r <= 1'b0;
            wait_r <= 1'b0;
            pin_r <= '0;
            cond_r <= '0;
            sd_r <= '0;
            holds_r <= '0;
            clocks_r <= '0;
            frac_r <= '0;
            pending_r <= '0;
            pin_out <= '0;
            pin_oe <= '0;
            err <= 1'b0;
        end else if (flush || overflow) begin
            busy_r <= 1'b0;
            wait_r <= 1'b0;
            pending_r <= '0;
            frac_r <= '0;
            pin_out <= '0;
            pin_oe <= '0;
            err <= !flush;
        end else if (enable && !err) begin
            pending_r <= pending_next;
            if (finished) busy_r <= 1'b0;
            if (wait_done) frac_r <= '0;
            if (busy_r && !wait_r && !finished) begin
                if (clocks_r > 17'd1) clocks_r <= clocks_r - 17'd1;
                else begin
                    holds_r <= holds_r - 5'd1;
                    clocks_r <= tick_length;
                    frac_r <= (div_int == 0) ? 8'd0 : tick_sum[7:0];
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
                clocks_r <= (command[12:8] == 0) ? 17'd1 : tick_length;
                if (!command[CMD_W] && command[12:8] != 0)
                    frac_r <= (div_int == 0) ? 8'd0 : tick_sum[7:0];
                else if (!busy_r) frac_r <= '0;
            end
        end
    end

    wire _unused = &{1'b0, cmd_free, resp_free, command[13]};
endmodule
