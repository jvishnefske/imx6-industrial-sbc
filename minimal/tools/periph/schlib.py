"""helpers to build KiCad schematic s-expr text"""
import re, uuid, sys, os
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sch import parse_top, find, first, unq, TOK

SY = '/nix/store/1zvkafhqwk2i7vbszbswi3iqcjp3jvir-kicad-symbols-402e704beb/share/kicad/symbols/'

def U(): return str(uuid.uuid4())

def block_span(text, start):
    """return end index of balanced paren block starting at text[start]=='('"""
    depth = 0
    for m in TOK.finditer(text, start):
        t = m.group(0)
        if t == '(': depth += 1
        elif t == ')':
            depth -= 1
            if depth == 0: return m.end()
    raise ValueError

def lib_block(path, name):
    t = Path(path).read_text()
    i = t.find('\n\t(symbol "%s"' % name)
    if i < 0: raise KeyError(name)
    i += 1
    while t[i] != '(': i += 1
    j = block_span(t, i)
    blk = t[i:j]
    if '(extends' in blk[:400]: raise ValueError('extends ' + name)
    return blk

def embed(blk, libid):
    name = re.match(r'\(symbol "([^"]*)"', blk).group(1)
    return blk.replace('(symbol "%s"' % name, '(symbol "%s"' % libid, 1)

def sym_pins_from_block(blk):
    """[(num, x, y, angle)] lib coords for unit 1 / common"""
    root, _ = parse_top('(x ' + blk + ')')
    top = root[1]
    out = []
    for sub in find(top, 'symbol'):
        m = re.search(r'_(\d+)_(\d+)$', unq(sub[1]))
        if int(m.group(1)) not in (0, 1): continue
        for p in find(sub, 'pin'):
            at = first(p, 'at')
            out.append((unq(first(p, 'number')[1]), float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0))
    return out

def fnum(v):
    s = ('%.4f' % v).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s

def prop_txt(name, val, x, y, hide=False, ang=0):
    h = '\n\t\t\t\t(hide yes)' if hide else ''
    return ('\t\t(property "%s" "%s"\n\t\t\t(at %s %s %d)\n\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)%s\n\t\t\t)\n\t\t)\n'
            % (name, val.replace('"', '\\"'), fnum(x), fnum(y), ang, h))

def symbol_inst(libid, ref, value, fp, x, y, pins, path, lcsc=None, dnp=False, extra=None, rot=0, inbom=True):
    s = '\t(symbol\n\t\t(lib_id "%s")\n\t\t(at %s %s %d)\n\t\t(unit 1)\n\t\t(exclude_from_sim no)\n\t\t(in_bom %s)\n\t\t(on_board yes)\n\t\t(dnp %s)\n\t\t(uuid "%s")\n' % (
        libid, fnum(x), fnum(y), rot, 'yes' if inbom else 'no', 'yes' if dnp else 'no', U())
    hide_ref = ref.startswith('#')
    s += prop_txt('Reference', ref, x + 2.54, y - 1.27, hide=hide_ref)
    s += prop_txt('Value', value, x + 2.54, y + 1.27)
    s += prop_txt('Footprint', fp or '', x, y, hide=True)
    s += prop_txt('Datasheet', '', x, y, hide=True)
    s += prop_txt('Description', '', x, y, hide=True)
    if lcsc: s += prop_txt('LCSC', lcsc, x, y, hide=True)
    for k, v in (extra or {}).items(): s += prop_txt(k, v, x, y, hide=True)
    for num in sorted(set(pins)):
        s += '\t\t(pin "%s"\n\t\t\t(uuid "%s")\n\t\t)\n' % (num, U())
    s += '\t\t(instances\n\t\t\t(project "rex"\n\t\t\t\t(path "%s"\n\t\t\t\t\t(reference "%s")\n\t\t\t\t\t(unit 1)\n\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)\n' % (path, ref)
    return s

def label_txt(kind, name, x, y, ang):
    just = 'left' if ang in (0, 90) else 'right'
    if kind == 'global_label':
        return ('\t(global_label "%s"\n\t\t(shape bidirectional)\n\t\t(at %s %s %d)\n\t\t(fields_autoplaced yes)\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n\t\t\t(justify %s)\n\t\t)\n\t\t(uuid "%s")\n'
                '\t\t(property "Intersheetrefs" "${INTERSHEET_REFS}"\n\t\t\t(at %s %s 0)\n\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n\t\t\t\t(hide yes)\n\t\t\t)\n\t\t)\n\t)\n'
                % (name, fnum(x), fnum(y), ang, just, U(), fnum(x), fnum(y)))
    return ('\t(label "%s"\n\t\t(at %s %s %d)\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n\t\t\t(justify %s bottom)\n\t\t)\n\t\t(uuid "%s")\n\t)\n'
            % (name, fnum(x), fnum(y), ang, just, U()))

def noconnect_txt(x, y):
    return '\t(no_connect\n\t\t(at %s %s)\n\t\t(uuid "%s")\n\t)\n' % (fnum(x), fnum(y), U())

def text_txt(s, x, y, size=2.54):
    return '\t(text "%s"\n\t\t(exclude_from_sim no)\n\t\t(at %s %s 0)\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size %s %s)\n\t\t\t)\n\t\t\t(justify left bottom)\n\t\t)\n\t\t(uuid "%s")\n\t)\n' % (
        s.replace('"', '\\"').replace('\n', '\\n'), fnum(x), fnum(y), size, size, U())

def label_angle_for_pin(lib_angle):
    # pin angle = direction from connection point to body; label should point away
    return {0: 180, 180: 0, 90: 270, 270: 90}[int(lib_angle) % 360]

def xform_angle(lib_angle, rot, mirror):
    """lib pin angle (lib coords, y up) -> schematic direction angle (degrees, KiCad schematic convention)"""
    a = lib_angle
    if mirror == 'y': a = (180 - a) % 360
    if mirror == 'x': a = (-a) % 360
    return (a + rot) % 360
