"""IMX6DQ6SDLHDG Rev.3 Table 2-4 (I2C) and Table 2-5 / Table 2-19 (JTAG)."""
import re

import pytest

item = pytest.mark.checklist

# 7-bit addresses of on-board I2C slaves (from their data sheets); extend when parts are added
I2C_ADDR = {'KSZ9893': [0x5F], 'AT24C256': [0x50],   # A2..A0 = 000
            'RTL8363': []}   # B8a: Realtek SMI on the I2C1 pads (not an I2C slave); EEPROM master only during autoload


def i2c_buses(board):
    """{bus number: {'SDA': net, 'SCL': net}} for i.MX I2C ports actually wired to a net"""
    buses = {}
    for n in range(1, 5):
        for sig in ('SDA', 'SCL'):
            for p in board.u1_pins(rf'I2C{n}_{sig}'):
                if not board.is_nc(p.net) and re.search(rf'I2C{n}_{sig}', board.short(p.net)):
                    buses.setdefault(n, {})[sig] = p.net
    return buses


def bus_devices(board, bus):
    devs = {}
    for sig, net in bus.items():
        for n in board.series_group(net):
            for c, pin in board.nodes(n):
                if c.ref != 'U1' and c.kind in ('U', 'J'):
                    devs[c.ref] = c
    return devs


@item('2-4.1')
def test_i2c_4_1_clock_rates(board):
    """2-4.1: verify target I2C clock rates (bus as fast as its slowest device). Needs the device data
    sheets and the software's SCL setting; the test lists what sits on each bus and skips."""
    b = i2c_buses(board)
    ev = {f'I2C{n}': sorted(f'{c.ref}={c.value}' for c in bus_devices(board, bus).values()) for n, bus in b.items()}
    pytest.skip(f'needs-judgement: per-device max SCL and the BSP clock setting are not in the design data; '
                f'devices per bus: {ev}')


@item('2-4.2')
def test_i2c_4_2_address_conflicts(board):
    """2-4.2: no I2C address conflicts on a bus. Checked: on-board slaves per bus with known addresses
    (I2C_ADDR table) are unique; a bus with >1 on-board slave of unknown address fails. Off-board devices on
    connectors (Qwiic etc.) are outside the board's control and only listed."""
    bad = []
    for n, bus in i2c_buses(board).items():
        devs = [c for c in bus_devices(board, bus).values() if c.kind == 'U']
        if len(devs) <= 1:
            continue
        seen = {}
        for c in devs:
            key = next((k for k in I2C_ADDR if k in c.value), None)
            if key is None:
                bad.append(f'I2C{n}: address of {c.ref} {c.value} unknown')
                continue
            for a in I2C_ADDR[key]:
                if a in seen:
                    bad.append(f'I2C{n}: {c.ref} and {seen[a]} both at 0x{a:02X}')
                seen[a] = c.ref
    assert not bad, '\n'.join(bad)


@item('2-4.3')
def test_i2c_4_3_single_pullup_set(board):
    """2-4.3: exactly one pull-up per I2C line (one pair per bus). Checked on every wired i.MX I2C port."""
    bad = []
    for n, bus in i2c_buses(board).items():
        for sig in ('SDA', 'SCL'):
            if sig not in bus:
                bad.append(f'I2C{n}_{sig} not wired')
                continue
            ups = [c for c, _, d in board.pulls(bus[sig]) if d == 'up']
            if len(ups) != 1:
                bad.append(f'I2C{n}_{sig}: {len(ups)} populated pull-ups {ups}')
    assert i2c_buses(board), 'no I2C bus found'
    assert not bad, '\n'.join(bad)


# Table 2-19: on-chip termination
JTAG_ONCHIP = {'JTAG_TCK': 'up', 'JTAG_TMS': 'up', 'JTAG_TDI': 'up', 'JTAG_TRSTB': 'up', 'JTAG_MOD': 'up'}


@item('2-5.1')
def test_jtag_5_1_tdo_no_pull(board):
    """2-5.1: no external pull-up/down on JTAG_TDO (on-chip keeper). Checked through series resistors."""
    p = board.u1_pin('JTAG_TDO')
    pulls = board.pulls(p.net)
    assert not pulls, f'JTAG_TDO pulls {pulls} on {sorted(board.series_group(p.net))}'


@item('2-5.2')
def test_jtag_5_2_respect_onchip_pulls(board):
    """2-5.2: external JTAG resistors (except TDO) must not oppose the on-chip pull (Table 2-19): no
    pull-downs on TCK/TMS/TDI/TRSTB (47 k on-chip pull-up). JTAG_MOD is the documented exception (it is meant
    to be pulled down, item 2-5.3); a pull-up on it is flagged here."""
    bad = []
    for sig, onchip in JTAG_ONCHIP.items():
        p = board.u1_pin(sig)
        for c, rail, d in board.pulls(p.net):
            if sig == 'JTAG_MOD':
                if d == 'up':
                    bad.append(f'{sig}: pull-up {c} keeps IEEE 1149.1-only mode (system taps off)')
            elif d != onchip:
                bad.append(f'{sig}: external pull-{d} {c} to {rail} opposes on-chip pull-{onchip}')
    assert not bad, '\n'.join(bad)


@item('2-5.3')
def test_jtag_5_3_jtag_mod_gnd(board):
    """2-5.3: JTAG_MOD to GND (direct or pull-down; 4.7 k in Table 2-5 text, 1 k in Table 2-19)."""
    p = board.u1_pin('JTAG_MOD')
    if board.is_gnd(p.net):
        return
    pulls = board.pulls(p.net)
    assert pulls and all(d == 'down' and (c.val or 0) <= 4.7e3 for c, _, d in pulls), \
        f'JTAG_MOD: {board.describe(p.net)}'
