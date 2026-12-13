`timescale 1ns/1ps
//////////////////////////////////////////////////////////////////////////////////
// trigger_unit.v
//
// Trigger / capture-request generator for the high-speed DAQ front end.
//
//   * runs in the ADC clock domain (clk = adc_clk), so trig_condition is a
//     clean synchronous level for the FIFO write enable;
//   * trig_condition is a LEVEL, not a pulse: it goes high on the trigger
//     event and stays high until the PS writes mode 0 (untrigger).  This is
//     how the block design uses it (wr_en) - the old "1-cycle pulse" comment
//     was wrong and made the capture length depend on chance;
//   * all registers use non-blocking assignments (the previous version mixed
//     blocking and non-blocking inside one clocked block, which is a
//     simulation/synthesis mismatch);
//   * mode/threshold are taken from sample_in directly through a 2-stage
//     synchroniser.  The previous version only updated the register when two
//     consecutive ADC samples happened to be equal, so a mode-0 write (stop)
//     could take an unbounded time to take effect - meanwhile the FIFO kept
//     filling and silently overflowed;
//   * the external hard trigger is synchronised and edge detected.
//
//   sample_in = { mode[7:0], threshold[15:0] }
//////////////////////////////////////////////////////////////////////////////////
module trigger_unit #(
    parameter integer WIDTH = 24          // 8 bit mode + 16 bit threshold
) (
    input  wire             clk,          // adc_clk
    input  wire [15:0]      adc,          // ADC data, synchronous to clk
    input  wire             reset,        // active high
    input  wire [WIDTH-1:0] sample_in,    // from PS via EMIO
    input  wire             hardtrigger,  // external trigger pin
    output reg              trig_condition
);

    localparam [7:0] MODE_UNTRIG = 8'd0,
                     MODE_GT     = 8'd1,
                     MODE_LT     = 8'd2,
                     MODE_IMM    = 8'd3,
                     MODE_HARD   = 8'd4;

    // ---- CDC of the PS controlled signals -----------------------------------
    (* ASYNC_REG = "TRUE" *) reg [WIDTH-1:0] cfg_s1, cfg_s2;
    (* ASYNC_REG = "TRUE" *) reg             htg_s1, htg_s2, htg_s3;

    wire [7:0]  mode      = cfg_s2[WIDTH-1:WIDTH-8];
    wire [15:0] threshold = cfg_s2[15:0];
    wire        htg_rise  = htg_s2 & ~htg_s3;

    always @(posedge clk) begin
        cfg_s1 <= sample_in;
        cfg_s2 <= cfg_s1;
        htg_s1 <= hardtrigger;
        htg_s2 <= htg_s1;
        htg_s3 <= htg_s2;
    end

    // ---- trigger decision ---------------------------------------------------
    always @(posedge clk) begin
        if (reset) begin
            trig_condition <= 1'b0;
        end else begin
            case (mode)
                MODE_IMM  : trig_condition <= 1'b1;                 // free run
                MODE_GT   : if (adc >  threshold) trig_condition <= 1'b1;
                MODE_LT   : if (adc <  threshold) trig_condition <= 1'b1;
                MODE_HARD : if (htg_rise)         trig_condition <= 1'b1;
                MODE_UNTRIG: trig_condition <= 1'b0;                // disarm
                default   : trig_condition <= 1'b0;
            endcase
        end
    end

endmodule
