"""Dump a .kicad_pcb to JSON for the checklist tests (run with KiCad's own python + pcbnew).

  pcb_dump.py BOARD.kicad_pcb OUT.json

Output (all lengths in mm):
  footprints: {ref: {value, layer, x, y, dnp, side, fields: {LCSC}, pads: [{num, net, x, y, layers}]}}
  nets: {name: {track_len, track_len_by_layer: {layer: mm}, widths: [mm], vias}}
  layers: [copper layer names]
  stackup_z: {copper layer name: z of the copper mid-plane below the top of F.Cu, mm} (from the board stackup;
             {} when the board has none) -- for via barrel lengths
  routing: {net: {tracks: [[layer, x1, y1, x2, y2, length, width, hits1, hits2]],
                  vias: [[x, y, top_layer, bottom_layer, diameter, hits]]}}
           hitsN / hits: ["REF.PAD", ...] pads of the same net that the track end / via centre lies in
           (pad flashed on that layer); arcs are listed with their end points and arc length
Pads also carry die: pad-to-die length (mm, footprint pad property) when it is non-zero.
"""
import json
import re
import sys

import pcbnew

MM = 1e-6


def stackup_z(src, b):
    """copper mid-plane depth (mm) per copper layer, from the (stackup ...) block of the board file"""
    with open(src, encoding='utf-8') as f:
        text = f.read()
    m = re.search(r'\(stackup\b', text)
    if not m:
        return {}
    depth, i, start = 0, m.end(), m.end()
    while depth >= 0 and i < len(text):  # end of the balanced (stackup ...) form
        depth += {'(': 1, ')': -1}.get(text[i], 0)
        i += 1
    block = text[start:i]
    std = {b.GetStandardLayerName(l): b.GetLayerName(l) for l in b.GetEnabledLayers().CuStack()}
    parts = re.split(r'\(layer "([^"]+)"', block)[1:]
    z, out, started = 0.0, {}, False
    for name, body in zip(parts[0::2], parts[1::2]):
        th = sum(float(t) for t in re.findall(r'\(thickness ([0-9.eE+-]+)', body))
        if name == 'F.Cu':
            started = True
        if not started:
            continue
        if name in std:
            out[std[name]] = z + th / 2
        z += th
        if name == 'B.Cu':
            break
    return out


def main(src, out):
    b = pcbnew.LoadBoard(src)
    fps = {}
    net_pads = {}
    for fp in b.GetFootprints():
        ref = fp.GetReference()
        pads = []
        for p in fp.Pads():
            pos = p.GetPosition()
            pads.append(dict(num=p.GetNumber(), net=p.GetNetname(), x=pos.x * MM, y=pos.y * MM,
                             layers=[b.GetLayerName(l) for l in p.GetLayerSet().CuStack()]))
            try:
                die = p.GetPadToDieLength() * MM
            except AttributeError:
                die = 0.0
            if die:
                pads[-1]['die'] = die
            if p.GetNetname():
                net_pads.setdefault(p.GetNetname(), []).append((f'{ref}.{p.GetNumber()}', p))
        pos = fp.GetPosition()
        try:
            dnp = bool(fp.IsDNP())
        except AttributeError:
            dnp = False
        fps[ref] = dict(value=fp.GetValue(), layer=b.GetLayerName(fp.GetLayer()), x=pos.x * MM, y=pos.y * MM,
                        dnp=dnp, pads=pads, side='B' if fp.IsFlipped() else 'F',
                        fields={'LCSC': fp.GetFieldText('LCSC') if fp.HasField('LCSC') else ''})
    def hits(net, pos, layers):
        return [name for name, p in net_pads.get(net, ()) if any(p.IsOnLayer(l) for l in layers) and p.HitTest(pos)]

    nets = {}
    routing = {}
    for t in b.GetTracks():
        n = nets.setdefault(t.GetNetname(), dict(track_len=0.0, track_len_by_layer={}, widths=[], vias=0))
        r = routing.setdefault(t.GetNetname(), dict(tracks=[], vias=[]))
        if t.GetClass() == 'PCB_VIA':
            n['vias'] += 1
            pos = t.GetPosition()
            span = [l for l in b.GetEnabledLayers().CuStack() if t.IsOnLayer(l)]
            r['vias'].append([pos.x * MM, pos.y * MM, b.GetLayerName(t.TopLayer()), b.GetLayerName(t.BottomLayer()),
                              t.GetWidth(t.TopLayer()) * MM, hits(t.GetNetname(), pos, span)])
            continue
        if t.GetClass() == 'PCB_ARC' or t.GetClass() == 'PCB_TRACK':
            ln = t.GetLength() * MM
            n['track_len'] += ln
            lay = b.GetLayerName(t.GetLayer())
            n['track_len_by_layer'][lay] = n['track_len_by_layer'].get(lay, 0.0) + ln
            a, e = t.GetStart(), t.GetEnd()
            r['tracks'].append([lay, a.x * MM, a.y * MM, e.x * MM, e.y * MM, ln, t.GetWidth() * MM,
                                hits(t.GetNetname(), a, [t.GetLayer()]), hits(t.GetNetname(), e, [t.GetLayer()])])
            w = round(t.GetWidth() * MM, 4)
            if w not in n['widths']:
                n['widths'].append(w)
    layers = [b.GetLayerName(l) for l in b.GetEnabledLayers().CuStack()]
    with open(out, 'w') as f:
        json.dump(dict(footprints=fps, nets=nets, layers=layers, stackup_z=stackup_z(src, b), routing=routing), f)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
