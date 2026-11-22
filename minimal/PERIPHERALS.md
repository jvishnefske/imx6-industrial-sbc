# Peripherals added 2026-11-20 (sheets [13], [21])

## i.MX6 pin map (all balls were unconnected; no BOOT_CFG-strapped pins used)

| Function | Net | U1 ball | Pad (IOMUX) | Bank / V |
|---|---|---|---|---|
| Qwiic SCL | I2C3_SCL | R4 | GPIO_5 → I2C3_SCL (ALT6) | NVCC_GPIO 3.3 V |
| Qwiic SDA | I2C3_SDA | T3 | GPIO_6 → I2C3_SDA (ALT2) | NVCC_GPIO 3.3 V |
| RS485 TX | UART3_TXD | B17 | SD4_CMD → UART3_TX_DATA | NVCC_NANDF 3.3 V |
| RS485 RX | UART3_RXD | E16 | SD4_CLK → UART3_RX_DATA | NVCC_NANDF 3.3 V |
| RS485 DE/~RE | RS485_DE | D15 | SD3_RST → UART3_RTS_B | NVCC_SD3 3.3 V |
| DRV SPI SCLK | ECSPI1_SCLK | U22 | DISP0_DAT20 → ECSPI1_SCLK | NVCC_LCD 3.3 V |
| DRV SPI MOSI | ECSPI1_MOSI | T20 | DISP0_DAT21 → ECSPI1_MOSI | NVCC_LCD 3.3 V |
| DRV SPI MISO | ECSPI1_MISO | V24 | DISP0_DAT22 → ECSPI1_MISO | NVCC_LCD 3.3 V |
| DRV SPI nCS | ECSPI1_SS0 | W24 | DISP0_DAT23 → ECSPI1_SS0 | NVCC_LCD 3.3 V |
| DRV IN1 | MOT_PWM1 | T2 | GPIO_9 → PWM1_OUT | NVCC_GPIO 3.3 V |
| DRV IN2 | MOT_PWM2 | T25 | DISP0_DAT9 → PWM2_OUT | NVCC_LCD 3.3 V |
| DRV IN3 | MOT_PWM3 | C20 | SD1_DAT1 → PWM3_OUT | NVCC_SD1 3.3 V |
| DRV IN4 | MOT_PWM4 | B21 | SD1_CMD → PWM4_OUT | NVCC_SD1 3.3 V |
| DRV nSLEEP | MOT_nSLEEP | T22 | DISP0_DAT15 → GPIO5_IO09 | NVCC_LCD 3.3 V |
| DRV DRVOFF/nFLT | MOT_DRVOFF | R23 | DISP0_DAT6 → GPIO4_IO27 | NVCC_LCD 3.3 V |
| DRV BRAKE | MOT_BRAKE | R24 | DISP0_DAT7 → GPIO4_IO28 | NVCC_LCD 3.3 V |
| Switch mgmt SCL/SDA | I2C1_SCL / I2C1_SDA | N5 / N6 | CSI0_DAT9/8 → I2C1 | pulled up to switch VDDIO 2.5 V |
| Switch INTRP_N / RESET_N | RGMII_INT / RGMII_RSTn | W22 / via R65 | unchanged from old PHY | |

## KSZ9893RNXI (U8) configuration
- **Straps (DS00002420E Table 3-3):**
  - RXD3,RXD2 = 11 (RGMII: R95, R96 pull-ups).
  - RXD1,RXD0 = 01 (I2C management: R227 down, R98 up).
  - RX_ER,PME_N = 01 (auto-negotiation + EEE: R229 down, R230 up).
  - RX_CTL = 0 (normal: R228).
  - LED1_0 = 1 (switch starts forwarding), LED1_1 = 1 (in-band management off).
  - LED2_0 = 1 (in-band status on), LED2_1 = 1 (port 3 at 100M). These come from the internal pull-ups with the LEDs to VDDIO. Software sets port 3 to 1000M.
- **Port 3 RGMII:** fixed 1 Gb/s link to the i.MX6 FEC. The KSZ9893 has no 125 MHz output.
- **RGMII reference clock, two options:**
  - **Default (internal):** the i.MX6 ENET PLL drives the RGMII TX clock. Set IOMUXC_GPR1[21] (ENET_CLK_SEL) = 1. Y4, R255 and C288 stay unfitted. In the device tree, use the `enet_ref` clock from the ANATOP PLL, as on i.MX6 boards without a PHY clock output.
  - **External (option, DNP):** fit Y4 (Epson SG-8018CG, C390515, programmed 125 MHz, 2.5 V CMOS), C288 (100 nF) and R255 (22R). Y4 then drives the ENET_REF_CLK pad (U1 ball V22, NVCC_ENET 2.5 V), the same pad the original OpenRex fed from the PHY's 125 MHz output.
  - Set GPR1[21] = 0 so the clock is taken from the pad. In the device tree, describe it as a fixed 125 MHz clock feeding `&fec` (`clocks`/`clock-names` "enet_out" removed, "ptp"/"enet_clk_ref" from the fixed clock).
  - Use this option if TX jitter at 1 Gb/s is a problem.
  - **Ball choice:** V22 (ENET_REF_CLK), not GPIO_16. GPIO_16 is the RMII/loop-back alternative. V22 was free; it isn't a boot strap pin.
- **RGMII delays:** apply in the switch's port-3 XMII control registers (`rx-internal-delay-ps` / `tx-internal-delay-ps` in DT), not on the PCB.
- **Power:** 1.2 V core is AVDDL 190 mA + DVDDL 250 mA = 440 mA, from U9 MIC33050 (600 mA). AVDDH is 3.3 V (140 mA), VDDIO 2.5 V.
- **Magnetics (2026-11-21):** HanRun HR911130A MagJack per port (J6/J8, LCSC C54408), replacing the BOOMELE jack + HX5008NLT + Bob-Smith network. Inside the jack: 1CT:1CT transformer + common-mode choke per pair, 4×75 Ω + 1 nF/2 kV Bob-Smith (out on P10), 350 µH OCL, 2250 VDC isolation, IEEE 802.3ab.
  - **Chip-side pins:** MDI0 P2/P3, MDI1 P4/P7, MDI2 P5/P6, MDI3 P8/P9; KSZ9893 TRXA–D go straight to them. P10 and the shield go to ETH_CHASSIS; FB9 stays chassis-to-GND.
  - **Centre taps:** the four chip-side centre taps are joined inside the jack on P1, decoupled by one 100 nF (C268/C273, net P<n>_TCT). **Deviation:** KSZ9893 DS §7.2 prefers separate taps, each with its own cap; a common-CT MagJack is the usual compromise and costs some common-mode/EMI margin.
  - **Removed:** T1, T2, R233–R236, R239–R242, C269–C272, C274–C277.

Device tree sketch:
```
&i2c1 { switch@5f { compatible = "microchip,ksz9893"; reg = <0x5f>;
  reset-gpios = <...RGMII_RSTn...>; interrupt-parent/interrupts = <...RGMII_INT...>;
  ethernet-ports { port@0 { reg=<0>; label="lan1"; }; port@1 { reg=<1>; label="lan2"; };
    port@2 { reg=<2>; label="cpu"; ethernet=<&fec>; phy-mode="rgmii-id";
      fixed-link { speed=<1000>; full-duplex; }; }; }; }; };
&fec { phy-mode = "rgmii"; fixed-link { speed = <1000>; full-duplex; }; };
```

## Motor driver U19 DRV8906-Q1 (6 integrated half-bridges) and J11 (Pico-Lock 6)
- **Driver:** TI DRV8906-Q1 (DRV8906QPWPRQ1, HTSSOP-24 with exposed pad, LCSC C1858362).
  - Six half-bridges with integrated FETs: 1 A RMS per output, OCP trip about 1.8 A typ (family data).
  - VM 4.5–32 V. Here VM = 12 V from +VIN (USB-C PD) through the current shunt R251.
  - It replaces the DRV8718S-Q1 gate driver and the external FET board.
- **Control:** SPI on ECSPI1 (SCLK, MOSI→SDI, MISO←SDO, SS0→nSCS). The PWM is generated on-chip and programmed over SPI (8-bit duty), so the four former PWM pads (T2, T25, C20, B21) are no-connects.
  - nSLEEP ← MOT_nSLEEP (10k pull-down R253: asleep at reset).
  - nFAULT → MOT_nFAULT (open drain, 10k pull-up R254), i.MX6 R23; it was MOT_DRVOFF.
  - VDD = 3.3 V with C278 100 nF and C286 1 µF next to pin 6.
  - VM: C282 100 nF at pin 21, plus bulk C283/C284 10 µF and C285 100 µF.
  - The exposed pad goes to GND through the footprint's thermal vias.
- **Current sensing:** the DRV8906 has no analog current output (only OCP and open-load diagnostics over SPI), and the i.MX6 has no ADC. So U21 INA226 (LCSC C49851) measures the motor supply.
  - Shunt R251 is 10 mΩ 2512 1 W (LCSC C1518135), between +VIN (Vin+) and MOT_VM (Vin−, Vbus): 81.92 mV full scale = 8.2 A, 2.5 µV/LSB = 0.25 mA.
  - On I2C3 at address **0x41** (A1 = GND, A0 = VS), chosen to avoid the common 0x40 of Qwiic sensors.
  - ALERT → MOT_ALERT, i.MX6 R24 (was MOT_BRAKE), 10k pull-up R256.
- **J11:** Molex Pico-Lock 504050-0691 (1.5 mm, 6-way, positive lock, SMT side entry, 3 A per contact, LCSC C563981) on the south edge, recessed 0.35 mm so its mounting pads keep the 0.3 mm copper-to-edge clearance.
  - **The pinout follows U19's perimeter order**, so the six outputs are nested parallel lanes on L1 with no crossings (generated and exact-checked by `tools/periph/motor_out6.py`).
  - The lanes stand off one via column from the pin rows, leaving room for the enclosed pins (VDD, SPI, nSLEEP, nFAULT, VM) to drop to inner layers.

| J11 pin | Signal | U19 pin |
|---|---|---|
| 1 | OUT1 | 2 |
| 2 | OUT5 | 3 |
| 3 | OUT6 | 10 |
| 4 | OUT4 | 11 |
| 5 | OUT3 | 14 |
| 6 | OUT2 | 23 |
| MP | GND | — |

- **Pairing:** any two outputs form an H-bridge (or drive a load to VM/GND as half-bridges). Choose the pairs in firmware; the connector order is set by routing, not by function.
- **Net classes** (rex.kicad_pro): MOTOR_OUT and MOTOR_VM are 0.4 mm / 0.15 mm, which leaves the 0.65 mm-pitch pins without neck-down.
  - Runs were widened afterwards where clearance allowed (`widen.py`): outputs to 0.5–0.8 mm, VM to 0.6 mm.
  - VM also has F.Cu pours along its route (`net_pour.py`).
  - VM reaches U19 pins 16/21 through 2 vias on In1 under the driver.
- **Flow (reproducible):** `motor_hbridge.py` (schematic, symbol, net classes) → `kopt.sync` (board update from netlist) → U19/J11 position → `motor_out6.py` → `kopt place` (passives) → `decap.py` → `kopt route` (VM) → `plane_vias.py` → `widen.py` → `net_pour.py` → `silk.py` → `kopt verify`.

## RS485 (U20 SP3485)
- **Linux:** `&uart3 { linux,rs485-enabled-at-boot-time; rs485-rts-active-high; }`.
- **Bus parts:** 680 Ω failsafe bias, SM712 TVS. 120 Ω termination R250 is DNP; fit it at the bus end.
- **J10:** A, B, GND. Moved to the east edge (x 145, facing E) to make room for the J11 FPC on the south edge.

## Verify before fab
- J6/J8 LEDs (HR911130A datasheet rev B): green 11 anode / 12 cathode, yellow 14 anode / 13 cathode; anodes via 220 Ω to 2.5 V, cathodes to SW_LEDx_0 / SW_LEDx_1.
- J6/J8 footprint `rex:HR911130A`: checked against the HanRun drawing (rev B, component-side view, 2026-11-21). Posts Ø3.25 at ±5.715; shield Ø1.63 at ±7.745, 3.05 behind the posts; signal rows 6.35/8.89 behind, 2.54 pitch, rows offset 1.27, pin 1 rear right; LED Ø1.02 at ±4.085/±6.625, 4.90 ahead; front face 10.80 ahead of the posts (fab line −10.92 flush with the edge). Tab down. 0–70 °C.
- DRV8906-Q1 PWP land pattern: the footprint is KiCad HTSSOP-24 EP3.4x7.8 Mask2.4x4.68 with thermal vias. Check the exposed-pad size and its GND connection against TI PPTD407 / the DRV89xx-Q1 datasheet before ordering.
- VM current: the VM path is 0.6 mm tracks plus F.Cu pours and 2 In1 vias. Budget it for the maximum simultaneous bridge current (2–3 A is fine; more needs a wider pour or a second via pair).
- KSZ9893RNXI stock: only 22 at LCSC.
- 125 MHz option Y4 (SG-8018CG X1G0055910055, C390515): order it programmed for 125.000 MHz; the part is programmable.

## Placement (2026-11-20, pass 2)
- **Bottom side = U1 and U2 only.** They are hand-assembled; JLCPCB SMT is top-only. Everything else is on top. `tools/periph/check_bottom.py` enforces this and runs inside `tools/topo/verify_board.sh`.
- **North (front) edge, west to east:**
  - J5 USB host
  - J4 USB-C 12 V PD + OTG
  - J6 ETH1
  - J8 ETH2

  The USB/PD cluster (U14–U18, L6 and their passives) was moved west as a rigid group, 29.56 mm.
- **RJ45:**
  - **Rotation:** rot 0, J6 at x 115.40 and J8 at x 134.00, y 60.87. The opening is the footprint's −y side, front face flush with Edge.Cuts.
  - **Pin 1:** rear row, east end (pin 1 is on the left looking into the opening).
  - **MDI pairs:** chip-side pins sit in the two rear rows. MDI1 (P4/P7) straddles MDI2 (P5/P6), so one pair crossing happens between the jack and U8.
- **USB-C:** rot 180. The opening is the footprint's +y side, flush with the edge.
- **Switch cluster (2026-11-21):** with the transformers gone, the whole [13] cluster (U8, U9, Y3, passives) moved 14 mm north as a rigid group, U8 now at (135.75, 78.6). A/B by airwire length (no Ethernet routing yet; DRC identical across candidates): MDI 251 mm vs 440 mm with U8 left in place; RGMII +15 mm summed over its nets. The 125 MHz option (Y4/R255/C288) stays by the CPU. CT caps C268/C273 sit behind each jack's P1.
- **U8 and U9:** every passive on top around U8; U9 (1.2 V) adjacent. RGMII from U8 to the U1 balls is about 45–50 mm; match lengths within the RGMII group.
- **Moved to edges:**
  - microSD J7: west edge, slot facing outward (rot 90).
  - BOOT switch SW1 and the PWR/USR LEDs: west edge, north of the Qwiic connector.
- **125 MHz option:** Y4/R255/C288 sit top-side west of U1, near ball V22.
