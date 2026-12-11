// SPI mode 0 slave, 16-bit words, MSB first. Runs on sclk.
module spi_slave (
    input  logic        sclk,
    input  logic        cs_n,       // active low
    input  logic        mosi,
    output logic        miso,
    input  logic        rst_n,

    // rx FIFO write side (sclk domain)
    output logic [15:0] rx_data,
    output logic        rx_wen,
    input  logic        rx_full,

    // tx FIFO read side (sclk domain)
    input  logic [15:0] tx_data,
    output logic        tx_ren,
    input  logic        tx_empty
);

// registers
logic [3:0]  bit_cnt_r;
logic [14:0] shift_r;
logic [1:0]  wcnt_r;
logic [15:0] nxt_r;
logic [15:0] tx_sh_r;
// wires
logic        cs_rst_n;
logic        word_end;
logic        tx_slot;

// --- ASSUMPTIONS ---
// -: cs_n high drops a partly received word
// -: words 0 and 1 of a transaction send zero on miso
// -: tx FIFO word must be pushed before sclk edge 16 of the prior word
// -: a word that arrives while rx_full is dropped

assign cs_rst_n = rst_n & ~cs_n;
assign word_end = (bit_cnt_r == 4'd15);
assign tx_slot  = |wcnt_r;

assign rx_data  = {shift_r, mosi};
assign rx_wen   = word_end & ~rx_full;
assign tx_ren   = word_end & tx_slot & ~tx_empty;
assign miso     = tx_sh_r[15];

// Receive and word bookkeeping
always_ff @(posedge sclk or negedge cs_rst_n) begin
  if (~cs_rst_n) begin
    bit_cnt_r <= '0;
    shift_r   <= '0;
    wcnt_r    <= '0;
    nxt_r     <= '0;
  end
  else begin
    bit_cnt_r <= bit_cnt_r + 4'd1;
    shift_r   <= {shift_r[13:0], mosi};
    if (word_end) begin
      if (wcnt_r != 2'd3) wcnt_r <= wcnt_r + 2'd1;
      nxt_r <= (tx_slot & ~tx_empty) ? tx_data : 16'h0000;
    end
  end
end

// Transmit shifter, changes on the falling edge
always_ff @(negedge sclk or negedge cs_rst_n) begin
  if (~cs_rst_n) begin
    tx_sh_r <= '0;
  end
  else begin
    if (bit_cnt_r == 4'd0) tx_sh_r <= nxt_r;
    else tx_sh_r <= {tx_sh_r[14:0], 1'b0};
  end
end

endmodule
