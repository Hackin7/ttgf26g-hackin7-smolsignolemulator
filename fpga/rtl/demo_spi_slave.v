`default_nettype none

// Slow mode-0 SPI, oversampled by clk. SCLK <= 1 MHz, clk >= 25 MHz.
// CS setup/hold and deselect time must each be at least 1 us.
module demo_spi_slave (
    input wire clk, input wire rst_n,
    input wire sclk, input wire cs_n, input wire mosi,
    output wire miso,
    output reg [15:0] address,
    input wire [15:0] read_data,
    output reg write_valid,
    output reg [15:0] write_data
);
    (* async_reg = "true" *) reg [2:0] sck_sync, cs_sync, mosi_sync;
    reg [5:0] bit_count;
    reg [7:0] opcode;
    reg [15:0] rx_shift, tx_shift;
    wire rising = sck_sync[2:1] == 2'b01;
    wire falling = sck_sync[2:1] == 2'b10;
    wire [15:0] received = {rx_shift[14:0], mosi_sync[2]};
    assign miso = tx_shift[15];

    always @(posedge clk) begin
        sck_sync <= {sck_sync[1:0], sclk};
        cs_sync <= {cs_sync[1:0], cs_n};
        mosi_sync <= {mosi_sync[1:0], mosi};
        write_valid <= 1'b0;
        if (!rst_n) begin
            sck_sync <= 0;
            cs_sync <= 3'b111;
            mosi_sync <= 0;
            bit_count <= 0;
            opcode <= 0;
            address <= 0;
            rx_shift <= 0;
            tx_shift <= 0;
            write_data <= 0;
        end else if (cs_sync[2]) begin
            bit_count <= 0;
            opcode <= 0;
            rx_shift <= 0;
            tx_shift <= 0;
        end else begin
            if (rising && bit_count < 56) begin
                rx_shift <= received;
                bit_count <= bit_count + 1'b1;
                if (bit_count == 7) opcode <= received[7:0];
                if (bit_count == 23) address <= received;
                if (bit_count == 39) begin
                    if (opcode == 8'h01) tx_shift <= read_data;
                    if (opcode == 8'h02) begin
                        write_data <= received;
                        write_valid <= 1'b1;
                    end
                end
            end
            // The falling edge after dummy bit 16 presents data bit 15.
            // Shift only AFTER a data bit has been sampled by the host.
            if (falling && bit_count > 40 && bit_count <= 56)
                tx_shift <= {tx_shift[14:0], 1'b0};
        end
    end
endmodule
