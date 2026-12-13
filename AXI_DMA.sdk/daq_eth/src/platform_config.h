/*
 * platform_config.h  --  board/platform glue for the lwIP echo-server template
 *
 * The Xilinx "lwIP Echo Server" template in SDK 2018.3 assumes this header
 * already exists in the application sources, but does not ship it, so a fresh
 * project stops at "platform_config.h: No such file or directory".
 * For Zynq (GEM0 over EMIO, driver emacps) this is all that is needed.
 */
#ifndef __PLATFORM_CONFIG_H_
#define __PLATFORM_CONFIG_H_

#include "xparameters.h"

/* GEM0 as instantiated by the block design (ps7_ethernet_0). */
#define PLATFORM_EMAC_BASEADDR XPAR_XEMACPS_0_BASEADDR

#endif /* __PLATFORM_CONFIG_H_ */
