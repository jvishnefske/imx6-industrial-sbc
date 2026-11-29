"""Dump a .kicad_pcb to JSON for the checklist tests (run with KiCad's own python + pcbnew).

  pcb_dump.py BOARD.kicad_pcb OUT.json

Output (all lengths in mm):
  footprints: {ref: {value, layer, x, y, dnp, pads: [{num, net, x, y, layers}]}}
  nets: {name: {track_len, track_len_by_layer: {layer: mm}, widths: [mm], vias}}
  layers: [copper layer names]
"""
import json
import sys

import pcbnew

MM = 1e-6


def main(src, out):
    b = pcbnew.LoadBoard(src)
    fps = {}
    for fp in b.GetFootprints():
        ref = fp.GetReference()
        pads = []
        for p in fp.Pads():
            pos = p.GetPosition()
            pads.append(dict(num=p.GetNumber(), net=p.GetNetname(), x=pos.x * MM, y=pos.y * MM,
                             layers=[b.GetLayerName(l) for l in p.GetLayerSet().CuStack()]))
        pos = fp.GetPosition()
        try:
            dnp = bool(fp.IsDNP())
        except AttributeError:
            dnp = False
        fps[ref] = dict(value=fp.GetValue(), layer=b.GetLayerName(fp.GetLayer()), x=pos.x * MM, y=pos.y * MM,
                        dnp=dnp, pads=pads)
    nets = {}
    for t in b.GetTracks():
        n = nets.setdefault(t.GetNetname(), dict(track_len=0.0, track_len_by_layer={}, widths=[], vias=0))
        if t.GetClass() == 'PCB_VIA':
            n['vias'] += 1
            continue
        if t.GetClass() == 'PCB_ARC' or t.GetClass() == 'PCB_TRACK':
            ln = t.GetLength() * MM
            n['track_len'] += ln
            lay = b.GetLayerName(t.GetLayer())
            n['track_len_by_layer'][lay] = n['track_len_by_layer'].get(lay, 0.0) + ln
            w = round(t.GetWidth() * MM, 4)
            if w not in n['widths']:
                n['widths'].append(w)
    layers = [b.GetLayerName(l) for l in b.GetEnabledLayers().CuStack()]
    json.dump(dict(footprints=fps, nets=nets, layers=layers), open(out, 'w'))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
