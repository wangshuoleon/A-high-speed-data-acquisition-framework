// Copyright 1986-2018 Xilinx, Inc. All Rights Reserved.
// --------------------------------------------------------------------------------
// Tool Version: Vivado v.2018.3 (win64) Build 2405991 Thu Dec  6 23:38:27 MST 2018
// Date        : Sun Dec 13 18:34:52 2026
// Host        : LAPTOP-85RG0KL6 running 64-bit major release  (build 9200)
// Command     : write_verilog -force -mode synth_stub
//               D:/daq/_eth/AXI_DMA.srcs/sources_1/bd/System/ip/System_packer_0/System_packer_0_stub.v
// Design      : System_packer_0
// Purpose     : Stub declaration of top-level module interface
// Device      : xc7z020clg484-1
// --------------------------------------------------------------------------------

// This empty module with port declaration file causes synthesis tools to infer a black box for IP.
// The synthesis directives are for Synopsys Synplify support to prevent IO buffer insertion.
// Please paste the declaration into a Verilog source file or add the file as an additional source.
(* X_CORE_INFO = "adc_word_packer,Vivado 2018.3" *)
module System_packer_0(adc_clk, reset, adc, enable, wr_en, din)
/* synthesis syn_black_box black_box_pad_pin="adc_clk,reset,adc[15:0],enable,wr_en,din[31:0]" */;
  input adc_clk;
  input reset;
  input [15:0]adc;
  input enable;
  output wr_en;
  output [31:0]din;
endmodule
