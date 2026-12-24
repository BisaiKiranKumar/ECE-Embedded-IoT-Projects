#!/usr/bin/env python3
"""Generate the hierarchical ESP32 mesh sensor-network schematic.

Builds one KiCad child sheet per physical board:
  * Sensor_Node_1 .. Sensor_Node_5 (identical battery-powered sensor nodes)
  * Gateway_1 .. Gateway_2 (identical redundant gateways)

Each child is a unique circuit-synth subcircuit so KiCad receives globally unique
references.  Nets inside each child are local labels, so the five node grounds
and five node 3V3 rails stay isolated from one another and from the gateways.

Connectivity is emitted in net-label mode (route_wires=False).  The plugin's
wired mode was tested on a TMP102 circuit and placed wire endpoints on the pin
tips while KiCad ERC still reported the pins unconnected; label mode produced the
correct netlist.  Unused IC pins are marked with KiCad no-connect flags after
placement.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB_DIR = HERE / "libraries"
STOCK_SYMBOL_DIR = Path("/usr/share/kicad/symbols")
STOCK_FOOTPRINT_DIR = Path("/usr/share/kicad/footprints")

# circuit-synth resolves project-local custom symbols through KICAD_SYMBOL_DIR.
os.environ["KICAD_SYMBOL_DIR"] = f"{LIB_DIR}:{STOCK_SYMBOL_DIR}"

from circuit_synth import Component, Net, circuit  # noqa: E402
from circuit_synth.kicad.sch_gen.main_generator import SchematicGenerator  # noqa: E402

PROJECT_NAME = "esp32_mesh_network"
PROJECT_TITLE = "ESP32 Wireless Mesh Sensor Network"

# ---------------------------------------------------------------------------
# Library identifiers and footprints (all checked against the installed KiCad 10
# libraries; esp32_mesh is the project-local library bundled beside this script)
# ---------------------------------------------------------------------------
SYM_ESP32 = "RF_Module:ESP32-WROOM-32E"
FP_ESP32 = "RF_Module:ESP32-WROOM-32D"  # same 38-pin + EP mechanical outline

SYM_BOOST = "esp32_mesh:TPS61099DRV"
FP_BOOST = "Package_SON:WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm"

SYM_LOAD_SW = "esp32_mesh:TPS22918DBV"
FP_LOAD_SW = "Package_TO_SOT_SMD:SOT-23-6"

SYM_TMP102 = "Sensor_Temperature:TMP102xxDRL"
FP_TMP102 = "Package_TO_SOT_SMD:SOT-563"

SYM_LIS3DH = "Sensor_Motion:LIS3DH"
FP_LIS3DH = "Package_LGA:LGA-16_3x3mm_P0.5mm_LayoutBorder3x5y"

SYM_BUCK = "Regulator_Switching:TPS62162DSG"
FP_BUCK = "Package_SON:WSON-8-1EP_2x2mm_P0.5mm_EP0.9x1.6mm_ThermalVias"

SYM_CP2102N = "Interface_USB:CP2102N-Axx-xQFN28"
FP_CP2102N = "Package_DFN_QFN:QFN-28-1EP_5x5mm_P0.5mm_EP3.35x3.35mm"

SYM_USB_C = "Connector:USB_C_Receptacle_USB2.0_16P"
FP_USB_C = "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12"

FP_R0603 = "Resistor_SMD:R_0603_1608Metric"
FP_C0603 = "Capacitor_SMD:C_0603_1608Metric"
FP_C0805 = "Capacitor_SMD:C_0805_2012Metric"
FP_C1206 = "Capacitor_SMD:C_1206_3216Metric"
FP_L2520 = "Inductor_SMD:L_TDK_NLV25_2.5x2.0mm"
FP_LED0603 = "LED_SMD:LED_0603_1608Metric"
FP_SW_PUSH = "Button_Switch_SMD:SW_SPST_TL3342"
FP_HDR1X03 = "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"
FP_HDR1X04 = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
FP_JST_PH2 = "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical"

# ---------------------------------------------------------------------------
# Unused pin lists (datasheet-defined NC pins of the stock symbols are not
# listed here; these are functional pins that are intentionally left open and
# receive an explicit KiCad no-connect flag after placement).
# ---------------------------------------------------------------------------
NODE_ESP32_NC = [
    "4", "5", "6", "7", "8", "9", "10", "11", "13", "14",
    "16", "23", "24", "27", "28", "29", "30", "31",
]
GATEWAY_ESP32_NC = [
    "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14",
    "16", "23", "27", "28", "29", "30", "31", "33", "36", "37",
]
NODE_TMP102_NC = ["3"]              # ALERT left open
NODE_LIS3DH_NC = ["9", "13", "15", "16"]  # INT2, ADC3, ADC2, ADC1
GATEWAY_CP2102N_NC = [
    "1", "2", "11", "12", "13", "14", "15", "16", "17", "18",
    "19", "20", "21", "22", "23", "24", "27", "28",
]
GATEWAY_USBC_NC = ["A8", "B8"]      # SBU1, SBU2


def _part(symbol: str, ref: str, value: str, footprint: str = "", **fields) -> Component:
    """Create a component with an explicit, globally unique reference."""
    return Component(
        symbol=symbol,
        ref=ref,
        value=value,
        footprint=footprint,
        **fields,
    )


def _connect(comp: Component, pin_map: dict[str, str], nets: dict[str, Net]) -> None:
    """Connect selected physical pins by number to locally scoped named nets."""
    for pin, net_name in pin_map.items():
        comp[pin] += nets[net_name]


def _flag(nets: dict[str, Net], net_name: str, ref: str) -> None:
    flag = _part("power:PWR_FLAG", ref, "PWR_FLAG")
    flag["1"] += nets[net_name]


# ---------------------------------------------------------------------------
# Sensor node builder
# ---------------------------------------------------------------------------
def _build_sensor_node(base: int) -> None:
    """Populate the currently active circuit with one complete sensor node.

    base = 100, 200, 300, 400, 500 selects the reference-designator block.
    """
    node_nets = [
        "GND", "BAT_P", "3V3", "SW_BOOST", "FB_BOOST", "SENSOR_3V3",
        "SW_CT", "SENSOR_PWR_EN", "EN_NODE", "BOOT_NODE",
        "I2C_SDA", "I2C_SCL", "VIB_INT", "PIR_OUT", "UART_TX", "UART_RX",
        "ACC_SA0",
    ]
    # is_power=False prevents circuit-synth from auto-inserting global power
    # symbols for names such as GND/3V3. Each sheet is an independent board.
    n = {name: Net(name, is_power=False) for name in node_nets}

    # --- Battery input: 3 V / 2000 mAh external pack on 2-pin JST PH --------
    j_bat = _part(
        "Connector_Generic:Conn_01x02", f"J{base + 1}", "BAT_3V_2000mAh",
        FP_JST_PH2,
    )
    _connect(j_bat, {"1": "BAT_P", "2": "GND"}, n)
    _flag(n, "BAT_P", f"#FLG{base + 1}")
    _flag(n, "GND", f"#FLG{base + 2}")

    # --- TPS61099DRVR ultra-low-Iq synchronous boost, 3.0 V -> 3.31 V --------
    # Pin map (TI SLVSD88M, DRV package): 1 GND, 2 VOUT, 3 FB, 4 EN, 5 SW,
    # 6 VIN, 7 PowerPAD (GND).  Inductor is VIN -> SW; VOUT is the output pin.
    u_boost = _part(SYM_BOOST, f"U{base + 2}", "TPS61099DRVR", FP_BOOST)
    _connect(u_boost, {
        "1": "GND", "2": "3V3", "3": "FB_BOOST", "4": "BAT_P",
        "5": "SW_BOOST", "6": "BAT_P", "7": "GND",
    }, n)
    l_boost = _part("Device:L", f"L{base + 1}", "2.2uH/1.9A", FP_L2520)
    _connect(l_boost, {"1": "BAT_P", "2": "SW_BOOST"}, n)
    for offset, net_name, value, fp in [
        (1, "BAT_P", "10uF/10V/X5R", FP_C0805),
        (2, "BAT_P", "100nF/16V/X7R", FP_C0603),
        (3, "3V3", "10uF/10V/X5R", FP_C0805),
        (4, "3V3", "10uF/10V/X5R", FP_C0805),
        (5, "3V3", "100nF/16V/X7R", FP_C0603),
    ]:
        cap = _part("Device:C", f"C{base + offset}", value, fp)
        cap["1"] += n[net_name]
        cap["2"] += n["GND"]
    # Feedback divider: VOUT = 1.000 V * (1 + 453k/196k) = 3.311 V.
    # Divider current at 3.31 V is 5.1 uA, above 100 x the 50 nA max FB leakage.
    r_fb1 = _part("Device:R", f"R{base + 1}", "453k/1%", FP_R0603)
    r_fb2 = _part("Device:R", f"R{base + 2}", "196k/1%", FP_R0603)
    r_fb1["1"] += n["3V3"]
    r_fb1["2"] += n["FB_BOOST"]
    r_fb2["1"] += n["FB_BOOST"]
    r_fb2["2"] += n["GND"]

    # --- TPS22918DBVR load switch gates the entire sensor rail ----------------
    # Pin map (TI SLVSD76C, DBV package): 1 VIN, 2 GND, 3 ON, 4 CT, 5 QOD,
    # 6 VOUT.  ON is active high.  CT = 1000 pF gives about 1.7 ms rise time at
    # 3.3 V.  QOD is tied to VOUT to discharge the sensor rail when disabled.
    u_sw = _part(SYM_LOAD_SW, f"U{base + 3}", "TPS22918DBVR", FP_LOAD_SW)
    _connect(u_sw, {
        "1": "3V3", "2": "GND", "3": "SENSOR_PWR_EN", "4": "SW_CT",
        "5": "SENSOR_3V3", "6": "SENSOR_3V3",
    }, n)
    c_sw_in = _part("Device:C", f"C{base + 6}", "1uF/16V/X7R", FP_C0603)
    c_sw_in["1"] += n["3V3"]
    c_sw_in["2"] += n["GND"]
    c_sw_out = _part("Device:C", f"C{base + 7}", "10uF/10V/X5R", FP_C0805)
    c_sw_out["1"] += n["SENSOR_3V3"]
    c_sw_out["2"] += n["GND"]
    c_ct = _part("Device:C", f"C{base + 8}", "1000pF/50V/C0G", FP_C0603)
    c_ct["1"] += n["SW_CT"]
    c_ct["2"] += n["GND"]

    # --- ESP32-WROOM-32E-N4 module -------------------------------------------
    # Pin map (Espressif ESP32-WROOM-32E datasheet Table 3):
    # 1/15/38 GND, 2 3V3, 3 EN, 12 IO27=PIR, 25 IO0=BOOT, 26 IO4=VIB_INT,
    # 33 IO21=SDA, 34 RXD0, 35 TXD0, 36 IO22=SCL, 37 IO23=SENSOR_PWR_EN.
    u_esp = _part(SYM_ESP32, f"U{base + 4}", "ESP32-WROOM-32E-N4", FP_ESP32)
    _connect(u_esp, {
        "1": "GND", "15": "GND", "38": "GND", "39": "GND",
        "2": "3V3", "3": "EN_NODE", "12": "PIR_OUT", "25": "BOOT_NODE",
        "26": "VIB_INT", "33": "I2C_SDA", "34": "UART_RX",
        "35": "UART_TX", "36": "I2C_SCL", "37": "SENSOR_PWR_EN",
    }, n)
    c_esp1 = _part("Device:C", f"C{base + 9}", "10uF/10V/X5R", FP_C0805)
    c_esp1["1"] += n["3V3"]
    c_esp1["2"] += n["GND"]
    c_esp2 = _part("Device:C", f"C{base + 10}", "100nF/16V/X7R", FP_C0603)
    c_esp2["1"] += n["3V3"]
    c_esp2["2"] += n["GND"]

    # EN reset network and EN pushbutton.
    r_en = _part("Device:R", f"R{base + 3}", "10k/1%", FP_R0603)
    r_en["1"] += n["3V3"]
    r_en["2"] += n["EN_NODE"]
    c_en = _part("Device:C", f"C{base + 11}", "1uF/16V/X7R", FP_C0603)
    c_en["1"] += n["EN_NODE"]
    c_en["2"] += n["GND"]
    sw_en = _part("Switch:SW_Push", f"SW{base + 1}", "EN", FP_SW_PUSH)
    sw_en["1"] += n["EN_NODE"]
    sw_en["2"] += n["GND"]

    # BOOT (GPIO0) pull-up and pushbutton: hold low while releasing EN to flash.
    r_boot = _part("Device:R", f"R{base + 4}", "10k/1%", FP_R0603)
    r_boot["1"] += n["3V3"]
    r_boot["2"] += n["BOOT_NODE"]
    sw_boot = _part("Switch:SW_Push", f"SW{base + 2}", "BOOT", FP_SW_PUSH)
    sw_boot["1"] += n["BOOT_NODE"]
    sw_boot["2"] += n["GND"]

    # Programming / UART header: 1 GND, 2 TXD0, 3 RXD0, 4 3V3.
    j_uart = _part(
        "Connector_Generic:Conn_01x04", f"J{base + 2}", "UART_PROG", FP_HDR1X04,
    )
    _connect(j_uart, {"1": "GND", "2": "UART_TX", "3": "UART_RX", "4": "3V3"}, n)

    # --- TMP102AIDRLT temperature sensor (I2C address 0x48) ------------------
    # Pin map: 1 SCL, 2 GND, 3 ALERT (open), 4 ADD0=GND -> 0x48, 5 V+, 6 SDA.
    u_temp = _part(SYM_TMP102, f"U{base + 5}", "TMP102AIDRLT", FP_TMP102)
    _connect(u_temp, {
        "1": "I2C_SCL", "2": "GND", "4": "GND", "5": "SENSOR_3V3", "6": "I2C_SDA",
    }, n)
    c_temp = _part("Device:C", f"C{base + 12}", "100nF/16V/X7R", FP_C0603)
    c_temp["1"] += n["SENSOR_3V3"]
    c_temp["2"] += n["GND"]

    # --- LIS3DHTR vibration / motion accelerometer (I2C address 0x18) --------
    # Pin map (ST Doc ID 17530): 1 VDD_IO, 2/3 NC, 4 SCL, 5/10/12 GND,
    # 6 SDA, 7 SDO/SA0=low via 10k -> 0x18, 8 CS=SENSOR_3V3 -> I2C mode,
    # 9 INT2 (open), 11 INT1 -> VIB_INT, 13/15/16 ADC3/2/1 (open), 14 VDD.
    u_acc = _part(SYM_LIS3DH, f"U{base + 6}", "LIS3DHTR", FP_LIS3DH)
    _connect(u_acc, {
        "1": "SENSOR_3V3", "4": "I2C_SCL", "5": "GND", "6": "I2C_SDA",
        "7": "ACC_SA0", "8": "SENSOR_3V3", "10": "GND", "11": "VIB_INT",
        "12": "GND", "14": "SENSOR_3V3",
    }, n)
    r_sa0 = _part("Device:R", f"R{base + 8}", "10k/1%", FP_R0603)
    r_sa0["1"] += n["ACC_SA0"]
    r_sa0["2"] += n["GND"]
    c_acc1 = _part("Device:C", f"C{base + 13}", "100nF/16V/X7R", FP_C0603)
    c_acc1["1"] += n["SENSOR_3V3"]
    c_acc1["2"] += n["GND"]
    c_acc2 = _part("Device:C", f"C{base + 14}", "10uF/10V/X5R", FP_C0805)
    c_acc2["1"] += n["SENSOR_3V3"]
    c_acc2["2"] += n["GND"]

    # I2C pull-ups on the switched sensor rail, so they do not leak into
    # unpowered sensors during deep sleep.
    r_sda = _part("Device:R", f"R{base + 5}", "4.7k/1%", FP_R0603)
    r_sda["1"] += n["SENSOR_3V3"]
    r_sda["2"] += n["I2C_SDA"]
    r_scl = _part("Device:R", f"R{base + 6}", "4.7k/1%", FP_R0603)
    r_scl["1"] += n["SENSOR_3V3"]
    r_scl["2"] += n["I2C_SCL"]

    # --- PIR motion-sensor module interface ----------------------------------
    # 3-pin header for an external 3.3 V PIR module: 1 GND, 2 SENSOR_3V3,
    # 3 PIR_OUT (to ESP32 IO27 / RTC GPIO).  100k pulldown keeps PIR_OUT low
    # while the switched sensor rail is off.  Verify the purchased module's
    # pin order before assembly.
    j_pir = _part(
        "Connector_Generic:Conn_01x03", f"J{base + 3}", "PIR_3V3_MODULE",
        FP_HDR1X03,
    )
    _connect(j_pir, {"1": "GND", "2": "SENSOR_3V3", "3": "PIR_OUT"}, n)
    r_pir = _part("Device:R", f"R{base + 7}", "100k/1%", FP_R0603)
    r_pir["1"] += n["PIR_OUT"]
    r_pir["2"] += n["GND"]
    c_pir = _part("Device:C", f"C{base + 15}", "100nF/16V/X7R", FP_C0603)
    c_pir["1"] += n["SENSOR_3V3"]
    c_pir["2"] += n["GND"]


# ---------------------------------------------------------------------------
# Gateway builder
# ---------------------------------------------------------------------------
def _build_gateway(base: int) -> None:
    """Populate the currently active circuit with one complete gateway."""
    gw_nets = [
        "GND", "VBUS", "USB_CC1", "USB_CC2", "USB_DP", "USB_DN",
        "USB_VBUS_SENSE", "SW_BUCK", "3V3", "EN_GW", "BOOT_GW",
        "UART_TX", "UART_RX", "CP_VDD", "CP_RST",
        "STATUS_LED", "LINK_LED", "PWR_LED_A", "STATUS_LED_A", "LINK_LED_A",
    ]
    n = {name: Net(name, is_power=False) for name in gw_nets}

    _flag(n, "VBUS", f"#FLG{base + 1}")
    _flag(n, "GND", f"#FLG{base + 2}")
    _flag(n, "CP_VDD", f"#FLG{base + 3}")
    _flag(n, "3V3", f"#FLG{base + 4}")  # 3V3 is driven via L from the buck SW pin

    # --- USB-C 16-pin receptacle: 5 V power + USB 2.0 full-speed data ---------
    # HRO TYPE-C-31-M-12 / USB 2.0 16P pin map:
    # A1/A12/B1/B12 GND, A4/A9/B4/B9 VBUS, A5 CC1, B5 CC2,
    # A6/B6 D+, A7/B7 D-, A8/B8 SBU (open), S1 shield.
    j_usb = _part(SYM_USB_C, f"J{base + 1}", "USB-C_5V_16P", FP_USB_C)
    _connect(j_usb, {
        "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "S1": "GND",
        "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
        "A5": "USB_CC1", "B5": "USB_CC2",
        "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DN", "B7": "USB_DN",
    }, n)
    r_cc1 = _part("Device:R", f"R{base + 1}", "5.1k/1%", FP_R0603)
    r_cc1["1"] += n["USB_CC1"]
    r_cc1["2"] += n["GND"]
    r_cc2 = _part("Device:R", f"R{base + 2}", "5.1k/1%", FP_R0603)
    r_cc2["1"] += n["USB_CC2"]
    r_cc2["2"] += n["GND"]

    c_vbus1 = _part("Device:C", f"C{base + 1}", "22uF/10V/X5R", FP_C1206)
    c_vbus1["1"] += n["VBUS"]
    c_vbus1["2"] += n["GND"]
    c_vbus2 = _part("Device:C", f"C{base + 2}", "100nF/25V/X7R", FP_C0603)
    c_vbus2["1"] += n["VBUS"]
    c_vbus2["2"] += n["GND"]

    # --- TPS62162DSGR fixed 3.3 V, 1 A synchronous buck ----------------------
    # Pin map (TI SLVSAM2E, DSG package): 1 PGND, 2 VIN, 3 EN, 4 AGND, 5 FB,
    # 6 VOS, 7 SW, 8 PG, 9 exposed pad.  FB is tied to AGND for the fixed
    # 3.3 V version; VOS senses the output rail after the 2.2 uH inductor.
    u_reg = _part(SYM_BUCK, f"U{base + 1}", "TPS62162DSGR", FP_BUCK)
    _connect(u_reg, {
        "1": "GND", "2": "VBUS", "3": "VBUS", "4": "GND", "5": "GND",
        "6": "3V3", "7": "SW_BUCK", "9": "GND",
    }, n)
    l_reg = _part("Device:L", f"L{base + 1}", "2.2uH/1.9A", FP_L2520)
    l_reg["1"] += n["SW_BUCK"]
    l_reg["2"] += n["3V3"]
    c_reg_in = _part("Device:C", f"C{base + 3}", "10uF/25V/X5R", FP_C0805)
    c_reg_in["1"] += n["VBUS"]
    c_reg_in["2"] += n["GND"]
    c_reg_out = _part("Device:C", f"C{base + 4}", "22uF/10V/X5R", FP_C0805)
    c_reg_out["1"] += n["3V3"]
    c_reg_out["2"] += n["GND"]
    c_reg_out2 = _part("Device:C", f"C{base + 5}", "100nF/16V/X7R", FP_C0603)
    c_reg_out2["1"] += n["3V3"]
    c_reg_out2["2"] += n["GND"]

    # --- ESP32-WROOM-32E-N4 gateway controller --------------------------------
    # 12 IO27 and 13 IO14 are not used here.  IO2 (pin 24) and IO4 (pin 26)
    # drive status LEDs; IO2 is a strapping pin and its LED is returned to GND
    # so the pin is not pulled high at reset.
    u_esp = _part(SYM_ESP32, f"U{base + 2}", "ESP32-WROOM-32E-N4", FP_ESP32)
    _connect(u_esp, {
        "1": "GND", "15": "GND", "38": "GND", "39": "GND",
        "2": "3V3", "3": "EN_GW", "24": "STATUS_LED", "25": "BOOT_GW",
        "26": "LINK_LED", "34": "UART_RX", "35": "UART_TX",
    }, n)
    c_esp1 = _part("Device:C", f"C{base + 6}", "10uF/10V/X5R", FP_C0805)
    c_esp1["1"] += n["3V3"]
    c_esp1["2"] += n["GND"]
    c_esp2 = _part("Device:C", f"C{base + 7}", "100nF/16V/X7R", FP_C0603)
    c_esp2["1"] += n["3V3"]
    c_esp2["2"] += n["GND"]

    r_en = _part("Device:R", f"R{base + 3}", "10k/1%", FP_R0603)
    r_en["1"] += n["3V3"]
    r_en["2"] += n["EN_GW"]
    c_en = _part("Device:C", f"C{base + 8}", "1uF/16V/X7R", FP_C0603)
    c_en["1"] += n["EN_GW"]
    c_en["2"] += n["GND"]
    sw_en = _part("Switch:SW_Push", f"SW{base + 1}", "EN", FP_SW_PUSH)
    sw_en["1"] += n["EN_GW"]
    sw_en["2"] += n["GND"]

    r_boot = _part("Device:R", f"R{base + 4}", "10k/1%", FP_R0603)
    r_boot["1"] += n["3V3"]
    r_boot["2"] += n["BOOT_GW"]
    sw_boot = _part("Switch:SW_Push", f"SW{base + 2}", "BOOT", FP_SW_PUSH)
    sw_boot["1"] += n["BOOT_GW"]
    sw_boot["2"] += n["GND"]

    # --- CP2102N-A02-GQFN28 USB-to-UART bridge, bus-powered -------------------
    # Pin map: 3 GND, 4 D+, 5 D-, 6 VDD (internal LDO output, net CP_VDD),
    # 7 VREGIN=VBUS, 8 VBUS=sense divider, 9 RSTb=CP_RST, 25 RXD=UART_TX
    # (ESP32 TXD0), 26 TXD=UART_RX (ESP32 RXD0), 29 EP=GND.
    u_br = _part(SYM_CP2102N, f"U{base + 3}", "CP2102N-A02-GQFN28", FP_CP2102N)
    _connect(u_br, {
        "3": "GND", "4": "USB_DP", "5": "USB_DN", "6": "CP_VDD",
        "7": "VBUS", "8": "USB_VBUS_SENSE", "9": "CP_RST",
        "25": "UART_TX", "26": "UART_RX", "29": "GND",
    }, n)
    r_vbus_top = _part("Device:R", f"R{base + 5}", "22.1k/1%", FP_R0603)
    r_vbus_top["1"] += n["VBUS"]
    r_vbus_top["2"] += n["USB_VBUS_SENSE"]
    r_vbus_bot = _part("Device:R", f"R{base + 6}", "47.5k/1%", FP_R0603)
    r_vbus_bot["1"] += n["USB_VBUS_SENSE"]
    r_vbus_bot["2"] += n["GND"]
    r_rst = _part("Device:R", f"R{base + 7}", "1k/1%", FP_R0603)
    r_rst["1"] += n["CP_VDD"]
    r_rst["2"] += n["CP_RST"]

    for offset, net_name, value, fp in [
        (9, "CP_VDD", "4.7uF/10V/X5R", FP_C0603),
        (10, "CP_VDD", "100nF/16V/X7R", FP_C0603),
        (11, "VBUS", "4.7uF/10V/X5R", FP_C0603),
        (12, "VBUS", "100nF/16V/X7R", FP_C0603),
    ]:
        cap = _part("Device:C", f"C{base + offset}", value, fp)
        cap["1"] += n[net_name]
        cap["2"] += n["GND"]

    # --- Power and status LEDs ------------------------------------------------
    r_pwr = _part("Device:R", f"R{base + 8}", "1k/1%", FP_R0603)
    r_pwr["1"] += n["3V3"]
    r_pwr["2"] += n["PWR_LED_A"]
    d_pwr = _part("Device:LED", f"D{base + 1}", "GREEN", FP_LED0603)
    d_pwr["2"] += n["PWR_LED_A"]
    d_pwr["1"] += n["GND"]

    r_stat = _part("Device:R", f"R{base + 9}", "1k/1%", FP_R0603)
    r_stat["1"] += n["STATUS_LED"]
    r_stat["2"] += n["STATUS_LED_A"]
    d_stat = _part("Device:LED", f"D{base + 2}", "GREEN", FP_LED0603)
    d_stat["2"] += n["STATUS_LED_A"]
    d_stat["1"] += n["GND"]

    r_link = _part("Device:R", f"R{base + 10}", "1k/1%", FP_R0603)
    r_link["1"] += n["LINK_LED"]
    r_link["2"] += n["LINK_LED_A"]
    d_link = _part("Device:LED", f"D{base + 3}", "BLUE", FP_LED0603)
    d_link["2"] += n["LINK_LED_A"]
    d_link["1"] += n["GND"]


# ---------------------------------------------------------------------------
# Hierarchical sheets (unique circuit names => unique child files/references)
# ---------------------------------------------------------------------------
@circuit(name="Sensor_Node_1")
def sensor_node_1():
    """Sensor node 1: ESP32 mesh node, 3 V/2000 mAh battery, TPS61099 boost, TPS22918 sensor load switch, TMP102, LIS3DH, PIR header."""
    _build_sensor_node(100)


@circuit(name="Sensor_Node_2")
def sensor_node_2():
    """Sensor node 2: identical to Sensor_Node_1 with 200-series references."""
    _build_sensor_node(200)


@circuit(name="Sensor_Node_3")
def sensor_node_3():
    """Sensor node 3: identical to Sensor_Node_1 with 300-series references."""
    _build_sensor_node(300)


@circuit(name="Sensor_Node_4")
def sensor_node_4():
    """Sensor node 4: identical to Sensor_Node_1 with 400-series references."""
    _build_sensor_node(400)


@circuit(name="Sensor_Node_5")
def sensor_node_5():
    """Sensor node 5: identical to Sensor_Node_1 with 500-series references."""
    _build_sensor_node(500)


@circuit(name="Gateway_1")
def gateway_1():
    """Redundant gateway 1: ESP32, USB-C 5 V input, TPS62162 3.3 V buck, CP2102N USB-UART, power/status LEDs."""
    _build_gateway(600)


@circuit(name="Gateway_2")
def gateway_2():
    """Redundant gateway 2: identical to Gateway_1 with 700-series references."""
    _build_gateway(700)


@circuit(name="esp32_mesh_network")
def build_system():
    """ESP32 wireless mesh sensor network. Five identical battery-powered sensor-node sheets (Sensor_Node_1..5) and two redundant gateway sheets (Gateway_1..2). Each sheet is an independent board: local labels keep GND and 3V3 isolated per sheet."""
    sensor_node_1()
    sensor_node_2()
    sensor_node_3()
    sensor_node_4()
    sensor_node_5()
    gateway_1()
    gateway_2()


# ---------------------------------------------------------------------------
# Post-placement no-connect annotation and project library tables
# ---------------------------------------------------------------------------
def _node_designators(base: int) -> list[tuple[str, list[str]]]:
    return [
        (f"U{base + 4}", NODE_ESP32_NC),
        (f"U{base + 5}", NODE_TMP102_NC),
        (f"U{base + 6}", NODE_LIS3DH_NC),
    ]


def _gateway_designators(base: int) -> list[tuple[str, list[str]]]:
    return [
        (f"U{base + 2}", GATEWAY_ESP32_NC),
        (f"U{base + 3}", GATEWAY_CP2102N_NC),
        (f"J{base + 1}", GATEWAY_USBC_NC),
        (f"U{base + 1}", ["8"]),
    ]


def _localize_child_labels(sheet_path: Path) -> int:
    """Convert generated hierarchical labels in a child sheet to local labels.

    circuit-synth emits hierarchical labels for every net in a child sheet.  With
    no sheet pins at the root, identical hierarchical labels across sibling sheets
    merge in KiCad ERC/netlist (for example Sensor_Node_1/GND with Gateway_2/GND).
    Each child here is an independent board, so its net names must be local to the
    sheet.  Local labels inside SENSOR_Node_n.kicad_sch stay scoped to that sheet.
    """
    text = sheet_path.read_text()
    text, count = re.subn(
        r'\(hierarchical_label ("(?:[^"\\]|\\.)*")\s*\n\s*\(shape [^)]+\)',
        r'(label \1',
        text,
    )
    if "hierarchical_label" in text:
        raise RuntimeError(f"Unconverted hierarchical label remains in {sheet_path.name}")
    sheet_path.write_text(text)
    return count


def _move_child_note_box(sheet_path: Path) -> None:
    """Move the generated blue note box to the empty lower-left A3 area."""
    text = sheet_path.read_text()
    old_box = "(at 184 110 0.0000)\n\t\t(size 80 30)"
    new_box = "(at 20 240 0.0000)\n\t\t(size 250 30)"
    if old_box in text:
        sheet_path.write_text(text.replace(old_box, new_box, 1))


def _add_no_connects(sheet_path: Path, nc_map: list[tuple[str, list[str]]]) -> int:
    """Add KiCad no-connect flags to the listed unconnected physical pins."""
    from kicad_sch_api import Schematic

    sch = Schematic.load(str(sheet_path))
    added = 0
    for ref, pins in nc_map:
        for pin in pins:
            pos = sch.get_component_pin_position(ref, pin)
            if pos is None:
                raise RuntimeError(f"Pin not found for no-connect: {sheet_path.name} {ref}.{pin}")
            sch.no_connects.add((pos.x, pos.y))
            added += 1
    sch.save(str(sheet_path))
    return added


def _strip_root_sheet_pins(root_path: Path) -> tuple[int, int, int]:
    """Remove root sheet pins and their stub wires/labels.

    The root is a system overview: each child sheet is an independent board, so
    there are no inter-sheet signals.  circuit-synth still infers sheet pins from
    same-named nets in sibling children; leaving those pins would imply shared
    rails that do not exist.
    """
    text = root_path.read_text()
    text, pin_count = re.subn(
        r'\n\t\t\(pin "[^"]+" [a-z_]+(?:\n\t\t\t[^\n]*)*\n\t\t\)',
        "",
        text,
    )
    text, wire_count = re.subn(
        r'\n\t\(wire\n(?:(?!\t\)\n)\t+[^\n]*\n)*\t\)',
        "",
        text,
    )
    text, label_count = re.subn(
        r'\n\t\(label "[^"]+"\n(?:(?!\t\)\n)\t+[^\n]*\n)*\t\)',
        "",
        text,
    )
    root_path.write_text(text)
    return pin_count, wire_count, label_count


def _write_library_tables() -> None:
    """Point project-local symbol/footprint tables at the bundled and stock libs."""
    symbol_libs = [
        "esp32_mesh", "Device", "power", "Connector_Generic", "Connector",
        "RF_Module", "Regulator_Switching", "Sensor_Temperature",
        "Sensor_Motion", "Switch", "Interface_USB",
    ]
    footprint_libs = [
        "RF_Module", "Package_SON", "Package_TO_SOT_SMD", "Capacitor_SMD",
        "Resistor_SMD", "Inductor_SMD", "Package_LGA", "Button_Switch_SMD",
        "Connector_PinHeader_2.54mm", "Connector_JST", "Connector_USB",
        "Package_DFN_QFN", "LED_SMD",
    ]
    sym_rows = []
    for lib in symbol_libs:
        if lib == "esp32_mesh":
            uri = "${KIPRJMOD}/libraries/esp32_mesh.kicad_sym"
            descr = "Project-local verified symbols"
        else:
            uri = str(STOCK_SYMBOL_DIR / f"{lib}.kicad_sym")
            descr = "KiCad 10 stock symbols"
        sym_rows.append(
            f'  (lib (name "{lib}")(type "KiCad")(uri "{uri}")(options "")(descr "{descr}"))'
        )
    (HERE / "sym-lib-table").write_text(
        "(sym_lib_table\n  (version 7)\n" + "\n".join(sym_rows) + "\n)\n"
    )
    fp_rows = []
    for lib in footprint_libs:
        uri = str(STOCK_FOOTPRINT_DIR / f"{lib}.pretty")
        fp_rows.append(
            f'  (lib (name "{lib}")(type "KiCad")(uri "{uri}")(options "")(descr "KiCad 10 stock footprints"))'
        )
    (HERE / "fp-lib-table").write_text(
        "(fp_lib_table\n  (version 7)\n" + "\n".join(fp_rows) + "\n)\n"
    )


def main() -> None:
    json_path = HERE / f"{PROJECT_NAME}.json"
    design = build_system()
    design.generate_json_netlist(str(json_path))

    gen = SchematicGenerator(str(HERE.parent), PROJECT_NAME)
    gen.paper_size = "A2"
    result = gen.generate_project(
        json_file=str(json_path),
        force_regenerate=True,
        generate_pcb=False,
        placement_algorithm="hierarchical",
        schematic_placement_config={"route_wires": False},
    )
    if not result.get("success", True):
        raise RuntimeError(result.get("error", "KiCad generation failed"))

    nc_count = 0
    label_count = 0
    for idx, base in enumerate((100, 200, 300, 400, 500), start=1):
        sheet = HERE / f"Sensor_Node_{idx}.kicad_sch"
        label_count += _localize_child_labels(sheet)
        nc_count += _add_no_connects(sheet, _node_designators(base))
        _move_child_note_box(sheet)
    for idx, base in enumerate((600, 700), start=1):
        sheet = HERE / f"Gateway_{idx}.kicad_sch"
        label_count += _localize_child_labels(sheet)
        nc_count += _add_no_connects(sheet, _gateway_designators(base))
        _move_child_note_box(sheet)
    root_path = HERE / f"{PROJECT_NAME}.kicad_sch"
    root_pins, root_wires, root_labels = _strip_root_sheet_pins(root_path)
    _write_library_tables()

    print(
        f"Generated {PROJECT_NAME}: {label_count} local net labels converted, "
        f"{nc_count} explicit no-connect flags added; root cleaned of "
        f"{root_pins} sheet pins, {root_wires} stub wires, {root_labels} stub labels"
    )


if __name__ == "__main__":
    main()
