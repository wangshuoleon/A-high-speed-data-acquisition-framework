/*****************************************************************************
 *  daq_eth.c -- Ethernet front end for the high speed DAQ frame.
 *
 *  This file is a drop-in replacement for the `echo.c` that the Xilinx
 *  "lwIP Echo Server" application template generates.  Keep the template's
 *  main.c / platform.c / platform_zynq.c: they bring up the GEM, the SCU timer
 *  and the interrupt controller, and they call the three entry points below.
 *
 *      print_app_header()   banner
 *      start_application()  called once, after the netif is up
 *      transfer_data()      called from the main loop, non blocking
 *
 *  It also links against the capture driver of the UART application
 *  (gpio.c, clk_wiz.c, AXI_DMA.c, SCU_GIC.c) -- copy those files into this
 *  project and delete echo.c.
 *
 *  Wire format (see host/pyqt/daq_host/protocol.py, they must agree)
 *  -----------------------------------------------------------------
 *    request  16 B : 'D' 'Q' ver cmd  fs_Hz(u16 LE) n_samples(u32) trigger(u8)
 *                    reserved(u8) threshold(u16) reserved(u16)
 *    response 16 B : 'D' 'Q' ver status n_samples(u32) fs_kHz(u32) n_bytes(u32)
 *    payload       : n_bytes of little-endian u16 samples, straight out of DDR
 *
 *  Why the payload needs no byte swapping
 *  --------------------------------------
 *  adc_word_packer builds  word = {first_sample[31:16], second_sample[15:0]},
 *  so the four bytes in memory are first_lo, first_hi, second_lo, second_hi --
 *  exactly the '<u2' order the host wants.  The UART version had to walk the
 *  buffer byte by byte because the port only sends one byte at a time; here the
 *  DMA buffer is handed to lwIP as-is, which is also why a 32 K-sample record
 *  now takes milliseconds instead of the ~6 s it needed at 115200 baud.
 *
 *  Capture sequence (unchanged from main.c, and it must stay that way)
 *  ------------------------------------------------------------------
 *    disarm + drain -> program ADC clock -> clear buffer -> arm DMA ->
 *    apply trigger -> wait -> disarm + drain -> send
 *
 *  The FIFO is reset once at boot only.  Between records fifo_drain.v empties
 *  it, so the first word of every record is the first sample after the trigger
 *  no matter how the asynchronous reset release lines up with adc_clk.
 *
 *  The DMA completion is polled rather than taken from the S2MM interrupt:
 *  the lwIP port owns the GIC in this application (platform_zynq.c), and a
 *  second XScuGic_CfgInitialize() on the same distributor would silently
 *  disable the EMAC interrupt.
 *****************************************************************************/

#include "daq_config.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "xil_types.h"
#include "xparameters.h"
#include "sleep.h"
#include "xil_io.h"
#include "xil_printf.h"
#include "xgpiops.h"
#include "xaxidma.h"
#include "clk_wiz.h"

#include "lwip/tcp.h"
#include "netif/xadapter.h"

#define RX_BUFFER_BASE    0x1400000

/* the lwIP template's main.c owns this */
extern struct netif *echo_netif;

/*
 * Hardware owned by this file.  The serial application kept Gpio / AxiDma0 as
 * globals initialised by Gpio_Init() and AXI_DMA_Init(); this application is
 * standalone, so it looks them up itself and nothing is shared.
 */
static XGpioPs  daq_gpio;
static XAxiDma  daq_dma;
static int      daq_hw_ready;

#define DAQ_GPIO_DEVICE_ID  XPAR_XGPIOPS_0_DEVICE_ID
#define DAQ_GPIO_WR_BANK    2       /* bank 2 = EMIO 54..85, bit0 = wr_en    */
#define DAQ_GPIO_WR_PIN     54      /* EMIO 54: write enable into the FIFO   */
#define DAQ_GPIO_RST_PIN    86      /* EMIO 86: input FIFO reset (bank 3)    */
#define DAQ_CLK_WIZ_ID      XPAR_CLK_WIZ_0_DEVICE_ID

static int daq_hw_init(void)
{
    XGpioPs_Config *gcfg;
    XAxiDma_Config *dcfg;

    if (daq_hw_ready) {
        return XST_SUCCESS;
    }

    gcfg = XGpioPs_LookupConfig(DAQ_GPIO_DEVICE_ID);
    if (gcfg == NULL) {
        return XST_FAILURE;
    }
    if (XGpioPs_CfgInitialize(&daq_gpio, gcfg, gcfg->BaseAddr) != XST_SUCCESS) {
        return XST_FAILURE;
    }

    /* EMIO 54..85 are the control word; EMIO 86 alone resets the FIFO. */
    XGpioPs_SetDirectionPin(&daq_gpio, DAQ_GPIO_WR_PIN, 1);
    XGpioPs_SetOutputEnablePin(&daq_gpio, DAQ_GPIO_WR_PIN, 1);
    XGpioPs_WritePin(&daq_gpio, DAQ_GPIO_WR_PIN, 0);

    XGpioPs_SetDirectionPin(&daq_gpio, DAQ_GPIO_RST_PIN, 1);
    XGpioPs_SetOutputEnablePin(&daq_gpio, DAQ_GPIO_RST_PIN, 1);
    XGpioPs_WritePin(&daq_gpio, DAQ_GPIO_RST_PIN, 0);

    dcfg = XAxiDma_LookupConfig(XPAR_AXIDMA_0_DEVICE_ID);
    if (dcfg == NULL) {
        return XST_FAILURE;
    }
    if (XAxiDma_CfgInitialize(&daq_dma, dcfg) != XST_SUCCESS) {
        return XST_FAILURE;
    }
    if (XAxiDma_HasSg(&daq_dma)) {      /* the BD is in simple mode */
        return XST_FAILURE;
    }

    daq_hw_ready = 1;
    return XST_SUCCESS;
}

static struct tcp_pcb *listen_pcb;
static struct tcp_pcb *client_pcb;

static u8  req_buf[16];            /* accumulating request  */
static u32 req_len;
static volatile int req_ready;
static u8  cur_req[16];            /* request being executed */

static u32 last_n_words;           /* what CMD_STATUS reports */

/* ------------------------------------------------------------------ helpers */
static void eth_pump(void)
{
    if (echo_netif != NULL) {
        xemacif_input(echo_netif);
    }
}

static void put_u32(u8 *p, u32 v)
{
    p[0] = (u8) (v & 0xFF);
    p[1] = (u8) ((v >> 8) & 0xFF);
    p[2] = (u8) ((v >> 16) & 0xFF);
    p[3] = (u8) ((v >> 24) & 0xFF);
}
static u16 get_u16(const u8 *p) { return (u16) (p[0] | ((u16) p[1] << 8)); }
static u32 get_u32(const u8 *p)
{
    return (u32) p[0] | ((u32) p[1] << 8) | ((u32) p[2] << 16) | ((u32) p[3] << 24);
}

/* Blocking send that keeps the stack alive and respects the send window. */
static int eth_send(const void *data, u32 len, int copy)
{
    const u8 *p = (const u8 *) data;
    u32 sent = 0;

    while (sent < len) {
        u32 room, chunk;
        err_t err;

        if (client_pcb == NULL) {
            return -1;
        }
        room = tcp_sndbuf(client_pcb);
        if (room < 512) {                       /* window closed: let ACKs in */
            eth_pump();
            tcp_output(client_pcb);
            continue;
        }
        chunk = len - sent;
        if (chunk > room)  chunk = room;
        if (chunk > 16384) chunk = 16384;

        err = tcp_write(client_pcb, p + sent, (u16) chunk,
                        copy ? TCP_WRITE_FLAG_COPY : 0);
        if (err == ERR_MEM) {                   /* out of pbufs: flush and retry */
            eth_pump();
            tcp_output(client_pcb);
            continue;
        }
        if (err != ERR_OK) {
            return -1;
        }
        sent += chunk;
        tcp_output(client_pcb);
    }
    return 0;
}

static void send_header(u8 status, u32 n_samples, u32 fs_khz, u32 n_bytes)
{
    u8 h[16];
    h[0]  = DQ_MAGIC0;
    h[1]  = DQ_MAGIC1;
    h[2]  = DQ_VERSION;
    h[3]  = status;
    put_u32(h + 4,  n_samples);
    put_u32(h + 8,  fs_khz);
    put_u32(h + 12, n_bytes);
    eth_send(h, sizeof(h), 1);
}

/* --------------------------------------------------------------- capture path */
static void disarm_and_drain(void)
{
    XGpioPs_Write(&daq_gpio, DAQ_GPIO_WR_BANK, 0x00000000);  /* mode 0 -> wr_en = 0 */
    usleep(DAQ_DRAIN_WINDOW_US);
    last_n_words = 0;
}

static void fifo_reset_pulse(void)
{
    XGpioPs_WritePin(&daq_gpio, DAQ_GPIO_RST_PIN, 1);
    usleep(DAQ_FIFO_RST_US);
    XGpioPs_WritePin(&daq_gpio, DAQ_GPIO_RST_PIN, 0);
    usleep(DAQ_DRAIN_WINDOW_US);
}

/* Returns DQ_ST_*; sends nothing itself. */
static u8 run_capture(u8 trigger, u16 threshold, u32 n_bytes)
{
    uint16_t *RxBufferPtr = (uint16_t *) RX_BUFFER_BASE;
    u32 i;
    u32 waited = 0;

    if (n_bytes < 4 || n_bytes > DAQ_MAX_RECORD_BYTES || (n_bytes & 3)) {
        return DQ_ST_BAD_PARAM;
    }
    if (daq_hw_init() != XST_SUCCESS) {
        return DQ_ST_DMA_FAIL;
    }

    disarm_and_drain();

    for (i = 0; i < n_bytes / 2; i++) {
        RxBufferPtr[i] = 0;
    }

    if (XAxiDma_SimpleTransfer(&daq_dma, (UINTPTR) RxBufferPtr, n_bytes,
                               XAXIDMA_DEVICE_TO_DMA) != XST_SUCCESS) {
        return DQ_ST_DMA_FAIL;
    }

    switch (trigger) {
    case DQ_TRIG_IMM: XGpioPs_Write(&daq_gpio, DAQ_GPIO_WR_BANK, 0x00030000); break;
    case DQ_TRIG_EXT: XGpioPs_Write(&daq_gpio, DAQ_GPIO_WR_BANK, 0x00040000); break;
    case DQ_TRIG_GT:  XGpioPs_Write(&daq_gpio, DAQ_GPIO_WR_BANK, (0x01u << 16) | threshold); break;
    case DQ_TRIG_LT:  XGpioPs_Write(&daq_gpio, DAQ_GPIO_WR_BANK, (0x02u << 16) | threshold); break;
    default:          XGpioPs_Write(&daq_gpio, DAQ_GPIO_WR_BANK, 0x00000000); break;
    }

    while (XAxiDma_Busy(&daq_dma, XAXIDMA_DEVICE_TO_DMA)) {
        if (waited >= DAQ_TRIGGER_TIMEOUT_US) {
            disarm_and_drain();
            return DQ_ST_TIMEOUT;
        }
        usleep(50);          /* leave the CPU to lwIP */
        waited += 50;
        eth_pump();          /* keep ACKs flowing while the trigger is armed */
    }

    disarm_and_drain();
    last_n_words = n_bytes / 4;
    return DQ_ST_OK;
}

/* --------------------------------------------------------------- tcp callbacks */
static err_t recv_cb(void *arg, struct tcp_pcb *tpcb, struct pbuf *p, err_t err);
static void  error_cb(void *arg, err_t err);

static err_t accept_cb(void *arg, struct tcp_pcb *newpcb, err_t err)
{
    (void) arg;
    if (err != ERR_OK || newpcb == NULL) {
        return ERR_VAL;
    }
    client_pcb = newpcb;
    tcp_nagle_disable(newpcb);          /* 16-byte requests: no 200 ms delay */
    tcp_arg(newpcb, NULL);
    tcp_recv(newpcb, recv_cb);
    tcp_err(newpcb, error_cb);
    req_len = 0;
    req_ready = 0;
    xil_printf("daq: host connected\r\n");
    return ERR_OK;
}

static void error_cb(void *arg, err_t err)
{
    (void) arg;
    (void) err;
    client_pcb = NULL;
    req_ready = 0;
    req_len = 0;
    xil_printf("daq: connection error\r\n");
}

static err_t recv_cb(void *arg, struct tcp_pcb *tpcb, struct pbuf *p, err_t err)
{
    u16 len;
    u32 room, take;

    (void) arg;
    if (p == NULL) {                     /* remote closed */
        tcp_close(tpcb);
        client_pcb = NULL;
        req_ready = 0;
        req_len = 0;
        xil_printf("daq: host closed\r\n");
        return ERR_OK;
    }
    if (err != ERR_OK) {
        pbuf_free(p);
        return ERR_VAL;
    }

    len  = p->tot_len;
    room = (u32) sizeof(req_buf) - req_len;
    take = (len < room) ? (u32) len : room;
    if (take && !req_ready) {
        pbuf_copy_partial(p, req_buf + req_len, (u16) take, 0);
        req_len += take;
        if (req_len == sizeof(req_buf)) {
            req_ready = 1;
        }
    }
    tcp_recved(tpcb, len);
    pbuf_free(p);
    return ERR_OK;
}

/* ------------------------------------------------------------------ requests */
static void handle_identify(void)
{
    static const char ident[] = "ZYNQ-7020 DAQ eth v2";
    send_header(DQ_ST_OK, 0, 0, (u32) (sizeof(ident) - 1));
    eth_send(ident, (u32) (sizeof(ident) - 1), 1);
}

static void handle_status(void)
{
    send_header(DQ_ST_OK, last_n_words, 0, 0);
}

static void handle_capture(void)
{
    u16 fs_mhz    = get_u16(req_buf + 4);
    u32 n_samples = get_u32(req_buf + 8);
    u8  trigger   = req_buf[12];
    u16 threshold = get_u16(req_buf + 14);
    u32 n_bytes;
    u8  rc;

    if (fs_mhz < 1 || fs_mhz > 255 || n_samples < 2 || n_samples > 32768 ||
        (n_samples & 1u)) {
        send_header(DQ_ST_BAD_PARAM, 0, 0, 0);
        return;
    }
    n_bytes = n_samples * 2;

    /* Nothing may still point into DDR before we overwrite it. */
    while (client_pcb != NULL && tcp_sndqueuelen(client_pcb) > 0) {
        eth_pump();
        tcp_output(client_pcb);
    }

    /* the only slow step: MMCM reprogramming and settling */
    clk_wiz_cfg(DAQ_CLK_WIZ_ID, (double) fs_mhz);
    usleep(DAQ_CLK_SETTLE_US);

    rc = run_capture(trigger, threshold, n_bytes);
    if (rc != DQ_ST_OK) {
        send_header(rc, 0, 0, 0);
        return;
    }

    send_header(DQ_ST_OK, n_samples, (u32) fs_mhz * 1000u, n_bytes);
    /* zero copy: lwIP reads the record straight out of the DMA buffer */
    eth_send((const void *) RX_BUFFER_BASE, n_bytes, 0);
}

/* ----------------------------------------------------------------- template API */
void print_app_header(void)
{
    xil_printf("\r\n---- high speed DAQ, Ethernet transport ----\r\n");
    xil_printf("port %d, %d bytes/request\r\n", DAQ_TCP_PORT, 16);
}

int start_application(void)
{
    struct tcp_pcb *pcb;

    /* capture engine: the FIFO is reset exactly once, at boot */
    if (daq_hw_init() != XST_SUCCESS) {
        xil_printf("daq: GPIO/DMA init failed\r\n");
        return -1;
    }
    fifo_reset_pulse();

    pcb = tcp_new();
    if (pcb == NULL) {
        xil_printf("daq: tcp_new failed\r\n");
        return -1;
    }
    if (tcp_bind(pcb, IP_ADDR_ANY, DAQ_TCP_PORT) != ERR_OK) {
        xil_printf("daq: tcp_bind failed\r\n");
        return -1;
    }
    listen_pcb = tcp_listen(pcb);
    tcp_accept(listen_pcb, accept_cb);

    xil_printf("daq: listening on %d\r\n", DAQ_TCP_PORT);
    return 0;
}

int transfer_data(void)
{
    if (!req_ready) {
        return 0;
    }

    /* Snapshot and re-arm first: eth_pump() inside handle_capture() can let
     * the next request start filling req_buf while this one executes. */
    memcpy(cur_req, req_buf, sizeof(cur_req));
    req_ready = 0;
    req_len = 0;

    if (cur_req[0] != DQ_MAGIC0 || cur_req[1] != DQ_MAGIC1 ||
        cur_req[2] != DQ_VERSION) {
        send_header(DQ_ST_BAD_PARAM, 0, 0, 0);
    } else {
        switch (cur_req[3]) {
        case DQ_CMD_CAPTURE:  handle_capture();  break;
        case DQ_CMD_IDENTIFY: handle_identify(); break;
        case DQ_CMD_STATUS:   handle_status();   break;
        case DQ_CMD_STOP:     disarm_and_drain();
                              send_header(DQ_ST_OK, 0, 0, 0); break;
        default:              send_header(DQ_ST_BAD_CMD, 0, 0, 0); break;
        }
    }
    return 0;
}
