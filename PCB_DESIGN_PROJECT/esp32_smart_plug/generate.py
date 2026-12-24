#!/usr/bin/env python3
"""
ESP32 Smart Plug — KiCad 10 schematic generator (circuit-synth).

Five functional blocks, one child sheet each:
  1. mcu            ESP32-WROOM-32E, EN/BOOT buttons, decoupling, UART header
  2. power_supply   HLK-PM01 isolated AC-DC 5 V + AMS1117-3.3 LDO
  3. relay_control  G5LE-1 DC5 relay, S8050 NPN driver, flyback, status LED
  4. ac_safety      AC in/out terminals, fuse, MOV, relay contact chain
  5. power_meter    BL0937 + 1 mOhm shunt + divider, isolated 3V3 + Si8641

Ground domains (see DESIGN_NOTES.md):
  GND        ESP32 / 5 V / 3 V3 domain (isolated from mains by HLK-PM01)
  METER_GND  line-side metering domain = neutral at the load end of the shunt

Post-processing applied after generation (see postprocess()):
  - root sheet: drop phantom sheet pins/labels for global power nets
    (GND, 3V3, +5V) — children use global power symbols, not sheet pins
  - explicit no-connect flags for intentionally unused pins
  - project sym-lib-table / fp-lib-table for the stock KiCad libraries

Run with the kicad_generation plugin Python:
  kicad_schematic_generate  (tool)
"""

from pathlib import Path
import re

from circuit_synth import Component, Net, circuit
from circuit_synth.kicad.sch_gen.main_generator import SchematicGenerator

# --------------------------------------------------------------------------
# Reference designators (project-wide unique)
# --------------------------------------------------------------------------
# MCU block
R_EN1, R_BOOT1, R_TX1, R_RX1 = "R1", "R2", "R3", "R4"
C_EN1, C_DEC1, C_DEC2, C_DEC3 = "C1", "C3", "C4", "C5"
SW_EN1, SW_BOOT1 = "SW1", "SW2"
J_UART1 = "J1"
U_MCU1 = "U1"

# Power supply block
U_PSU1, U_LDO1 = "U2", "U3"
C_PSU_IN1, C_PSU_OUT1, C_LDO_IN1, C_LDO_OUT1 = "C6", "C7", "C8", "C9"
C_LDO_DEC1 = "C10"

# Relay block
K_REL1 = "K1"
Q_DRV1 = "Q1"
R_BASE1, R_LED1, R_PD1 = "R5", "R6", "R18"
D_FLY1 = "D1"
LED1 = "D2"

# AC safety block
J_ACIN1, J_ACOUT1 = "J2", "J3"
F_FUSE1 = "F1"
RV_MOV1 = "RV1"

# Metering block
U_METER1 = "U4"
U_ISO1 = "U5"
U_DCDC1 = "U6"
R_SHUNT1 = "R7"
R_VP1, R_VP2, R_VP3, R_VP4, R_VP5, R_VP6 = "R8", "R9", "R10", "R11", "R12", "R13"
R_VP_BOT1 = "R14"
R_IP1, R_IN1 = "R15", "R16"
R_SEL1 = "R17"
C_IP1, C_IN1, C_VP1, C_VDD_M1 = "C11", "C12", "C13", "C14"
C_M3V3_1, C_M3V3_2 = "C15", "C16"
C_ISO_D1, C_ISO_D2 = "C17", "C18"

# PWR_FLAG reference designators
FLG_AC_L_IN, FLG_AC_N, FLG_AC_L_FUSED = "#FLG01", "#FLG02", "#FLG03"
FLG_5V, FLG_3V3, FLG_GND = "#FLG04", "#FLG05", "#FLG06"
FLG_M3V3, FLG_METER_GND = "#FLG07", "#FLG08"


# --------------------------------------------------------------------------
# Component factory helpers
# --------------------------------------------------------------------------
def res(ref, value, footprint="Resistor_SMD:R_0805_2012Metric"):
    return Component(symbol="Device:R", ref=ref, value=value, footprint=footprint)


def cap(ref, value, footprint="Capacitor_SMD:C_0805_2012Metric"):
    return Component(symbol="Device:C", ref=ref, value=value, footprint=footprint)


def cpol(ref, value, footprint="Capacitor_THT:CP_Radial_D6.3mm_P2.50mm"):
    return Component(symbol="Device:C_Polarized", ref=ref, value=value, footprint=footprint)


def pwr_flag(ref, net_name):
    """KiCad PWR_FLAG marking net_name as a driven power source for ERC."""
    flag = Component(symbol="power:PWR_FLAG", ref=ref, value="PWR_FLAG")
    flag["1"] += Net(net_name)
    return flag


# --------------------------------------------------------------------------
# Block 1: MCU
# --------------------------------------------------------------------------
@circuit(name="mcu")
def mcu_block():
    u = Component(
        symbol="RF_Module:ESP32-WROOM-32E",
        ref=U_MCU1,
        value="ESP32-WROOM-32E",
        footprint="RF_Module:ESP32-WROOM-32D",
    )
    # Power
    u["2"] += Net("3V3")
    for p in ("1", "15", "38", "39"):
        u[p] += Net("GND")

    # EN: 10k pull-up + 1uF to GND + button to GND
    r_en = res(R_EN1, "10k")
    c_en = cap(C_EN1, "1uF")
    sw_en = Component(
        symbol="Switch:SW_Push", ref=SW_EN1, value="EN",
        footprint="Button_Switch_THT:SW_PUSH_6mm",
    )
    r_en["1"] += Net("3V3")
    r_en["2"] += Net("EN")
    c_en["1"] += Net("EN")
    c_en["2"] += Net("GND")
    sw_en["1"] += Net("EN")
    sw_en["2"] += Net("GND")
    u["3"] += Net("EN")

    # BOOT (IO0): 10k pull-up + button to GND
    r_boot = res(R_BOOT1, "10k")
    sw_boot = Component(
        symbol="Switch:SW_Push", ref=SW_BOOT1, value="BOOT",
        footprint="Button_Switch_THT:SW_PUSH_6mm",
    )
    r_boot["1"] += Net("3V3")
    r_boot["2"] += Net("BOOT")
    sw_boot["1"] += Net("BOOT")
    sw_boot["2"] += Net("GND")
    u["25"] += Net("BOOT")

    # Decoupling on 3V3
    for ref, val in ((C_DEC1, "10uF"), (C_DEC2, "100nF"), (C_DEC3, "100nF")):
        c = cap(ref, val)
        c["1"] += Net("3V3")
        c["2"] += Net("GND")

    # UART programming header: 1=GND 2=TX 3=RX 4=3V3 (series 470R each way)
    j = Component(
        symbol="Connector_Generic:Conn_01x04", ref=J_UART1, value="UART",
        footprint="Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical",
    )
    j["1"] += Net("GND")
    j["2"] += Net("UART_TX")
    j["3"] += Net("UART_RX")
    j["4"] += Net("3V3")

    r_tx = res(R_TX1, "470")
    r_rx = res(R_RX1, "470")
    r_tx["1"] += Net("UART_TX")
    r_tx["2"] += Net("ESP_TXD0")
    r_rx["1"] += Net("UART_RX")
    r_rx["2"] += Net("ESP_RXD0")
    u["35"] += Net("ESP_TXD0")   # TXD0 / IO1
    u["34"] += Net("ESP_RXD0")   # RXD0 / IO3

    # Application GPIOs
    u["8"] += Net("RELAY_CTRL")  # IO32  -> relay driver
    u["36"] += Net("LED_CTRL")   # IO22  -> status LED
    u["30"] += Net("CF_ISO")     # IO18  <- metering CF
    u["31"] += Net("CF1_ISO")    # IO19  <- metering CF1
    u["33"] += Net("SEL_ISO")    # IO21  -> metering SEL

    # Strapping pins IO2(24), IO12(14), IO15(23), IO5(29) left unconnected
    # (internal pull-up/pull-down defaults); all other unused pins get
    # explicit no-connect flags in postprocess().


# --------------------------------------------------------------------------
# Block 2: Power supply
# --------------------------------------------------------------------------
@circuit(name="power_supply")
def power_supply_block():
    psu = Component(
        symbol="Converter_ACDC:HLK-PM01", ref=U_PSU1, value="HLK-PM01",
        footprint="Converter_ACDC:Converter_ACDC_Hi-Link_HLK-PMxx",
    )
    psu["1"] += Net("AC_L_FUSED")
    psu["2"] += Net("AC_N")
    psu["3"] += Net("GND")
    psu["4"] += Net("+5V")

    # 5 V bulk + decoupling
    c_in = cpol(C_PSU_IN1, "470uF")
    c_in["1"] += Net("+5V")
    c_in["2"] += Net("GND")
    c_out = cap(C_PSU_OUT1, "100nF")
    c_out["1"] += Net("+5V")
    c_out["2"] += Net("GND")

    # AMS1117-3.3 LDO (pin 3 VIN, pin 2 VOUT/tab, pin 1 GND)
    ldo = Component(
        symbol="Regulator_Linear:AMS1117-3.3", ref=U_LDO1, value="AMS1117-3.3",
        footprint="Package_TO_SOT_SMD:SOT-223-3_TabPin2",
    )
    ldo["3"] += Net("+5V")
    ldo["2"] += Net("3V3")
    ldo["1"] += Net("GND")

    c_lin = cap(C_LDO_IN1, "10uF")
    c_lin["1"] += Net("+5V")
    c_lin["2"] += Net("GND")
    c_lout = cpol(C_LDO_OUT1, "22uF")
    c_lout["1"] += Net("3V3")
    c_lout["2"] += Net("GND")
    c_ldec = cap(C_LDO_DEC1, "100nF")
    c_ldec["1"] += Net("3V3")
    c_ldec["2"] += Net("GND")

    # This block is the source of the DC rails for ERC: HLK-PM01 -Vout/+Vout
    # and the AMS1117 VO pin are already power_out drivers, so GND, +5V and
    # 3V3 need no PWR_FLAG (adding one triggers a power_out/power_out ERC rule).


# --------------------------------------------------------------------------
# Block 3: Relay control
# --------------------------------------------------------------------------
@circuit(name="relay_control")
def relay_control_block():
    # Omron G5LE-1 terminal map (bottom view) from the KiCad symbol/footprint
    # geometry, which reproduces Omron's mounting-hole and internal-connection
    # drawing: 1 = COM, 2 = coil, 3 = NO, 4 = NC, 5 = coil.
    k = Component(
        symbol="Relay:G5LE-1", ref=K_REL1, value="G5LE-1 DC5",
        footprint="Relay_THT:Relay_SPDT_Omron-G5LE-1",
    )
    k["5"] += Net("+5V")        # coil +
    k["2"] += Net("RELAY_COIL") # coil - (collector side)
    k["1"] += Net("AC_L_FUSED") # COM
    k["3"] += Net("AC_L_OUT")   # NO -> switched load live
    # pin 4 (NC) intentionally unconnected -> NC flag in postprocess()

    # NPN low-side driver
    q = Component(
        symbol="Transistor_BJT:S8050", ref=Q_DRV1, value="S8050",
        footprint="Package_TO_SOT_THT:TO-92_Inline",
    )
    q["3"] += Net("RELAY_COIL")   # collector
    q["1"] += Net("GND")          # emitter
    q["2"] += Net("RELAY_BASE")   # base

    r_b = res(R_BASE1, "1k")
    r_b["1"] += Net("RELAY_CTRL")
    r_b["2"] += Net("RELAY_BASE")

    # Base pull-down keeps the relay off while the ESP32 is in reset
    r_pd = res(R_PD1, "10k")
    r_pd["1"] += Net("RELAY_BASE")
    r_pd["2"] += Net("GND")

    # Flyback diode across the coil: cathode to +5V, anode to collector node
    d = Component(
        symbol="Device:D", ref=D_FLY1, value="1N4007",
        footprint="Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
    )
    d["1"] += Net("+5V")
    d["2"] += Net("RELAY_COIL")

    # Status LED driven by ESP32 GPIO (active high): GPIO -> 330R -> LED -> GND
    led = Component(
        symbol="Device:LED", ref=LED1, value="LED",
        footprint="LED_SMD:LED_0805_2012Metric",
    )
    r_led = res(R_LED1, "330")
    r_led["1"] += Net("LED_CTRL")
    r_led["2"] += Net("LED_A")
    led["2"] += Net("LED_A")
    led["1"] += Net("GND")


# --------------------------------------------------------------------------
# Block 4: AC safety and input
# --------------------------------------------------------------------------
@circuit(name="ac_safety")
def ac_safety_block():
    jin = Component(
        symbol="Connector:Screw_Terminal_01x02", ref=J_ACIN1, value="AC IN",
        footprint="TerminalBlock:TerminalBlock_bornier-2_P5.08mm",
    )
    jin["1"] += Net("AC_L_IN")
    jin["2"] += Net("AC_N")

    # Fuse in the live conductor
    f = Component(
        symbol="Device:Fuse", ref=F_FUSE1, value="F1A 250V",
        footprint="Fuse:Fuse_Littelfuse-NANO2-451_453",
    )
    f["1"] += Net("AC_L_IN")
    f["2"] += Net("AC_L_FUSED")

    # MOV across L (after fuse) and N
    rv = Component(
        symbol="Device:Varistor", ref=RV_MOV1, value="275VAC MOV",
        footprint="Varistor:RV_Disc_D7mm_W3.4mm_P5mm",
    )
    rv["1"] += Net("AC_L_FUSED")
    rv["2"] += Net("AC_N")

    # Load terminal block: live from relay NO, neutral = load end of shunt
    jout = Component(
        symbol="Connector:Screw_Terminal_01x02", ref=J_ACOUT1, value="AC OUT",
        footprint="TerminalBlock:TerminalBlock_bornier-2_P5.08mm",
    )
    jout["1"] += Net("AC_L_OUT")
    jout["2"] += Net("METER_GND")

    # AC input nets are fed by a connector (passive) -> PWR_FLAGs for ERC
    pwr_flag(FLG_AC_L_IN, "AC_L_IN")
    pwr_flag(FLG_AC_N, "AC_N")
    pwr_flag(FLG_AC_L_FUSED, "AC_L_FUSED")


# --------------------------------------------------------------------------
# Block 5: Power metering (line-side domain + isolation barrier)
# --------------------------------------------------------------------------
@circuit(name="power_meter")
def power_meter_block():
    # Isolated 3.3 V for the metering domain from +5V
    dcdc = Component(
        symbol="Converter_DCDC:MEE1S0503SC", ref=U_DCDC1, value="MEE1S0503SC",
        footprint="Converter_DCDC:Converter_DCDC_Murata_MEE1SxxxxSC_THT",
    )
    dcdc["2"] += Net("+5V")        # +Vin
    dcdc["1"] += Net("GND")        # -Vin
    dcdc["4"] += Net("M3V3")       # +Vout
    dcdc["3"] += Net("METER_GND")  # -Vout

    c_m1 = cap(C_M3V3_1, "10uF")
    c_m1["1"] += Net("M3V3")
    c_m1["2"] += Net("METER_GND")
    c_m2 = cap(C_M3V3_2, "100nF")
    c_m2["1"] += Net("M3V3")
    c_m2["2"] += Net("METER_GND")

    # BL0937 metering IC
    u = Component(
        symbol="Sensor:BL0937", ref=U_METER1, value="BL0937",
        footprint="Package_SO:SOP-8_3.9x4.9mm_P1.27mm",
    )
    u["1"] += Net("M3V3")        # VDD
    u["5"] += Net("METER_GND")   # GND

    # Current channel: 1 mOhm shunt in the neutral conductor.
    # Mains neutral on R7.1; load neutral = METER_GND on R7.2.
    r_sh = res(R_SHUNT1, "1mR", "Resistor_SMD:R_2512_6332Metric")
    r_sh["1"] += Net("AC_N")
    r_sh["2"] += Net("METER_GND")

    r_ip = res(R_IP1, "1k")
    r_in = res(R_IN1, "1k")
    r_ip["1"] += Net("AC_N")
    r_ip["2"] += Net("IP_FILT")
    r_in["1"] += Net("METER_GND")
    r_in["2"] += Net("IN_FILT")
    c_ip = cap(C_IP1, "33nF")
    c_ip["1"] += Net("IP_FILT")
    c_ip["2"] += Net("IN_FILT")
    c_in = cap(C_IN1, "33nF")
    c_in["1"] += Net("IN_FILT")
    c_in["2"] += Net("METER_GND")
    u["2"] += Net("IP_FILT")
    u["3"] += Net("IN_FILT")

    # Voltage channel: 6 x 330k from fused live, 1k bottom, 33nF filter
    chain = [R_VP1, R_VP2, R_VP3, R_VP4, R_VP5, R_VP6]
    prev = Net("AC_L_FUSED")
    for i, ref in enumerate(chain):
        r = res(ref, "330k", "Resistor_SMD:R_1206_3216Metric")
        r["1"] += prev
        nxt = Net(f"VP_TAP{i+1}")
        r["2"] += nxt
        prev = nxt
    r_bot = res(R_VP_BOT1, "1k")
    r_bot["1"] += prev
    r_bot["2"] += Net("METER_GND")
    c_vp = cap(C_VP1, "33nF")
    c_vp["1"] += prev
    c_vp["2"] += Net("METER_GND")
    u["4"] += prev   # VP

    # VDD decoupling
    c_vdd = cap(C_VDD_M1, "100nF")
    c_vdd["1"] += Net("M3V3")
    c_vdd["2"] += Net("METER_GND")

    # Meter outputs: CF (active power), CF1 (I/V rms), SEL (CF1 select)
    u["6"] += Net("CF_PULSE")
    u["7"] += Net("CF1_PULSE")
    u["8"] += Net("SEL_PULSE")
    r_sel = res(R_SEL1, "10k")
    r_sel["1"] += Net("SEL_PULSE")
    r_sel["2"] += Net("METER_GND")

    # Digital isolator Si8641 (3 forward A->B, 1 reverse B4->A4).
    # Side 1 = metering domain, side 2 = ESP32 domain.
    iso = Component(
        symbol="Isolator:Si8641BB-B-IS", ref=U_ISO1, value="Si8641BB-B-IS",
        footprint="Package_SO:SOIC-16W_7.5x10.3mm_P1.27mm",
    )
    iso["1"] += Net("M3V3")        # VDD1
    iso["2"] += Net("METER_GND")   # GND1
    iso["8"] += Net("METER_GND")   # GND1
    iso["7"] += Net("M3V3")        # EN1
    iso["16"] += Net("3V3")        # VDD2
    iso["15"] += Net("GND")        # GND2
    iso["9"] += Net("GND")         # GND2
    iso["10"] += Net("3V3")        # EN2

    iso["3"] += Net("CF_PULSE")    # A1 in  <- BL0937 CF
    iso["4"] += Net("CF1_PULSE")   # A2 in  <- BL0937 CF1
    iso["5"] += Net("METER_GND")   # A3 in  unused -> tied low
    iso["6"] += Net("SEL_PULSE")   # A4 out -> BL0937 SEL
    iso["11"] += Net("SEL_ISO")    # B4 in  <- ESP32 IO21
    iso["13"] += Net("CF1_ISO")    # B2 out -> ESP32 IO19
    iso["14"] += Net("CF_ISO")     # B1 out -> ESP32 IO18
    # pin 12 (B3) unused output -> NC flag in postprocess()

    c_d1 = cap(C_ISO_D1, "100nF")
    c_d1["1"] += Net("3V3")
    c_d1["2"] += Net("GND")
    c_d2 = cap(C_ISO_D2, "100nF")
    c_d2["1"] += Net("M3V3")
    c_d2["2"] += Net("METER_GND")

    # M3V3 and METER_GND are driven by U6 (+Vout/-Vout, power_out pins), so
    # they need no PWR_FLAG (a flag would clash power_out vs power_out).


# --------------------------------------------------------------------------
# Root
# --------------------------------------------------------------------------
@circuit(name="esp32_smart_plug")
def build():
    mcu_block()
    power_supply_block()
    relay_control_block()
    ac_safety_block()
    power_meter_block()


# ==========================================================================
# Post-processing (runs after circuit-synth writes the .kicad_sch files)
# ==========================================================================

# Global power nets whose child connections are made by power symbols, not
# hierarchical sheet pins. circuit-synth's sibling heuristic still emits
# root sheet pins/labels for them, which KiCad ERC flags as dangling.
ROOT_POWER_NETS = {"GND", "3V3", "+3V3", "+5V", "5V"}

NO_CONNECTS = {
    "mcu.kicad_sch": {
        "U1": ["4", "5", "6", "7", "9", "10", "11", "12", "13",
               "14", "16", "23", "24", "26", "27", "28", "29", "37"],
    },
    "relay_control.kicad_sch": {"K1": ["4"]},
    "power_meter.kicad_sch": {"U5": ["12"]},
}


def _block_end(text, open_idx):
    depth = 0
    instr = False
    i = open_idx
    while i < len(text):
        c = text[i]
        if c == '"' and text[i - 1] != "\\":
            instr = not instr
        elif not instr:
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    raise ValueError("unbalanced parentheses")


def _blocks(text, indent):
    """All blocks at a given tab depth: (newline_idx, open_idx, close_idx, token, raw)."""
    pat = "\n" + "\t" * indent + "("
    out = []
    i = 0
    while True:
        j = text.find(pat, i)
        if j < 0:
            break
        s = j + 1 + indent
        e = _block_end(text, s)
        tok = re.match(r"\((\w+)", text[s:]).group(1)
        out.append((j, s, e, tok, text[j:e + 1]))
        i = e + 1
    return out


def _strip_root_power_pins(root_path: Path):
    """Remove phantom GND/3V3/+5V sheet pins, stub wires and labels on root."""
    text = root_path.read_text(encoding="utf-8")
    blocks = _blocks(text, 1)
    drop_points = set()
    replacement = {}

    for (j, s, e, tok, raw) in blocks:
        if tok == "sheet":
            inner = _blocks(raw, 2)
            new_raw = raw
            changed = False
            for (j2, s2, e2, tok2, raw2) in reversed(inner):
                if tok2 != "pin":
                    continue
                name = re.search(r'\(pin "([^"]+)"', raw2).group(1)
                if name not in ROOT_POWER_NETS:
                    continue
                m = re.search(r"\(at ([-\d.]+) ([-\d.]+)", raw2)
                if m:
                    drop_points.add((round(float(m.group(1)), 2),
                                     round(float(m.group(2)), 2)))
                new_raw = new_raw[:j2] + new_raw[e2 + 1:]
                changed = True
            if changed:
                replacement[j] = new_raw
        elif tok == "label":
            name = re.search(r'\(label "([^"]+)"', raw).group(1)
            if name in ROOT_POWER_NETS:
                m = re.search(r"\(at ([-\d.]+) ([-\d.]+)", raw)
                if m:
                    drop_points.add((round(float(m.group(1)), 2),
                                     round(float(m.group(2)), 2)))
                replacement[j] = None

    # Second pass: drop the stub wires that ended on a removed pin or label
    for (j, s, e, tok, raw) in blocks:
        if tok != "wire":
            continue
        pts = [(round(float(a), 2), round(float(b), 2))
               for a, b in re.findall(r"\(xy ([-\d.]+) ([-\d.]+)\)", raw)]
        if any(p in drop_points for p in pts):
            replacement[j] = None

    out = []
    pos = 0
    for (j, s, e, tok, raw) in blocks:
        out.append(text[pos:j])
        if j in replacement:
            new = replacement[j]
            if new is not None:
                out.append(new)
        else:
            out.append(raw)
        pos = e + 1
    out.append(text[pos:])
    root_path.write_text("".join(out), encoding="utf-8")


def _add_no_connects(project_dir: Path, mapping):
    from kicad_sch_api import Schematic

    for fname, comps in mapping.items():
        path = project_dir / fname
        sch = Schematic.load(str(path))
        for ref, pins in comps.items():
            for pin in pins:
                p = sch.get_component_pin_position(ref, pin)
                if p is None:
                    raise RuntimeError(f"{fname}: pin {pin} of {ref} not found")
                sch.no_connects.add((round(p.x, 2), round(p.y, 2)))
        sch.save(str(path))


def _write_lib_tables(project_dir: Path):
    for tpl_name, out_name, var, path in (
        ("sym-lib-table", "sym-lib-table", "SYMBOL", "/usr/share/kicad/symbols"),
        ("fp-lib-table", "fp-lib-table", "FOOTPRINT", "/usr/share/kicad/footprints"),
    ):
        text = (Path("/usr/share/kicad/template") / tpl_name).read_text(encoding="utf-8")
        text = re.sub(r"\$\{KICAD\d*_%s_DIR\}" % var, path, text)
        (project_dir / out_name).write_text(text, encoding="utf-8")


def _renumber_power_refs(project_dir: Path):
    """Give power symbols project-unique #PWRnnn refs (circuit-synth numbers
    them per sheet, which KiCad reports as annotation errors)."""
    counter = 0
    flg_counter = 0
    for path in sorted(project_dir.glob("*.kicad_sch")):
        if path.name == "esp32_smart_plug.kicad_sch":
            continue  # root has no symbols
        text = path.read_text(encoding="utf-8")
        blocks = _blocks(text, 1)
        out = []
        pos = 0
        changed = False
        for (j, s, e, tok, raw) in blocks:
            if tok != "symbol" or '(lib_id "power:' not in raw:
                out.append(text[pos:e + 1])
                pos = e + 1
                continue
            m = re.search(r'\(property "Reference" "([^"]+)"', raw)
            if not m:
                out.append(text[pos:e + 1])
                pos = e + 1
                continue
            old = m.group(1)
            if 'lib_id "power:PWR_FLAG"' in raw:
                flg_counter += 1
                new = f"#FLG{flg_counter:02d}"
            else:
                counter += 1
                new = f"#PWR{counter:03d}"
            if old != new:
                changed = True
                body = raw.replace(f'(property "Reference" "{old}"',
                                   f'(property "Reference" "{new}"', 1)
                body = body.replace(f'(reference "{old}")',
                                    f'(reference "{new}")')
            else:
                body = raw
            out.append(text[pos:j])
            out.append(body)
            pos = e + 1
        if changed:
            out.append(text[pos:])
            path.write_text("".join(out), encoding="utf-8")


def postprocess(project_dir: Path):
    _strip_root_power_pins(project_dir / "esp32_smart_plug.kicad_sch")
    _renumber_power_refs(project_dir)
    _add_no_connects(project_dir, NO_CONNECTS)
    _write_lib_tables(project_dir)
    print("postprocess: root pins stripped, refs renumbered, NC flags added, lib tables written")


def main():
    out = Path(__file__).resolve().parent
    design = build()
    json_path = out / "esp32_smart_plug.json"
    design.generate_json_netlist(str(json_path))
    result = SchematicGenerator(str(out.parent), out.name).generate_project(
        json_file=str(json_path),
        force_regenerate=True,
        generate_pcb=False,
        placement_algorithm="hierarchical",
        schematic_placement_config={"route_wires": True},
    )
    if not result.get("success", True):
        raise RuntimeError(result.get("error", "KiCad generation failed"))
    postprocess(out)
    print("generation result:", result.get("success"), result.get("error", ""))


if __name__ == "__main__":
    main()
