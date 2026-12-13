// Copyright 1986-2018 Xilinx, Inc. All Rights Reserved.
// --------------------------------------------------------------------------------
// Tool Version: Vivado v.2018.3 (win64) Build 2405991 Thu Dec  6 23:38:27 MST 2018
// Date        : Sun Dec 13 18:34:52 2026
// Host        : LAPTOP-85RG0KL6 running 64-bit major release  (build 9200)
// Command     : write_verilog -force -mode synth_stub
//               D:/daq/_eth/AXI_DMA.srcs/sources_1/bd/System/ip/System_drain_0/System_drain_0_stub.v
// Design      : System_drain_0
// Purpose     : Stub declaration of top-level module interface
// Device      : xc7z020clg484-1
// --------------------------------------------------------------------------------

// This empty module with port declaration file causes synthesis tools to infer a black box for IP.
// The synthesis directives are for Synopsys Synplify support to prevent IO buffer insertion.
// Please paste the declaration into a Verilog source file or add the file as an additional source.
(* X_CORE_INFO = "fifo_drain,Vivado 2018.3" *)
module System_drain_0(rd_clk, reset, wr_en_adc, empty, dout, tready, 
  tvalid, tdata, rd_en, draining)
/* synthesis syn_black_box black_box_pad_pin="rd_clk,reset,wr_en_adc,empty,dout[31:0],tready,tvalid,tdata[31:0],rd_en,draining" */;
  input rd_clk;
  input reset;
  input wr_en_adc;
  input empty;
  input [31:0]dout;
  input tready;
  output tvalid;
  output [31:0]tdata;
  output rd_en;
  output draining;
endmodule
