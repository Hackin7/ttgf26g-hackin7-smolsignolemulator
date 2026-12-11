`default_nettype none
`ifndef CHIP_TOP
`define CHIP_TOP tt_um_hackin7_smolsignolemulator
`endif

module dut_adapter (
    input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [7:0] uio_in, output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input wire clk, input wire rst_n
);
`ifdef DESIGN_CHIP
    `CHIP_TOP dut (
`else
    tt_um_greymecha_demo dut (
`endif
        .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in),
        .uio_out(uio_out), .uio_oe(uio_oe),
        .ena(1'b1), .clk(clk), .rst_n(rst_n)
    );
endmodule
