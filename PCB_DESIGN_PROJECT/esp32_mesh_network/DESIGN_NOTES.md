# Design Notes — ESP32 Mesh Sensor Network Schematic

Project root: `/home/kiran_kumar/Intelligent_Systems_IoT/esp32_mesh_eda/generated/esp32_mesh_network`

## 1. Requirements and assumptions

Requested:
- Hierarchical KiCad schematic.
- 5 identical sensor nodes (one sensor-node sheet type, instantiated as five unique sheets).
- 2 redundant gateways (one gateway sheet type, instantiated as two unique sheets).
- Sensor node: ESP32 module, programming/UART header, EN/BOOT buttons, decoupling,
  3 V / 2000 mAh battery, ultra-low-Iq boost or buck-boost to 3.3 V (6-month target),
  TPS22918 load switch controlled by an ESP32 GPIO gating sensor power, temperature,
  vibration and motion (PIR or IMU) sensors.
- Gateway: ESP32 module, stable 3.3 V regulation, USB-UART programming interface,
  status LEDs, power input.
- ERC with `kicad-cli`; no unconnected power pins or missing footprints.

Engineering assumptions:
1. **Battery:** external 3.0 V nominal / 2000 mAh primary pack on a 2-pin JST PH connector
   (pin 1 = BAT_P, pin 2 = GND). Assumed discharge range roughly 2.0–3.2 V, for which the
   TPS61099 boost is appropriate. If the actual pack is LiFePO4 (3.6 V full charge), confirm
   the TPS61099 down-mode/pass-through behaviour and ESP32 3.6 V maximum.
2. **PIR:** 3-pin header for an external 3.3 V PIR module, pin order
   1 = GND, 2 = SENSOR_3V3, 3 = PIR_OUT. No specific bare PIR part is committed; the
   purchased module's pin order and output polarity must be checked before assembly.
   (Panasonic EKMB1301111K or AM312-compatible 3-pin modules are candidates; the bare
   sensor footprint is not interchangeable with a 2.54 mm header.)
3. **Wake policy:** the TPS22918 gates the entire sensor rail, including the PIR and
   accelerometer. The node therefore wakes on the ESP32 RTC timer, enables the sensor rail,
   samples, transmits, and disables the rail again. If PIR/vibration event wake during deep
   sleep is required, keep the relevant sensor on always-on 3V3 (and revisit the budget);
   the current circuit does not support sensor-driven wake while the rail is off.
4. **Mesh:** ESP32-WROOM-32E supports Wi-Fi/BLE; ESP-WIFI-MESH is a firmware choice. No
   radio antenna connector is added because the module uses its PCB antenna.
5. **6-month life:** calculated for a 60 mA average active load for 1 s every 300 s and
   datasheet typical sleep currents; not measured or simulated.
6. **Gateways:** each gateway is an independent board with its own USB-C 5 V supply and
   USB-UART bridge; redundancy is wireless/network-level, not a wired shared rail.

## 2. Sensor-node architecture and pin audit

Reference block for node 1 (100s); nodes 2–5 use identical circuits with 200s–500s refs.

### 2.1 Power path

```
J101 (3 V / 2000 mAh) -> BAT_P -> L101 (2.2 uH) -> SW_BOOST
                                      |                |
                                     U102 TPS61099DRVR (VIN pin 6, EN pin 4 = BAT_P)
                                      |
                                    3V3 (VOUT pin 2) -> U103 TPS22918 VIN pin 1
                                                           |
                                                           +-> SENSOR_3V3 (VOUT pin 6)
                                                           |
                                        TMP102, LIS3DH, PIR header, I2C pull-ups
```

`U102 TPS61099DRVR` (TI SLVSD88M, WSON-6 DRV):
| Pin | Name | Net | Evidence/function |
|---|---|---|---|
| 1 | GND | GND | ground |
| 2 | VOUT | 3V3 | boost output |
| 3 | FB | FB_BOOST | divider midpoint, 1.000 V reference |
| 4 | EN | BAT_P | enabled whenever battery present; must not float |
| 5 | SW | SW_BOOST | inductor switching node, L101 pin 2 |
| 6 | VIN | BAT_P | input supply |
| 7 | PowerPAD | GND | connect to GND |

- Adjustable output: `VOUT = 1.000 V × (1 + R101/R102) = 1.000 × (1 + 453k/196k) = 3.311 V`.
- Divider current at 3.311 V is 5.10 µA; R102 current is 5.10 µA at 1.000 V, above
  100 × the 50 nA maximum FB leakage stated in the datasheet.
- Input: C101 10 µF/10 V X5R + C102 100 nF/16 V X7R.
- Output: C103, C104 10 µF/10 V X5R each + C105 100 nF/16 V X7R (20 µF nominal minimum
  recommended by the datasheet; DC-bias derating must be checked for the chosen capacitors).
- L101: 2.2 µH, 1.9 A saturation, 80 mΩ class (TDK NLV25 / Würth 74404024022 class).
- The TPS61099 datasheet recommends 2.2 µH for VOUT > 3.0 V and a minimum 20 µF nominal
  output capacitor. The inductor is between VIN and SW, not between SW and VOUT.

`U103 TPS22918DBVR` (TI SLVSD76C, SOT-23-6 DBV):
| Pin | Name | Net | Evidence/function |
|---|---|---|---|
| 1 | VIN | 3V3 | switch input |
| 2 | GND | GND | device ground |
| 3 | ON | SENSOR_PWR_EN | active-high control from ESP32 IO23 (pin 37) |
| 4 | CT | SW_CT | 1000 pF C0G to GND sets slew rate |
| 5 | QOD | SENSOR_3V3 | tied to VOUT for internal quick output discharge |
| 6 | VOUT | SENSOR_3V3 | switched sensor supply |

- Datasheet: CT capacitor 1000 pF gives 1680 µs typical 10–90% rise at VIN = 3.3 V
  (Table 2); formula `SR = 0.55 × CT[pF] + 30 µs/V` gives 580 µs/V.
- QOD tied directly to VOUT uses internal RPD; total sensor-rail capacitance is about
  31 µF, well below the 200 µF limit for internal QOD.
- Output capacitors: C107 10 µF/10 V X5R at the switch, plus local 100 nF/10 µF at sensors.

### 2.2 ESP32 sensor-node pin map

Symbol `RF_Module:ESP32-WROOM-32E`, footprint `RF_Module:ESP32-WROOM-32D`
(value `ESP32-WROOM-32E-N4`). Datasheet: Espressif ESP32-WROOM-32E/32UE v2.1 Table 3.

| Module pin | Name | Net | Use |
|---|---|---|---|
| 1, 15, 38, 39 | GND | GND | ground; 39 is the exposed pad included in the stock symbol/footprint |
| 2 | 3V3 | 3V3 | 3.3 V supply |
| 3 | EN | EN_NODE | 10 kΩ pull-up to 3V3, 1 µF to GND, pushbutton to GND |
| 12 | IO27 | PIR_OUT | PIR module output input (RTC GPIO17) |
| 25 | IO0 | BOOT_NODE | 10 kΩ pull-up to 3V3, BOOT pushbutton to GND |
| 26 | IO4 | VIB_INT | LIS3DH INT1 input (RTC GPIO10) |
| 33 | IO21 | I2C_SDA | TMP102 + LIS3DH SDA |
| 34 | RXD0/IO3 | UART_RX | to UART_PROG pin 3 |
| 35 | TXD0/IO1 | UART_TX | to UART_PROG pin 2 |
| 36 | IO22 | I2C_SCL | TMP102 + LIS3DH SCL |
| 37 | IO23 | SENSOR_PWR_EN | TPS22918 ON |
| 17–22, 32 | NC | — | symbol-defined no-connect pins, left open |
| 4–11, 13, 14, 16, 23, 24, 27–31 | unused I/O | — | explicit KiCad no-connect flags |

Strapping pins: GPIO0 has the intended 10 kΩ pull-up and BOOT button; GPIO2 is unused and
relies on its default pull-down; GPIO12 (MTDI) and GPIO15 (MTDO) and GPIO5 are left open
using their internal default pulls. No strapping pin is externally pulled high.

`J102 UART_PROG` (1×4, 2.54 mm): 1 GND, 2 UART_TX (ESP32 TXD0), 3 UART_RX (ESP32 RXD0),
4 3V3. External USB-UART adapter must cross TX/RX.

### 2.3 Sensors

`U105 TMP102AIDRLT` (TI TMP102 datasheet, SOT-563, stock symbol `TMP102xxDRL`):
| Pin | Name | Net | Notes |
|---|---|---|---|
| 1 | SCL | I2C_SCL | pulled up to SENSOR_3V3 via 4.7 kΩ |
| 2 | GND | GND | ground |
| 3 | ALERT | open | explicit no-connect |
| 4 | ADD0 | GND | address 0x48 |
| 5 | V+ | SENSOR_3V3 | 1.4–3.6 V; C112 100 nF bypass |
| 6 | SDA | I2C_SDA | pulled up to SENSOR_3V3 via 4.7 kΩ |

`U106 LIS3DHTR` (ST Doc ID 17530, LGA-16, stock symbol `LIS3DH`):
| Pin | Name | Net | Notes |
|---|---|---|---|
| 1 | VDD_IO | SENSOR_3V3 | I/O supply |
| 2, 3 | NC | — | symbol-defined no-connect |
| 4 | SCL/SPC | I2C_SCL | I2C clock |
| 5, 10, 12 | GND | GND | pin 10 is reserved and must be grounded per ST Table 2 |
| 6 | SDA/SDI/SDO | I2C_SDA | I2C data |
| 7 | SDO/SA0 | ACC_SA0 | 10 kΩ pull-down to GND → I2C address 0x18 |
| 8 | CS | SENSOR_3V3 | high selects I2C mode |
| 9 | INT2 | open | explicit no-connect |
| 11 | INT1 | VIB_INT | to ESP32 IO4 |
| 13, 15, 16 | ADC3/ADC2/ADC1 | open | explicit no-connects (may float per datasheet) |
| 14 | VDD | SENSOR_3V3 | core supply; C113 100 nF + C114 10 µF |

I2C pull-ups R105/R106 = 4.7 kΩ to `SENSOR_3V3`. Because the pull-ups are on the switched
rail, they do not leak into unpowered sensors when TPS22918 is off. Sensor addresses:
TMP102 0x48, LIS3DH 0x18 (no conflict).

PIR header `J103`: 1 GND, 2 SENSOR_3V3, 3 PIR_OUT; R107 100 kΩ pulldown PIR_OUT→GND;
C115 100 nF at the header. PIR output goes to ESP32 IO27 (pin 12).

## 3. Gateway architecture and pin audit

Reference block gateway 1 (600s); gateway 2 is identical with 700s refs.

### 3.1 USB-C input

`J601` `Connector:USB_C_Receptacle_USB2.0_16P`, footprint
`Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12`:
A1/A12/B1/B12 GND, S1 shield GND, A4/A9/B4/B9 VBUS, A5 CC1, B5 CC2,
A6/B6 D+, A7/B7 D−, A8/B8 SBU1/SBU2 open (explicit no-connect).

- R601/R602 = 5.1 kΩ 1% CC1/CC2 to GND (USB-C UFP, 5 V sink).
- C601 22 µF/10 V X5R + C602 100 nF/25 V X7R on VBUS; C603 10 µF/25 V X5R at buck input.
- No USB data-line ESD array is populated. A USBLC6-2SC6 or equivalent TVS array is
  recommended before production; it was left out to keep the requested block set focused.

### 3.2 3.3 V buck

`U601 TPS62162DSGR` (TI SLVSAM2E, WSON-8 DSG, stock symbol `TPS62162DSG`):
| Pin | Name | Net | Notes |
|---|---|---|---|
| 1 | PGND | GND | power ground |
| 2 | VIN | VBUS | 3–17 V input |
| 3 | EN | VBUS | enabled with input |
| 4 | AGND | GND | analog ground |
| 5 | FB | GND | fixed 3.3 V version: connect FB to AGND (datasheet recommendation) |
| 6 | VOS | 3V3 | output sense after inductor |
| 7 | SW | SW_BUCK | switch node, L601 pin 1 |
| 8 | PG | open | explicit no-connect (open-drain) |
| 9 | EP/PAD | GND | thermal pad |

- L601 2.2 µH/1.9 A between SW_BUCK and 3V3.
- C603 10 µF/25 V X5R input, C604 22 µF/10 V X5R + C605 100 nF/16 V X7R output
  (datasheet recommends 10 µF input and 22 µF output for the 2.2 µH standard LC pair).
- PWR_FLAG on 3V3 is required because the stock regulator symbol and inductor do not
  expose a KiCad `power_out` pin on the 3V3 rail; it is an ERC source marker only.
- Datasheet rating: 3–17 V input, 1 A continuous (up to 1 A nominal), 3.3 V fixed output;
  sufficient for ESP32 Wi-Fi peaks with margin to be confirmed by bench measurement.

### 3.3 CP2102N USB-UART bridge

`U603 CP2102N-A02-GQFN28` (Silicon Labs CP2102N datasheet Rev. 1.5, QFN-28 5×5 mm):
| Pin | Name | Net | Notes |
|---|---|---|---|
| 1, 2 | DCD, RI/CLK | open | explicit no-connects |
| 3, 29 | GND, EP | GND | ground and exposed pad |
| 4 | D+ | USB_DP | to USB-C A6/B6 |
| 5 | D− | USB_DN | to USB-C A7/B7 |
| 6 | VDD | CP_VDD | internal 5 V-to-3.3 V LDO output; 4.7 µF + 100 nF to GND |
| 7 | VREGIN | VBUS | 5 V regulator input; 4.7 µF + 100 nF to GND |
| 8 | VBUS | USB_VBUS_SENSE | 22.1 kΩ top / 47.5 kΩ bottom divider from VBUS |
| 9 | RSTb | CP_RST | 1 kΩ pull-up to CP_VDD |
| 25 | RXD | UART_TX | receives ESP32 TXD0 (net UART_TX) |
| 26 | TXD | UART_RX | transmits to ESP32 RXD0 (net UART_RX) |
| 11–24, 27, 28 | suspend/charger/GPIO/flow-control | open | explicit no-connects |
| 10 | NC | — | symbol-defined no-connect |

- Bus-powered configuration: `VREGIN = VBUS`; `CP_VDD` is the internal LDO output and is
  deliberately **not** tied to the gateway 3V3 rail (avoiding two regulator outputs tied
  together). `PWR_FLAG` on `CP_VDD` marks the internal LDO as the ERC source.
- VBUS sense divider: 5.0 V → 3.412 V at pin 8; 5.25 V → 3.583 V. CP2102N VIO = VDD =
  3.3 V; absolute maximum on VBUS pin is VIO + 2.5 V = 5.8 V and VIH is VIO − 0.6 V =
  2.7 V, so 3.41 V is valid. Datasheet Figure 2.5 requires this divider.
- No crystal or external EEPROM is needed; the CP2102N includes the oscillator and default
  USB configuration.
- DTR/RTS are not wired to the ESP32 auto-reset transistors; EN/BOOT pushbuttons are
  provided for manual download mode.

### 3.4 ESP32 gateway pin map

Same module/ref footprint as sensor nodes. Pins 1, 15, 38, 39 → GND; pin 2 → 3V3;
pin 3 → EN_GW (10 kΩ + 1 µF + EN button); pin 25 → BOOT_GW (10 kΩ + BOOT button);
pin 34 → UART_RX (to CP2102N TXD pin 26); pin 35 → UART_TX (to CP2102N RXD pin 25);
pin 24 (IO2) → STATUS_LED; pin 26 (IO4) → LINK_LED.
Unused functional pins: 4–14, 16, 23, 27–31, 33, 36, 37 receive explicit no-connect
flags; symbol NC pins 17–22 and 32 stay open. Strapping pins GPIO12/15/5 are left on their
internal defaults; GPIO2 LED returns to GND, so it is low at reset.

LEDs: D601 power (3V3 → 1 kΩ → LED → GND), D602 status (GPIO2 → 1 kΩ → LED → GND),
D603 link (GPIO4 → 1 kΩ → LED → GND); 0603 LEDs.

## 4. Power-budget calculation

Python calculation output used for this section:
- `VOUT = 1.0 × (1 + 453e3/196e3) = 3.311224 V`
- Divider current = `3.311224 / 649e3 = 5.102 µA`
- Sleep = `10 µA (ESP32 deep sleep RTC timer + RTC memory) + 1 µA (TPS61099 Iq) + 5.102 µA
  (divider) + 0.5 µA (TPS22918 shutdown) = 16.602 µA`
- 6 months = 4380 h; budget = `2000 mAh / 4380 h = 456.62 µA`
- Active at 60 mA load: `I_battery = 60 mA × 3.311 V / (3.0 V × 0.90) = 73.58 mA`
- 1 s / 300 s duty: `73.58 mA × 1/300 = 245.27 µA`; total = `261.87 µA`
- 6-month consumption = `261.87 µA × 4380 h = 1147 mAh` (57.4% of 2000 mAh)
- 2 s / 300 s duty: `507.15 µA` → `2221 mAh` (exceeds pack)
- Maximum active duration per 300 s at 60 mA: `(456.62 − 16.60)/73.58 mA × 300 s = 1.79 s`

Sources for typical currents:
- ESP32 Series Datasheet v5.3 Table 4-2: Deep-sleep, RTC timer + RTC memory = 10 µA.
- TPS61099 SLVSD88M: 1 µA quiescent current (0.4 µA into VIN + 0.6 µA into VOUT typical).
- TPS22918 SLVSD76C: shutdown current 0.5 µA typical at VIN = 3.3 V.
- Feedback divider calculated from the selected 1% resistors.

This ignores battery self-discharge, temperature/aging derating, converter efficiency variation,
and ESP32 wake/connection overhead beyond the assumed 60 mA average. Confirm by measurement.

## 5. Datasheet evidence

Downloaded into `/home/kiran_kumar/Intelligent_Systems_IoT/esp32_mesh_eda/datasheets/`:
| File | Source | Used for |
|---|---|---|
| `tps61099.pdf` / `.txt` | https://www.ti.com/lit/ds/symlink/tps61099.pdf (SLVSD88M) | pin map, fixed/adjustable FB, 1 µA Iq, 1 A peak switch limit, typical application, 2.2 µH/≥20 µF guidance |
| `tps22918.pdf` / `.txt` | https://www.ti.com/lit/ds/symlink/tps22918.pdf (SLVSD76C) | DBV pin map, CT rise-time formula/table, QOD rules, shutdown current |
| `tps62162.pdf` / `.txt` | https://www.ti.com/lit/ds/symlink/tps62162.pdf (SLVSAM2E) | DSG pin map, fixed-output FB to AGND, 2.2 µH + 10 µF/22 µF, VOS |
| `esp32-wroom-32e.pdf` / `.txt` | Espressif ESP32-WROOM-32E/32UE datasheet v2.1 | 38-pin definitions, EN, UART0, strapping pins, GPIO mapping |
| `esp32_chip.pdf` / `.txt` | Espressif ESP32 Series Datasheet v5.3 | deep-sleep 10 µA, default strapping pulls |
| `lis3dh.pdf` / `.txt` | https://www.st.com/resource/en/datasheet/cd00274221.pdf (Doc ID 17530) | pin map, reserved pin 10 to GND, I2C CS high, decoupling, ADC pins may float |
| `tmp102.pdf` / `.txt` | https://www.ti.com/lit/ds/symlink/tmp102.pdf | pin map, ADD0 address, 0.1 µF bypass |
| CP2102N datasheet | https://www.silabs.com/documents/public/data-sheets/cp2102n-datasheet.pdf (Rev. 1.5; fetched as search excerpts, direct PDF returned HTTP 403) | pin map, bus-powered connection, VDD/VREGIN decoupling, VBUS divider, RSTb pull-up |

USB-C 16P pin mapping and HRO `TYPE-C-31-M-12` footprint were checked against the stock
KiCad symbol/footprint (17 pads including S1 match 17 symbol pins; A8/B8 SBU left open).

## 6. Library and symbol verification

- Stock KiCad 10 libraries at `/usr/share/kicad/symbols` and `/usr/share/kicad/footprints`.
- Project-local library `libraries/esp32_mesh.kicad_sym` contains:
  - `TPS22918DBV` — no stock symbol; authored from TI SLVSD76C pinout/electrical types.
  - `TPS61099DRV` — stock pin map preserved; `SW` modeled as passive switch node rather
    than a supply input; PowerPAD pin 7 included and wired to GND.
- `kicad-cli sym export svg` loaded both custom symbols successfully.
- Custom symbol pin counts match footprints: TPS22918 6 pins ↔ SOT-23-6 6 pads; TPS61099
  7 pins ↔ WSON-6 + EP 7 pads.
- All other symbols are stock KiCad 10 symbols; footprint-to-symbol pad count check passed
  for every physical component (see verification audit).
- `sym-lib-table` and `fp-lib-table` in the project directory point at the bundled custom
  symbol library and absolute paths to the installed stock libraries.

## 7. Generation and verification evidence

Generated by `generate.py` through the `kicad_schematic_generate` plugin tool; project is
native KiCad 10 (`kicad-cli 10.0.9`).

Commands run from the project directory:
```bash
kicad-cli sch erc --format json -o verification/erc.json esp32_mesh_network.kicad_sch
kicad-cli sch erc --format report -o verification/erc.rpt esp32_mesh_network.kicad_sch
kicad-cli sch export netlist --format kicadsexpr esp32_mesh_network.kicad_sch -o verification/netlist.net
kicad-cli sch export bom esp32_mesh_network.kicad_sch --output verification/bom.csv
kicad-cli sch export svg --output verification/svg esp32_mesh_network.kicad_sch
kicad-cli sch export pdf --output verification/schematic.pdf esp32_mesh_network.kicad_sch
python3 verification/verify_connectivity.py
```

Results:
- ERC: **0 errors, 0 warnings** (JSON + report), no excluded violations. Default-ignored
  checks listed by KiCad: `single_global_label`, `four_way_junction`,
  `simulation_model_issue`, `footprint_filter`.
- 234 physical components: 5 × 34 sensor-node + 2 × 32 gateway, 234 unique references.
- 18 PWR_FLAG symbols (2 per node: BAT_P/GND; 4 per gateway: VBUS/GND/CP_VDD/3V3) — not
  in BOM or netlist.
- 385 exported nets; 125 canonical child nets and 715 canonical pin connections match
  exactly by node set. No net contains references from two different children.
- 199 explicit no-connect flags: each node has 23 (ESP32 18, TMP102 1, LIS3DH 4); each
  gateway has 42 (ESP32 21, CP2102N 18, USB-C 2, TPS62162 1). Total: 5 × 23 + 2 × 42 = 199.
  Counts are verified in the generated files.
- Footprint existence and pad-number coverage: verifier problem list is empty.
- BOM: 234 rows, no blank footprint fields.
- Rendered PDF has 8 pages (root + 5 nodes + 2 gateways). Root page shows exactly seven
  sheets; child note boxes are placed in the lower-left empty area.

### Generator workarounds (documented, not hidden)

1. **`route_wires=True` was rejected after testing.** On a TMP102 test circuit, the wired
   generator placed wire endpoints visually on pin tips yet KiCad ERC reported the power
   pins unconnected and the exported netlist omitted the connections. Net-label mode
   (`route_wires=False`) produced correct connectivity and ERC. This project therefore uses
   local net labels at every connected pin.
2. **Child labels localized.** Circuit Synth initially emitted `hierarchical_label`s in
   child sheets. With no root sheet pins, same-named hierarchical labels merged across
   unrelated sheets (e.g. Sensor_Node_1/GND with Gateway_2/GND). `generate.py` converts child
   labels to KiCad local `label`s, which scope nets per sheet. This preserves independent
   boards and was verified by the node-set audit and cross-sheet isolation check.
3. **Root sheet pins removed.** The generator inferred 125 sheet pins and stub wires/labels
   on the root from same-named sibling nets. Those implied shared rails that do not exist;
   the root is kept as a pure 7-sheet overview. The generator source is unchanged; these
   cleanups are deterministic post-processing steps in `generate.py`.
4. **Note box moved.** The generated child docstring text box was moved to lower-left
   (20, 240 mm; 250 × 30 mm) to keep it clear of the circuit.
5. **`is_power=False` on all nets.** This prevents Circuit Synth from auto-inserting global
   `power:GND`/`power:+3V3` symbols in child sheets (which would short the independent node
   and gateway rails). ERC power-source requirements are satisfied per sheet by PWR_FLAG.

These are generator-defect workarounds; the exported connectivity was independently compared
against the canonical JSON rather than trusting ERC alone.

## 8. Not verified / limitations

- **Simulation:** no SPICE/transient/efficiency simulation was run. The 6-month life is a
  hand calculation from datasheet typical currents and stated assumptions. The TPS61099 loop,
  startup, burst behaviour and ESP32 Wi-Fi peak load have not been simulated or measured.
  TPS61099 output-current estimate at 3.0 V → 3.311 V (η = 85%, ILIM(min) = 0.8 A,
  ripple 0.3 A) is about 0.50 A; check ESP32 Wi-Fi TX headroom on hardware.
- **PCB:** no placement, routing, DRC, stackup, thermal or EMC work was requested/performed.
- **PIR:** header for an external module; exact sensor part and pin order are not committed.
  A bare EKMB1301111K footprint would need a datasheet-verified project-local symbol and
  footprint instead of the 3-pin header.
- **Battery:** exact chemistry/protection/NTC not specified. No reverse-polarity protection,
  fuse, or battery charger is included (primary 3 V pack assumed). The JST PH pin order
  (1 = +, 2 = −) must match the purchased pack.
- **USB:** no ESD/TVS array or common-mode filter populated; CP2102N DTR/RTS auto-reset is
  not implemented (use EN/BOOT buttons).
- **Gateway buck:** TPS62162DSGR is rated to 1 A; ESP32 Wi-Fi bursts and thermal rise must
  be checked on the actual board. Output capacitor DC bias derating must be checked for the
  chosen 22 µF 0805 part.
- **Sensor rail:** all sensors including PIR/LIS3DH are on the switched rail; event-driven
  wake during deep sleep is not possible without moving a sensor to always-on 3V3.
- **ERC ignored defaults:** KiCad's default `ignored_checks` include single global label,
  four-way junction, SPICE model issue and footprint filter. No project exclusions were added.
