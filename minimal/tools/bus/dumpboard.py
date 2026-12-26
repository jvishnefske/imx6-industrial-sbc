import pcbnew, sys, re
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
b=pcbnew.LoadBoard(pg.path(sys.argv[1])); mm=pcbnew.ToMM
out={'vias':[],'tracks':[],'pads':[]}
for t in b.GetTracks():
    if t.GetClass()=='PCB_VIA':
        out['vias'].append(dict(net=t.GetNetname(),x=round(mm(t.GetPosition().x),4),y=round(mm(t.GetPosition().y),4),d=mm(t.GetWidth(pcbnew.F_Cu)) if hasattr(t,'GetWidth') else 0,drill=mm(t.GetDrill())))
    else:
        out['tracks'].append(dict(net=t.GetNetname(),l=b.GetLayerName(t.GetLayer()),x1=round(mm(t.GetStart().x),4),y1=round(mm(t.GetStart().y),4),x2=round(mm(t.GetEnd().x),4),y2=round(mm(t.GetEnd().y),4),w=mm(t.GetWidth())))
for fp in b.GetFootprints():
    for p in fp.Pads():
        bb=p.GetBoundingBox()
        if mm(bb.GetBottom())<95 or mm(bb.GetTop())>135 or mm(bb.GetRight())<88 or mm(bb.GetLeft())>116: continue
        out['pads'].append(dict(ref=fp.GetReference(),num=p.GetNumber(),net=p.GetNetname(),x=round(mm(p.GetPosition().x),4),y=round(mm(p.GetPosition().y),4),
          w=mm(p.GetSize().x),h=mm(p.GetSize().y),shape=int(p.GetShape()),rot=p.GetOrientationDegrees(),
          lay=[n for n,L in (('F',pcbnew.F_Cu),('B',pcbnew.B_Cu),('I1',pcbnew.In1_Cu),('I4',pcbnew.In4_Cu)) if p.IsOnLayer(L)],drill=mm(p.GetDrillSize().x)))
out['crtyd_F']=[]
for fp in b.GetFootprints():
    if fp.IsFlipped(): continue
    try: bb=fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
    except Exception: continue
    x0,y0,x1,y1=mm(bb.GetLeft()),mm(bb.GetTop()),mm(bb.GetRight()),mm(bb.GetBottom())
    if x1-x0<=0 or y1<95 or y0>135 or x1<88 or x0>116: continue
    out['crtyd_F'].append([[x0,y0],[x1,y0],[x1,y1],[x0,y1]])
pg.write_json(sys.argv[2], out)
print(len(out['vias']),len(out['tracks']),len(out['pads']))
