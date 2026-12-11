`default_nettype none
`ifndef OSC_DIV
`define OSC_DIV 12
`endif

// GreyMecha/Army ECP5 board wrapper for tt_um_hackin7_smolsignolemulator.
module top (
    // Optional external oscillator and active-low physical buttons (unused).
    input wire clk_ext,

    // RP2350 interconnects
    input wire host_sck, input wire host_cs_n, input wire host_mosi,
    output wire host_miso,
    input wire host_rst_n,
    inout wire [2:0] host_aux,

    // LEDs + Buttons
    input wire [4:0] btn,
    input wire btn_grey_n, input wire btn_rst_n,
    output wire [7:0] led,

    // Exposed Pins
    inout wire [7:0] pmod_j1, inout wire [7:0] pmod_j2,

    // OLED + Buzzer
    inout wire oled_scl, inout wire oled_sda, inout wire oled_dc,
    inout wire oled_cs, inout wire oled_rst, inout wire buzzer,

    // FPGA configuration flash
    output wire flash_cs_n, inout wire [3:0] flash_dq
);
    // --- Clocking ------------------------------------------------------
    // ECP5 internal oscillator: nominal frequency = 310 MHz / DIV.
    // DIV accepts integers from 2 to 128; DIV=12 gives approximately 25.83 MHz.
    // Actual frequency varies with process, voltage, and temperature.
    // nextpnr derives the clock constraint from this divider.
    wire clk;
    OSCG #(.DIV(`OSC_DIV)) oscillator (.OSC(clk));

    // --- DUT ---------------------------------------------------------
    wire [7:0] uo_out, uio_out, uio_oe;
    wire [7:0] lane_in;
`ifdef UART_RP2350
    // Test image only, no J1 jumpers required:
    //   lane 0 P0 (UART TX) -> RP2350 UART0 RX GP15 (and J1 pin 0)
    //   RP2350 UART0 TX GP14 -> lane 0 P1 (UART RX) instead of J1 pin 1
    assign lane_in = {pmod_j1[7:2], host_aux[1], pmod_j1[0]};
    assign host_aux[2] = uio_oe[0] ? uio_out[0] : 1'bz;
    // GP14 is an input: leave it undriven, rather than assigning constant Z
    // (which Yosys can propagate into the lane input before IO inference).
    assign host_aux[0] = 1'bz;
`elsif BUS_RP2350
    // Test image only: lane 0 P0..P3 <-> the display bus, which the RP2350
    // also reaches: P0 = SCLK/GP2 (C14), P1 = MOSI/GP3 (C13), P2 = DC/GP4
    // (E14), P3 = CS/GP5 (D14). Bidirectional, so the RP2350 can be either
    // peer (PIO SPI, I2C, UART, pulses). Display reset GP6 stays released.
    assign lane_in = {pmod_j1[7:4], oled_cs, oled_dc, oled_sda, oled_scl};
    assign oled_scl = uio_oe[0] ? uio_out[0] : 1'bz;
    assign oled_sda = uio_oe[1] ? uio_out[1] : 1'bz;
    assign oled_dc  = uio_oe[2] ? uio_out[2] : 1'bz;
    assign oled_cs  = uio_oe[3] ? uio_out[3] : 1'bz;
    assign host_aux = 3'bzzz;
`else
    assign lane_in = pmod_j1;
    assign host_aux = 3'bzzz;
`endif
    // SPI interface
    wire [7:0] ui_in = {5'b0, host_mosi, host_cs_n, host_sck};
    assign host_miso = uo_out[0];
    dut_adapter adapter (
        .ui_in(ui_in), .uo_out(uo_out), .uio_in(lane_in),
        .uio_out(uio_out), .uio_oe(uio_oe), .clk(clk), .rst_n(host_rst_n)
    );

    // IO Pins
    genvar i;
    generate for (i = 0; i < 8; i = i + 1) begin: gpio
        assign pmod_j1[i] = uio_oe[i] ? uio_out[i] : 1'bz;
    end endgenerate

    assign led = uo_out;

    // --- Other Wiring --------------------------------------------------
    assign pmod_j2 = 8'bzzzzzzzz;
`ifndef BUS_RP2350
    assign {oled_scl, oled_sda, oled_dc, oled_cs} = 4'bzzzz;
`endif
    assign {oled_rst, buzzer} = 2'bzz;
    assign flash_cs_n = 1'b1;
    assign flash_dq = 4'bzzzz;
endmodule
