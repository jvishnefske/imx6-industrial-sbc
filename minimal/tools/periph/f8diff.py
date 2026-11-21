"""Dry-run of 'Update PCB from Schematic' (F8): list what F8 would change on the board.
usage: kpy.sh f8diff.py board.kicad_pcb netlist.xml   (netlist: kicad-cli sch export netlist --format kicadxml)
Exit 1 if anything differs. Compares by symbol path (F8's default link), then ref, value, footprint, fields, pad nets."""
import sys
import xml.etree.ElementTree as ET
import pcbnew

BRD, NETF = sys.argv[1:3]
b = pcbnew.LoadBoard(BRD)
t = ET.parse(NETF)
SKIP = {'Footprint', 'Reference', 'Value'}
comps = {}
for c in t.iter('comp'):
    sp = c.find('sheetpath')
    props = {p.get('name'): p.get('value') for p in c.findall('property')}
    if 'exclude_from_board' in props:
        continue
    path = sp.get('tstamps') + c.findtext('tstamps').split()[0]
    fields = {f.get('name'): (f.text or '') for f in c.iter('field')}
    comps[path] = dict(ref=c.get('ref'), value=c.findtext('value'), fp=c.findtext('footprint') or '',
                       dnp='dnp' in props, bom='exclude_from_bom' not in props,
                       fields={k: v for k, v in fields.items() if k not in SKIP})
padnet = {}
for n in t.iter('net'):
    for d in n.iter('node'):
        padnet[(d.get('ref'), d.get('pin'))] = n.get('name')

def esc(s):
    return s.replace('/', '{slash}') if s.startswith(('unconnected-(', 'Net-(')) else s

issues = []
seen = set()
for fp in b.GetFootprints():
    path = fp.GetPath().AsString()
    ref = fp.GetReference()
    c = comps.get(path)
    if c is None:
        issues.append(('extra', ref, f'no symbol with path {path} -> F8 deletes it (or relinks by ref)'))
        continue
    seen.add(path)
    if c['ref'] != ref: issues.append(('ref', ref, f'sch ref {c["ref"]}'))
    if c['value'] != fp.GetValue(): issues.append(('value', ref, f'pcb {fp.GetValue()!r} sch {c["value"]!r}'))
    pfp = fp.GetFPIDAsString()
    if c['fp'] != pfp: issues.append(('footprint', ref, f'pcb {pfp} sch {c["fp"]!r}'))
    if c['dnp'] != fp.IsDNP(): issues.append(('dnp', ref, f'pcb {fp.IsDNP()} sch {c["dnp"]}'))
    if c['bom'] == fp.IsExcludedFromBOM(): issues.append(('bom', ref, f'pcb excl {fp.IsExcludedFromBOM()} sch incl {c["bom"]}'))
    pf = {f.GetName(): f.GetText() for f in fp.GetFields()}
    for k, v in c['fields'].items():
        if pf.get(k) != v: issues.append(('field', ref, f'{k}: pcb {pf.get(k)!r} sch {v!r}'))
    for p in fp.Pads():
        num = p.GetNumber()
        if not num: continue
        want = padnet.get((c['ref'], num))
        have = p.GetNetname()
        if want is None:
            if have: issues.append(('net', ref, f'pad {num}: pcb {have!r} sch <no pin>'))
            continue
        if esc(want) != have:
            issues.append(('net', ref, f'pad {num}: pcb {have!r} sch {want!r}'))
for path, c in comps.items():
    if path not in seen:
        issues.append(('missing', c['ref'], f'{c["value"]} {c["fp"]} not on board -> F8 adds it'))

from collections import Counter
print('by kind:', dict(Counter(k for k, _, _ in issues)))
for k, r, m in sorted(issues, key=lambda x: (x[0], x[1])):
    print(f'{k:9s} {r:8s} {m}')
sys.exit(1 if issues else 0)
