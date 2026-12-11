`default_nettype none

module tt_um_greymecha_demo (
    input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [7:0] uio_in, output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input wire ena, input wire clk, input wire rst_n
);
    reg [15:0] scratch;
    reg [7:0] gpio_out, gpio_oe;
    wire [15:0] address, write_data;
    reg [15:0] read_data;
    wire write_valid, miso;
    demo_spi_slave spi (
        .clk(clk), .rst_n(rst_n), .sclk(ui_in[0]), .cs_n(ui_in[1]),
        .mosi(ui_in[2]), .miso(miso), .address(address),
        .read_data(read_data), .write_valid(write_valid), .write_data(write_data)
    );
    always @* begin
        case (address)
            16'h0000: read_data = 16'h4754;
            16'h0001: read_data = 16'h0100;
            16'h0002: read_data = scratch;
            16'h0003: read_data = {8'b0, gpio_out};
            16'h0004: read_data = {8'b0, gpio_oe};
            16'h0005: read_data = {8'b0, uio_in};
            default: read_data = 0;
        endcase
    end
    always @(posedge clk) begin
        if (!rst_n) begin
            scratch <= 0;
            gpio_out <= 0;
            gpio_oe <= 0;
        end else if (write_valid && ena) begin
            case (address)
                16'h0002: scratch <= write_data;
                16'h0003: gpio_out <= write_data[7:0];
                16'h0004: gpio_oe <= write_data[7:0];
                default: begin end
            endcase
        end
    end
    assign uo_out = {scratch[7:1], miso};
    assign uio_out = gpio_out;
    assign uio_oe = gpio_oe;
    wire _unused = &{ui_in[7:3], 1'b0};
endmodule
