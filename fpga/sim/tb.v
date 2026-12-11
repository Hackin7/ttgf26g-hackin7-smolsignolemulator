`timescale 1ns/1ps
`default_nettype none

module OSCG #(parameter DIV=12)(output reg OSC=0);
    // OSCG nominal 310 MHz / DIV. No ECP5 library needed for RTL simulation.
    always #(DIV * 1000.0 / 620.0) OSC = ~OSC;
endmodule

module tb;
    reg host_sck = 0, host_cs_n = 1, host_mosi = 0;
    reg host_rst_n = 0;
    wire host_miso;
    wire [7:0] led;
    tri [7:0] pmod_j1;
`ifdef DESIGN_CHIP
    // External pull-ups on J1; absent in demo tests.
    genvar p;
    generate for (p=0; p<8; p=p+1) begin: pulls
        pullup(pmod_j1[p]);
    end endgenerate
`endif
    tri [7:0] pmod_j2;
    tri [2:0] host_aux;
`ifdef UART_RP2350
    // RP2350 UART0 RX on GP15 idles high through its input pull-up.
    pullup(host_aux[2]);
    wire uart_rx = host_aux[2];
    // RP2350 UART0 TX on GP14 drives lane 0 P1.
    reg rp_uart_tx = 1;
    assign host_aux[1] = rp_uart_tx;
`endif
    tri [5:0] shared_io;
`ifdef BUS_RP2350
    // RP2350 GP2..GP5 on the display bus (shared_io[3:0] = lane P0..P3).
    // As in the hardware tests: pull-down on GP3 (SCK), pull-up on GP4 (CS).
    reg [3:0] rp_oe = 0, rp_out = 0;
    genvar b;
    generate for (b = 0; b < 4; b = b + 1) begin: rp_bus
        assign shared_io[b] = rp_oe[b] ? rp_out[b] : 1'bz;
    end endgenerate
    pulldown(shared_io[1]);
    pullup(shared_io[2]);
    wire [3:0] rp_bus_in = shared_io[3:0];
`endif
    tri [3:0] flash_dq;
    wire flash_cs_n;
    reg [4:0] btn = 5'b11111;
    reg btn_grey_n = 1, btn_rst_n = 1;
    reg [7:0] external_data = 0, external_oe = 0;
    genvar i;
    generate for (i=0; i<8; i=i+1) begin: external_gpio
        assign pmod_j1[i] = external_oe[i] ? external_data[i] : 1'bz;
    end endgenerate
    top harness (
        .clk_ext(1'b0), .btn(btn), .btn_grey_n(btn_grey_n), .btn_rst_n(btn_rst_n),
        .host_sck(host_sck), .host_cs_n(host_cs_n), .host_mosi(host_mosi),
        .host_miso(host_miso), .host_rst_n(host_rst_n), .host_aux(host_aux),
        .led(led), .pmod_j1(pmod_j1), .pmod_j2(pmod_j2),
        .oled_scl(shared_io[0]), .oled_sda(shared_io[1]), .oled_dc(shared_io[2]),
        .oled_cs(shared_io[3]), .oled_rst(shared_io[4]), .buzzer(shared_io[5]),
        .flash_cs_n(flash_cs_n), .flash_dq(flash_dq)
    );
    initial begin
        $dumpfile("../build/sim/harness.vcd");
        $dumpvars(0, tb);
    end
endmodule
