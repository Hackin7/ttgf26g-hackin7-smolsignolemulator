// Async FIFO: gray pointers, first-word-fall-through read.
module cdc_fifo #(
    parameter DATA_WIDTH = 16,
    parameter ADDR_WIDTH = 2
) (
    // write side
    input  logic                  wclk,
    input  logic                  wrst_n,
    input  logic                  wen,
    input  logic [DATA_WIDTH-1:0] wdata,
    output logic                  wfull,

    // read side
    input  logic                  rclk,
    input  logic                  rrst_n,
    input  logic                  ren,
    output logic [DATA_WIDTH-1:0] rdata,
    output logic                  rempty
);

localparam DEPTH = 1 << ADDR_WIDTH;

// registers
logic [DATA_WIDTH-1:0] mem_r [DEPTH];
logic [ADDR_WIDTH:0]   write_bin_ptr_r;
logic [ADDR_WIDTH:0]   write_grey_ptr_r;
logic [ADDR_WIDTH:0]   read_bin_ptr_r;
logic [ADDR_WIDTH:0]   read_grey_ptr_r;
logic [ADDR_WIDTH:0]   read_grey_write_sync1_r;
logic [ADDR_WIDTH:0]   read_grey_write_sync2_r;
logic [ADDR_WIDTH:0]   write_grey_read_sync1_r;
logic [ADDR_WIDTH:0]   write_grey_read_sync2_r;
logic                  full_r;
logic                  empty_r;
// wires
logic                  wpush;
logic                  rpop;
logic [ADDR_WIDTH:0]   write_bin_ptr_nx;
logic [ADDR_WIDTH:0]   write_grey_ptr_nx;
logic [ADDR_WIDTH:0]   read_bin_ptr_nx;
logic [ADDR_WIDTH:0]   read_grey_ptr_nx;
logic                  full_nx;
logic                  empty_nx;

// --- ASSUMPTIONS ---
// -: wrst_n and rrst_n assert together, or one side is idle
// -: a pushed word is only read after rempty drops

assign wpush    = wen & ~full_r;
assign rpop     = ren & ~empty_r;
assign write_bin_ptr_nx  = write_bin_ptr_r + {{ADDR_WIDTH{1'b0}}, wpush};
assign write_grey_ptr_nx  = (write_bin_ptr_nx >> 1) ^ write_bin_ptr_nx;
assign read_bin_ptr_nx  = read_bin_ptr_r + {{ADDR_WIDTH{1'b0}}, rpop};
assign read_grey_ptr_nx  = (read_bin_ptr_nx >> 1) ^ read_bin_ptr_nx;
generate
  if (ADDR_WIDTH == 1) begin : gen_full_aw1
    assign full_nx = (write_grey_ptr_nx == ~read_grey_write_sync2_r);
  end else begin : gen_full_awn
    assign full_nx = (write_grey_ptr_nx == {~read_grey_write_sync2_r[ADDR_WIDTH:ADDR_WIDTH-1], read_grey_write_sync2_r[ADDR_WIDTH-2:0]});
  end
endgenerate
assign empty_nx = (read_grey_ptr_nx == write_grey_read_sync2_r);

assign wfull  = full_r;
assign rempty = empty_r;
assign rdata  = mem_r[read_bin_ptr_r[ADDR_WIDTH-1:0]];

// Write domain
always_ff @(posedge wclk or negedge wrst_n) begin
  if (~wrst_n) begin
    write_bin_ptr_r <= '0;
    write_grey_ptr_r <= '0;
    read_grey_write_sync1_r <= '0;
    read_grey_write_sync2_r <= '0;
    full_r <= 1'b0;
  end
  else begin
    write_bin_ptr_r <= write_bin_ptr_nx;
    write_grey_ptr_r <= write_grey_ptr_nx;
    read_grey_write_sync1_r <= read_grey_ptr_r;
    read_grey_write_sync2_r <= read_grey_write_sync1_r;
    full_r <= full_nx;
  end
end

always_ff @(posedge wclk) begin
  if (wpush) mem_r[write_bin_ptr_r[ADDR_WIDTH-1:0]] <= wdata;
end

// Read domain
always_ff @(posedge rclk or negedge rrst_n) begin
  if (~rrst_n) begin
    read_bin_ptr_r  <= '0;
    read_grey_ptr_r  <= '0;
    write_grey_read_sync1_r  <= '0;
    write_grey_read_sync2_r  <= '0;
    empty_r <= 1'b1;
  end
  else begin
    read_bin_ptr_r  <= read_bin_ptr_nx;
    read_grey_ptr_r  <= read_grey_ptr_nx;
    write_grey_read_sync1_r  <= write_grey_ptr_r;
    write_grey_read_sync2_r  <= write_grey_read_sync1_r;
    empty_r <= empty_nx;
  end
end

endmodule
