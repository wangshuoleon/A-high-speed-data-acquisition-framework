-- Copyright 1986-2018 Xilinx, Inc. All Rights Reserved.
-- --------------------------------------------------------------------------------
-- Tool Version: Vivado v.2018.3 (win64) Build 2405991 Thu Dec  6 23:38:27 MST 2018
-- Date        : Sun Dec 13 18:34:52 2026
-- Host        : LAPTOP-85RG0KL6 running 64-bit major release  (build 9200)
-- Command     : write_vhdl -force -mode synth_stub
--               D:/daq/_eth/AXI_DMA.srcs/sources_1/bd/System/ip/System_drain_0/System_drain_0_stub.vhdl
-- Design      : System_drain_0
-- Purpose     : Stub declaration of top-level module interface
-- Device      : xc7z020clg484-1
-- --------------------------------------------------------------------------------
library IEEE;
use IEEE.STD_LOGIC_1164.ALL;

entity System_drain_0 is
  Port ( 
    rd_clk : in STD_LOGIC;
    reset : in STD_LOGIC;
    wr_en_adc : in STD_LOGIC;
    empty : in STD_LOGIC;
    dout : in STD_LOGIC_VECTOR ( 31 downto 0 );
    tready : in STD_LOGIC;
    tvalid : out STD_LOGIC;
    tdata : out STD_LOGIC_VECTOR ( 31 downto 0 );
    rd_en : out STD_LOGIC;
    draining : out STD_LOGIC
  );

end System_drain_0;

architecture stub of System_drain_0 is
attribute syn_black_box : boolean;
attribute black_box_pad_pin : string;
attribute syn_black_box of stub : architecture is true;
attribute black_box_pad_pin of stub : architecture is "rd_clk,reset,wr_en_adc,empty,dout[31:0],tready,tvalid,tdata[31:0],rd_en,draining";
attribute X_CORE_INFO : string;
attribute X_CORE_INFO of stub : architecture is "fifo_drain,Vivado 2018.3";
begin
end;
