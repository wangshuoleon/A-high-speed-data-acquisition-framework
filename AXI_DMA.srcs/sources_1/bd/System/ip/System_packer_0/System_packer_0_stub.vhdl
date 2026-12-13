-- Copyright 1986-2018 Xilinx, Inc. All Rights Reserved.
-- --------------------------------------------------------------------------------
-- Tool Version: Vivado v.2018.3 (win64) Build 2405991 Thu Dec  6 23:38:27 MST 2018
-- Date        : Sun Dec 13 18:34:52 2026
-- Host        : LAPTOP-85RG0KL6 running 64-bit major release  (build 9200)
-- Command     : write_vhdl -force -mode synth_stub
--               D:/daq/_eth/AXI_DMA.srcs/sources_1/bd/System/ip/System_packer_0/System_packer_0_stub.vhdl
-- Design      : System_packer_0
-- Purpose     : Stub declaration of top-level module interface
-- Device      : xc7z020clg484-1
-- --------------------------------------------------------------------------------
library IEEE;
use IEEE.STD_LOGIC_1164.ALL;

entity System_packer_0 is
  Port ( 
    adc_clk : in STD_LOGIC;
    reset : in STD_LOGIC;
    adc : in STD_LOGIC_VECTOR ( 15 downto 0 );
    enable : in STD_LOGIC;
    wr_en : out STD_LOGIC;
    din : out STD_LOGIC_VECTOR ( 31 downto 0 )
  );

end System_packer_0;

architecture stub of System_packer_0 is
attribute syn_black_box : boolean;
attribute black_box_pad_pin : string;
attribute syn_black_box of stub : architecture is true;
attribute black_box_pad_pin of stub : architecture is "adc_clk,reset,adc[15:0],enable,wr_en,din[31:0]";
attribute X_CORE_INFO : string;
attribute X_CORE_INFO of stub : architecture is "adc_word_packer,Vivado 2018.3";
begin
end;
