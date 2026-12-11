/*
 * Copyright (c) 2026 nuslayschips
 * SPDX-License-Identifier: Apache-2.0
 *
 * Single-core shrunk SPI command parser and host control registers on clk.
 * Adapted from nuslayschips spi_interface.sv for 1x2 GF180 utilization test.
 */

`default_nettype none

module spi_interface #(
    parameter int IMEM_ADDR_W = 4,
    parameter int BURST_CNT_W = 8
) (
    input  logic                   clk,
    input  logic                   rst_n,
    input  logic                   cs_n,       // raw pin, synchronised here

    // rx FIFO read side
    input  logic [15:0]            rx_data,
    input  logic                   rx_empty,
    output logic                   rx_ren,

    // tx FIFO write side
    output logic [15:0]            tx_data,
    output logic                   tx_wen,
    input  logic                   tx_full,
    output logic                   tx_rst_n,   // low while cs_n is high: flushes tx

    // IROM burst access: 1-cycle sync read
    output logic                   imem_re,
    output logic                   imem_we,
    output logic [IMEM_ADDR_W-1:0] imem_addr,
    output logic [15:0]            imem_wdata,
    input  logic [15:0]            imem_rdata,

    // Core 0 host FIFOs (h2c = host->core, c2h = core->host)
    output logic                   core0_fifo_flush,
    input  logic [4:0]             core0_h2c_free,
    input  logic                   core0_h2c_full,
    output logic                   core0_h2c_push,
    output logic [15:0]            core0_h2c_wdata,
    input  logic [4:0]             core0_c2h_free,
    input  logic                   core0_c2h_empty,
    output logic                   core0_c2h_pop,
    input  logic [15:0]            core0_c2h_rdata,

    // Core control
    output logic                   core0_run,
    output logic                   core0_start,
    output logic                   core0_stop,

    // Lane 0 divider configuration (atomic host writes, idle lane only)
    input  logic                   lane0_idle,
    output logic [15:0]            lane0_div_int,
    output logic [7:0]             lane0_div_frac
);

localparam [15:0] CMD_HBEAT        = 16'h0001;
localparam [15:0] CMD_ECHO         = 16'h0002;

localparam [15:0] CMD_IROM_RD      = 16'h0010;
localparam [15:0] CMD_IROM_WR      = 16'h0011;
localparam [15:0] CMD_L0_CLKDIV    = 16'h0014;

localparam [15:0] CMD_C0_FF_FLUSH  = 16'h0016;
localparam [15:0] CMD_C0_FF_ST_IN  = 16'h0018;
localparam [15:0] CMD_C0_FF_ST_OUT = 16'h0019;
localparam [15:0] CMD_C0_FF_PUSH   = 16'h001A;
localparam [15:0] CMD_C0_FF_POP    = 16'h001B;

localparam [15:0] CMD_C0_START     = 16'h0020;
localparam [15:0] CMD_C0_STOP      = 16'h0021;

typedef enum logic [3:0] {
    STATE_IDLE,
    STATE_ECHO,
    STATE_BURST_ADDR,
    STATE_BURST_SIZE,
    STATE_BURST_WR,
    STATE_IROM_RD_REQ,
    STATE_IROM_RD_PUSH,
    STATE_FIFO_SIZE,
    STATE_FIFO_PUSH,
    STATE_FIFO_POP,
    STATE_DIV_INT,
    STATE_DIV_FRAC
} state_t;

// registers
state_t                   state_r;
logic                     cs_s1_r;
logic                     cs_s2_r;
logic                     cs_s3_r;
logic                     cs_s4_r;
logic                     cs_s5_r;
logic                     end_r;
logic                     txr_r;

logic                     is_write_r;
logic [IMEM_ADDR_W-1:0]   addr_r;
logic [BURST_CNT_W-1:0]   cnt_r;

logic                     core0_run_r;
logic [15:0]              div_int_pending_r;

// wires
logic                     cs_end;
logic                     in_rd_burst;
logic                     _unused;

assign cs_end      = cs_s4_r & ~cs_s5_r;
assign tx_rst_n    = txr_r;
assign in_rd_burst = (state_r == STATE_IROM_RD_REQ)
                   | (state_r == STATE_IROM_RD_PUSH)
                   | (state_r == STATE_FIFO_POP);

assign core0_run       = core0_run_r;
assign imem_addr       = addr_r;
assign imem_wdata      = rx_data;
assign core0_h2c_wdata = rx_data;
assign _unused         = 1'b0;

// Combinational decode and datapath outputs
always_comb begin
  rx_ren           = 1'b0;
  tx_wen           = 1'b0;
  tx_data          = 16'h0000;

  imem_re          = 1'b0;
  imem_we          = 1'b0;

  core0_fifo_flush = 1'b0;
  core0_h2c_push   = 1'b0;
  core0_c2h_pop    = 1'b0;

  core0_start      = 1'b0;
  core0_stop       = 1'b0;

  case (state_r)
    STATE_IDLE: begin
      rx_ren = ~rx_empty & ~tx_full;
      if (rx_ren) begin
        case (rx_data)
          CMD_HBEAT: begin
            tx_wen  = 1'b1;
            tx_data = 16'hFFFF;
          end
          CMD_ECHO: begin
            tx_wen  = 1'b1;
            tx_data = 16'h0000;
          end
          CMD_C0_FF_FLUSH: core0_fifo_flush = 1'b1;
          CMD_C0_FF_ST_IN: begin
            tx_wen  = 1'b1;
            tx_data = {11'b0, core0_h2c_free};
          end
          CMD_C0_FF_ST_OUT: begin
            tx_wen  = 1'b1;
            tx_data = {11'b0, core0_c2h_free};
          end
          CMD_C0_START: core0_start = 1'b1;
          CMD_C0_STOP:  core0_stop  = 1'b1;
          default: ;
        endcase
      end
    end

    STATE_ECHO: begin
      rx_ren = ~rx_empty & ~tx_full;
      if (rx_ren) begin
        tx_wen  = 1'b1;
        tx_data = rx_data;
      end
    end

    STATE_BURST_ADDR,
    STATE_BURST_SIZE,
    STATE_FIFO_SIZE,
    STATE_DIV_INT,
    STATE_DIV_FRAC: begin
      rx_ren = ~rx_empty;
    end

    STATE_BURST_WR: begin
      rx_ren = ~rx_empty;
      if (rx_ren) imem_we = 1'b1;
    end

    STATE_IROM_RD_REQ: begin
      if (txr_r & ~end_r) imem_re = 1'b1;
    end

    STATE_IROM_RD_PUSH: begin
      if (txr_r & ~end_r & ~tx_full) begin
        tx_wen  = 1'b1;
        tx_data = imem_rdata;
      end
    end

    STATE_FIFO_PUSH: begin
      rx_ren = ~rx_empty;
      if (rx_ren) core0_h2c_push = ~core0_h2c_full;
    end

    STATE_FIFO_POP: begin
      if (txr_r & ~end_r & ~tx_full) begin
        tx_wen        = 1'b1;
        core0_c2h_pop = ~core0_c2h_empty;
        tx_data       = core0_c2h_empty ? 16'h0000 : core0_c2h_rdata;
      end
    end

    default: ;
  endcase
end

// CS synchroniser, flush and end-of-transaction tracking
always_ff @(posedge clk or negedge rst_n) begin
  if (~rst_n) begin
    cs_s1_r <= 1'b1;
    cs_s2_r <= 1'b1;
    cs_s3_r <= 1'b1;
    cs_s4_r <= 1'b1;
    cs_s5_r <= 1'b1;
    txr_r   <= 1'b0;
    end_r   <= 1'b0;
  end
  else begin
    cs_s1_r <= cs_n;
    cs_s2_r <= cs_s1_r;
    cs_s3_r <= cs_s2_r;
    cs_s4_r <= cs_s3_r;
    cs_s5_r <= cs_s4_r;
    txr_r   <= ~cs_s2_r;
    if (cs_end) end_r <= 1'b1;
    else if (rx_empty) end_r <= 1'b0;
  end
end

// State and control registers
always_ff @(posedge clk or negedge rst_n) begin
  if (~rst_n) begin
    state_r     <= STATE_IDLE;
    is_write_r  <= 1'b0;
    addr_r      <= '0;
    cnt_r             <= '0;
    core0_run_r       <= 1'b0;
    div_int_pending_r <= 16'd1;
    lane0_div_int     <= 16'd1;
    lane0_div_frac    <= 8'd0;
  end
  else begin
    case (state_r)
      STATE_IDLE: begin
        if (rx_ren) begin
          case (rx_data)
            CMD_ECHO: state_r <= STATE_ECHO;

            CMD_IROM_RD: begin
              is_write_r <= 1'b0;
              state_r    <= STATE_BURST_ADDR;
            end
            CMD_IROM_WR: begin
              is_write_r <= 1'b1;
              state_r    <= STATE_BURST_ADDR;
            end

            CMD_C0_FF_PUSH: begin
              is_write_r <= 1'b1;
              state_r    <= STATE_FIFO_SIZE;
            end
            CMD_C0_FF_POP: begin
              is_write_r <= 1'b0;
              state_r    <= STATE_FIFO_SIZE;
            end

            CMD_C0_START: core0_run_r <= 1'b1;
            CMD_C0_STOP:  core0_run_r <= 1'b0;

            CMD_L0_CLKDIV: state_r <= STATE_DIV_INT;

            default: ;
          endcase
        end
      end

      STATE_ECHO: begin
        if (rx_ren) state_r <= STATE_IDLE;
      end

      STATE_BURST_ADDR: begin
        if (rx_ren) begin
          addr_r  <= rx_data[IMEM_ADDR_W-1:0];
          state_r <= STATE_BURST_SIZE;
        end
      end

      STATE_BURST_SIZE: begin
        if (rx_ren) begin
          cnt_r <= rx_data[BURST_CNT_W-1:0];
          if (rx_data[BURST_CNT_W-1:0] == '0) state_r <= STATE_IDLE;
          else if (is_write_r)                state_r <= STATE_BURST_WR;
          else                                state_r <= STATE_IROM_RD_REQ;
        end
      end

      STATE_BURST_WR: begin
        if (rx_ren) begin
          addr_r <= addr_r + {{(IMEM_ADDR_W-1){1'b0}}, 1'b1};
          cnt_r  <= cnt_r - {{(BURST_CNT_W-1){1'b0}}, 1'b1};
          if (cnt_r == {{(BURST_CNT_W-1){1'b0}}, 1'b1}) state_r <= STATE_IDLE;
        end
      end

      STATE_IROM_RD_REQ: begin
        if (txr_r & ~end_r) state_r <= STATE_IROM_RD_PUSH;
      end

      STATE_IROM_RD_PUSH: begin
        if (txr_r & ~end_r & ~tx_full) begin
          addr_r <= addr_r + {{(IMEM_ADDR_W-1){1'b0}}, 1'b1};
          cnt_r  <= cnt_r - {{(BURST_CNT_W-1){1'b0}}, 1'b1};
          if (cnt_r == {{(BURST_CNT_W-1){1'b0}}, 1'b1}) state_r <= STATE_IDLE;
          else                                          state_r <= STATE_IROM_RD_REQ;
        end
      end

      STATE_FIFO_SIZE: begin
        if (rx_ren) begin
          cnt_r <= rx_data[BURST_CNT_W-1:0];
          if (rx_data[BURST_CNT_W-1:0] == '0) state_r <= STATE_IDLE;
          else if (is_write_r)                state_r <= STATE_FIFO_PUSH;
          else                                state_r <= STATE_FIFO_POP;
        end
      end

      STATE_FIFO_PUSH: begin
        if (rx_ren) begin
          cnt_r <= cnt_r - {{(BURST_CNT_W-1){1'b0}}, 1'b1};
          if (cnt_r == {{(BURST_CNT_W-1){1'b0}}, 1'b1}) state_r <= STATE_IDLE;
        end
      end

      STATE_FIFO_POP: begin
        if (txr_r & ~end_r & ~tx_full) begin
          cnt_r <= cnt_r - {{(BURST_CNT_W-1){1'b0}}, 1'b1};
          if (cnt_r == {{(BURST_CNT_W-1){1'b0}}, 1'b1}) state_r <= STATE_IDLE;
        end
      end

      STATE_DIV_INT: begin
        if (rx_ren) begin
          div_int_pending_r <= rx_data;
          state_r <= STATE_DIV_FRAC;
        end
      end

      STATE_DIV_FRAC: begin
        if (rx_ren) begin
          if (lane0_idle) begin
            lane0_div_int  <= div_int_pending_r;
            lane0_div_frac <= rx_data[7:0];
          end
          state_r <= STATE_IDLE;
        end
      end

      default: state_r <= STATE_IDLE;
    endcase

    if (end_r & (rx_empty | in_rd_burst)) state_r <= STATE_IDLE;
  end
end

endmodule
