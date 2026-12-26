"""Sheet-edit helpers shared by motor_trim.py and motor_fpc.py: library symbols, sheet paths, power-symbol
numbering, placing a symbol with a label / power symbol / no-connect at every pin, deleting s-expr spans."""
import re

from schlib import (SY, lib_block, embed, sym_pins_from_block, symbol_inst, label_txt, noconnect_txt,
                    label_angle_for_pin)


def lib(libid):
    lb, name = libid.split(':')
    blk = embed(lib_block(SY + lb + '.kicad_sym', name), libid)
    return blk, sym_pins_from_block(blk)


def add_libsym(t, libid, blk):
    if '(symbol "%s"' % libid in t: return t
    i = t.find('\t(lib_symbols\n') + len('\t(lib_symbols\n')
    return t[:i] + '\t\t' + blk.replace('\n', '\n\t') + '\n' + t[i:]


def sheet_path(t):
    m = re.search(r'\(instances\s*\(project "rex"\s*\(path "([^"]+)"', t)
    return m.group(1)


def max_pwr(t):
    return max([int(x) for x in re.findall(r'"#PWR0?(\d+)"', t)] + [0])


def place(libid, ref, value, fp, x, y, nets, path, pwr, lcsc=None, dnp=False, extra=None):
    """symbol + a label / power symbol / no-connect at every pin (rot 0)"""
    blk, pins = lib(libid)
    out = [symbol_inst(libid, ref, value, fp, x, y, [p[0] for p in pins], path, lcsc=lcsc, dnp=dnp, extra=extra)]
    need = {libid: blk}
    for num, px, py, ang in pins:
        X, Y = x + px, y - py
        net = nets[num]
        if net == 'NC': out.append(noconnect_txt(X, Y))
        elif net.startswith('P:'):
            plib = net[2:]; pblk, ppins = lib(plib); need[plib] = pblk
            out.append(symbol_inst(plib, '#PWR0%d' % pwr[0], plib.split(':')[1], '', X, Y, [ppins[0][0]], path, inbom=False)); pwr[0] += 1
        elif net.startswith('G:'): out.append(label_txt('global_label', net[2:], X, Y, label_angle_for_pin(ang)))
        else: out.append(label_txt('label', net[2:], X, Y, label_angle_for_pin(ang)))
    return ''.join(out), need


def delete_spans(t, spans):
    for s, e in sorted(set(spans), reverse=True):
        while s > 0 and t[s - 1] == '\t': s -= 1
        if t[e:e + 1] == '\n': e += 1
        t = t[:s] + t[e:]
    return t
