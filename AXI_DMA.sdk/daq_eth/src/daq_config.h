/*****************************************************************************
 *  daq_config.h -- build-time constants shared by the two PS applications.
 *****************************************************************************/
#ifndef DAQ_CONFIG_H
#define DAQ_CONFIG_H

/* ---- Ethernet ------------------------------------------------------------ */
#define DAQ_TCP_PORT          5001
#define DAQ_IP0               192
#define DAQ_IP1               168
#define DAQ_IP2               1
#define DAQ_IP3               10
#define DAQ_GW3               1

/* ---- record -------------------------------------------------------------- */
#define DAQ_MAX_RECORD_BYTES  65532u
#define DAQ_FIFO_RST_US       1000
#define DAQ_CLK_SETTLE_US     500
#define DAQ_DRAIN_WINDOW_US   60
#define DAQ_TRIGGER_TIMEOUT_US 5000000u   /* how long an armed trigger may wait */

/* ---- protocol (must match host/pyqt/daq_host/protocol.py) ---------------- */
#define DQ_MAGIC0             'D'
#define DQ_MAGIC1             'Q'
#define DQ_VERSION            1

#define DQ_CMD_CAPTURE        0x01
#define DQ_CMD_IDENTIFY       0x02
#define DQ_CMD_STOP           0x03
#define DQ_CMD_STATUS         0x04

#define DQ_TRIG_NONE          0
#define DQ_TRIG_GT            1
#define DQ_TRIG_LT            2
#define DQ_TRIG_IMM           3
#define DQ_TRIG_EXT           4

#define DQ_ST_OK              0
#define DQ_ST_BAD_PARAM       1
#define DQ_ST_DMA_FAIL        2
#define DQ_ST_TIMEOUT         3
#define DQ_ST_BUSY            4
#define DQ_ST_BAD_CMD         5

#endif /* DAQ_CONFIG_H */
