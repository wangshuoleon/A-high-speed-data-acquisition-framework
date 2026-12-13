`timescale 1ns/1ps
//=============================================================================
// adc_word_packer.v
//
//   Packs two consecutive 12/16-bit ADC samples into one 32-bit word *inside
//   the ADC clock domain*, so the clock-domain-crossing FIFO becomes a
//   symmetric 32->32 FIFO.  A symmetric FWFT FIFO is a textbook AXI4-Stream
//   source; the 16->32 ("asymmetric") FIFO is not, and the two-gate glue in
//   the original block design cannot turn it into one.
//
//   Frame rule: `enable` is the capture request (trigger_unit output).
//       * while enable = 0 the pairing phase is held at 0, so every capture
//         starts its first word on the first sample after the trigger;
//       * while enable = 1 a word is written every 2 adc_clk cycles.
//
//   Word layout:  din = { first_sample, second_sample }
//                 (first sample in bits [31:16]) which is the order that
//                 main.c already streams out over UART.
//=============================================================================
module adc_word_packer #(
    parameter integer DW = 16          // ADC sample width
) (
    input  wire            adc_clk,
    input  wire            reset,      // synchronous, active high, adc_clk domain
    input  wire [DW-1:0]   adc,        // one new sample per adc_clk
    input  wire            enable,     // capture request (level)
    output reg             wr_en,      // one adc_clk pulse per complete word
    output reg  [2*DW-1:0] din         // packed word
);

    reg          phase;                // 0 = waiting for the first sample
    reg [DW-1:0] first_s;

    always @(posedge adc_clk) begin
        if (reset) begin
            phase   <= 1'b0;
            first_s <= {DW{1'b0}};
            wr_en   <= 1'b0;
            din     <= {2*DW{1'b0}};
        end else begin
            wr_en <= 1'b0;
            if (!enable) begin
                phase <= 1'b0;                 // re-arm: next frame starts a word
            end else if (!phase) begin
                first_s <= adc;
                phase   <= 1'b1;
            end else begin
                din   <= {first_s, adc};       // first sample in the high half
                wr_en <= 1'b1;
                phase <= 1'b0;
            end
        end
    end

endmodule
