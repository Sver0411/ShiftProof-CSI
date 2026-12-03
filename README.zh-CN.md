# ShiftProof-CSI

[English](README.md) | **简体中文**

[![射频畸变抵消](https://img.shields.io/badge/%E5%B0%84%E9%A2%91%E7%95%B8%E5%8F%98%E6%8A%B5%E6%B6%88-9.10e--15%20%E6%9C%80%E5%A4%A7%E8%AF%AF%E5%B7%AE-16a34a?style=flat-square)](#核心实测效果)
[![跨房间准确率](https://img.shields.io/badge/%E8%B7%A8%E6%88%BF%E9%97%B4%E7%B2%BE%E5%BA%A6-97.8%25%20%C2%B7%200%20%E8%AF%AF%E6%8A%A5%E8%B7%8C%E5%80%92-0284c7?style=flat-square)](#核心实测效果)
[![ESP32-S3 内存](https://img.shields.io/badge/ESP32--S3%20%E5%86%85%E5%AD%98-7%2C696%20B%20%C2%B7%200%20B%20%E5%A0%86-b9770e?style=flat-square)](#核心实测效果)
[![离线审计](https://img.shields.io/badge/%E7%A6%BB%E7%BA%BF%E5%AE%A1%E8%AE%A1-18%2F18%20%E9%A1%B9%E9%80%9A%E8%BF%87-6c3483?style=flat-square)](#一键复现)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)

**ShiftProof-CSI 用普通 ESP32-S3 单片机的 20 MHz Wi-Fi 信号实现无摄像头室内活动与跌倒感知——逐包抵消射频芯片抖动至机器精度，全链路仅占 `7,696 B` 内存，并自带双板实时网页演示与 2 分钟房间校准工具。**

[工作原理](#工作原理) · [核心实测效果](#核心实测效果) · [双板硬件实时演示](#双板硬件实时演示) · [一键复现](#一键复现) · [适用边界与硬件路线](#适用边界与硬件路线)

---

## 解决什么问题

普通 Wi-Fi 信号穿过房间时会被墙壁、家具和人体反射，52 个子载波中已经包含步行、静坐、跌倒甚至呼吸的细微变化。但在真实换房间部署时，传统 Wi-Fi 感知容易失效：

- **射频芯片每包都在抖动。** 自动增益控制（AGC）随机缩放幅度，不同步时钟导致相位旋转与频偏倾斜——原始幅度/相位换个设备或隔天就会漂移。
- **传统频谱分不清时间顺序。** “向前跌倒”与“倒放起身”的傅里叶功率谱几乎完全一样。
- **陌生房间极易误报，而单片机内存极小。** 强行输出预测会在陌生环境频繁误报跌倒，而常规浮点模型往往超出 MCU 的内存预算。

---

## 工作原理

ShiftProof-CSI 在一套零堆分配、逐位可复现的 ISO C11 流水线中端到端解决这三个问题：

- **数学“光学防抖”。** 通过对称子载波三元闭合比值与半带功率倾斜，无需导频即可从代数上把每包的增益、相偏和频偏斜率抵消至 **`9.10 × 10⁻¹⁵`**（[数学证明](docs/THEORY_AND_PROOFS.md)）。
- **区分时间方向的特征表达。** 48 维紧凑特征将频谱能量与突发上升/回落不对称度、姿态阶跃拟合和 16 秒呼吸频带结合，一眼分清跌倒与反向动作（[特征理论](docs/FEATURE_THEORY.md)）。
- **拿不准就不乱报警。** 默认零查询门控只在信号质量与置信度同时达标时才输出标签或跌倒告警，不确定的窗口安全弃权，避免“狼来了”。
- **塞进不到 `8 KiB` 内存且逐位一致。** 仅靠两个滑动窗口槽位流式计算全部特征，ESP32-S3 总计只占 **`7,696 B` RAM** 和 **0 B 堆内存**，在 `27,648` 个窗口上与 Python 参考逐位完全一致。

```mermaid
flowchart LR
    A["ESP32-S3 20 MHz Wi-Fi CSI<br/>(52 子载波 @ 4 Hz)"] -->|"1. 代数防抖"| B["射频畸变净化器<br/>(抵消增益/相偏至 9.1e-15)"]
    B -->|"2. 时序特征提取"| C["48 维有序动作 +<br/>16 s 呼吸频带特征"]
    C -->|"3. 逐位一致 C11"| D["零堆分配推理核<br/>(7,696 B RAM · 0 B 堆)"]
    D -->|"4. 质量与置信度门控"| E["输出活动/跌倒告警<br/>或安全弃权"]
```

![逐包射频畸变抵消与静态反射体物理边界](assets/rf_invariance.svg)

---

## 核心实测效果

| 测试项 | ShiftProof-CSI 表现 | 说明与对比 |
|---|---|---|
| **逐包射频畸变抵消** | 最大特征误差 **`9.10 × 10⁻¹⁵`** | 覆盖 `0.001×–984×` 增益、任意相偏与线性频偏 |
| **时间方向跌倒区分** | 跨房间跌倒召回 **+20.3 pp** / 照护场景 **+19.3 pp** | 对比同场景无序傅里叶/包络特征 |
| **陌生房间精度（零查询）** | 采纳精度 **97.8%** · **0/1,152** 跌倒误报（`0.0%` FAR） | 在 `24` 个未见房间上超出匹配对照包络 **+2.98 pp** |
| **ISO C11 逐位一致性** | **27,648 / 27,648** 窗口完全一致 | `arm64` 与 `x86-64` 输出 `22.6 MB` 逐字节相同轨迹 |
| **ESP32-S3 固件体量** | **7,696 B** RAM · **0 B** 堆 · **ESP-IDF v5.4.4** | 独立二次干净编译产出的全部烧录镜像**逐字节一致** |

同时我们从理论上证明并演示了单链路 Wi-Fi 感知的物理边界（定理 1b）：由于静态墙体反射在芯片失真之前已与人体回波线性叠加，单链路无法彻底抹除墙面布局变化的影响，且切向移动比径向移动微弱得多。完整封存数据与抗干扰边界见 [docs/RESULTS.md](docs/RESULTS.md)。

![正序与倒放跌倒的不对称分离度及双基地可见度分析](assets/temporal_visibility.svg)

![封存多房间评测前沿与零查询门控表现](assets/sealed_frontier.svg)

---

## 双板硬件实时演示

[demo/](demo/README.md) 目录提供开箱即用的双板 ESP32-S3 固件（`tx_beacon/` 发包 + `rx_shiftproof_usb/` 芯片端实跑 C11 核心）以及零依赖中英双语实时网页控制台（含 2 分钟向导式房间校准）：

```sh
python3 demo/build_and_flash.py demo/tx_beacon --port /dev/cu.usbmodem1101
python3 demo/build_and_flash.py demo/rx_shiftproof_usb --port /dev/cu.usbmodem101
python3 demo/web_dashboard.py --port /dev/cu.usbmodem101 --http-port 8766
```

---

## 一键复现

在 **Python 3.9+**、**NumPy**、**SciPy** 与 **C11 编译器**下验证（依赖见 `requirements.txt`）：

```sh
# 1. 运行全部 18 项自动化离线审计（定理证明、C11 一致性、跨房间封存测试、文档链接与图哈希校验）
python3 scripts/audit_all.py

# 2. 在全部 27,648 个窗口上复现标准 ISO C11 接收端一致性
python3 scripts/shiftproof.py replay-receiver --trace /tmp/shiftproof-trace.bin.gz --output /tmp/shiftproof-parity.json

# 3. 交叉编译并验证逐字节可复现的 ESP32-S3 固件（需 ESP-IDF v5.4.4）
python3 scripts/shiftproof.py build-esp32s3 --work /tmp/shiftproof-esp32s3 --out /tmp/shiftproof-s3-evidence
```

| 目录 | 说明 |
|---|---|
| `native/` | 零堆分配标准 ISO C11 接收端、流式特征提取器与 ESP32-S3 固件组件（[native/README.md](native/README.md)） |
| `demo/` | 双板 ESP32-S3 硬件演示固件与中英双语实时网页控制台及房间校准器（[demo/README.md](demo/README.md)） |
| `experiments/` & `scripts/` | 52 子载波 HT20 CSI 物理仿真器、18 项审计脚本（[audit_all.py](scripts/audit_all.py)）、统一命令行（[shiftproof.py](scripts/shiftproof.py)）与 matplotlib 绘图脚本 |
| `docs/` & `results/` | 数学证明（[THEORY_AND_PROOFS.md](docs/THEORY_AND_PROOFS.md)）、特征理论（[FEATURE_THEORY.md](docs/FEATURE_THEORY.md)）、部署规范（[DEPLOYMENT.md](docs/DEPLOYMENT.md)）、封存实验记录与 [audit.json](results/audit.json) |

---

## 适用边界与硬件路线

本仓库已完成全部 24 房间跨环境仿真基准、数学证明、`27,648` 窗口 C11 逐位一致性、ESP32-S3 逐字节可复现固件构建以及真实双板实时房间校准演示。更大规模的多房间真实人体实验与多人并发感知方案详见 [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) 与 [docs/RESULTS.md](docs/RESULTS.md)。

---

## 开源协议与研究体系

采用 [MIT License](LICENSE) 开源。

属于四层 AIoT 与 CPS 研究体系的 **L1 · 可靠感知与无线物理层**：**L1** **ShiftProof-CSI** · [SensorTrust](https://github.com/Sver0411/SensorTrust) | **L2** [TAIS](https://github.com/Sver0411/TAIS) · [AdaptiveSense](https://github.com/Sver0411/AdaptiveSense) | **L3** [PQ-Slipstream](https://github.com/Sver0411/PQ-Slipstream) · [IoT-MPQUIC-Scheduler](https://github.com/Sver0411/IoT-MPQUIC-Scheduler) · [NetAdapt-IoT](https://github.com/Sver0411/NetAdapt-IoT) · [sqrtw-aoi-csit-artifacts](https://github.com/Sver0411/sqrtw-aoi-csit-artifacts) | **L4** [SafeAge-ROS2](https://github.com/Sver0411/SafeAge-ROS2) · [AgriTinyVision](https://github.com/Sver0411/AgriTinyVision) · [EdgeFaultLab](https://github.com/Sver0411/EdgeFaultLab)
