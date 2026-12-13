`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company: 
// Engineer: 
// 
// Create Date: 2025/08/15 02:24:24
// Design Name: 
// Module Name: top
// Project Name: 
// Target Devices: 
// Tool Versions: 
// Description: 
// 
// Dependencies: 
// 
// Revision:
// Revision 0.01 - File Created
// Additional Comments:
//   RGMII PHY (RTL8211) sits on the PL side, so GEM0 is routed through EMIO and
//   converted GMII->RGMII by gmii_to_rgmii_0 inside the block design.  The MDIO
//   pad is bidirectional: the IP exposes the usual o/t/i triplet and the
//   tri-state buffer lives here, so the top level stays a plain IOBUF.
//////////////////////////////////////////////////////////////////////////////////


module top(
    input  wire [11:0] adc,
    output wire adc_clk,
    output wire tx,
    input  wire rx,
    input  wire hardtrigger,
    // RGMII PHY
    output wire [3:0] RGMII_0_td,
    output wire       RGMII_0_txc,
    output wire       RGMII_0_tx_ctl,
    input  wire [3:0] RGMII_0_rd,
    input  wire       RGMII_0_rxc,
    input  wire       RGMII_0_rx_ctl,
    // MDIO
    output wire       MDIO_PHY_0_mdc,
    inout  wire       MDIO_PHY_0_mdio_io
    );

  wire [3:0]  dummy_bits;
  wire        mdio_o;
  wire        mdio_t;
  wire        mdio_i;

  assign dummy_bits = 4'h0;

  // MDIO pad: t = 1 releases the line (PHY drives), t = 0 drives our data out
  assign MDIO_PHY_0_mdio_io = mdio_t ? 1'bz : mdio_o;
  assign mdio_i             = MDIO_PHY_0_mdio_io;

  //instantiate the ps core
  System_wrapper zynq_u(
    .din_0({dummy_bits,adc}),
    .adc_clk(adc_clk),
    .UART_0_0_rxd(rx),
    .UART_0_0_txd(tx),
    .hardtrigger_0(hardtrigger),
    .RGMII_0_td(RGMII_0_td),
    .RGMII_0_txc(RGMII_0_txc),
    .RGMII_0_tx_ctl(RGMII_0_tx_ctl),
    .RGMII_0_rd(RGMII_0_rd),
    .RGMII_0_rxc(RGMII_0_rxc),
    .RGMII_0_rx_ctl(RGMII_0_rx_ctl),
    .MDIO_PHY_0_mdc(MDIO_PHY_0_mdc),
    .MDIO_PHY_0_mdio_o(mdio_o),
    .MDIO_PHY_0_mdio_t(mdio_t),
    .MDIO_PHY_0_mdio_i(mdio_i)
  );

endmodule
