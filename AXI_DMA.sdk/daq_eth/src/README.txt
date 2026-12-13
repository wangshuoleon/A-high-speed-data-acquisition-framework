SDK 应用：以太网版采集服务（daq_eth）
=====================================

与 `../daq`（串口版）并列的第二个 PS 应用。两个工程共用同一套 PL，
只有"记录怎么送出去"不同：串口版发 UART，本版发千兆以太网。


一、建工程（SDK 2018.3）
------------------------
1. Vivado 里 Hardware Manager → Export Hardware（勾 Include bitstream），
   生成 `.hdf`；或者直接用 `Tools → Create and Package` 之外的方式导出。
2. SDK → File → New → Application Project
   - 名字：`daq_eth`
   - 处理器：`ps7_cortexa9_0`
   - 模板：**lwIP Echo Server**（不要选 Empty Application）
3. 模板会带来 `main.c`、`platform.c/h`、`platform_zynq.c`、`echo.c`。
   **删掉 `echo.c`**，把本目录的 `daq_eth.c`、`daq_config.h`、
   `clk_wiz.c/h`、`platform_config.h` 加进 `src/`。
4. BSP 里确认带了 lwIP 库：2018.3 的库名是 **`lwip202`**（2.0.2），
   不是 lwip220。模板默认会勾上；若没有，在 BSP 的 `system.mss` 里加：

       BEGIN LIBRARY
        PARAMETER LIBRARY_NAME = lwip202
        PARAMETER LIBRARY_VER = 1.2
        PARAMETER PROC_INSTANCE = ps7_cortexa9_0
        PARAMETER API_MODE = RAW_API
        PARAMETER lwip_dhcp = false
        PARAMETER dhcp_does_arp_check = false
       END

   （静态 IP，所以 DHCP 关掉；`dhcp_does_arp_check` 必须跟着关，
     否则 lwIP 的 init.c 会 `#error`。）
5. Build。`main.c`（模板自带的）不需要改，它调用 `print_app_header()`、
   `start_application()`、`transfer_data()`，这三个函数都在 `daq_eth.c` 里。

   注意：从本版起 `daq_eth.c` **不再依赖 `../daq/src` 的全局对象**
   （`Gpio`、`AxiDma0`、`AXI_DMA_Init()`、`Gpio_Init()`、`BANK1_START_PIN`
   全部去掉了），GPIO/DMA 由它自己 `XGpioPs_LookupConfig` /
   `XAxiDma_LookupConfig` 初始化。唯一还需要从串口版拿的是
   `clk_wiz.c/h`（MMCM 动态重配的薄封装），本目录已带一份。


二、网络参数
------------
`daq_config.h` 里改：

    DAQ_IP0..3 = 192.168.1.10     静态 IP（模板默认走 DHCP，这里不用 DHCP）
    DAQ_TCP_PORT = 5001           与上位机一致

直连 PC：PC 网卡设 192.168.1.x/24，网关 192.168.1.1。
交换机型连接：把 PC 也设成同网段，或用路由器。


三、和模板/教程的差异（都是踩过的坑）
------------------------------------
- **DMA 完成用轮询 `XAxiDma_Busy()`，不用 S2MM 中断。**
  lwIP 的 `platform_zynq.c` 自己 `XScuGic_CfgInitialize()` 了一个 GIC 实例；
  如果我们的 `ScuGic_Init()` 再初始化一次同一个 distributor，EMAC 的中断会被
  关掉，表现为"能发不能收"或干脆 ping 不通。
- **触发等待期间要喂协议栈。** `run_capture()` 里 50 µs 一次的 `eth_pump()`
  保证 TCP ACK 还在处理，否则主机侧会看到窗口不动。
- **payload 零拷贝。** 送完一帧后如果还有没 ACK 的数据，lwIP 仍指向 DDR 里的
  DMA 缓冲区；所以下一次采集前先 `tcp_sndqueuelen()==0` 等干净。
- **记录长度上限 65532 字节**（16 位长度字段），对应 32766 个采样。
- **`platform_config.h` 模板里不带。** SDK 的 lwIP echo 模板引用它但不提供
  这个文件，本目录附了一份（只有 `PLATFORM_EMAC_BASEADDR` 一行有效内容）。


四、联调顺序（没有示波器也能做）
--------------------------------
1. 只烧 PL（不含 bitstream 的 elf 也行），先 `ping 192.168.1.10`。
   ping 不通 → 查 RGMII 引脚/时序约束/PHY 复位，与固件无关。
2. 跑上位机 `python -m daq_host.run`，连 192.168.1.10:5001，
   "调试信息"里应看到 `ZYNQ-7020 DAQ eth v2`。
3. 点"立即采集"，深度先设 256。若返回 status=3（超时），说明触发没生效，
   查 `gpio1_Dout[32]`（mode 0 未清）和 `trigger_unit` 的 mode 写入。
4. 深度拉到 32768 看吞吐：千兆下应该在 1 ms 量级，UART 时代要 6 s。


五、验证状态
------------
在没有实物板卡的环境里做到的验证（2026-12）：

- BSP：用 `hsi::generate_bsp -sw_mss` 从本设计的 `system.hwdef` 生成，
  含 `lwip202` + `emacps`，`libxil.a`、`liblwip4.a` 均编译通过。
- 应用：`daq_eth.c`、`clk_wiz.c`、模板的 `main.c`/`platform.c`/
  `platform_zynq.c` 五个文件用 `arm-none-eabi-gcc -Wall -Wextra` 全部编译通过，
  零警告。
- **链接没做**：SDK 会为每个应用自动生成 `lscript.ld`（内存映射随 hw 设计变），
  这一步必须在 GUI 里 New Application 时产生，命令行流程里没有等价物。

上板时若出现 `lwip/tcp.h: No such file`，是 BSP 没带 lwip202；
若出现 `undefined reference to XGpioPs_...`，是 BSP 的 gpiops 驱动没勾上。
