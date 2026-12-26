import pcbnew, sys, re
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
b=pcbnew.LoadBoard(pg.path(sys.argv[1])); mm=pcbnew.ToMM
L={pcbnew.F_Cu:'F',pcbnew.In1_Cu:'I1',pcbnew.In2_Cu:'I2',pcbnew.In3_Cu:'I3',pcbnew.In4_Cu:'I4',pcbnew.B_Cu:'B'}
def sn(n): return n.split('/')[-1]
out={'pads':[],'vias':[],'tracks':[]}
for fp in b.GetFootprints():
    ref=fp.GetReference()
    for p in fp.Pads():
        bb=p.GetBoundingBox()
        lays=[L[l] for l in L if p.IsOnLayer(l)]
        out['pads'].append(dict(ref=ref,num=p.GetNumber(),net=sn(p.GetNetname()),x=mm(p.GetPosition().x),y=mm(p.GetPosition().y),
            w=mm(bb.GetWidth()),h=mm(bb.GetHeight()),shape=int(p.GetShape()),lay=lays,drill=mm(p.GetDrillSize().x)))
for t in b.GetTracks():
    if t.GetClass()=='PCB_VIA':
        out['vias'].append(dict(net=sn(t.GetNetname()),x=mm(t.GetPosition().x),y=mm(t.GetPosition().y),d=mm(t.GetWidth(pcbnew.F_Cu)) if hasattr(t,'GetWidth') else 0,drill=mm(t.GetDrillValue())))
    else:
        out['tracks'].append(dict(net=sn(t.GetNetname()),l=L.get(t.GetLayer(),'?'),x1=mm(t.GetStart().x),y1=mm(t.GetStart().y),x2=mm(t.GetEnd().x),y2=mm(t.GetEnd().y),w=mm(t.GetWidth())))
pg.write_json(sys.argv[2], out)
print(len(out['pads']),len(out['vias']),len(out['tracks']))
