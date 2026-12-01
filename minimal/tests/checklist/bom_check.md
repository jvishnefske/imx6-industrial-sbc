# BOM check (JLCPCB SMT, top side) - 2026-11-29

Source: JLC parts API (`selectSmtComponentList`, live 2026-11-29; jlcsearch returned null stock for most parts), lcsc.com.
Scope: every fitted part of minimal/rex.kicad_sch after B1 (DNP excluded). `LCSC` = the schematic/board field after B4.
Status: OK; MISSING (no number in the field); OUT OF STOCK (stock 0); LOW STOCK (< 3x the quantity, JLC adds attrition); CHECK (number set, but value / footprint / design decision to confirm).
Test: `minimal/tests/test_bom.py` (field present + schematic = board + JLC parts top side). Stock/class are a snapshot, not tested.

| refs | value | LCSC | MPN | class | stock | qty | status | notes |
|---|---|---|---|---|---|---|---|---|
| D1 | RB751V-40-TP | C131730 | LRB751V-40T1G | extended | 160882 | 1 | CHECK | old BOM C668986 RB751V-40-TP has stock 4 (too low for JLC attrition); proposed LRC LRB751V-40T1G, same SOD-323 RB751V-40 part -> change Value to RB751V-40 / LRB751V-40T1G; alt: C77353 CJ RB751V-40 stock 9080 |
| L1 | 4µ7 | - | XAL7030-472MEC | extended | 1999 | 1 | MISSING | NO LCSC in old BOM; candidate only - BOARD AGENT MUST CHECK FOOTPRINT (same rex:inductor as L2/L4/L5); candidates (4.7uH): C19191671 Coilcraft XAL7030-472MEC Irms 9A Isat 10.1A stock 1999; C553961 Vishay IHLP2525CZER4R7M01 Irms 5.5A (marginal at 5.8A) Isat 10A stock 8292; C2847483 KOHERelec MDA7030-4R7M 5.5A/6.5A stock 1391 (marginal); C840529 SRP7028A-4R7M stock 0 |
| L2, L4, L5 | 3u3 | - | XAL7030-332MEC | extended | 465 | 3 | MISSING | NO LCSC in old BOM; candidate only - BOARD AGENT MUST CHECK FOOTPRINT; rex:inductor: 2 pads 1.83x3.43 mm at +/-2.77 mm, silk 7.5x7.5, crtyd 8.25 -> 7x7/7.5x7.5 class; XAL7030 body 7.5x7.5 matches silk best; candidates (3.3uH): C5448588 Coilcraft XAL7030-332MEC Irms 10A Isat 12.3A stock 465; C506574 Vishay IHLP2525CZER3R3M01 (6.9x6.5) Irms 6A Isat 13.5A stock 9825; C913186 Bourns SRP7028A-3R3M (7.3x6.6) 6A/12A stock 815; C2847482 KOHERelec MDA7030-3R3M 6.5A/9.5A stock 832 |
| Q3, Q4 | SI4816BDY-T1-GE3 | C3279887 | SI4816BDY-T1-E3 | extended | 19 | 2 | CHECK | old BOM C2838495 SI4816BDY-T1-GE3 is OUT OF STOCK (0); proposed C3279887 SI4816BDY-T1-E3 (genuine Vishay, same die, non-halogen-free suffix) stock 19 - only 19 for 4 needed plus attrition, tight; pin-compatible clone C7202993 TECH PUBLIC TPSI4816BDY-T1-GE3 stock 1795 (verify Schottky/asym-FET specs before using in ISL6236 buck); LOW STOCK 19 for qty 2 |
| U10 | SST25VF016B-75-4I-QAF | C637012 | SST25VF016B-50-4I-QAF | extended | 93 | 1 | CHECK | exact SST25VF016B-75-4I-QAF not on JLC/LCSC; proposed SST25VF016B-50-4I-QAF (same WSON-8 5x6, 50 MHz grade instead of 75) stock 93 - change Value; SST25VF016B is legacy; drop-in-footprint alt C2456208 Winbond W25Q16JVZPIQ (WSON-8 5x6) stock 7225 (different write cmd set, U-Boot supports both) |
| U11, U13 | ISL6236AIRZ | C1530817 | ISL6236AIRZ | extended | 1 | 2 | LOW STOCK | from old BOM, MPN matches; STOCK 1 vs 2 needed (U11,U13) - SHORT; ISL6236AIRZ-T C2659121 stock 0; must source elsewhere / consignment; LOW STOCK 1 for qty 2 |
| U8 | KSZ9893RNXI | C633484 | KSZ9893RNXI | extended | 0 | 1 | OUT OF STOCK | OUT OF STOCK; OUT OF STOCK (0); KSZ9893RNXI-TR C631690 also 0; needs global sourcing/consignment |
| U9 | MIC33050-4YHL_TR | C148023 | MIC33050-4YHL-TR | extended | 0 | 1 | OUT OF STOCK | OUT OF STOCK (0) at JLC; no in-stock MIC33050-4 (1.2V fixed) variant (C621899 -AYHL adj stock 6 would need FB resistors); needs consignment/global sourcing or redesign; OUT OF STOCK |
| Y1 | 24MHz | C179634 | ABM7-24.000MHZ-D2Y-T | extended | 4089 | 1 | CHECK | OLD BOM C5188899 IS WRONG: it is an active OSC3225 4-pin oscillator (and stock 0); Y1 is a passive 2-pad crystal; rex:CRYSTAL footprint is 2-pad, pads 1.9x2.6 mm at 4.3 mm pitch, silk 6.8x3.6 -> looks like 6035-2P; proposed ABM7-24.000MHZ-D2Y-T (6035-2P, CL 18 pF) - BOARD AGENT MUST VERIFY footprint and load caps; 5032-2P alt (needs footprint change): C112570 X503224MSB2GI stock 9402 / C1985382 ABM3-24.000MHZ-D2Y-T |
| Y2 | 32.768kHz | C32346 | Q13FC13500004 | basic | 211803 | 1 | CHECK | old BOM C32346 is a 3.2x1.5 mm (SMD3215-2P) crystal: DOES NOT FIT rex:CRYSTAL (2-pad 4.3 mm pitch, 6.8x3.6 body) -> board agent must change Y2 footprint to Crystal_SMD_3215-2Pin_3.2x1.5mm (or similar); C32346 is JLC basic, CL 12.5 pF - check C175/C176 load caps; no 32.768 kHz crystal in a 6035-2P body found on JLC |
| C12, C13, C137, C147, C148, C156, C172 | 22u/25V | C45783 | CL21A226MAQNNNE | basic | 4287819 | 7 | OK |  |
| C151 | 10u | C15850 | CL21A106KAYNNNE | basic | 9176767 | 1 | OK |  |
| C175, C176 | 15p | C1548 | 0402CG150J500NT | basic | 1266489 | 2 | OK |  |
| C179 | 1n | C1523 | 0402B102K500NT | basic | 3109659 | 1 | OK |  |
| C204, C221, C222, C223, C19, C141, C177, C178, C180, C186, C194, C199, C80 | 10u | C19702 | CL10A106KP8NNNC | basic | 12443776 | 13 | OK | 10V X5R; max rail +5V_LDO - OK |
| C205, C211, C212, C219, C224, C230, C231, C238, C242, C87, C88, C89, C7, C18, C20, C181, C187, C190, C195, C268, C273, C203, C290, C278, C289 | 100n | C1525 | CL05B104KO5NNNC | basic | 27444849 | 25 | OK | 16V X7R; used on boot caps / 5V - OK |
| C206, C207, C225, C226, C1 | 1u | C52923 | CL05A105KA5NQNC | basic | 10756833 | 5 | OK |  |
| C208, C227 | 1u/50V | C28323 | CL21B105KBFNNNE | basic | 3959195 | 2 | OK |  |
| C209, C210, C220, C228, C229, C2, C241 | 10u/50V | C13585 | CL31A106KBHNNNE | basic | 3570655 | 7 | OK |  |
| C213, C214, C215, C216, C217, C232, C233, C234, C235, C236 | 100u | C15008 | CL31A107MQHNNNE | basic | 2000480 | 10 | OK | 100uF 6.3V X5R on +3V3/+2V5/+1V5/+1V375 - voltage OK, heavy DC-bias derating at 3V3 |
| C218, C237, C139, C182, C183, C184, C185, C188, C189, C196, C197, C198, C200, C201, C202, C248, C249 | 10n | C15195 | CL05B103KB5NNNC | basic | 3600553 | 17 | OK |  |
| C239, C240 | 100n/50V | C307331 | CL05B104KB54PNC | basic | 20517654 | 2 | OK |  |
| C244, C245, C243, C247 | 4u7 | C23733 | CL05A475MP5NRNC | basic | 4978242 | 4 | OK |  |
| C250 | 1uF/50V | C15849 | CL10A105KB8NNNC | basic | 16825872 | 1 | OK |  |
| C251, C252, C255, C261 | 10uF/50V | C440198 | GRM21BR61H106KE43L | basic | 1268219 | 4 | OK | B11 owner 2026-12-01: 50 V X5R (+VIN abs max margin; C261 USB host VBUS shares the line) |
| C253, C256 | 100nF/50V | C14663 | CC0603KRX7R9BB104 | basic | 43410794 | 2 | OK |  |
| C254, C260, C262, C265 | 100nF | C1525 | CL05B104KO5NNNC | basic | 27444849 | 4 | OK | 16V X7R; used on boot caps / 5V - OK |
| C257, C258 | 22uF/25V | C45783 | CL21A226MAQNNNE | basic | 4287819 | 2 | OK |  |
| C259 | 100pF | C1546 | 0402CG101J500NT | basic | 2429777 | 1 | OK |  |
| C266 | 10uF | C19702 | CL10A106KP8NNNC | basic | 12443776 | 1 | OK | 10V X5R; max rail +5V_LDO - OK |
| C267, C286 | 1u | C29266 | CL05A105KO5NNNC | extended | 1890897 | 2 | OK |  |
| C3, C4, C21, C22, C23, C24, C25, C26, C27, C28, C29, C30, C90, C91, C92, C93, C94, C95, C97, C98, C99, C100, C102, C103, C104, C105, C107, C108, C109, C110, C112, C113, C114, C115, C116, C117, C119, C120, C121, C122, C123, C124, C125, C126, C130, C131, C132, C133, C134, C136, C138, C140, C142, C143, C144, C145, C146, C149, C150, C152, C153, C154, C155, C157, C158, C159, C160, C161, C162, C163, C164, C165, C166, C167, C168, C169, C170, C171, C174, C61, C62, C64, C68, C73, C77, C79, C81, C82 | 220n | C16772 | CL05B224KO5NNNC | basic | 468913 | 88 | OK |  |
| C83, C84, C85, C86 | 18p | C1549 | 0402CG180J500NT | basic | 904799 | 4 | OK |  |
| C96, C101, C106, C111, C118, C127, C128, C129, C135, C173 | 22u | C59461 | CL10A226MQ8NRNC | basic | 4873690 | 10 | OK |  |
| D2 | KT-0603R | C2286 | KT-0603R | basic | 8353844 | 1 | OK |  |
| D3 | KT-0603W | C2290 | KT-0603W | basic | 2207504 | 1 | OK |  |
| D4 | SMAJ15A | C86819 | SMAJ15A/TR13 | extended | 152700 | 1 | OK |  |
| D5 | SM712 | C521963 | SM712 | extended | 384001 | 1 | OK |  |
| FB2, FB1, FB8 | 220R, 2.5A | C88988 | BLM18SG221TN1D | extended | 73841 | 3 | OK | value 220R@100MHz 2.5A matches BLM18SG221TN1D (from old BOM, verified) |
| FB3, FB4, FB6, FB7 | BLM18KG101TN1D | C160981 | BLM18KG101TN1D | extended | 17895 | 4 | OK | from old BOM, verified |
| FB9 | GZ2012D101TF | C1015 | GZ2012D101TF | basic | 2444773 | 1 | OK |  |
| J10 | KF350-3.5-3P | C474893 | KF350-3.5-3P | extended | 8574 | 1 | OK |  |
| J11 | SM07B-SRSS-TB | C160406 | SM07B-SRSS-TB(LF)(SN) | extended | 21191 | 1 | OK |  |
| J4, J5 | TYPE-C-31-M-12 | C165948 | TYPE-C-31-M-12 | extended | 387918 | 2 | OK |  |
| J6, J8 | HR911130A | C54408 | HR911130A | extended | 27966 | 2 | OK |  |
| J7 | 104031-0811 | C585350 | 1040310811 | extended | 41085 | 1 | OK |  |
| J9 | Qwiic SM04B-SRSS-TB | C160404 | SM04B-SRSS-TB(LF)(SN) | extended | 33782 | 1 | OK |  |
| L3 | VLCF4020T-100MR85 | C136244 | VLCF4020T-100MR85 | extended | 2820 | 1 | OK | from old BOM, verified; rex:inductor2 pads 1.6x3.9 at +/-1.45 match TDK VLCF4020 4x4 |
| L6 | 15uH | C83374 | SWPA6045S150MT | extended | 9465 | 1 | OK |  |
| Q1, Q2 | 2N7002BKW,115 | C51886151 | 2N7002BKW | extended | 7903 | 2 | OK | TECH PUBLIC clone of 2N7002BKW (MPN lacks ",115"); OK functionally; Nexperia genuine C455035 stock 1359 |
| Q5, Q8, Q9 | 2N7002BKW,115 | C455035 | 2N7002BKW,115 | extended | 1359 | 3 | OK | genuine Nexperia 2N7002BKW,115 (SC-70=SOT-323); Q1/Q2 group uses TECH PUBLIC clone C51886151 - consider unifying all 5 on one part; alt: C51886151 (TECH PUBLIC 2N7002BKW) stock 7903 |
| Q6, Q7 | SI4816BDY-T1-GE3 | C3279887 | SI4816BDY-T1-E3 | extended | 19 | 2 | OK | same part as Q3/Q4; footprint SOP-8_3.76x4.96 is fine for SO-8; see Q3 notes: genuine stock 19 total covers Q3,Q4,Q6,Q7 (4) barely; LOW STOCK 19 for qty 2 |
| R1, R50, R112, R90, R92, R161, R83, R35 | 22R | C25092 | 0402WGF220JTCE | basic | 6283009 | 8 | OK |  |
| R11, R12 | 768R | C2998164 | FRC0402F7680TS | extended | 6189 | 2 | OK |  |
| R114 | 330R | C25104 | 0402WGF3300TCE | basic | 1919717 | 1 | OK |  |
| R118, R142 | 10R | C25077 | 0402WGF100JTCE | basic | 3005601 | 2 | OK |  |
| R119 | 14k | C54831 | 0402WGF1402TCE | extended | 202604 | 1 | OK |  |
| R120, R59 | 4k99 | C23046 | 0603WAF4991T5E | basic | 1490274 | 2 | OK |  |
| R121, R122, R145, R146 | 1R | C22936 | 0603WAF100KT5E | basic | 340249 | 4 | OK |  |
| R123 | 39k | C23153 | 0603WAF3902T5E | basic | 682220 | 1 | OK |  |
| R124, R125, R148, R149 | 200k | C25764 | 0402WGF2003TCE | basic | 3002546 | 4 | OK |  |
| R126, R150 | 10k5 | C25850 | 0402WGF1052TCE | extended | 117438 | 2 | OK |  |
| R134 | 12k | C25752 | 0402WGF1202TCE | basic | 837879 | 1 | OK |  |
| R135 | 3k3 | C25890 | 0402WGF3301TCE | basic | 1280813 | 1 | OK |  |
| R138 | 330k | C23137 | 0603WAF3303T5E | basic | 671266 | 1 | OK |  |
| R139 | 120k | C25808 | 0603WAF1203T5E | basic | 837159 | 1 | OK |  |
| R147 | 27k | C22967 | 0603WAF2702T5E | basic | 544012 | 1 | OK |  |
| R166 | 24k | C25769 | 0402WGF2402TCE | preferred-extended | 1462656 | 1 | OK |  |
| R168 | 511k | C64042 | 0402WGF5113TCE | extended | 83147 | 1 | OK |  |
| R169 | 105k | C25742 | 0402WGF1053TCE | extended | 159592 | 1 | OK |  |
| R171 | 13.3k | C122547 | 0402WGF1332TCE | extended | 80137 | 1 | OK |  |
| R172, R173 | 56k | C25796 | 0402WGF5602TCE | preferred-extended | 488979 | 2 | OK |  |
| R20 | 191R | C25085 | 0402WGF1910TCE | extended | 7367 | 1 | OK |  |
| R231, R232 | 2.2k | C25879 | 0402WGF2201TCE | basic | 3873970 | 2 | OK |  |
| R237, R238, R243, R244 | 220R | C25091 | 0402WGF2200TCE | basic | 1398997 | 4 | OK |  |
| R245, R246 | 4.7k | C25900 | 0402WGF4701TCE | basic | 11598824 | 2 | OK |  |
| R248, R249 | 680R | C25130 | 0402WGF6800TCE | preferred-extended | 279824 | 2 | OK |  |
| R256 | 0R1 | C724023 | RL0402FR-070R1L | extended | 20070 | 1 | OK | no JLC basic 0R1 0402 exists; best-stocked extended chosen (62.5 mW = 1/16 W, 1%); alts: C2088598 ERJ-2BWFR100X 250mW stock 9664; C1883533 PE0402FRF070R1L 63mW stock 8396 |
| R259, R261, R263, R265, R267, R269 | 33k | C25779 | 0402WGF3302TCE | basic | 1919732 | 6 | OK |  |
| R3, R15 | 200R | C25087 | 0402WGF2000TCE | basic | 967636 | 2 | OK |  |
| R30 | 1k6 | C4908 | 0402WGF1601TCE | extended | 390032 | 1 | OK |  |
| R37 | 2M2 | C11490 | 0402WGF2204TCE | extended | 119378 | 1 | OK |  |
| R38, R39, R40, R127, R129, R130, R131, R132, R133, R136, R151, R153, R154, R155, R158, R49, R60, R62, R63, R64, R67, R68, R69, R104, R165, R6, R7, R75, R95, R96, R98, R227, R228, R229, R230, R100, R109, R110, R115, R167, R175, R176, R177, R178, R247 | 10k | C25744 | 0402WGF1002TCE | basic | 30617216 | 45 | OK |  |
| R4, R10 | 240R | C25094 | 0402WGF2400TCE | extended | 402157 | 2 | OK |  |
| R53 | 10M | C7250 | 0603WAF1005T5E | basic | 705409 | 1 | OK |  |
| R56, R89 | 4k7 | C25900 | 0402WGF4701TCE | basic | 11598824 | 2 | OK |  |
| R61, R113 | 1k | C11702 | 0402WGF1001TCE | basic | 24892947 | 2 | OK |  |
| R73, R143, R144, R170, R174, R258, R260, R262, R264, R266, R268 | 100k | C25741 | 0402WGF1003TCE | basic | 10715794 | 11 | OK |  |
| R84 | 6.04k 1% | C25913 | 0402WGF6041TCE | extended | 150499 | 1 | OK |  |
| R93, R106, R107, R108, R116, R117, R128, R140, R141, R152, R163, R164, R51, R65, R70, R71, R74, R76, R78, R80, R13, R14, R18, R19, R34, R88, R180, R182, R184, R186, R187, R189, R192, R194, R196, R198, R200, R202, R204, R206, R208, R210, R212, R213, R216, R217, R220, R221, R224, R226 | 0R | C17168 | 0402WGF0000TCE | basic | 11821898 | 50 | OK |  |
| SW1 | TS-1187A-B-A-B | C318884 | TS-1187A-B-A-B | basic | 604249 | 1 | OK |  |
| U12 | TPS62175DQC | C32097 | TPS62175DQCR | extended | 8909 | 1 | OK | from old BOM, verified (TPS62175DQCR = reel of TPS62175DQC) |
| U14 | CH224A | C42459160 | CH224A | extended | 1765 | 1 | OK | stock 1765 OK; package ESSOP-10 matches SSOP-10-1EP footprint |
| U15, U18 | USBLC6-2SC6 | C2827654 | USBLC6-2SC6 | extended | 175999 | 2 | OK | TECH PUBLIC USBLC6-2SC6 (second-source, not ST) - acceptable |
| U16 | TPS54202DDCR | C191884 | TPS54202DDCR | extended | 189650 | 1 | OK |  |
| U17 | AP2171WG-7 | C110466 | AP2171WG-7 | extended | 92533 | 1 | OK |  |
| U20 | SP3485EN-L/TR | C8963 | SP3485EN-L/TR | basic | 285677 | 1 | OK |  |
| U21 | 74HC14 | C5605 | 74HC14D,653 | basic | 197493 | 1 | OK | 74HC14D,653 at 3.3V OK (HC 2-6V) |
| U6 | TPS3808DBV | C24584 | TPS3808G09DBVR | extended | 6630 | 1 | OK | value TPS3808DBV is not orderable; SENSE=+1V5_DDR via R59 4k99 / R67 10k -> SENSE = 1.00 V at nominal; TPS3808G09DBVR (0.84 V threshold) trips at 1V5 ~= 1.26 V (84%) with present divider - sensible; proposed, stock 6630; TPS3808G01DBVR (C19653, 0.405 V adj) would trip at only 0.61 V and has stock 1 - not recommended without changing R59/R67; set Value to TPS3808G09DBVR |
| U7 | SN74AHC1G09DBVR | C840099 | SN74AHC1G09DBVR | extended | 29217 | 1 | OK | from old BOM, verified |
| Y3 | 25MHz 12pF | C9006 | X322525MOB4SI | basic | 439247 | 1 | OK |  |

## Not JLC-assembled (excluded from the test)

- FID1, FID2, FID3, FID4 (Fiducial): not JLC-assembled: Fiducial (board feature / no component)
- U2 (H5TC4G63AFR): not JLC-assembled: hand-assembled bottom (DDR3), not JLC
- U1 (MCIMX6Q5EYM10AC): not JLC-assembled: hand-assembled bottom (CPU BGA), not JLC
- MH1, MH2, MH3, MH4 (MountingHole_Pad): not JLC-assembled: MountingHole_Pad (board feature / no component)
- J3 (TC2050 JTAG+UART): Tag-Connect TC2050-IDC-NL is a footprint-only (no part placed) - not JLC assembled; leave LCSC empty / exclude from BOM
- TP6, TP7, TP11, TP8, TP9, TP3, TP10, TP5, TP12, TP13, TP14, TP15 (TestPoint): not JLC-assembled: TestPoint (board feature / no component)
- DNP (B1a/B1b, 2026-11-29): C75, C76, R105, R23, R26, R27, R48, R54, R55, R77, R79 (plus the project's earlier DNPs).

## Decisions taken in B4 / open for the owner

- R256 0R1 0402: C724023 YAGEO RL0402FR-070R1L (100 mohm 1 % 62.5 mW, extended; no JLC basic 0R1 0402 exists). Alternatives C2088598 (ERJ-2BWFR100X, 250 mW), C1883533.
- C15850 verified: Samsung CL21A106KAYNNNE 10 uF 25 V X5R 0805, basic (C151 only since B11).
- C440198 verified 2026-12-01: Murata GRM21BR61H106KE43L 10 uF 50 V X5R 0805, basic, stock 1268219 (C251/C252/C255 on +VIN, C261 on USB_HOST_VBUS; B11).
- Y2: C32346 (Epson FC-135 3.2x1.5) did not fit rex:CRYSTAL; footprint changed to Crystal:Crystal_SMD_3215-2Pin_3.2x1.5mm in B1e (schematic + board).
- Y1: the old BOM number C5188899 is an active 4-pin oscillator (wrong part); set C179634 ABM7-24.000MHZ-D2Y-T (6035 2-pad, 18 pF CL): footprint rex:CRYSTAL and load caps C83/C84 to confirm.
- U6: value TPS3808DBV is not orderable; set C24584 TPS3808G09DBVR (0.84 V threshold: reset at ~1.26 V on +1V5_DDR with R59/R67). Owner: confirm threshold, then change Value.
- U10: SST25VF016B-75 not stocked; set C637012 SST25VF016B-50-4I-QAF (same WSON-8, 50 MHz grade, stock 93). Owner: change Value or pick W25Q16JVZPIQ C2456208 (different command set).
- D1: set C131730 LRC LRB751V-40T1G (same RB751V-40 die; old C668986 stock 4). Value still RB751V-40-TP.
- Q5/Q8/Q9: C455035 genuine Nexperia; Q1/Q2 use the TECH PUBLIC clone C51886151: consider one part for all five.
- L1 / L2 / L4 / L5 (buck inductors, rex:inductor 7.5x7.5): LEFT EMPTY. Candidates XAL7030-472MEC C19191671 (4.7 uH, 9 A) and XAL7030-332MEC C5448588 (3.3 uH, 10 A, stock 465); IHLP2525CZER3R3M01 C506574 as alternative. The footprint must be checked against the chosen part first.
- Not buyable at JLC today: U8 KSZ9893RNXI (0), U9 MIC33050-4YHL (0), U11/U13 ISL6236AIRZ (1 for 2), Q3/Q4/Q6/Q7 SI4816BDY C3279887 (19 for 4): consign / global sourcing or redesign.
