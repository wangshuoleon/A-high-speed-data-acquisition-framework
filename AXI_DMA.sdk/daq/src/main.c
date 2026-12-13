/*****************************************************************************
 *  Capture flow (revised)
 *
 *  1. UART: sampling-clock divider, record length, trigger mode / threshold
 *  2. program the ADC clock, wait for MMCM lock
 *  3. clear the DMA buffer
 *  4. arm the S2MM transfer
 *  5. apply the trigger  -> the FPGA starts writing at the trigger sample
 *  6. wait for completion with a timeout
 *  7. disarm (mode 0); the FPGA drains whatever is left in the FIFO
 *  8. stream the record out over UART
 *
 *  What was wrong with the previous ordering
 *  -----------------------------------------
 *  a) clk_wiz_cfg() reprogrammes the MMCM, i.e. adc_clk stops and restarts.
 *     It used to run *after* the FIFO had been reset, so the first samples of
 *     a record could be clocked by a resettling clock.
 *  b) The FIFO reset pulse was issued far too early.  Between the reset and
 *     the DMA arm the write enable could still be high (the old trigger_unit
 *     only updated its mode register when two consecutive ADC samples were
 *     equal), so the 1024-sample FIFO silently overflowed and its stale
 *     content became the head of the next record.
 *  c) buffer_size is 16 bit wide and was never range checked: a sampling
 *     depth of 32768 samples = 65536 bytes wraps to 0 on the wire.
 *  d) XAxiDma_SimpleTransfer()'s return value was ignored and the completion
 *     wait had no timeout, so a single DMA error hung the whole loop.
 *
 *  Frame start
 *  -----------
 *  The FIFO is reset exactly ONCE, before the first capture.  It is never
 *  reset between captures, because that reset is asynchronous to adc_clk and
 *  therefore made the number of samples swallowed at the head of a record
 *  depend on the release phase (measured: 6 or 8 samples, i.e. +3 or +4 words,
 *  for a 4 ns shift of the release edge).
 *
 *  Instead the FPGA (fifo_drain.v) drains the FIFO on the falling edge of the
 *  capture request: rd_en is held high until the FIFO reports empty.  So every
 *  capture starts on an empty FIFO whose pointers are where they were, and the
 *  first word of the record is the first sample after the trigger - by
 *  construction, not by luck.  The PS just has to give the drain time to
 *  finish before it re-arms.
 *
 *  DRAIN_WINDOW_US covers the worst case: a completely full 1024-word FIFO
 *  drains in ~10 us at 100 MHz, plus 3 synchroniser stages.
 ******************************************************************************/

#include "COMMON.h"
#include "xil_io.h"

#define RX_INTR_ID        XPAR_FABRIC_AXI_DMA_0_S2MM_INTROUT_INTR
#define UART_DEVICE_ID    XPAR_XUARTPS_0_DEVICE_ID
#define GPIO_DEVICE_ID    XPAR_XGPIOPS_0_DEVICE_ID

#define RX_BUFFER_BASE    0x1400000      /* DDR, 4-byte aligned */
#define MAX_RECORD_BYTES  65532u         /* room for the 16-bit length on the wire */

#define FIFO_RST_US       1000           /* power-up FIFO reset pulse width */
#define CLK_SETTLE_US     500            /* after MMCM lock                */
#define DRAIN_WINDOW_US   60             /* time for fifo_drain to empty   */

extern XUartPs_Config *Config;
extern XGpioPs Gpio;

static void wait_tx_idle(void)
{
    /* XUartPs_SendByte() already polls the TX FIFO; nothing else needed here. */
}

/* Disarm and give the FPGA time to drain the capture FIFO to empty. */
static void disarm_and_drain(void)
{
    XGpioPs_Write(&Gpio, 2, 0x00000000);   /* mode 0 = untrigger -> wr_en = 0 */
    usleep(DRAIN_WINDOW_US);
}

static void fifo_reset_pulse(void)
{
    XGpioPs_WritePin(&Gpio, BANK1_START_PIN, 1);
    usleep(FIFO_RST_US);
    XGpioPs_WritePin(&Gpio, BANK1_START_PIN, 0);
    usleep(DRAIN_WINDOW_US);
}

static void uart_wait_byte(u8 *out)
{
    while (!XUartPs_IsReceiveData(Config->BaseAddress))
        ;
    *out = XUartPs_RecvByte(Config->BaseAddress);
}

int main(void)
{
    int      Index;
    uint16_t *RxBufferPtr;
    u8       frequency_register, lsb, msb, trigger_type, dumy;
    u16      trigger_threshold;
    u32      buffer_size;

    RxBufferPtr = (uint16_t *) RX_BUFFER_BASE;

    Xil_DCacheDisable();          /* keep the original behaviour: buffer is DDR */

    uart_initial();
    Gpio_Init();
    ScuGic_Init();

    /* one reset only: puts the FIFO in a known state, then it stays there */
    fifo_reset_pulse();

    while (1) {
        /* ---- 0. make sure nothing is being written, and the FIFO is empty - */
        disarm_and_drain();

        /* ---- 1. sampling clock ------------------------------------------- */
        uart_wait_byte(&frequency_register);
        clk_wiz_cfg(CLK_WIZ_ID, (double) frequency_register);
        usleep(CLK_SETTLE_US);

        /* ---- 2. record length -------------------------------------------- */
        uart_wait_byte(&lsb);
        uart_wait_byte(&msb);
        buffer_size = ((u32) msb << 8) | (u32) lsb;
        if (buffer_size < 4)                buffer_size = 4;
        if (buffer_size > MAX_RECORD_BYTES) buffer_size = MAX_RECORD_BYTES;
        buffer_size &= ~3u;                 /* whole 32-bit words */

        /* ---- 3. buffer ---------------------------------------------------- */
        for (Index = 0; Index < (int) (buffer_size / 2); Index++)
            RxBufferPtr[Index] = 0;

        /* ---- 4. DMA ------------------------------------------------------- */
        AXI_DMA_Init(&AxiDma0, XPAR_AXIDMA_0_DEVICE_ID);
        AXI_DMA_RxInt_Init(&AxiDma0, RX_INTR_ID, RxIntrHandler);
        TxDone = 0;
        RxDone = 0;
        Error  = 0;

        if (XAxiDma_SimpleTransfer(&AxiDma0, (UINTPTR) RxBufferPtr, buffer_size,
                                   XAXIDMA_DEVICE_TO_DMA) != XST_SUCCESS) {
            xil_printf("ERR: S2MM transfer rejected\r\n");
            continue;
        }

        /* ---- 5. trigger --------------------------------------------------- */
        uart_wait_byte(&trigger_type);
        switch (trigger_type) {
        case 0:                                   /* untriggered / free run   */
            XGpioPs_Write(&Gpio, 2, 0x00000000);
            uart_wait_byte(&dumy);
            uart_wait_byte(&dumy);
            break;
        case 3:                                   /* trigger immediately      */
            XGpioPs_Write(&Gpio, 2, 0x00030000);
            uart_wait_byte(&dumy);
            uart_wait_byte(&dumy);
            break;
        case 4:                                   /* external hard trigger    */
            XGpioPs_Write(&Gpio, 2, 0x00040000);
            uart_wait_byte(&dumy);
            uart_wait_byte(&dumy);
            break;
        case 1:                                   /* ADC > threshold          */
            uart_wait_byte(&lsb);
            uart_wait_byte(&msb);
            trigger_threshold = ((u16) msb << 8) | (u16) lsb;
            XGpioPs_Write(&Gpio, 2, (0x01u << 16) | trigger_threshold);
            break;
        case 2:                                   /* ADC < threshold          */
            uart_wait_byte(&lsb);
            uart_wait_byte(&msb);
            trigger_threshold = ((u16) msb << 8) | (u16) lsb;
            XGpioPs_Write(&Gpio, 2, (0x02u << 16) | trigger_threshold);
            break;
        default:
            XGpioPs_Write(&Gpio, 2, 0x00000000);
            break;
        }

        /* ---- 6. wait for completion (with a timeout) ---------------------- */
        {
            u32 guard = 0;
            while (!RxDone && !Error && guard < 100000000u)
                guard++;
            if (!RxDone && !Error) {
                xil_printf("ERR: DMA timeout\r\n");
            }
        }

        /* ---- 7. stop writing and drain ------------------------------------ */
        disarm_and_drain();

        /* ---- 8. stream the record out, high half of each word first ------- */
        if (RxDone && !Error) {
            u32 Length_in_u32 = buffer_size / 4;
            u32 i;
            for (i = 0; i < Length_in_u32; i++) {
                uint32_t data = Xil_In32((u32) RxBufferPtr + i * 4);
                XUartPs_SendByte(Config->BaseAddress, (data >> 16) & 0xFF);
                XUartPs_SendByte(Config->BaseAddress, (data >> 24) & 0xFF);
                XUartPs_SendByte(Config->BaseAddress, (data >>  0) & 0xFF);
                XUartPs_SendByte(Config->BaseAddress, (data >>  8) & 0xFF);
            }
        }
        wait_tx_idle();
    }

    return 0;
}
