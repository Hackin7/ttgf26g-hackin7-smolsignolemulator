<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This project is a 640×480 @ 60 Hz VGA Playground starter design compatible with the TinyVGA PMOD (`uo_out = {hsync, B0, G0, R0, vsync, B1, G1, R1}`) and [vga-playground.com](https://vga-playground.com).

An `hvsync_generator` module produces standard 640×480 @ 60 Hz negative-polarity `HSYNC` and `VSYNC` pulses from a `25.175 MHz` pixel clock, and drives four selectable 6-bit RGB (`RGB222`) animated demo patterns.

## How to test

Connect a TinyVGA PMOD to the dedicated output header (`uo[7:0]`), clock the design at `25.175 MHz`, and release reset (`rst_n = 1`):

- `ui[1:0]` selects the pattern (`00`: animated XOR plasma, `01`: scrolling color bars, `10`: moving checkerboard, `11`: 64-color RGB palette).
- `ui[2]` pauses animation when high.

## External hardware

- TinyVGA PMOD connected to `uo[7:0]` and a VGA display.
