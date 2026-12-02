#!/usr/bin/env python3
"""Zero-dependency bilingual (EN/ZH, English default) real-time web dashboard
and guided room calibration for ShiftProof-CSI on ESP32-S3."""
import argparse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import select
import sys
import termios
import threading
import time
from urllib.parse import parse_qs, urlparse

DEMO_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DEMO_DIR))
import room_calibrator as rc

LABELS_EN = {
    -2: "Unavailable",
    -1: "Withhold",
    0: "Empty",
    1: "Breathing",
    2: "Walking",
    3: "Fall",
}

LABELS_ZH = {
    -2: "信号不足",
    -1: "安全拒识",
    0: "空房间",
    1: "静坐呼吸",
    2: "行走",
    3: "跌倒",
}

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ShiftProof-CSI · ESP32-S3 Live Sensing Dashboard</title>
<style>
  :root {
    --bg: #0b1020;
    --panel: rgba(18, 25, 46, 0.88);
    --panel2: rgba(15, 23, 42, 0.72);
    --border: rgba(148, 163, 184, 0.16);
    --text: #e2e8f0;
    --muted: #94a3b8;
    --cyan: #38bdf8;
    --emerald: #34d399;
    --amber: #fbbf24;
    --rose: #fb7185;
    --violet: #a78bfa;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "PingFang SC", sans-serif;
    background: radial-gradient(circle at 12% 0%, #172554 0%, var(--bg) 52%), var(--bg);
    color: var(--text);
    min-height: 100vh;
    padding: 18px 22px 36px;
  }
  .wrap { max-width: 1380px; margin: 0 auto; }
  header {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 12px; margin-bottom: 16px; padding-bottom: 14px;
    border-bottom: 1px solid var(--border);
  }
  .brand h1 { font-size: 21px; font-weight: 700; letter-spacing: -0.02em; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .brand p { color: var(--muted); font-size: 13px; margin-top: 3px; }
  .pill-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .pill {
    display: inline-flex; align-items: center; gap: 7px;
    padding: 6px 12px; border-radius: 999px; font-size: 12px; font-weight: 600;
    background: rgba(30, 41, 59, 0.88); border: 1px solid var(--border);
  }
  .lang-switch {
    display: inline-flex; border-radius: 999px; overflow: hidden;
    border: 1px solid rgba(56, 189, 248, 0.35); background: rgba(15, 23, 42, 0.9);
  }
  .lang-btn {
    border: none; border-radius: 0; padding: 5px 11px; font-size: 12px; font-weight: 700;
    background: transparent; color: var(--muted); cursor: pointer;
  }
  .lang-btn.active { background: #0284c7; color: #fff; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--emerald); box-shadow: 0 0 10px var(--emerald); }
  .dot.warn { background: var(--amber); box-shadow: 0 0 10px var(--amber); }
  .dot.err { background: var(--rose); box-shadow: 0 0 10px var(--rose); }

  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 14px;
    padding: 16px 18px; backdrop-filter: blur(10px);
    box-shadow: 0 10px 30px rgba(0,0,0,0.28);
  }
  .grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
  @media (max-width: 1050px) { .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  @media (max-width: 600px) { .grid-4 { grid-template-columns: 1fr; } }

  .card-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.07em; color: var(--muted); margin-bottom: 8px; }
  .card-value { font-size: 24px; font-weight: 700; line-height: 1.2; letter-spacing: -0.02em; }
  .card-sub { font-size: 12px; color: var(--muted); margin-top: 7px; display: flex; justify-content: space-between; gap: 8px; }
  .badge-state { display: inline-block; padding: 3px 9px; border-radius: 6px; font-size: 12px; font-weight: 700; margin-top: 6px; }
  .st-still { background: rgba(52, 211, 153, 0.16); color: var(--emerald); }
  .st-micro { background: rgba(56, 189, 248, 0.16); color: var(--cyan); }
  .st-walk  { background: rgba(251, 191, 36, 0.18); color: var(--amber); }
  .st-fall  { background: rgba(251, 113, 133, 0.22); color: var(--rose); }
  .st-muted { background: rgba(148, 163, 184, 0.16); color: var(--muted); }

  .wizard {
    margin-bottom: 16px;
    border: 1px solid rgba(56, 189, 248, 0.32);
    background: linear-gradient(135deg, rgba(14, 31, 61, 0.92), rgba(18, 25, 46, 0.92));
  }
  .wiz-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 12px; }
  .wiz-head h2 { font-size: 16px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
  .wiz-tip { font-size: 12.5px; color: var(--muted); line-height: 1.5; margin-bottom: 12px; }
  .wiz-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 12px; }
  @media (max-width: 1050px) { .wiz-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  @media (max-width: 600px) { .wiz-grid { grid-template-columns: 1fr; } }
  .wiz-box {
    background: var(--panel2); border: 1px solid var(--border); border-radius: 11px; padding: 12px 13px;
    display: flex; flex-direction: column; justify-content: space-between; gap: 8px;
  }
  .wiz-box.active { border-color: var(--cyan); box-shadow: 0 0 18px rgba(56, 189, 248, 0.22); }
  .wiz-box.done { border-color: rgba(52, 211, 153, 0.45); }
  .wiz-title { display: flex; justify-content: space-between; align-items: center; font-weight: 700; font-size: 13.5px; gap: 6px; }
  .wiz-desc { font-size: 11.5px; color: var(--muted); line-height: 1.45; }
  .wiz-meta { font-size: 11.5px; color: var(--cyan); font-family: ui-monospace, monospace; white-space: nowrap; }
  .wiz-actions { display: flex; gap: 6px; margin-top: 2px; }
  .wiz-banner {
    display: none; align-items: center; justify-content: space-between; gap: 12px;
    padding: 10px 14px; border-radius: 10px; margin-bottom: 12px;
    background: rgba(56, 189, 248, 0.14); border: 1px solid rgba(56, 189, 248, 0.4);
    font-size: 13px; font-weight: 600;
  }
  .wiz-banner.show { display: flex; }
  .wiz-banner.prep { background: rgba(251, 191, 36, 0.16); border-color: rgba(251, 191, 36, 0.45); color: var(--amber); }

  .prob-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-top: 10px; }
  @media (max-width: 720px) { .prob-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  .prob-item { background: rgba(9, 13, 27, 0.55); border: 1px solid var(--border); border-radius: 8px; padding: 7px 10px; }
  .prob-top { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 5px; }

  .charts { display: grid; grid-template-columns: 1.35fr 1fr; gap: 16px; margin-bottom: 16px; }
  @media (max-width: 980px) { .charts { grid-template-columns: 1fr; } }
  .chart-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 10px; gap: 10px; }
  .chart-head h2 { font-size: 15px; font-weight: 600; }
  .chart-head span { font-size: 12px; color: var(--muted); }
  canvas { width: 100%; height: 240px; display: block; border-radius: 10px; background: rgba(9, 13, 27, 0.72); }

  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th, td { padding: 8px 8px; text-align: left; border-bottom: 1px solid rgba(148, 163, 184, 0.1); }
  th { color: var(--muted); font-weight: 600; font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; }
  td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }

  .meter-track { width: 100%; height: 7px; border-radius: 999px; background: rgba(148,163,184,0.16); overflow: hidden; margin-top: 6px; }
  .meter-fill { height: 100%; width: 0%; border-radius: 999px; transition: width 0.18s ease, background 0.18s ease; background: linear-gradient(90deg, var(--cyan), var(--emerald)); }

  button {
    font-family: inherit; font-size: 12.5px; border-radius: 8px; border: 1px solid var(--border);
    padding: 7px 11px; color: var(--text); background: rgba(30, 41, 59, 0.9); cursor: pointer; font-weight: 600;
  }
  button.primary { background: #0284c7; border-color: #38bdf8; }
  button.success { background: #059669; border-color: #34d399; }
  button.danger  { background: #be123c; border-color: #fb7185; }
  button.ghost   { background: transparent; color: var(--muted); padding: 7px 9px; font-weight: 500; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  button:hover:not(:disabled) { filter: brightness(1.12); }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <h1>ShiftProof-CSI
        <span style="font-size:12px;font-weight:700;color:var(--cyan);background:rgba(56,189,248,0.14);padding:3px 9px;border-radius:999px;">ESP32-S3 LIVE</span>
        <span id="roomActiveBadge" style="font-size:12px;font-weight:700;color:var(--amber);background:rgba(251,191,36,0.14);padding:3px 9px;border-radius:999px;"></span>
      </h1>
      <p id="subtitleText"></p>
    </div>
    <div class="pill-row">
      <div class="pill"><span id="connDot" class="dot warn"></span><span id="connText"></span></div>
      <div class="pill mono">RSSI: <strong id="pillRssi">--</strong> dBm</div>
      <div class="pill mono"><span id="lblAcc"></span>: <strong id="pillAcc">0</strong> · <span id="lblGap"></span>: <strong id="pillGap">0</strong></div>
      <div class="pill mono" style="color:var(--emerald);">Heap Allocs: <strong id="pillAlloc">0 / 0</strong></div>
      <div class="lang-switch" role="group" aria-label="Language switcher">
        <button id="btnLangEn" class="lang-btn" onclick="setLang('en')">EN</button>
        <button id="btnLangZh" class="lang-btn" onclick="setLang('zh')">中文</button>
      </div>
    </div>
  </header>

  <section class="card wizard">
    <div class="wiz-head">
      <h2 id="wizHeading"></h2>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        <span id="calAccText" class="mono" style="font-size:12px;color:var(--emerald);"></span>
        <button id="trainBtn" class="success" onclick="trainRoom()" disabled></button>
        <button id="resetAllBtn" class="ghost" onclick="clearCal('all')"></button>
      </div>
    </div>
    <div id="wizTip" class="wiz-tip"></div>

    <div id="wizBanner" class="wiz-banner">
      <span id="wizBannerText"></span>
      <button id="cancelCapBtn" class="danger" onclick="cancelCapture()"></button>
    </div>

    <div class="wiz-grid">
      <div class="wiz-box" id="box-empty">
        <div>
          <div class="wiz-title"><span id="t-empty"></span><span class="wiz-meta" id="cnt-empty"></span></div>
          <div class="wiz-desc" id="d-empty"></div>
        </div>
        <div class="wiz-actions">
          <button class="primary cap-btn" style="flex:1" onclick="startCapture('empty', 5, 24)"></button>
          <button class="ghost clr-btn" onclick="clearCal('empty')"></button>
        </div>
      </div>

      <div class="wiz-box" id="box-breathing">
        <div>
          <div class="wiz-title"><span id="t-breathing"></span><span class="wiz-meta" id="cnt-breathing"></span></div>
          <div class="wiz-desc" id="d-breathing"></div>
        </div>
        <div class="wiz-actions">
          <button class="primary cap-btn" style="flex:1" onclick="startCapture('breathing', 5, 24)"></button>
          <button class="ghost clr-btn" onclick="clearCal('breathing')"></button>
        </div>
      </div>

      <div class="wiz-box" id="box-walking">
        <div>
          <div class="wiz-title"><span id="t-walking"></span><span class="wiz-meta" id="cnt-walking"></span></div>
          <div class="wiz-desc" id="d-walking"></div>
        </div>
        <div class="wiz-actions">
          <button class="primary cap-btn" style="flex:1" onclick="startCapture('walking', 5, 24)"></button>
          <button class="ghost clr-btn" onclick="clearCal('walking')"></button>
        </div>
      </div>

      <div class="wiz-box" id="box-fall">
        <div>
          <div class="wiz-title"><span id="t-fall"></span><span class="wiz-meta" id="cnt-fall"></span></div>
          <div class="wiz-desc" id="d-fall"></div>
        </div>
        <div class="wiz-actions">
          <button class="primary cap-btn" style="flex:1" onclick="startCapture('fall', 5, 24)"></button>
          <button class="ghost clr-btn" onclick="clearCal('fall')"></button>
        </div>
      </div>
    </div>

    <div style="border-top:1px solid var(--border);padding-top:12px;">
      <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;">
        <div>
          <span id="lblRoomFast" style="font-size:12px;color:var(--muted);"></span>
          <strong id="roomFastLabel" style="font-size:19px;margin-left:6px;color:var(--cyan);">--</strong>
          <span id="roomFastConf" class="mono" style="font-size:12px;color:var(--muted);margin-left:8px;"></span>
        </div>
        <div>
          <span id="lblRoom48" style="font-size:12px;color:var(--muted);"></span>
          <strong id="room48Label" style="font-size:15px;margin-left:4px;color:var(--emerald);">--</strong>
        </div>
      </div>
      <div class="prob-grid">
        <div class="prob-item">
          <div class="prob-top"><span id="pl-empty"></span><span class="mono" id="p-empty">0%</span></div>
          <div class="meter-track"><div class="meter-fill" id="bar-empty" style="background:var(--emerald);"></div></div>
        </div>
        <div class="prob-item">
          <div class="prob-top"><span id="pl-breathing"></span><span class="mono" id="p-breathing">0%</span></div>
          <div class="meter-track"><div class="meter-fill" id="bar-breathing" style="background:var(--cyan);"></div></div>
        </div>
        <div class="prob-item">
          <div class="prob-top"><span id="pl-walking"></span><span class="mono" id="p-walking">0%</span></div>
          <div class="meter-track"><div class="meter-fill" id="bar-walking" style="background:var(--amber);"></div></div>
        </div>
        <div class="prob-item">
          <div class="prob-top"><span id="pl-fall"></span><span class="mono" id="p-fall">0%</span></div>
          <div class="meter-track"><div class="meter-fill" id="bar-fall" style="background:var(--rose);"></div></div>
        </div>
      </div>
    </div>
  </section>

  <section class="grid-4">
    <div class="card">
      <div class="card-label" id="kpiLblMotion"></div>
      <div class="card-value mono" id="kpiMotion">0.00000</div>
      <div class="meter-track"><div class="meter-fill" id="motionBar"></div></div>
      <div><span id="motionBadge" class="badge-state st-still"></span></div>
    </div>

    <div class="card">
      <div class="card-label" id="kpiLblOnChip"></div>
      <div class="card-value" id="kpiDecision">--</div>
      <div class="card-sub">
        <span><span id="lblProposed"></span>: <strong id="kpiProposed">--</strong></span>
        <span class="mono">Fall: <strong id="kpiFall">--</strong></span>
      </div>
      <div class="meter-track"><div class="meter-fill" id="fallBar" style="background:linear-gradient(90deg,var(--amber),var(--rose));"></div></div>
    </div>

    <div class="card">
      <div class="card-label" id="kpiLblBreath"></div>
      <div class="card-value mono" id="kpiBreath">-- / --</div>
      <div class="card-sub">
        <span><span id="lblBurst"></span>: <strong class="mono" id="kpiBurst">--</strong></span>
        <span><span id="lblFeatCnt"></span>: <strong class="mono" id="kpiFeatCnt">0</strong></span>
      </div>
    </div>

    <div class="card">
      <div class="card-label" id="kpiLblCompute"></div>
      <div class="card-value mono" id="kpiLatency">-- µs</div>
      <div class="card-sub">
        <span><span id="lblDsp"></span>: <strong class="mono" id="kpiDsp">-- µs</strong></span>
        <span><span id="lblHeap"></span>: <strong class="mono" id="kpiHeap">-- KiB</strong></span>
      </div>
    </div>
  </section>

  <section class="charts">
    <div class="card">
      <div class="chart-head">
        <h2 id="chartMotionTitle"></h2>
        <span id="chartMotionSub" class="mono"></span>
      </div>
      <canvas id="motionCanvas"></canvas>
    </div>

    <div class="card">
      <div class="chart-head">
        <h2 id="chartTiltTitle"></h2>
        <span id="chartTiltSub" class="mono"></span>
      </div>
      <canvas id="tiltCanvas"></canvas>
    </div>
  </section>

  <section class="card">
    <div class="chart-head">
      <h2 id="logTitle"></h2>
      <span id="logSub"></span>
    </div>
    <table>
      <thead>
        <tr>
          <th id="thWin"></th>
          <th id="thRoom48"></th>
          <th id="thOnChip"></th>
          <th class="num" id="thConf"></th>
          <th class="num" id="thBreath"></th>
          <th class="num" id="thCompute"></th>
        </tr>
      </thead>
      <tbody id="decTableBody"></tbody>
    </table>
  </section>
</div>

<script>
const I18N = {
  en: {
    pageTitle: 'ShiftProof-CSI · ESP32-S3 Live Sensing Dashboard',
    subtitle: '20 MHz HT20 LLTF Physics-Invariant Wi-Fi CSI · Live 0.5 s Room Classifier & On-Chip Zero-Alloc ISO C11 Inference',
    connecting: 'Connecting serial...',
    live4hz: 'LIVE · 4 Hz',
    waitingTx: 'Serial OK · Waiting TX',
    reconnecting: 'Reconnecting local server...',
    acc: 'RX Pkts',
    gap: 'Gaps',
    notCalibrated: 'Room Model Not Calibrated',
    calibratedBadge: n => `Room Model Active (${n} classes)`,
    wizHeading: 'Guided Room Calibration (1–2 min)',
    trainBtn: 'Calibrate & Activate Room Model',
    trainingBtn: 'Calibrating...',
    resetAll: 'Reset All',
    wizTip: '<strong>Placement tip:</strong> Power the TX board from a USB charger/power bank <strong>1.5–4 m</strong> across your room from the RX board. Record at least 2 classes (all 4 recommended, 24 s each with a <strong>5 s prep countdown</strong>). Calibration persists to <span class="mono">room_profile.json</span> and exports a C header <span class="mono">room_model_export.h</span>.',
    cancelCap: 'Cancel Capture',
    cap24: 'Capture 24s',
    clear: 'Clear',
    slotsUnit: (s, f) => `${s} slots · ${f} win`,
    classes: {
      empty: 'Empty Room',
      breathing: 'Seated Breathing',
      walking: 'Walking',
      fall: 'Fall / Impact',
      withhold: 'Withhold',
    },
    cardTitles: {
      empty: '1. Empty Room',
      breathing: '2. Seated Breathing',
      walking: '3. Walking',
      fall: '4. Simulated Fall',
    },
    cardDescs: {
      empty: 'Leave the TX–RX line-of-sight during the 5 s countdown and keep the room still for 24 s to capture static background.',
      breathing: 'Sit calmly near the TX–RX path and breathe normally for 24 s without large limb motion.',
      walking: 'Walk naturally back and forth across the TX–RX sensing zone for 24 s.',
      fall: 'Safely drop onto a bed/sofa/mat or perform a rapid squat-and-freeze (2–3 times in 24 s, staying still 3 s after each).',
    },
    prepBanner: (lbl, sec) => `Get ready [${lbl}]: starting in ${sec} s...`,
    recBanner: (lbl, sec, s, f) => `Recording [${lbl}]: ${sec} s left (${s} slots / ${f} 8s windows)`,
    lblRoomFast: 'Room-Specific Live Prediction (0.5 s fast):',
    lblRoom48: '8 s Full 48-Dim Room Model:',
    waitingCal: 'Awaiting calibration...',
    tendency: lbl => `(raw: ${lbl})`,
    confDist: (c, d) => `Conf ${c}% · Dist ${d}`,
    kpiLblMotion: 'RF-Sanitized Motion Energy (4 Hz)',
    kpiLblOnChip: 'On-Chip Simulated Reference (8 s)',
    kpiLblBreath: '16 s Breathing-Band Energy (Cl / Ti)',
    kpiLblCompute: 'ESP32-S3 Xtensa Compute',
    lblProposed: 'Proposed',
    lblBurst: 'Burst Peak',
    lblFeatCnt: '48-Dim Win',
    lblDsp: 'Slot DSP',
    lblHeap: 'Free Heap',
    waitingFirst8s: 'Waiting for 8s window',
    waitingSignal: 'Waiting for CSI',
    motionNoPkt: 'NO PACKET',
    motionInvalid: 'INVALID TONES',
    motionStill: 'STILL / BREATHING',
    motionMicro: 'MICRO-MOTION',
    motionWalk: 'MOVING / WALKING',
    motionImpulse: 'STRONG IMPULSE!',
    chartMotionTitle: 'Live RF-Sanitized Motion Curve (AGC / Phase Invariant)',
    chartMotionSub: 'log10(||z_t - z_{t-1}||²) · Last 30 s',
    impulseLine: 'Impulse Threshold (0.03)',
    chartTiltTitle: 'Dual Half-Band Power Tilt (Tilt Lower / Upper)',
    chartTiltSub: '20 MHz 52 Subcarriers · Responds to Breathing & Motion',
    logTitle: '8-Second On-Chip C11 & Room-Calibrated Log',
    logSub: 'Latest 8 windows',
    thWin: 'Window',
    thRoom48: 'Room 48-Dim Model',
    thOnChip: 'On-Chip Reference',
    thConf: 'Room Conf',
    thBreath: '16s Breath (Cl/Ti)',
    thCompute: 'ESP32-S3 Time',
    logEmpty: 'Waiting for receiver to complete an 8-second window...',
    pendingCal: 'Uncalibrated',
    looFmt: (f, d) => [f != null ? `4s Fast ${(f*100).toFixed(1)}%` : '', d != null ? `48-Dim ${(d*100).toFixed(1)}%` : ''].filter(Boolean).join(' · ') + ' (LOOCV)',
  },
  zh: {
    pageTitle: 'ShiftProof-CSI · ESP32-S3 房间专属实时感知监控台',
    subtitle: '20 MHz HT20 LLTF 物理不变 Wi-Fi CSI · 一键适配房间模型（0.5 秒快速推理 + 8 秒片上零堆分配 ISO C11）',
    connecting: '连接串口中...',
    live4hz: '实时接收中 · 4 Hz',
    waitingTx: '串口已连 · 等待发包',
    reconnecting: '正在重连本地服务...',
    acc: '已收包',
    gap: '丢槽',
    notCalibrated: '尚未校准房间模型',
    calibratedBadge: n => `房间专属模型已生效 (${n} 类)`,
    wizHeading: '我的房间专属校准向导（约 1–2 分钟）',
    trainBtn: '一键校准并启用房间模型',
    trainingBtn: '正在校准...',
    resetAll: '重置全部数据',
    wizTip: '<strong>建议摆放：</strong>把发射板 TX 插到充电宝/充电头上，放到离接收板 RX <strong>1.5–4 米</strong>的桌子另一侧或房间对面，按顺序采集至少 2 类（推荐 4 类各采 24 秒，含 <strong>5 秒准备倒计时</strong>）。校准后自动保存到 <span class="mono">room_profile.json</span> 并导出 C 头文件 <span class="mono">room_model_export.h</span>。',
    cancelCap: '取消本次采集',
    cap24: '采集 24s',
    clear: '清空',
    slotsUnit: (s, f) => `${s} 槽 · ${f} 窗`,
    classes: {
      empty: '空房间',
      breathing: '静坐呼吸',
      walking: '房间走动',
      fall: '跌倒 / 强冲击',
      withhold: '安全拒识',
    },
    cardTitles: {
      empty: '1. 空房间 (empty)',
      breathing: '2. 静坐呼吸 (breathing)',
      walking: '3. 房间走动 (walking)',
      fall: '4. 模拟跌倒 (fall)',
    },
    cardDescs: {
      empty: '点击后 5 秒内离开两块板子连线区域，保持房间无人走动 24 秒，记录静态背景底噪。',
      breathing: '坐在两块板子连线中间或近旁，保持安静正常呼吸 24 秒（不要大幅晃动）。',
      walking: '在两块板子之间自然来回走动 24 秒，采集持续人体多径扰动。',
      fall: '在床/沙发/垫子旁快速倒下或大幅快蹲后静止 3 秒（24 秒内做 2–3 次即可，注意安全）。',
    },
    prepBanner: (lbl, sec) => `请就位 [${lbl}]：准备倒计时 ${sec} 秒...`,
    recBanner: (lbl, sec, s, f) => `正在采集 [${lbl}]：剩余 ${sec} 秒（已收 ${s} 槽 / ${f} 个 8s 窗）`,
    lblRoomFast: '房间专属实时识别（0.5s 快速响应）：',
    lblRoom48: '8s 完整 48 维房间模型：',
    waitingCal: '等待校准...',
    tendency: lbl => `(倾向: ${lbl})`,
    confDist: (c, d) => `置信度 ${c}% · 距离 ${d}`,
    kpiLblMotion: '实时射频清洗运动强度 (4 Hz)',
    kpiLblOnChip: '原版片上仿真权重参考 (8s)',
    kpiLblBreath: '16 秒呼吸频带能量 (Closure / Tilt)',
    kpiLblCompute: 'ESP32-S3 Xtensa 实机算力',
    lblProposed: '原始倾向',
    lblBurst: '突发峰值',
    lblFeatCnt: '48 维已收',
    lblDsp: '单槽 DSP',
    lblHeap: '剩余堆',
    waitingFirst8s: '等待首个 8s 窗口',
    waitingSignal: '等待信号',
    motionNoPkt: '未收到包 (NO-PKT)',
    motionInvalid: '子载波无效',
    motionStill: '静止 / 呼吸 (STILL)',
    motionMicro: '微动 / 呼吸起伏 (MICRO)',
    motionWalk: '走动 / 挥手 (MOVING)',
    motionImpulse: '强烈冲击！(IMPULSE)',
    chartMotionTitle: '实时射频清洗运动曲线（抗 AGC / 相位跳变）',
    chartMotionSub: 'log10(||z_t - z_{t-1}||²) · 最近 30 秒',
    impulseLine: '强冲击阈值 (0.03)',
    chartTiltTitle: '双半带功率倾斜特征 (Tilt Lower / Upper)',
    chartTiltSub: '20 MHz 52 子载波 · 实时响应挥手/呼吸/走动',
    logTitle: '每 8 秒片上 C11 推理 & 房间模型对比日志',
    logSub: '最新 8 条',
    thWin: '窗口',
    thRoom48: '房间专属 48 维识别',
    thOnChip: '原版仿真片上输出',
    thConf: '房间置信度',
    thBreath: '16s 呼吸 (Cl/Ti)',
    thCompute: 'ESP32-S3 算力',
    logEmpty: '等待接收端完成 8 秒采样窗口...',
    pendingCal: '待校准',
    looFmt: (f, d) => [f != null ? `4s快速 ${(f*100).toFixed(1)}%` : '', d != null ? `48维 ${(d*100).toFixed(1)}%` : ''].filter(Boolean).join(' · ') + ' (LOOCV)',
  },
};

let lang = localStorage.getItem('sp_lang') === 'zh' ? 'zh' : 'en';
const T = () => I18N[lang];

const MAX_POINTS = 120;
const slots = [];
const decisions = [];
let featCount = 0;
let lastCal = null;
let lastFastPred = null;
let last48Pred = null;
let lastConnState = 'connecting';

function setLang(next) {
  lang = next === 'zh' ? 'zh' : 'en';
  localStorage.setItem('sp_lang', lang);
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  document.title = T().pageTitle;
  document.getElementById('btnLangEn').classList.toggle('active', lang === 'en');
  document.getElementById('btnLangZh').classList.toggle('active', lang === 'zh');
  applyStaticText();
  if (lastCal) updateCalUI(lastCal);
  if (slots.length) renderLatestSlot(slots[slots.length - 1]);
  if (decisions.length) renderLatestDecision(decisions[0]);
  if (lastFastPred) updateRoomPredUI(lastFastPred, false);
  if (last48Pred) updateRoomPredUI(last48Pred, true);
  renderDecisionTable();
  drawMotionChart();
  drawTiltChart();
}

function applyStaticText() {
  const t = T();
  document.getElementById('subtitleText').textContent = t.subtitle;
  document.getElementById('lblAcc').textContent = t.acc;
  document.getElementById('lblGap').textContent = t.gap;
  document.getElementById('wizHeading').textContent = t.wizHeading;
  document.getElementById('trainBtn').textContent = t.trainBtn;
  document.getElementById('resetAllBtn').textContent = t.resetAll;
  document.getElementById('wizTip').innerHTML = t.wizTip;
  document.getElementById('cancelCapBtn').textContent = t.cancelCap;
  document.querySelectorAll('.cap-btn').forEach(b => b.textContent = t.cap24);
  document.querySelectorAll('.clr-btn').forEach(b => b.textContent = t.clear);
  ['empty', 'breathing', 'walking', 'fall'].forEach(c => {
    document.getElementById('t-' + c).textContent = t.cardTitles[c];
    document.getElementById('d-' + c).textContent = t.cardDescs[c];
    document.getElementById('pl-' + c).textContent = t.classes[c];
  });
  document.getElementById('lblRoomFast').textContent = t.lblRoomFast;
  document.getElementById('lblRoom48').textContent = t.lblRoom48;
  if (!lastFastPred) document.getElementById('roomFastLabel').textContent = t.waitingCal;
  document.getElementById('kpiLblMotion').textContent = t.kpiLblMotion;
  document.getElementById('kpiLblOnChip').textContent = t.kpiLblOnChip;
  document.getElementById('kpiLblBreath').textContent = t.kpiLblBreath;
  document.getElementById('kpiLblCompute').textContent = t.kpiLblCompute;
  document.getElementById('lblProposed').textContent = t.lblProposed;
  document.getElementById('lblBurst').textContent = t.lblBurst;
  document.getElementById('lblFeatCnt').textContent = t.lblFeatCnt;
  document.getElementById('lblDsp').textContent = t.lblDsp;
  document.getElementById('lblHeap').textContent = t.lblHeap;
  if (!decisions.length) document.getElementById('kpiDecision').textContent = t.waitingFirst8s;
  if (!slots.length) document.getElementById('motionBadge').textContent = t.waitingSignal;
  document.getElementById('chartMotionTitle').textContent = t.chartMotionTitle;
  document.getElementById('chartMotionSub').textContent = t.chartMotionSub;
  document.getElementById('chartTiltTitle').textContent = t.chartTiltTitle;
  document.getElementById('chartTiltSub').textContent = t.chartTiltSub;
  document.getElementById('logTitle').textContent = t.logTitle;
  document.getElementById('logSub').textContent = t.logSub;
  document.getElementById('thWin').textContent = t.thWin;
  document.getElementById('thRoom48').textContent = t.thRoom48;
  document.getElementById('thOnChip').textContent = t.thOnChip;
  document.getElementById('thConf').textContent = t.thConf;
  document.getElementById('thBreath').textContent = t.thBreath;
  document.getElementById('thCompute').textContent = t.thCompute;
  renderConnStatus();
}

function renderConnStatus() {
  const t = T();
  const dot = document.getElementById('connDot');
  const txt = document.getElementById('connText');
  if (lastConnState === 'live') { dot.className = 'dot'; txt.textContent = t.live4hz; }
  else if (lastConnState === 'wait') { dot.className = 'dot warn'; txt.textContent = t.waitingTx; }
  else if (lastConnState === 'err') { dot.className = 'dot err'; txt.textContent = t.reconnecting; }
  else { dot.className = 'dot warn'; txt.textContent = t.connecting; }
}

function motionCategory(inc, present, valid) {
  const t = T();
  if (!present) return { text: t.motionNoPkt, cls: 'st-fall' };
  if (!valid) return { text: t.motionInvalid, cls: 'st-walk' };
  if (inc < 0.0004) return { text: t.motionStill, cls: 'st-still' };
  if (inc < 0.004)  return { text: t.motionMicro, cls: 'st-micro' };
  if (inc < 0.03)   return { text: t.motionWalk, cls: 'st-walk' };
  return { text: t.motionImpulse, cls: 'st-fall' };
}

function setupCanvas(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  if (canvas.width !== Math.round(rect.width * dpr) || canvas.height !== Math.round(rect.height * dpr)) {
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w: rect.width, h: rect.height };
}

function drawMotionChart() {
  const { ctx, w, h } = setupCanvas(document.getElementById('motionCanvas'));
  ctx.clearRect(0, 0, w, h);
  const pad = { l: 46, r: 14, t: 16, b: 24 };
  const pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
  const yMin = -5, yMax = 0.2;
  const yOf = v => pad.t + ph * (1 - (Math.max(yMin, Math.min(yMax, v)) - yMin) / (yMax - yMin));
  ctx.font = '11px ui-monospace, monospace';
  ctx.lineWidth = 1;

  [-5, -4, -3, -2, -1, 0].forEach(lv => {
    const y = yOf(lv);
    ctx.strokeStyle = 'rgba(148,163,184,0.12)';
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.fillStyle = '#64748b';
    ctx.fillText('1e' + lv, 6, y + 4);
  });

  const yImp = yOf(Math.log10(0.03));
  ctx.save();
  ctx.setLineDash([5, 5]);
  ctx.strokeStyle = 'rgba(251, 113, 133, 0.45)';
  ctx.beginPath(); ctx.moveTo(pad.l, yImp); ctx.lineTo(w - pad.r, yImp); ctx.stroke();
  ctx.fillStyle = 'rgba(251, 113, 133, 0.85)';
  ctx.fillText(T().impulseLine, pad.l + 6, yImp - 5);
  ctx.restore();

  if (slots.length < 2) return;
  const stepX = pw / (MAX_POINTS - 1);
  const startIdx = Math.max(0, MAX_POINTS - slots.length);
  const grad = ctx.createLinearGradient(0, pad.t, 0, h - pad.b);
  grad.addColorStop(0, 'rgba(56, 189, 248, 0.42)');
  grad.addColorStop(1, 'rgba(56, 189, 248, 0.02)');

  ctx.beginPath();
  slots.forEach((s, i) => {
    const x = pad.l + (startIdx + i) * stepX;
    const y = yOf(Math.log10(Math.max(s.inc, 1e-5)));
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = '#38bdf8';
  ctx.lineWidth = 2.2;
  ctx.stroke();

  const lastX = pad.l + (startIdx + slots.length - 1) * stepX;
  const firstX = pad.l + startIdx * stepX;
  ctx.lineTo(lastX, h - pad.b);
  ctx.lineTo(firstX, h - pad.b);
  ctx.closePath();
  ctx.fillStyle = grad;
  ctx.fill();

  slots.forEach((s, i) => {
    if (s.inc >= 0.03) {
      const x = pad.l + (startIdx + i) * stepX;
      const y = yOf(Math.log10(Math.max(s.inc, 1e-5)));
      ctx.fillStyle = '#fb7185';
      ctx.beginPath(); ctx.arc(x, y, 3.5, 0, Math.PI * 2); ctx.fill();
    }
  });
}

function drawTiltChart() {
  const { ctx, w, h } = setupCanvas(document.getElementById('tiltCanvas'));
  ctx.clearRect(0, 0, w, h);
  const pad = { l: 44, r: 14, t: 16, b: 24 };
  const pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;

  let lo = -0.35, hi = 0.35;
  slots.forEach(s => {
    if (s.present) {
      lo = Math.min(lo, s.tilt0 - 0.05, s.tilt1 - 0.05);
      hi = Math.max(hi, s.tilt0 + 0.05, s.tilt1 + 0.05);
    }
  });
  lo = Math.max(-1, lo); hi = Math.min(1, hi);
  const yOf = v => pad.t + ph * (1 - (v - lo) / (hi - lo));

  ctx.font = '11px ui-monospace, monospace';
  [lo, (lo + hi) / 2, hi].forEach(v => {
    const y = yOf(v);
    ctx.strokeStyle = 'rgba(148,163,184,0.12)';
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.fillStyle = '#64748b';
    ctx.fillText((v >= 0 ? '+' : '') + v.toFixed(2), 4, y + 4);
  });

  if (slots.length < 2) return;
  const stepX = pw / (MAX_POINTS - 1);
  const startIdx = Math.max(0, MAX_POINTS - slots.length);

  [['tilt0', '#34d399', 'Tilt Lower'], ['tilt1', '#a78bfa', 'Tilt Upper']].forEach(([key, color, label], idx) => {
    ctx.beginPath();
    slots.forEach((s, i) => {
      const x = pad.l + (startIdx + i) * stepX;
      const y = yOf(s[key]);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = color;
    ctx.fillText('● ' + label, pad.l + 8 + idx * 96, pad.t + 12);
  });
}

function className(key) {
  return (T().classes && T().classes[key]) || key;
}

function updateRoomPredUI(pred, isFull48) {
  if (!pred) return;
  const t = T();
  if (isFull48) {
    last48Pred = pred;
    document.getElementById('room48Label').textContent = `${className(pred.public)} (${Math.round(pred.confidence * 100)}%)`;
    return;
  }
  lastFastPred = pred;
  const el = document.getElementById('roomFastLabel');
  el.textContent = className(pred.public) + (pred.public === 'withhold' ? ' ' + t.tendency(className(pred.proposed)) : '');
  el.style.color = pred.public === 'fall' ? 'var(--rose)' :
                   pred.public === 'walking' ? 'var(--amber)' :
                   pred.public === 'breathing' ? 'var(--cyan)' :
                   pred.public === 'empty' ? 'var(--emerald)' : 'var(--muted)';
  document.getElementById('roomFastConf').textContent = t.confDist(Math.round(pred.confidence * 100), pred.distance.toFixed(2));
  ['empty', 'breathing', 'walking', 'fall'].forEach(c => {
    const pct = Math.round((pred.probs[c] || 0) * 100);
    document.getElementById('p-' + c).textContent = pct + '%';
    document.getElementById('bar-' + c).style.width = pct + '%';
  });
}

function updateCalUI(cal) {
  if (!cal) return;
  lastCal = cal;
  const t = T();
  let readyClasses = 0;
  ['empty', 'breathing', 'walking', 'fall'].forEach(c => {
    const info = cal.counts[c] || { slots: 0, feats: 0 };
    document.getElementById('cnt-' + c).textContent = t.slotsUnit(info.slots, info.feats);
    const box = document.getElementById('box-' + c);
    box.classList.toggle('active', cal.capture && cal.capture.active && cal.capture.label === c);
    box.classList.toggle('done', info.slots >= 16);
    if (info.slots >= 16 || info.feats >= 1) readyClasses++;
  });

  document.getElementById('trainBtn').disabled = readyClasses < 2 || (cal.capture && cal.capture.active);

  const banner = document.getElementById('wizBanner');
  if (cal.capture && cal.capture.active) {
    banner.classList.add('show');
    const lbl = className(cal.capture.label);
    if (cal.capture.phase === 'prep') {
      banner.classList.add('prep');
      document.getElementById('wizBannerText').textContent = t.prepBanner(lbl, cal.capture.remain_s);
    } else {
      banner.classList.remove('prep');
      document.getElementById('wizBannerText').textContent =
        t.recBanner(lbl, cal.capture.remain_s, cal.capture.collected_slots, cal.capture.collected_feats);
    }
  } else {
    banner.classList.remove('show', 'prep');
  }

  const badge = document.getElementById('roomActiveBadge');
  const accEl = document.getElementById('calAccText');
  if (cal.profile_summary && cal.profile_summary.active) {
    badge.textContent = t.calibratedBadge(cal.profile_summary.classes.length);
    badge.style.color = 'var(--emerald)';
    badge.style.background = 'rgba(52, 211, 153, 0.16)';
    accEl.textContent = t.looFmt(cal.profile_summary.fast_loo, cal.profile_summary.full48_loo);
  } else {
    badge.textContent = t.notCalibrated;
    badge.style.color = 'var(--amber)';
    badge.style.background = 'rgba(251, 191, 36, 0.14)';
    accEl.textContent = '';
  }
}

function renderLatestSlot(s) {
  lastConnState = s.present ? 'live' : 'wait';
  renderConnStatus();
  document.getElementById('pillRssi').textContent = s.present ? s.rssi : '--';
  document.getElementById('pillAcc').textContent = s.acc;
  document.getElementById('pillGap').textContent = s.gaps;
  document.getElementById('kpiDsp').textContent = s.dsp_us + ' µs';

  document.getElementById('kpiMotion').textContent = s.inc.toFixed(5);
  const logPct = Math.max(0, Math.min(100, ((Math.log10(Math.max(s.inc, 1e-5)) + 5) / 4.5) * 100));
  const bar = document.getElementById('motionBar');
  bar.style.width = logPct.toFixed(1) + '%';
  bar.style.background = s.inc >= 0.03 ? 'linear-gradient(90deg,#fbbf24,#fb7185)' :
                         s.inc >= 0.004 ? 'linear-gradient(90deg,#38bdf8,#fbbf24)' :
                         'linear-gradient(90deg,#34d399,#38bdf8)';

  const cat = motionCategory(s.inc, s.present, s.valid);
  const badge = document.getElementById('motionBadge');
  badge.textContent = cat.text;
  badge.className = 'badge-state ' + cat.cls;
}

function updateSlotUI(s) {
  slots.push(s);
  if (slots.length > MAX_POINTS) slots.shift();
  renderLatestSlot(s);
  if (s.room_fast) updateRoomPredUI(s.room_fast, false);
  drawMotionChart();
  drawTiltChart();
}

function renderLatestDecision(d) {
  const pubLbl = lang === 'zh' ? d.public_zh : d.public_en;
  const propLbl = lang === 'zh' ? d.proposed_zh : d.proposed_en;
  document.getElementById('kpiDecision').textContent = pubLbl;
  document.getElementById('kpiProposed').textContent = propLbl;
  document.getElementById('kpiFall').textContent = d.fall_score.toFixed(3);
  const fallPct = Math.max(0, Math.min(100, ((d.fall_score + 0.5) / 1.5) * 100));
  document.getElementById('fallBar').style.width = fallPct.toFixed(1) + '%';

  document.getElementById('kpiBreath').textContent = d.breath_cl.toFixed(3) + ' / ' + d.breath_ti.toFixed(3);
  document.getElementById('kpiBurst').textContent = d.burst.toFixed(4);
  document.getElementById('kpiLatency').textContent = d.compute_us + ' µs';
  document.getElementById('kpiHeap').textContent = (d.free_heap / 1024).toFixed(1) + ' KiB';
  document.getElementById('pillAlloc').textContent = d.walloc + ' / ' + d.calloc;
}

function updateDecisionUI(d) {
  decisions.unshift(d);
  if (decisions.length > 8) decisions.pop();
  renderLatestDecision(d);
  if (d.room_48) updateRoomPredUI(d.room_48, true);
  renderDecisionTable();
}

function renderDecisionTable() {
  const t = T();
  const tbody = document.getElementById('decTableBody');
  if (!decisions.length) {
    tbody.innerHTML = `<tr><td colspan="6" style="color:var(--muted);text-align:center;padding:16px;">${t.logEmpty}</td></tr>`;
    return;
  }
  tbody.innerHTML = decisions.map(x => {
    const r48 = x.room_48 ? `<strong>${className(x.room_48.public)}</strong>` : `<span style="color:var(--muted)">${t.pendingCal}</span>`;
    const rConf = x.room_48 ? Math.round(x.room_48.confidence * 100) + '%' : '--';
    const pubLbl = lang === 'zh' ? x.public_zh : x.public_en;
    const propLbl = lang === 'zh' ? x.proposed_zh : x.proposed_en;
    return `
      <tr>
        <td class="mono">E${x.epoch}·W${x.window}</td>
        <td>${r48}</td>
        <td>${pubLbl} <span style="color:var(--muted)">(${propLbl})</span></td>
        <td class="num mono">${rConf}</td>
        <td class="num mono">${x.breath_cl.toFixed(2)} / ${x.breath_ti.toFixed(2)}</td>
        <td class="num mono" style="color:var(--emerald);">${x.compute_us} µs</td>
      </tr>`;
  }).join('');
}

async function startCapture(label, prep, duration) {
  const res = await fetch(`/api/cal/start?label=${label}&prep=${prep}&duration=${duration}`, { method: 'POST' });
  updateCalUI(await res.json());
}
async function cancelCapture() {
  const res = await fetch('/api/cal/cancel', { method: 'POST' });
  updateCalUI(await res.json());
}
async function clearCal(label) {
  const res = await fetch(`/api/cal/clear?label=${label}`, { method: 'POST' });
  updateCalUI(await res.json());
}
async function trainRoom() {
  const btn = document.getElementById('trainBtn');
  btn.disabled = true;
  btn.textContent = T().trainingBtn;
  try {
    const res = await fetch('/api/cal/train', { method: 'POST' });
    const data = await res.json();
    if (data.error) alert(data.error);
    else updateCalUI(data);
  } finally {
    btn.textContent = T().trainBtn;
  }
}

async function boot() {
  setLang(lang);
  const snap = await fetch('/api/state').then(r => r.json());
  featCount = snap.feat_count || 0;
  document.getElementById('kpiFeatCnt').textContent = featCount;
  (snap.slots || []).forEach(updateSlotUI);
  (snap.decisions || []).slice().reverse().forEach(updateDecisionUI);
  if (snap.cal) updateCalUI(snap.cal);

  const es = new EventSource('/events');
  es.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.type === 'slot') updateSlotUI(msg.data);
    else if (msg.type === 'decision') updateDecisionUI(msg.data);
    else if (msg.type === 'feat') {
      featCount = msg.data.count;
      document.getElementById('kpiFeatCnt').textContent = featCount;
      if (msg.data.room_48) {
        updateRoomPredUI(msg.data.room_48, true);
        if (decisions.length > 0) {
          decisions[0].room_48 = msg.data.room_48;
          renderDecisionTable();
        }
      }
    } else if (msg.type === 'cal') updateCalUI(msg.data);
  };
  es.onerror = () => {
    lastConnState = 'err';
    renderConnStatus();
  };
}
window.addEventListener('resize', () => { drawMotionChart(); drawTiltChart(); });
boot();
</script>
</body>
</html>
"""


class LiveHub:
    def __init__(self, port: str, work_dir: Path):
        self.port = port
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.cal_data_path = work_dir / "room_calibration_data.json"
        self.profile_path = work_dir / "room_profile.json"
        self.header_path = work_dir / "room_model_export.h"

        self.lock = threading.Lock()
        self.slots = deque(maxlen=120)
        self.decisions = deque(maxlen=16)
        self.clients = set()
        self.feat_count = 0

        self.cal_data = self._load_cal_data()
        self.profile = self._load_profile()

        self.cap_active = False
        self.cap_label = ""
        self.cap_prep_end = 0.0
        self.cap_end = 0.0
        self.cap_slots = []
        self.cap_feats = []

    def _load_cal_data(self):
        if self.cal_data_path.is_file():
            try:
                return json.loads(self.cal_data_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {c: {"slot_runs": [], "feat48": []} for c in rc.CLASSES}

    def _save_cal_data_locked(self):
        self.cal_data_path.write_text(json.dumps(self.cal_data, ensure_ascii=False), encoding="utf-8")

    def _load_profile(self):
        if self.profile_path.is_file():
            try:
                return json.loads(self.profile_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return None

    def subscribe(self):
        q = queue.Queue(maxsize=128)
        with self.lock:
            self.clients.add(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            self.clients.discard(q)

    def broadcast(self, payload: dict):
        msg = f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
        with self.lock:
            dead = []
            for q in self.clients:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self.clients.discard(q)

    def _cal_status_locked(self) -> dict:
        now = time.time()
        counts = {}
        for c in rc.CLASSES:
            entry = self.cal_data.get(c, {"slot_runs": [], "feat48": []})
            counts[c] = {
                "slots": sum(len(r) for r in entry.get("slot_runs", [])),
                "feats": len(entry.get("feat48", [])),
            }
        cap = {"active": False}
        if self.cap_active:
            if now < self.cap_prep_end:
                cap = {
                    "active": True,
                    "phase": "prep",
                    "label": self.cap_label,
                    "remain_s": max(1, int(round(self.cap_prep_end - now))),
                    "collected_slots": 0,
                    "collected_feats": 0,
                }
            else:
                cap = {
                    "active": True,
                    "phase": "record",
                    "label": self.cap_label,
                    "remain_s": max(0, int(round(self.cap_end - now))),
                    "collected_slots": len(self.cap_slots),
                    "collected_feats": len(self.cap_feats),
                }
        prof_sum = {"active": False}
        if self.profile:
            fm = self.profile.get("fast_model")
            dm = self.profile.get("full48_model")
            classes = (fm or dm or {}).get("classes", [])
            prof_sum = {
                "active": bool(fm or dm),
                "classes": classes,
                "fast_loo": fm["loo_acc"] if fm else None,
                "full48_loo": dm["loo_acc"] if dm else None,
                "created_at": self.profile.get("created_at", ""),
            }
        return {"counts": counts, "capture": cap, "profile_summary": prof_sum}

    def start_capture(self, label: str, prep_s: float, dur_s: float) -> dict:
        if label not in rc.CLASSES:
            label = "empty"
        now = time.time()
        with self.lock:
            self.cap_active = True
            self.cap_label = label
            self.cap_prep_end = now + max(0.0, prep_s)
            self.cap_end = self.cap_prep_end + max(8.0, dur_s)
            self.cap_slots = []
            self.cap_feats = []
            st = self._cal_status_locked()
        self.broadcast({"type": "cal", "data": st})
        return st

    def cancel_capture(self) -> dict:
        with self.lock:
            self.cap_active = False
            self.cap_slots = []
            self.cap_feats = []
            st = self._cal_status_locked()
        self.broadcast({"type": "cal", "data": st})
        return st

    def clear_cal(self, label: str) -> dict:
        with self.lock:
            if label == "all":
                self.cal_data = {c: {"slot_runs": [], "feat48": []} for c in rc.CLASSES}
                self.profile = None
                if self.profile_path.is_file():
                    self.profile_path.unlink()
            elif label in rc.CLASSES:
                self.cal_data[label] = {"slot_runs": [], "feat48": []}
            self._save_cal_data_locked()
            st = self._cal_status_locked()
        self.broadcast({"type": "cal", "data": st})
        return st

    def train_room(self) -> dict:
        with self.lock:
            data_copy = json.loads(json.dumps(self.cal_data))
        profile = rc.train_room_profile(data_copy, self.profile_path, self.header_path)
        with self.lock:
            self.profile = profile
            st = self._cal_status_locked()
        self.broadcast({"type": "cal", "data": st})
        return st

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "slots": list(self.slots),
                "decisions": list(self.decisions),
                "feat_count": self.feat_count,
                "cal": self._cal_status_locked(),
            }

    def _tick_capture_locked(self, now: float):
        if not self.cap_active:
            return False
        if now >= self.cap_end:
            entry = self.cal_data.setdefault(self.cap_label, {"slot_runs": [], "feat48": []})
            if self.cap_slots:
                entry["slot_runs"].append(list(self.cap_slots))
            if self.cap_feats:
                entry["feat48"].extend(self.cap_feats)
            self.cap_active = False
            self.cap_slots = []
            self.cap_feats = []
            self._save_cal_data_locked()
            return True
        return True

    def handle_line(self, line: str):
        now = time.time()
        cal_to_broadcast = None

        if line.startswith("SP_SLOT,"):
            parts = line.split(",")
            if len(parts) < 13:
                return
            item = {
                "slot": int(parts[1]),
                "present": int(parts[2]),
                "rssi": int(parts[3]),
                "valid": int(parts[4]),
                "inc": float(parts[5]),
                "tilt0": float(parts[6]),
                "tilt1": float(parts[7]),
                "acc": int(parts[8]),
                "gaps": int(parts[9]),
                "filt": int(parts[10]),
                "dsp_us": int(parts[11]),
            }
            with self.lock:
                self.slots.append(item)
                if self.cap_active and now >= self.cap_prep_end and now < self.cap_end:
                    self.cap_slots.append(item)
                if self._tick_capture_locked(now):
                    cal_to_broadcast = self._cal_status_locked()
                if self.profile and self.profile.get("fast_model") and len(self.slots) >= 12 and (item["slot"] % 2 == 0):
                    fv = rc.extract_fast_features(list(self.slots)[-16:])
                    if fv is not None:
                        item["room_fast"] = rc.predict_gaussian(self.profile["fast_model"], fv)
            self.broadcast({"type": "slot", "data": item})

        elif line.startswith("SP_DEC,"):
            parts = line.split(",")
            if len(parts) < 15:
                return
            pub = int(parts[3])
            prop = int(parts[4])
            item = {
                "epoch": int(parts[1]),
                "window": int(parts[2]),
                "public": pub,
                "public_en": LABELS_EN.get(pub, str(pub)),
                "public_zh": LABELS_ZH.get(pub, str(pub)),
                "proposed": prop,
                "proposed_en": LABELS_EN.get(prop, str(prop)),
                "proposed_zh": LABELS_ZH.get(prop, str(prop)),
                "fall_score": float(parts[5]),
                "routine_score": float(parts[6]),
                "breath_cl": float(parts[7]),
                "breath_ti": float(parts[8]),
                "burst": float(parts[9]),
                "reasons": int(parts[10]),
                "compute_us": int(parts[11]),
                "walloc": int(parts[12]),
                "calloc": int(parts[13]),
                "free_heap": int(parts[14]),
            }
            with self.lock:
                self.decisions.appendleft(item)
            self.broadcast({"type": "decision", "data": item})

        elif line.startswith("SP_FEAT,"):
            parts = line.split(",")
            if len(parts) < 51:
                return
            vec = [float(x) for x in parts[3:51]]
            room_48 = None
            with self.lock:
                self.feat_count += 1
                cnt = self.feat_count
                if self.cap_active and now >= self.cap_prep_end and now < self.cap_end:
                    self.cap_feats.append(vec)
                    cal_to_broadcast = self._cal_status_locked()
                if self.profile and self.profile.get("full48_model"):
                    room_48 = rc.predict_gaussian(self.profile["full48_model"], vec)
                    if self.decisions:
                        self.decisions[0]["room_48"] = room_48
            self.broadcast({"type": "feat", "data": {"count": cnt, "room_48": room_48}})

        if cal_to_broadcast is not None:
            self.broadcast({"type": "cal", "data": cal_to_broadcast})

    def serial_loop(self):
        while True:
            fd = None
            try:
                fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
                attrs = termios.tcgetattr(fd)
                attrs[0] = attrs[1] = attrs[3] = 0
                attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
                attrs[4] = attrs[5] = termios.B115200
                attrs[6][termios.VMIN] = 0
                attrs[6][termios.VTIME] = 0
                termios.tcsetattr(fd, termios.TCSANOW, attrs)
                buf = b""
                while True:
                    r, _, _ = select.select([fd], [], [], 1.0)
                    if not r:
                        continue
                    chunk = os.read(fd, 4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        raw, buf = buf.split(b"\n", 1)
                        line = raw.decode("utf-8", errors="replace").strip()
                        if line:
                            self.handle_line(line)
            except Exception:
                time.sleep(1.0)
            finally:
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass


def make_handler(hub: LiveHub):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_json(self, obj: dict, code: int = 200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif parsed.path == "/api/state":
                self._send_json(hub.snapshot())
            elif parsed.path == "/events":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                q = hub.subscribe()
                try:
                    while True:
                        try:
                            msg = q.get(timeout=15.0)
                            self.wfile.write(msg)
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    hub.unsubscribe(q)
            else:
                self.send_error(404)

        def do_POST(self):
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if parsed.path == "/api/cal/start":
                label = qs.get("label", ["empty"])[0]
                prep = float(qs.get("prep", ["5"])[0])
                dur = float(qs.get("duration", ["24"])[0])
                self._send_json(hub.start_capture(label, prep, dur))
            elif parsed.path == "/api/cal/cancel":
                self._send_json(hub.cancel_capture())
            elif parsed.path == "/api/cal/clear":
                label = qs.get("label", ["all"])[0]
                self._send_json(hub.clear_cal(label))
            elif parsed.path == "/api/cal/train":
                try:
                    self._send_json(hub.train_room())
                except Exception as exc:
                    self._send_json({"error": str(exc)}, code=400)
            else:
                self.send_error(404)

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default="/dev/cu.usbmodem101", help="ESP32-S3 RX serial port (e.g. /dev/ttyACM0)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--http-port", type=int, default=8766)
    ap.add_argument("--work-dir", default=str(DEMO_DIR), help="Directory for room_profile.json and calibration data")
    args = ap.parse_args()

    hub = LiveHub(args.port, Path(args.work_dir))
    t = threading.Thread(target=hub.serial_loop, daemon=True)
    t.start()

    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer((args.host, args.http_port), make_handler(hub))
    print(f"ShiftProof-CSI Live Dashboard running at http://{args.host}:{args.http_port} (RX: {args.port})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
