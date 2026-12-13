# High Speed DAQ — PyQt5 上位机

`high_speed_daq.mlapp`（MATLAB App Designer）的 Python 重写，不依赖 MATLAB。
功能对齐原 App：选链路 → 设采样时钟/深度 → 触发 → 看波形 → 导出。
在此之上多了两件事：**千兆以太网传输** 和 **无硬件也能跑的自测**。

```
host/pyqt/
├─ daq_host/
│  ├─ protocol.py     线协议：串口(legacy) + 以太网(16B 请求/16B 响应) + ADC 换算
│  ├─ transport.py    SerialTransport / TcpTransport，统一的 capture() 接口
│  ├─ plot.py         波形控件（默认 matplotlib，可切 pyqtgraph）
│  ├─ _plot_mpl.py    matplotlib 后端
│  ├─ _plot_pg.py     pyqtgraph 后端（可选）
│  ├─ mainwindow.py   主窗口
│  ├─ run.py          入口
│  └─ mock_daq.py     假板卡（TCP 服务器），没有硬件时用它验界面
├─ tools/smoke_test.py  无头端到端自测（26 项断言 + 截图）
└─ requirements.txt
```

## 运行

```bat
:: Anaconda 的 python.exe 直接双击运行会找不到 MKL 的 DLL，先把 Library\bin 加进 PATH
set PATH=D:\ProgramData\Anaconda3;D:\ProgramData\Anaconda3\Library\bin;%PATH%
cd host\pyqt
python -m daq_host.run
```

没有板子时，开一个终端跑假板卡，界面上填 `127.0.0.1:5001` 即可：

```bat
python -m daq_host.mock_daq --port 5001
```

自测（不需要显示器，`QT_QPA_PLATFORM=offscreen` 由脚本自己设）：

```bat
python tools\smoke_test.py
```

输出 `RESULT: 26 passed, 0 failed`，并在 `tools\_smoke_out\` 留下 CSV/NPZ/PNG 和窗口截图。

## 两种链路

**串口（legacy，字节级兼容原固件）**

| 方向 | 内容 |
|---|---|
| TX | `u8 fs[MHz]` + `u16le 记录字节数`，然后 `u8 触发码` + `u16le 参数` |
| RX | 每 32 bit FIFO 字按 `w>>16, w>>24, w>>0, w>>8` 发；直接 `<u2` 读就是采样顺序 |

触发码：1 高于阈值 / 2 低于阈值 / 3 立即 / 4 外部。
阈值 `counts = floor((V+5)/10*4096)`。

**以太网（新）** 端口 5001，静态 IP 192.168.1.10。

| 方向 | 内容 |
|---|---|
| 请求 16 B | `'D' 'Q'` ver cmd `fs_Hz(u16)` `n_samples(u32)` `trigger(u8)` rsvd `threshold(u16)` rsvd |
| 响应 16 B | `'D' 'Q'` ver status `n_samples(u32)` `fs_kHz(u32)` `n_bytes(u32)` |
| 之后 | `n_bytes` 个小端 `u16` 采样 |

`cmd`: 1 采集 / 2 识别 / 3 停止 / 4 缓冲状态。
`status`: 0 ok / 1 参数非法 / 2 DMA 失败 / 3 超时 / 4 忙 / 5 未知命令。
两侧的常量必须同步修改：`protocol.py` 与 `daq_config.h`。

## 和原 MATLAB App 的差异

- **采样频率**：仍然按 500 MHz ÷ divider（divider 只能以 1/8 步进）算实际值，
  下发给板卡的是四舍五入后的整数 MHz。界面同时显示"设定 / 实际 / 分频比"。
  例：设 7 MHz → 实际 7.0053 MHz（÷71.375）。
- **采样深度**：2…32768，强制偶数（一个 32 位字装两个采样）。
- **导出**：CSV（`time_ns, voltage_v, counts`）、NPZ（含 fs/transport）、PNG。
  原 App 的 Export 按钮没有回调，这里是实装的。
- **Debug 按钮**：原 App 是 `keyboard`（进 MATLAB 命令行）。这里换成结构化调试面板：
  请求/响应帧的十六进制、帧长、耗时、counts/volts 极值、前 8 点，可一键复制。
- **Check Buffer**：串口模式查 `in_waiting`；以太网模式发 `CMD_STATUS`。
- **未移植**：半成品的 4 通道解码和锁相/扫频（原代码里 `A0ChannelCheckBox` 等属性
  根本没在 `properties` 里声明，是死代码）。

## 已知限制

- 串口模式没有长度头，靠"读够 `n*2` 字节"判断结束；外部触发下最长等 20 s，可点"停止"取消。
- 以太网模式一次只服务一个客户端，请求是严格的一问一答（不流水线）。
- 假板卡是为了验界面和协议，不代表真实固件的时序；真机首次联调请看 `FIX_REPORT.md` 的排障清单。
- 波形控件默认 matplotlib（Anaconda 自带）。`pip install pyqtgraph` 后设
  `set DAQ_PLOT_BACKEND=pyqtgraph` 可换更快的后端。
