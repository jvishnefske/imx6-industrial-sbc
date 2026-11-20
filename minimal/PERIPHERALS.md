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
- **Port 3 RGMII:** fixed 1 Gb/s link to the i.MX6 FEC. The KSZ9893 has no 125 MHz output, so ENET_REF_CLK is unused. Clock the RGMII TXC from the internal ENET PLL by setting IOMUXC_GPR1[21].
- **RGMII delays:** apply in the switch's port-3 XMII control registers (`rx-internal-delay-ps` / `tx-internal-delay-ps` in DT), not on the PCB.
- **Power:** 1.2 V core is AVDDL 190 mA + DVDDL 250 mA = 440 mA, from U9 MIC33050 (600 mA). AVDDH is 3.3 V (140 mA), VDDIO 2.5 V.
- **Magnetics:** discrete HX5008NLT with separate centre taps, each on its own 0.1 µF (DS §7.2), then 75 Ω Bob-Smith + 1 nF/2 kV to chassis, and FB9 chassis-to-GND.

Device tree sketch:
```
&i2c1 { switch@5f { compatible = "microchip,ksz9893"; reg = <0x5f>;
  reset-gpios = <...RGMII_RSTn...>; interrupt-parent/interrupts = <...RGMII_INT...>;
  ethernet-ports { port@0 { reg=<0>; label="lan1"; }; port@1 { reg=<1>; label="lan2"; };
    port@2 { reg=<2>; label="cpu"; ethernet=<&fec>; phy-mode="rgmii-id";
      fixed-link { speed=<1000>; full-duplex; }; }; }; }; };
&fec { phy-mode = "rgmii"; fixed-link { speed = <1000>; full-duplex; }; };
```

## DRV8718S-Q1 (U19) and breakout J11 (2×20, 1.27 mm)
- **Supplies:** PVDD/VM = MOT_VM from +VIN through R251 (0R; remove it to feed VM from J11). DRAIN sense is tied to VM through R252 (0R). DVDD and AREF are 3.3 V.
- **Default states:** nSLEEP is pulled low (asleep at reset) and DRVOFF is pulled high (drivers off at reset).
- **J11 pinout:**

| Pins | Signal |
|---|---|
| 1, 2 | VM |
| 3 | DRAIN |
| 4 | GND |
| 5–7 | GH1/SH1/GL1 |
| 8–10 | GH2/SH2/GL2 |
| 11 | GND |
| 12–14 | GH3/SH3/GL3 |
| 15–17 | GH4/SH4/GL4 |
| 18 | GND |
| 19–21 | GH5/SH5/GL5 |
| 22–24 | GH6/SH6/GL6 |
| 25 | GND |
| 26–28 | GH7/SH7/GL7 |
| 29–31 | GH8/SH8/GL8 |
| 32–35 | SP1/SN1/SP2/SN2 |
| 36, 37 | SO1/SO2 (the i.MX6 has no ADC; route to an external ADC) |
| 38 | GND |
| 39 | +3V3 |
| 40 | GND |

- **External FET board:** VM rating ≤ 37 V. The board holds 16 N-FETs plus shunts.

## RS485 (U20 SP3485)
- **Linux:** `&uart3 { linux,rs485-enabled-at-boot-time; rs485-rts-active-high; }`.
- **Bus parts:** 680 Ω failsafe bias, SM712 TVS. 120 Ω termination R250 is DNP; fit it at the bus end.
- **J10:** A, B, GND.

## Verify before fab
- RJ45 LED polarity: pins 9/11 are assumed to be the anodes.
- J6/J8 footprint: derived from the Amphenol RJHSE538X; check against the BOOMELE drawing.
- DRV8718 RVJ exposed-pad size: the footprint uses a 5.6 mm EP; check against TI MPQF275C.
- KSZ9893RNXI stock: only 22 at LCSC.
