`timescale 1ns/1ps
//=============================================================================
// fifo_drain.v
//
//   AXI4-Stream source for the acquisition FIFO that gets rid of the
//   "reset defines the frame start" problem.
//
//   The old design pulsed the FIFO reset from the PS before every capture.
//   That reset is asynchronous to adc_clk, so which edge of adc_clk sees the
//   release is a lottery - and the number of samples swallowed at the head of
//   the record changed with it (simulation: +3 words or +4 words depending on
//   a 4 ns shift of the reset release).
//
//   This module never resets the FIFO between captures.  Instead it DRAINS it:
//
//     * normal mode   tvalid = ~empty, rd_en = tready & tvalid   (plain FWFT)
//     * on the falling edge of the capture request (wr_en_adc), or on reset,
//       it switches to drain mode: tvalid = 0, rd_en = ~empty, and pops every
//       word still in the FIFO out to nothing.
//
//   When the drain finishes the FIFO is empty and its pointers are back to the
//   same value, so the next capture starts its first word on the first sample
//   after the trigger - the frame start is defined by the trigger alone.
//
//   rd_en is deliberately combinational: a registered rd_en pops one cycle
//   after the beat was accepted and therefore hands the same word out twice.
//=============================================================================
module fifo_drain #(
    parameter integer DW     = 32,
    parameter integer SETTLE = 16      // cycles of stable `empty` before leaving drain
) (
    input  wire          rd_clk,
    input  wire          reset,        // rd_clk domain, active high
    input  wire          wr_en_adc,    // capture request, ADC clock domain (level)
    input  wire          empty,
    input  wire [DW-1:0] dout,
    input  wire          tready,
    output wire          tvalid,
    output wire [DW-1:0] tdata,
    output wire          rd_en,
    output reg           draining
);

    // ---- capture request into the read clock domain -------------------------
    // wr_s3 is the OLDEST sample, so the falling edge of the capture request is
    // (wr_s3 = 1, wr_s2 = 0).  Getting this backwards starts a drain exactly
    // when the capture begins, which silently eats the whole record.
    (* ASYNC_REG = "TRUE" *) reg wr_s1, wr_s2, wr_s3;
    wire wr_fall = wr_s3 & ~wr_s2;

    always @(posedge rd_clk) begin
        wr_s1 <= wr_en_adc;
        wr_s2 <= wr_s1;
        wr_s3 <= wr_s2;
    end

    // ---- drain timer --------------------------------------------------------
    reg [7:0] settle = 8'd0;

    initial draining = 1'b1;

    always @(posedge rd_clk) begin
        if (reset) begin
            draining <= 1'b1;
            settle   <= 8'd0;
        end else if (!draining) begin
            if (wr_fall) begin
                draining <= 1'b1;
                settle   <= 8'd0;
            end
        end else begin
            if (!empty)
                settle <= 8'd0;
            else if (settle >= SETTLE)
                draining <= 1'b0;
            else
                settle <= settle + 8'd1;
        end
    end

    // ---- stream ------------------------------------------------------------
    assign tdata  = dout;
    assign tvalid = ~empty & ~draining;
    assign rd_en  = draining ? ~empty : (tready & tvalid);

endmodule
