<p align="center">
  <img src="assets/banner.png" alt="Intelligent_Systems_IoT Banner" width="100%">
</p>

<h1 align="center">Intelligent_Systems_IoT</h1>

<p align="center">
  <b>2-Layer ESP32 Hardware & IoT PCB Designs — Built with Agent-EDA, KiCad, and Freerouting</b>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/KiCad-10-blue?style=flat-square" alt="KiCad">
  <img src="https://img.shields.io/badge/Board-2--Layer%20PCB-green?style=flat-square" alt="2-Layer PCB">
  <img src="https://img.shields.io/badge/MCU-ESP32-red?style=flat-square" alt="ESP32">
  <img src="https://img.shields.io/badge/Workflow-Agent--EDA%20%7C%20Linux%20Ubuntu-lightgrey?style=flat-square" alt="Workflow">
</p>

---

## Overview

This folder contains two complete **2-layer PCB hardware projects** designed around the **ESP32** ecosystem. The schematics and design workflows were initiated on **Ubuntu Linux** using **Agent-EDA** (by BoltzPCB), followed by layout, autorouting via **Freerouting**, and Design Rule Check (DRC) verification in **KiCad**.

### Repository Structure

```text
PCB_DESIGN_PROJECT/
├── assets/
│   ├── banner.png                  # Repository banner logo
│   ├── smart_plug_3d.png           # 3D render of ESP32 Smart Plug
│   └── mesh_network_3d.png         # 3D render of ESP32 Mesh Network
├── esp32_smart_plug/               # AC-to-DC power control & metering PCB
│   ├── schematics/
│   └── pcb/
├── esp32_mesh_network/             # Wireless mesh nodes & gateway PCBs
│   ├── schematics/
│   └── pcb/
├── ESP32_Smart_Plug_Report.pdf     # Project report
└── README.md
