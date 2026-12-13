set_property IOSTANDARD LVCMOS33 [get_ports adc_clk]
set_property PACKAGE_PIN AA19 [get_ports adc_clk]

set_property IOSTANDARD LVCMOS33 [get_ports {adc[7]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[6]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[5]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[4]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[2]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[1]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[0]}]



# Global setting for all unused pins

set_property IOSTANDARD LVCMOS33 [get_ports rx]
set_property IOSTANDARD LVCMOS33 [get_ports tx]
set_property PACKAGE_PIN M17 [get_ports rx]
set_property PACKAGE_PIN L17 [get_ports tx]
set_property PACKAGE_PIN Y21 [get_ports {adc[7]}]
set_property PACKAGE_PIN AB22 [get_ports {adc[5]}]
set_property PACKAGE_PIN AA21 [get_ports {adc[4]}]
set_property PACKAGE_PIN AB21 [get_ports {adc[3]}]
set_property PACKAGE_PIN AB20 [get_ports {adc[2]}]
set_property PACKAGE_PIN AB19 [get_ports {adc[1]}]
set_property PACKAGE_PIN Y19 [get_ports {adc[0]}]

set_property IOSTANDARD LVCMOS33 [get_ports {adc[11]}]
set_property PACKAGE_PIN U22 [get_ports {adc[11]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[10]}]
set_property PACKAGE_PIN V22 [get_ports {adc[10]}]
set_property PACKAGE_PIN W22 [get_ports {adc[9]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[9]}]
set_property PACKAGE_PIN Y20 [get_ports {adc[8]}]
set_property IOSTANDARD LVCMOS33 [get_ports {adc[8]}]

set_property PACKAGE_PIN AA22 [get_ports {adc[6]}]

set_property PACKAGE_PIN G15 [get_ports hardtrigger]
set_property IOSTANDARD LVCMOS33 [get_ports hardtrigger]
set_property SLEW FAST [get_ports adc_clk]
set_property DRIVE 8 [get_ports adc_clk]






set_property PULLDOWN true [get_ports hardtrigger]

# NOTE: the repo used to constrain a 'dedicated_clk' port that this top level
# does not have (it lives on an older board revision).  XDC files may not use
# 'if', so the two lines were dropped instead of guarded.

################################################################################
# Gigabit Ethernet: GEM0 routed over EMIO -> GMII-to-RGMII -> RTL8211 (Smart ZYNQ)
#   PS  : ENET0 = EMIO, MDIO = EMIO, FCLK_CLK2 = 200 MHz (gmii_to_rgmii refclk)
#   PL  : gmii_to_rgmii_0 ("shared logic in core"), MDIO pad tri-stated in top.v
################################################################################

# ---- MDIO -------------------------------------------------------------------
set_property IOSTANDARD LVCMOS33 [get_ports MDIO_PHY_0_mdc]
set_property PACKAGE_PIN G21     [get_ports MDIO_PHY_0_mdc]

set_property IOSTANDARD LVCMOS33 [get_ports MDIO_PHY_0_mdio_io]
set_property PACKAGE_PIN H22     [get_ports MDIO_PHY_0_mdio_io]
set_property PULLUP true         [get_ports MDIO_PHY_0_mdio_io]

# ---- RGMII transmit ---------------------------------------------------------
set_property IOSTANDARD LVCMOS33 [get_ports {RGMII_0_td[*]}]
set_property SLEW FAST           [get_ports {RGMII_0_td[*]}]
set_property PACKAGE_PIN E21     [get_ports {RGMII_0_td[0]}]
set_property PACKAGE_PIN F21     [get_ports {RGMII_0_td[1]}]
set_property PACKAGE_PIN F22     [get_ports {RGMII_0_td[2]}]
set_property PACKAGE_PIN G20     [get_ports {RGMII_0_td[3]}]

set_property IOSTANDARD LVCMOS33 [get_ports RGMII_0_txc]
set_property SLEW FAST           [get_ports RGMII_0_txc]
set_property PACKAGE_PIN D21     [get_ports RGMII_0_txc]

set_property IOSTANDARD LVCMOS33 [get_ports RGMII_0_tx_ctl]
set_property SLEW FAST           [get_ports RGMII_0_tx_ctl]
set_property PACKAGE_PIN G22     [get_ports RGMII_0_tx_ctl]

# ---- RGMII receive ----------------------------------------------------------
set_property IOSTANDARD LVCMOS33 [get_ports {RGMII_0_rd[*]}]
set_property PACKAGE_PIN A22     [get_ports {RGMII_0_rd[0]}]
set_property PACKAGE_PIN A18     [get_ports {RGMII_0_rd[1]}]
set_property PACKAGE_PIN A19     [get_ports {RGMII_0_rd[2]}]
set_property PACKAGE_PIN B20     [get_ports {RGMII_0_rd[3]}]

set_property IOSTANDARD LVCMOS33 [get_ports RGMII_0_rxc]
set_property PACKAGE_PIN B19     [get_ports RGMII_0_rxc]

set_property IOSTANDARD LVCMOS33 [get_ports RGMII_0_rx_ctl]
set_property PACKAGE_PIN A21     [get_ports RGMII_0_rx_ctl]

# The PHY drives rxc; declare it or every IDDR in the bridge is unconstrained.
create_clock -period 8.000 -name RGMII_0_rxc -waveform {0.000 4.000} [get_ports RGMII_0_rxc]

# Only one of the three speed clocks is live at a time (selected by speed_mode),
# so they are logically exclusive rather than synchronous.
# All three are produced by gmii_to_rgmii's internal MMCM and are verified to
# exist in the synthesis clock report (clocks_eth_synth.rpt); no Tcl 'if' is
# allowed in an XDC file.
set_clock_groups -logically_exclusive \
    -group [get_clocks -include_generated_clocks gmii_clk_125m_out] \
    -group [get_clocks -include_generated_clocks gmii_clk_25m_out] \
    -group [get_clocks -include_generated_clocks gmii_clk_2_5m_out]

