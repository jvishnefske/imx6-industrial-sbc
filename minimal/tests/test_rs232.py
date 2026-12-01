"""B11 (owner 2026-12-01): the RS-232 DB9 (J12 via U26 SP3232) has its own i.MX6 UART with RTS/CTS; J3 (Tag-Connect
JTAG + console) keeps UART1.

DCE wiring (i.MX6 UART reset default UFCR[DCEDTE] = 0, DCE; Linux imx uart without fsl,dte-mode). In DCE mode TX_DATA
and CTS_B are outputs, RX_DATA and RTS_B are inputs (IMX6DQRM, UART chapter, external signals / UFCR[DCEDTE]); the
IOMUX daisy chain (SELECT_INPUT) exists only for the input signals RX_DATA and RTS_B:
  UARTn TX_DATA -> T1IN 11 -> T1OUT 14 -> DB9 2 (RxD to the PC)
  DB9 3 (TxD from the PC) -> R1IN 13 -> R1OUT 12 -> UARTn RX_DATA
  DB9 7 (RTS from the PC) -> R2IN 8 -> R2OUT 9 -> UARTn RTS_B
  UARTn CTS_B -> T2IN 10 -> T2OUT 7 -> DB9 8 (CTS to the PC);  DB9 5 GND
PADS: every pad that carries a UART2..5 signal in its DCE direction (pad, ALT, SELECT_INPUT register, daisy value), from
the IMX6DQRM IOMUX chapter as encoded in linux arch/arm/boot/dts/nxp/imx/imx6q-pinfunc.h (the first define of each pad).
"""
import re

# ball -> (pad, function, ALT, SELECT_INPUT offset from IOMUXC 0x020E0000 or None, daisy value)
PADS = {
    # UART2
    'E24': ('EIM_D26', 'UART2_TX_DATA', 4, None, None), 'R3': ('GPIO_7', 'UART2_TX_DATA', 4, None, None),
    'C13': ('SD3_DAT5', 'UART2_TX_DATA', 1, None, None), 'D19': ('SD4_DAT7', 'UART2_TX_DATA', 2, None, None),
    'E25': ('EIM_D27', 'UART2_RX_DATA', 4, 0x928, 1), 'R5': ('GPIO_8', 'UART2_RX_DATA', 4, 0x928, 3),
    'D13': ('SD3_DAT4', 'UART2_RX_DATA', 1, 0x928, 5), 'E18': ('SD4_DAT4', 'UART2_RX_DATA', 2, 0x928, 6),
    'J19': ('EIM_D29', 'UART2_RTS_B', 4, 0x924, 1), 'D14': ('SD3_CLK', 'UART2_RTS_B', 1, 0x924, 3),
    'C19': ('SD4_DAT5', 'UART2_RTS_B', 2, 0x924, 4),
    'G23': ('EIM_D28', 'UART2_CTS_B', 4, None, None), 'B13': ('SD3_CMD', 'UART2_CTS_B', 1, None, None),
    'B20': ('SD4_DAT6', 'UART2_CTS_B', 2, None, None),
    # UART3
    'F22': ('EIM_D24', 'UART3_TX_DATA', 2, None, None), 'B17': ('SD4_CMD', 'UART3_TX_DATA', 2, None, None),
    'G22': ('EIM_D25', 'UART3_RX_DATA', 2, 0x930, 1), 'E16': ('SD4_CLK', 'UART3_RX_DATA', 2, 0x930, 3),
    'F23': ('EIM_EB3', 'UART3_RTS_B', 2, 0x92C, 1), 'H21': ('EIM_D31', 'UART3_RTS_B', 4, 0x92C, 3),
    'D15': ('SD3_RST', 'UART3_RTS_B', 1, 0x92C, 5),
    'D25': ('EIM_D23', 'UART3_CTS_B', 2, None, None), 'J20': ('EIM_D30', 'UART3_CTS_B', 4, None, None),
    'B15': ('SD3_DAT3', 'UART3_CTS_B', 1, None, None),
    # UART4
    'W5': ('KEY_COL0', 'UART4_TX_DATA', 4, None, None), 'M2': ('CSI0_DAT12', 'UART4_TX_DATA', 3, None, None),
    'V6': ('KEY_ROW0', 'UART4_RX_DATA', 4, 0x938, 1), 'L1': ('CSI0_DAT13', 'UART4_RX_DATA', 3, 0x938, 3),
    'L4': ('CSI0_DAT16', 'UART4_RTS_B', 3, 0x934, 0),
    'L3': ('CSI0_DAT17', 'UART4_CTS_B', 3, None, None),
    # UART5
    'U7': ('KEY_COL1', 'UART5_TX_DATA', 4, None, None), 'M4': ('CSI0_DAT14', 'UART5_TX_DATA', 3, None, None),
    'U6': ('KEY_ROW1', 'UART5_RX_DATA', 4, 0x940, 1), 'M5': ('CSI0_DAT15', 'UART5_RX_DATA', 3, 0x940, 3),
    'T6': ('KEY_COL4', 'UART5_RTS_B', 4, 0x93C, 0), 'M6': ('CSI0_DAT18', 'UART5_RTS_B', 3, 0x93C, 2),
    'V5': ('KEY_ROW4', 'UART5_CTS_B', 4, None, None), 'L6': ('CSI0_DAT19', 'UART5_CTS_B', 3, None, None),
}
# pad -> NVCC bank ball (IMX6DQCEC ball map: KEY_* / GPIO_* on NVCC_GPIO, CSI0_* on NVCC_CSI, EIM_* on NVCC_EIM*,
# SD3_* on NVCC_SD3, SD4_* on NVCC_NANDF)
BANK = {'KEY_': 'P7', 'GPIO_': 'P7', 'CSI0_': 'N7', 'EIM_': 'K19', 'SD3_': 'G14', 'SD4_': 'G15'}
# SP3232 pin -> (signal, DB9 pin, SP3232 pin on the DB9 side)
SP = {'TX_DATA': ('11', '14', '2'), 'RX_DATA': ('12', '13', '3'), 'RTS_B': ('9', '8', '7'), 'CTS_B': ('10', '7', '8')}


def _db9_uart(board):
    """{signal: (ball, n)} of the U1 balls on U26 T1IN / R1OUT / R2OUT / T2IN"""
    u26 = board.comps['U26'].pins
    out = {}
    for sig, (pin, _, _) in SP.items():
        net = u26[pin]
        balls = [p for p in board.u1 if p.net == net]
        assert len(balls) == 1, f'U26 pin {pin} ({sig}) net {net}: U1 balls {[p.ball for p in balls]}'
        b = balls[0].ball
        assert b in PADS, f'U26 pin {pin} ({sig}) on U1 {b}: not a UART pad'
        m = re.fullmatch(r'UART(\d)_(.*)', PADS[b][1])
        assert m.group(2) == sig, f'U1 {b} {PADS[b][0]} is {PADS[b][1]}, U26 pin {pin} needs {sig} (DCE)'
        out[sig] = (b, int(m.group(1)))
    return out


def test_rs232_own_uart_with_rtscts(board):
    """DB9 on one UART (TX, RX, RTS_B, CTS_B all on the same UARTn), not UART1; J3 keeps UART1 TX / RX"""
    u = _db9_uart(board)
    ns = {n for _, n in u.values()}
    assert len(ns) == 1, f'DB9 signals on several UARTs: {u}'
    n = ns.pop()
    assert n != 1, 'DB9 must not share UART1 with J3'
    j3 = board.comps['J3'].pins
    assert board.short(j3['7']) == 'UART1_TXD' and board.short(j3['9']) == 'UART1_RXD', (j3['7'], j3['9'])
    for sig, (b, _) in u.items():
        net = board.comps['U1'].pins[b]
        others = sorted({ref for ref, _, _, _ in board.nets[net]} - {'U1', 'U26'})
        assert not others, f'{net}: also on {others}'
    assert 'R288' not in board.comps, 'R288 (UART1 RXD sharing) must be gone'


def test_rs232_pad_function_and_symbol(board):
    """each DB9 ball's symbol pin name carries the UART function the PADS table gives it (table <-> symbol cross-check)"""
    for sig, (b, n) in _db9_uart(board).items():
        func = [p.func for p in board.u1 if p.ball == b][0]
        assert PADS[b][1] in func.split('/'), f'U1 {b}: symbol {func!r} lacks {PADS[b][1]}'


def test_rs232_pads_on_3v3_banks(board):
    """the DB9 UART balls sit on NVCC banks fed from +3V3 (SP3232 logic side runs at 3.3 V)"""
    for sig, (b, n) in _db9_uart(board).items():
        pad = PADS[b][0]
        bank = [v for k, v in BANK.items() if pad.startswith(k)][0]
        rail = board.comps['U1'].pins[bank]
        group = board.series_group(rail, 1.0) | {rail}
        assert any(board.short(r) == '+3V3' for r in group) or any(
            board.short(o) == '+3V3' for c, o in board.two_pin(rail, ('R',)) if c.val is not None and c.val <= 1.0), \
            f'U1 {b} ({pad}) bank ball {bank} on {rail}, not +3V3'


def test_rs232_sp3232_db9_dce_wiring(board):
    """SP3232 driver / receiver to DB9 female DCE: 2 RxD to PC (T1OUT), 3 TxD from PC (R1IN), 7 RTS from PC (R2IN),
    8 CTS to PC (T2OUT), 5 GND"""
    u26, j12 = board.comps['U26'].pins, board.comps['J12'].pins
    for sig, (_, side, db) in SP.items():
        assert u26[side] == j12[db], f'{sig}: U26 pin {side} ({u26[side]}) != J12 pin {db} ({j12[db]})'
    assert board.is_gnd(j12['5']), j12['5']
