# ESP32 Wireless Mesh Sensor Network — Hierarchical KiCad Schematic

Native KiCad 10 project generated with the BoltzPCB `kicad_generation` plugin (Circuit Synth).
Root project: `esp32_mesh_network.kicad_sch`.

## Hierarchy

| Root sheet instance | Child file | Physical meaning | Refs |
|---|---|---|---|
| `Sensor_Node_1` … `Sensor_Node_5` | `Sensor_Node_1.kicad_sch` … `Sensor_Node_5.kicad_sch` | Five identical battery-powered mesh sensor nodes | 100s … 500s |
| `Gateway_1`, `Gateway_2` | `Gateway_1.kicad_sch`, `Gateway_2.kicad_sch` | Two identical redundant gateways | 600s, 700s |

Each child is an independent board. Net labels inside each child are local to that sheet,
so the five battery/3V3/GND domains are **not** shorted together in the netlist. The root
sheet is a system overview with seven sheet symbols and no hierarchical pins or wires.

## Sensor node (34 components per node, 170 total)

- **Controller:** `ESP32-WROOM-32E-N4` module (`RF_Module:ESP32-WROOM-32E` symbol,
  `RF_Module:ESP32-WROOM-32D` footprint). EN reset pull-up/RC and pushbutton, BOOT/GPIO0
  pull-up and pushbutton, 4-pin UART programming header (`GND, TXD0, RXD0, 3V3`), local
  3V3 decoupling.
- **Battery:** 2-pin JST PH input, value `BAT_3V_2000mAh` (3 V nominal / 2000 mAh).
- **Boost regulator:** `TPS61099DRVR` (1 µA quiescent current, 1 A peak switch limit,
  WSON-6). 2.2 µH inductor from BAT_P to SW; adjustable output set by 453 kΩ / 196 kΩ 1%
  divider to **3.311 V**; 10 µF + 100 nF input and 2 × 10 µF + 100 nF output.
- **Sensor load switch:** `TPS22918DBVR` (SOT-23-6). VIN = 3V3, VOUT = SENSOR_3V3,
  ON = ESP32 IO23 (`SENSOR_PWR_EN`), CT = 1000 pF to GND (≈1.68 ms typical rise at 3.3 V),
  QOD tied to VOUT. Gate the whole sensor rail during deep sleep.
- **Temperature:** `TMP102AIDRLT` (SOT-563, I2C address 0x48). Powered from
  `SENSOR_3V3`; 100 nF bypass.
- **Vibration/motion accelerometer:** `LIS3DHTR` (LGA-16, I2C address 0x18). `SDO/SA0`
  pulled low through 10 kΩ, `CS` tied to `SENSOR_3V3` for I2C mode, `INT1` to ESP32 IO4
  (`VIB_INT`). Powered from `SENSOR_3V3`; 100 nF + 10 µF decoupling.
- **PIR motion interface:** 3-pin 2.54 mm header `PIR_3V3_MODULE`
  (1 = GND, 2 = `SENSOR_3V3`, 3 = `PIR_OUT`), with 100 kΩ pulldown and 100 nF bypass.
  `PIR_OUT` goes to ESP32 IO27 (pin 12). **Verify the purchased PIR module's pin order.**
- **I2C:** IO21 = SDA, IO22 = SCL, 4.7 kΩ pull-ups to `SENSOR_3V3` (so pull-ups are off
  when the sensor rail is gated).

## Gateway (32 components per gateway, 64 total)

- **Controller:** `ESP32-WROOM-32E-N4` module, EN/BOOT buttons, 3V3 decoupling,
  UART0 to the USB bridge.
- **Power input:** USB-C 16-pin receptacle (`USB_C_Receptacle_USB2.0_16P` /
  HRO `TYPE-C-31-M-12`), 5.1 kΩ pull-downs on CC1 and CC2 (UFP 5 V sink), VBUS decoupling,
  shield to GND.
- **3.3 V regulation:** `TPS62162DSGR` fixed 3.3 V, 1 A synchronous buck (3–17 V input),
  2.2 µH inductor, 10 µF/25 V input + 22 µF/10 V output + 100 nF. FB tied to GND for fixed
  output; VOS senses the rail after the inductor.
- **USB-UART programming:** `CP2102N-A02-GQFN28` bus-powered bridge. `VREGIN` = VBUS,
  `VDD` = local `CP_VDD` (internal 3.3 V LDO output, not tied to the gateway 3V3 rail),
  `VBUS` sense = 22.1 kΩ / 47.5 kΩ divider from VBUS, `RSTb` 1 kΩ pull-up to CP_VDD.
  CP2102N `RXD` ← ESP32 `TXD0`; CP2102N `TXD` → ESP32 `RXD0`.
- **Status LEDs:** power LED from 3V3, `STATUS_LED` on GPIO2, `LINK_LED` on GPIO4;
  each through 1 kΩ to a 0603 LED to GND. GPIO2 is a strapping pin and the LED path to GND
  keeps it low at reset.

## Power budget summary (sensor node)

Assumptions: 3.0 V / 2000 mAh battery, 90% boost efficiency, 60 mA average active load,
one 1 s wake per 300 s (5 min), 4380 h = 6 months.

| Item | Typical value |
|---|---|
| ESP32 deep sleep (RTC timer + RTC memory) | 10 µA |
| TPS61099 quiescent current | 1 µA |
| Feedback divider (3.311 V / 649 kΩ) | 5.1 µA |
| TPS22918 shutdown leakage (sensor rail off) | 0.5 µA |
| **Sleep total** | **16.6 µA** |
| 6-month average budget for 2000 mAh | 456.6 µA |
| Active burst, 1 s / 300 s at 60 mA load | 245.3 µA battery-side average |
| **Estimated 6-month average** | **261.9 µA → ≈1147 mAh (57% of pack)** |

The target is feasible only if the active burst stays below about **1.79 s per 300 s** at
60 mA average. At 2 s / 300 s the estimate exceeds the pack capacity (≈2221 mAh).
This is a calculation from datasheet typical values, **not** a measured or simulated result.

## Verification

Run on KiCad CLI `10.0.9`:

- `kicad-cli sch erc --format json -o verification/erc.json esp32_mesh_network.kicad_sch`
  → **0 errors, 0 warnings**.
- `kicad-cli sch export netlist --format kicadsexpr …` → 234 physical components,
  234 unique references, 385 nets.
- `verification/verify_connectivity.py` → all 125 canonical child nets and 715 canonical
  pin connections match the KiCad netlist exactly by node set; no cross-sheet leakage;
  all 234 physical components have an existing footprint; all 199 intentional open pins
  have explicit no-connect flags; no component pin is left both unconnected and unmarked.
- `kicad-cli sch export bom …` → 234 rows, no empty footprints.
- Rendered schematic/PDF/PNG and inspected for hierarchy, labels and overlap.

See `DESIGN_NOTES.md` for pin maps, datasheet evidence, calculations, generator workarounds
and limitations.

## Regenerate

```bash
/home/kiran_kumar/agent_eda/tools/tool_environments/kicad_schematic_generate/.venv/bin/python \
  /home/kiran_kumar/Intelligent_Systems_IoT/esp32_mesh_eda/generated/esp32_mesh_network/generate.py
```

Or call the `kicad_schematic_generate` tool with the absolute `generate.py` path.

## Status

- **Schematic:** ERC-clean, connectivity-audited, footprints verified.
- **Not performed:** SPICE/electrical simulation, PCB placement/routing, thermal/EMI
  verification, firmware. No PCB is generated.
- **Open inputs to confirm:** battery chemistry/discharge curve, exact PIR module and pin
  order, USB-C current budget, whether sensors must remain powered for event wake
  (current design gates the entire sensor rail, so wake is timer-based unless firmware
  keeps the rail on).
