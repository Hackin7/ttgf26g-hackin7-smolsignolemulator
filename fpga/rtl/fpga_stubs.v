`default_nettype none
// FPGA-only stand-ins for ASIC-only cells and macros. Never used by the ASIC
// flow; unused modules are dropped by `hierarchy -top top`.

// Metal-art GDS macro (blackbox with no ports in the ASIC flow). Yosys treats
// empty modules as blackboxes, so give it a body; it then flattens away.
module gds_art ();
    wire _fpga_stub = 1'b0;
endmodule

// GF180 7-track D latch, as instantiated by the latch IMEM under `SYNTHESIS`
// (which Yosys defines). Transparent while E is high.
module gf180mcu_fd_sc_mcu7t5v0__latq_1 (
    input  wire E,
    input  wire D,
    output reg  Q
);
    always @* if (E) Q = D;
endmodule
