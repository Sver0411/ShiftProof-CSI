# ShiftProof-CSI

[English](README.md) | **简体中文**

[![射频干扰消除](https://img.shields.io/badge/射频干扰消除-9.10e--15%20最大误差-16a34a?style=flat-square)](#核心结果一览)
[![跨房间精度](https://img.shields.io/badge/跨房间接受精度-97.8%25%20%C2%B7%200%2F1%2C152%20误报跌倒-0284c7?style=flat-square)](#核心结果一览)
[![逐比特C11一致](https://img.shields.io/badge/ISO%20C11%20一致性-27%2C648%2F27%2C648%20窗口-b9770e?style=flat-square)](#规范-c11-内核与-esp32-s3-固件证据)
[![ESP32-S3内存](https://img.shields.io/badge/ESP32--S3%20RAM-7%2C696%20B%20(%3C8%20KiB)%20%C2%B7%200%20B%20堆分配-6c3483?style=flat-square)](#规范-c11-内核与-esp32-s3-固件证据)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)

> **用普通 20 MHz Wi-Fi 和 ESP32-S3 实现无摄像头室内活动、呼吸与跌倒感知**  
> 在代数上把廉价 Wi-Fi 芯片的逐包增益与相位抖动抵消到机器精度（`9.10 × 10⁻¹⁵`），证明单链路跨房间感知的物理极限，靠时序特征打破“跌倒 vs 起身”频谱盲区（跌倒召回 `+19.3 至 +20.3 pp`），编译进 **7,696 B RAM** 的逐字节可复现 ESP32-S3 固件，并配套**双板中英双语实时 Web 监控台与 2 分钟房间校准向导**（[demo/](demo/README.md)）。

[核心结果](#核心结果一览) · [系统架构](#系统架构) · [可视化亮点](#可视化亮点) · [密封跨房间评测](#密封多房间评测结果) · [C11与ESP32-S3证据](#规范-c11-内核与-esp32-s3-固件证据) · [完整复现](#快速开始与完整复现) · [仓库结构](#仓库结构)

---

## 核心结果一览

在 **24 房间密封跨房间队列**（每测试臂 `1,536` 窗口 / `384` 跌倒 / `1,152` 非跌倒）、**209–235 个锁定因果基线**、**27,648 个** 逐比特一致的 C11 窗口及独立洁净 **ESP-IDF v5.4.4** 交叉编译上通过全部 **18/18 项自动化审计检查**：

| 能力维度 / 评测基准 | **ShiftProof-CSI（本方法）** | 核心影响与诚实对比 |
|---|---|---|
| **精确射频硬件干扰消除（定理 1a）** | 任意逐包 `0.001×–984×` AGC 增益、RPO/CFO 与线性 SFO 下最大特征误差 **`9.10 × 10⁻¹⁵`** | 无需导频标定即可将逐包射频失真抵消至机器精度（闭环后直流误差 `3.33 × 10⁻¹⁶`） |
| **单链路可观测性极限（定理 1b）** | 严格证明在“逐包增益 + 加性静态多径”下，**不存在**任何非常数联合不变映射 | 5 mm 受控位移见证：径向位移改变双基地路程 **2.948 mm**，切向仅 **0.000859 mm**；仅移动一个静态反射体即可使响应跨 **3 个数量级** 变化（`6.60e-11 → 7.03e-8`） |
| **扩展跨房间选择性服务（默认零查询 Cap 0）** | **545** 正确 · 仅 **12** 错误（**97.8%** 接受精度）· **99/384** 跌倒命中 · **0/1,152** 跌倒误报（`0.0%` FAR） | 跨房间服务率领先匹配事后基线包络 **+2.98 pp**（照护事件领先 **+4.53 pp**：`377/438` = **86.1%** 精度，`1.48%` FAR）；209 个对比策略的任意混合均无法在 Cap 0 同等代价下同时追平服务与跌倒命中 |
| **时序有序运动特征消融** | 相比无序傅里叶功率/包络特征，跨房间与照护事件公开跌倒召回分别提升 **+20.31 pp** 与 **+19.27 pp** | 前序对齐队列 Cap 0 达 **681** 正确 / **37** 错误（**94.8%** 精度）与 **138/384** 跌倒命中、**0/1,152** 误报（对比 `TT-BCC` 仅 `53` 正确 / `24` 跌倒） |
| **逐比特一致的规范 ISO C11 内核** | **27,648 / 27,648** 窗口特征、分数、决策与状态完全一致（`3,295` 回复，`-ffp-contract=off`） | 独立 C11 运行器在 **arm64** 与 **x86-64** 生成 **逐字节一致的 22,579,440 B** 轨迹；消除 `room 25008 window 57` 浮点分裂，双构建完全收敛至 IEEE-754 位模式 `3e992a59` |
| **逐字节可复现的 ESP32-S3 固件** | **7,696 B** 总计费 RAM（**低于 8 KiB 整整 496 B**）· **0 B** 项目堆分配 · **ESP-IDF v5.4.4 / Xtensa GCC 14.2.0** | 两次独立洁净构建生成的全部 **7 个目标文件** 与 **3 个刷写镜像**（`app`、`bootloader`、`partition table`）**逐字节完全相同** |

---

## 为什么单链路 Wi-Fi CSI 跨房间泛化会失效

普通 20 MHz Wi-Fi 电磁波像水池里的波纹一样充满房间，经由墙壁、家具和人体反射后，在 52 个子载波（`esp-csi` HT20/LLTF）里足以记录行走、跌倒甚至毫米级呼吸起伏。但一换到新房间，通常会撞上三堵硬墙：

1. **芯片自身抖动，像拿一台亮度乱闪、手还狂抖的相机：** 每个数据包都会被芯片的自动增益（AGC $g_n$）、不同步时钟相位（RPO/CFO $\theta_n$）和频率斜坡（SFO $\beta_n$）乘性污染，直接看原始幅度/相位换台设备就会失效。
2. **墙壁与家具的静态反射提前混进了信号（定理 1b）：** 静态反射 $S_k$ 在芯片失真*之前*就和人体运动 $D_{nk}$ 叠加在一起——移动反射体或沿切向走动会让信号强度相差几个数量级，这是单链路无法绕开的物理上限。
3. **传统频谱分不清时间先后，且单片机内存极紧：** 跌倒与其时间倒放拥有完全相同的傅里叶功率；同时 Python/float64 原型跨编译器容易出现数值分歧，难以放进几 KB 的 MCU 内存。

---

## 系统架构

```mermaid
flowchart LR
    A["ESP32-S3 HT20 LLTF CSI<br/>(52 路有符号 int8 I/Q @ 4 Hz)"] --> B["有界三元组闭环与<br/>相邻子载波清洗器"]
    B -->|"精确抵消 AGC / RPO / SFO<br/>(误差 9.10e-15)"| C["48 维时序有序运动与<br/>16 秒呼吸频带草图"]
    C --> D["规范 ISO C11 评分内核<br/>(-ffp-contract=off · 0 B 堆分配)"]
    D --> E["冻结源标定选择性门控<br/>(默认零查询 Cap 0)"]
    E -->|"48 B 小端遥测帧<br/>(UART1 有界环形队列)"| F["公开类别 / 跌倒告警<br/>或安全拒识"]
    C -.->|"源子空间残差与<br/>质量/MAD 监测"| E
```

ShiftProof-CSI 从物理层到板端固件端到端打通了四件事：

1. **数学“光学防抖”（误差 `9.10e-15`）：** 构造对称子载波三元组闭环 $q = 2a\overline{b}/(|a|^2+|b|^2)$（$a = H_{k-8}H_{k+8}$，$b = H_k^2$）、半带功率倾斜与不相交三元组稳健中位数，无需导频即可把逐包增益、相位和斜坡失真完全约掉（[理论证明与受控见证](docs/THEORY_AND_PROOFS.md)）。
2. **分清“跌倒”和“起身”（48 维时序有序特征）：** 在轻量频谱之外，刻画“突发冲击 → 快速静止”的先后不对称性、双平台姿态阶跃、前后有符号倾斜位移与 16 秒呼吸频带能量（[特征理论](docs/FEATURE_THEORY.md)）。
3. **看不准就主动拒识，绝不乱报跌倒（默认零查询）：** 结合类内置信度与信号质量门控，把握不足时安全拒识。密封对照表明付费主动查询（Cap 8）带来 `0` 增量收益，因此默认干净运行在 **零查询 Cap 0**（[完整结果](docs/RESULTS.md)）。
4. **塞进 `7,696 B` RAM + 开箱即用双板 Web 演示：** 仅占两个数据包槽位流式计算、**0 B 项目堆分配**（[部署规范](docs/DEPLOYMENT.md)），并附带双板 ESP32-S3 中英双语实时网页监控台与 2 分钟房间校准向导（[demo/README.md](demo/README.md)）。

---

## 可视化亮点

### 1. 机器精度射频不变性与静态反射体不可能性见证

<p align="center">
  <img src="assets/rf_invariance.svg" alt="逐包射频干扰不变性与加性静态反射体偏移见证" width="100%"/>
</p>

- **左图：** 在 `0.001×–984×` 逐包 AGC 增益与任意 RPO/CFO/SFO 扰动下，ShiftProof-CSI 商特征误差保持在 **`9.10 × 10⁻¹⁵`**，而原始幅度与解卷绕相位完全失真。
- **右图：** 仅叠加一个静态反射体 $S_k$ 即可使可观测特征变化高达 **`0.282`**，直观印证 **定理 1b**（单条未标定链路上无法同时对逐包增益与未知静态多径保持不变）。

---

### 2. 打破时间反演盲区与双基地几何可见度分析

<p align="center">
  <img src="assets/temporal_visibility.svg" alt="正向与倒放跌倒的时序不对称性及双基地反射体敏感度" width="100%"/>
</p>

- **左图：** 正向跌倒与时间倒放跌倒在前 20 维频谱/包络特征上几乎完全重合（最大差异 `1.67 × 10⁻¹⁶`），而 ShiftProof-CSI 的时序突发/稳定与有符号位移特征将其清晰分离，直接贡献了 **+20.31 pp**（跨房间）与 **+19.27 pp**（照护事件）的公开跌倒召回增益。
- **右图：** 固定收发机与 5 mm 位移幅度，径向步进引发 **2.948 mm** 双基地路程变化，正交切向仅 **0.000859 mm**；调整单个静态反射体位置会使径向峰值倾斜增量能量在 `6.60 × 10⁻¹¹` 至 `7.03 × 10⁻⁸` 之间跨越三个数量级。

---

### 3. 密封多房间评测与匹配因果包络

<p align="center">
  <img src="assets/sealed_frontier.svg" alt="密封多房间查询预算扫描、冻结对照与匹配事后包络" width="100%"/>
</p>

- 在完全相同的 24 房间（`1,536` 窗口）密封时钟与未打开标签置换校验下，与 **209–235** 个因果基线直接对比。
- 既突出默认零查询选择性发布的极低误报优势（跨房间 **97.8%** 精度、**0.0%** 跌倒误报、服务率领先匹配包络 **+2.98 / +4.53 pp**），也诚实呈现单指标跌倒召回与 `Frozen-Gate Baseline (cut 4)`（照护事件误报率高达 **6.42%**）之间的权衡边界。

---

### 4. 多房间压力边界与极端信道退化

<p align="center">
  <img src="assets/sealed_stress.svg" alt="低信噪比、脉冲干扰、单音污染与连续轨迹下的多房间压力边界" width="100%"/>
</p>

- 系统绘制包级脉冲干扰（相比纯干净控制，跌倒命中从 `27` 提升至 `109`）、深衰落、多人干扰、单音污染与 `0 dB` 低信噪比（质量门控将错误发布从 `1,533/1,536` 压制至仅 `3/1,536`，同时坦诚报告 `0 dB` 下跌倒召回归零）的精确边界。

---

## 密封多房间评测结果

每行均在 **1,536 个连续 8 秒窗口**（`24` 个未见房间 × `64` 窗口：`384` 次跌倒、`1,152` 次非跌倒）上评测；对未知活动输出任意公开标签均计为错误（[完整表格与连续轨迹研究](docs/RESULTS.md)）：

| 评测队列与策略 | 正确 / 1,536 | 错误 / 1,536 | 接受精度 | 跌倒命中 / 384 | 跌倒误报 / 1,152 (FAR) | 付费查询数 |
|---|---:|---:|---:|---:|---:|---:|
| **扩展跨房间，`ShiftProof-CSI`（Cap 0，默认）** | **545** | **12** | **97.8%** | **99** | **0 (0.00%)** | **0** |
| 扩展跨房间，`ShiftProof-CSI`（Cap 8） | 545 | 12 | 97.8% | 99 | 0 (0.00%) | 103 |
| 扩展跨房间，`Frozen-Gate Baseline (cut 4)` | 677 | 31 | 95.6% | 222 | 2 (0.17%) | 0 |
| **扩展照护事件，`ShiftProof-CSI`（Cap 0，默认）** | **377** | **61** | **86.1%** | **100** | **17 (1.48%)** | **0** |
| 扩展照护事件，`ShiftProof-CSI`（Cap 8） | 377 | 61 | 86.1% | 100 | 17 (1.48%) | 85 |
| 扩展照护事件，`Frozen-Gate Baseline (cut 4)` | 503 | 118 | 81.0% | 217 | 65 (5.64%) | 0 |
| **前序跨房间，`Aligned Ordered-Feature`（Cap 0）** | **681** | **37** | **94.8%** | **138** | **0 (0.00%)** | **0** |
| 前序跨房间，`TT-BCC`（分块重标定） | 53 | — | — | 24 | — | — |

*科学诚实说明：* 在 ShiftProof-CSI 实测的 `(Q, W, FAR)` 代价上限下，扩展 Cap 0 策略的服务率分别超出匹配事后包络 **+2.98 pp**（跨房间）与 **+4.53 pp**（照护），且 209 个锁定基线的任意线性混合均无法在同等代价下同时追平服务与跌倒命中。与此同时，单指标跌倒召回仍低于事后跌倒包络，且两项新队列均未达到 50% 覆盖率、50% 跌倒召回与 +5 pp 服务目标。

---

## 规范 C11 内核与 ESP32-S3 固件证据

| 验证层级 | 审计范围与实测结果 | 证据文件 |
|---|---|---|
| **宿主机逐比特 C11 重放** | **27,648 / 27,648** 窗口的特征、分数、决策、树叶与状态在两种 `-ffp-contract=off` C11 构建间逐比特一致（`432` 会话、`884,736` 时隙、`3,295` 配对回复） | [results/extended_care/parity.json](results/extended_care/parity.json) |
| **跨架构与临界样本一致性** | 独立 C11 运行器在 **arm64** 与 **x86-64** 生成 **逐字节一致的 22,579,440 B** 轨迹；消除 `room 25008 window 57` 历史浮点差异（`0.184376`）并统一至位模式 `3e992a59` | [results/extended_care/host_architecture_parity.json](results/extended_care/host_architecture_parity.json) |
| **ESP32-S3 内存与固件开销** | **ESP-IDF v5.4.4** / **Xtensa GCC 14.2.0**：总计费 RAM **7,696 B**（`3,600 B` 项目可变存储 + `4,096 B` 主任务栈预留，**低于 8 KiB 整整 496 B**），**0 B** 项目堆分配，`600,848 B` 应用镜像 | [results/extended_care/deployment/esp32s3.json](results/extended_care/deployment/esp32s3.json) |
| **逐字节可复现交叉编译** | 两次独立洁净 SDK 构建在全部 **7 个目标文件**、`app`、`bootloader`、`partition table` 与链接 `.map` 上逐字节一致（**18/18** 审计通过） | [results/extended_care/deployment/repeat_build.json](results/extended_care/deployment/repeat_build.json) |

---

## 快速开始与完整复现

已在 **Python 3.9+**、**NumPy 2.0.2**、**SciPy 1.13.1** 与 **C11 编译器** 下验证（依赖见 `requirements.txt`）。

```sh
# 1. 运行全部 18 项自动化审计（理论见证、C11 一致性、密封多房间与扩展研究、
#    Markdown 链接校验、矢量 SVG 与数据哈希一致性检查）
python3 scripts/audit_all.py

# 2. 在全部 27,648 个窗口上重放规范 C11 接收机
python3 scripts/shiftproof.py replay-receiver \
  --trace /tmp/shiftproof-trace.bin.gz \
  --output /tmp/shiftproof-parity.json

# 3. 重放扩展照护研究并重生成全部发布表格与 6 张矢量 SVG 图表
python3 scripts/shiftproof.py study replay
python3 scripts/shiftproof.py tables
python3 scripts/shiftproof.py figures

# 4. 交叉编译并校验逐字节可复现的 ESP32-S3 固件（需安装 ESP-IDF v5.4.4）
python3 scripts/shiftproof.py build-esp32s3 \
  --work /tmp/shiftproof-esp32s3 \
  --out /tmp/shiftproof-s3-evidence

# 5. 可选：启动双板 ESP32-S3 实时双语 Web 监控台（默认英文，支持 EN/中文 切换）与房间校准向导
python3 demo/build_and_flash.py demo/tx_beacon --port /dev/cu.usbmodem1101
python3 demo/build_and_flash.py demo/rx_shiftproof_usb --port /dev/cu.usbmodem101
python3 demo/web_dashboard.py --port /dev/cu.usbmodem101 --http-port 8766
```

---

## 仓库结构

| 目录 / 路径 | 说明 |
|---|---|
| `native/` | 零堆分配规范 ISO C11 接收机、流式特征提取、UART1 协议编解码与 ESP32-S3 固件组件（[native/README.md](native/README.md)） |
| `demo/` | 双板 ESP32-S3 交互式实机演示（`tx_beacon/` + `rx_shiftproof_usb/`）与零依赖中英双语（`EN / 中文`）实时 Web 监控台及房间专属校准向导（[demo/README.md](demo/README.md)） |
| `scripts/` | 统一命令行工具（[shiftproof.py](scripts/shiftproof.py)）、18 项总审计脚本（[audit_all.py](scripts/audit_all.py)）、射频参考实现与矢量 SVG 生成器 |
| `experiments/` | 物理建模的 52 子载波 HT20 CSI 仿真器与锁定因果对比基线（[experiments/incumbents/README.md](experiments/incumbents/README.md)） |
| `docs/` | 完整技术文档：[RESULTS.md](docs/RESULTS.md)、[THEORY_AND_PROOFS.md](docs/THEORY_AND_PROOFS.md)、[FEATURE_THEORY.md](docs/FEATURE_THEORY.md)、[DEPLOYMENT.md](docs/DEPLOYMENT.md) 与 [PAPER_BLUEPRINT.md](docs/PAPER_BLUEPRINT.md) |
| `assets/` | 6 张与源码/数据 SHA-256 哈希绑定的矢量 SVG 图表 |
| `results/` | 密封多房间账本、扩展研究封存清单（[seal.json](results/extended_care/seal.json)）、一致性收据、ESP32-S3 链接摘要与 [audit.json](results/audit.json) |

---

## 范围说明与诚实局限

- **仿真与真实空口边界：** 全部多房间与连续轨迹队列均基于 HT20/LLTF 整数 I/Q 物理模型仿真生成。真实 ESP32-S3 空口配对采集、Xtensa 板端运行延迟与功耗、真实 Wi-Fi 无线丢包及伦理审批下的人体实地试验均属于尚未开展的后续硬件工作（完整实测协议见 [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) 与 [docs/PAPER_BLUEPRINT.md](docs/PAPER_BLUEPRINT.md)）。
- **已知物理失效边界：** 多人同时移动、`0 dB` 极低信噪比、窄带单音干扰、纯切向双基地轨迹以及隐蔽语义标签互换均为本质困难工况，已在 [docs/RESULTS.md](docs/RESULTS.md) 中定量公开。
- **封存证明范围：** 发布的 SHA-256 封存记录保证确认运行前的本地代码与模型内容完整性；独立第三方时间戳与外部标签托管留待真实实地实验补齐。

---

## 开源许可与四层研究技术栈

本项目采用 [MIT 协议](LICENSE) 开源。

`ShiftProof-CSI` 属于可复现四层 AIoT 与信息物理系统（CPS）研究栈中的 **L1 · 可信感知与无线物理层**：

- **L1 · 可信感知与无线物理层：** [ShiftProof-CSI](https://github.com/Sver0411/ShiftProof-CSI) · [SensorTrust](https://github.com/Sver0411/SensorTrust)
- **L2 · 自适应观测层：** [AdaptiveSense](https://github.com/Sver0411/AdaptiveSense) · [TAIS](https://github.com/Sver0411/TAIS)
- **L3 · 新鲜度与有损链路层：** [sqrtw-aoi-csit-artifacts](https://github.com/Sver0411/sqrtw-aoi-csit-artifacts) · [IoT-MPQUIC-Scheduler](https://github.com/Sver0411/IoT-MPQUIC-Scheduler) · [NetAdapt-IoT](https://github.com/Sver0411/NetAdapt-IoT) · [EventGuard-LoRa](https://github.com/Sver0411/EventGuard-LoRa)
- **L4 · 韧性与 CPS 控制层：** [SafeAge-ROS2](https://github.com/Sver0411/SafeAge-ROS2) · [EdgeFaultLab](https://github.com/Sver0411/EdgeFaultLab) · [TinyEdgeBench](https://github.com/Sver0411/TinyEdgeBench) · [AgriTinyVision](https://github.com/Sver0411/AgriTinyVision) · [AgriTwin-CPS](https://github.com/Sver0411/AgriTwin-CPS) · [Smart-Agriculture-Edge-AI](https://github.com/Sver0411/Smart-Agriculture-Edge-AI)
