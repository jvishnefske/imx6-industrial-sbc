# Draw DDR region copper (tracks/vias/pads) per layer with PIL. usage: viz.py board out_prefix [x0 y0 x1 y1]
import pcbnew,sys
from PIL import Image,ImageDraw
b=pcbnew.LoadBoard(sys.argv[1]);M=pcbnew.ToMM;pre=sys.argv[2]
x0,y0,x1,y1=[float(v) for v in sys.argv[3:7]] if len(sys.argv)>6 else (84,99,114,129)
S=int(__import__("os").environ.get("VZS","40"))
W,H=int((x1-x0)*S),int((y1-y0)*S)
COL={pcbnew.F_Cu:(220,60,60),pcbnew.In1_Cu:(230,180,40),pcbnew.In2_Cu:(80,200,80),pcbnew.In3_Cu:(60,200,200),pcbnew.In4_Cu:(200,90,220),pcbnew.B_Cu:(70,120,255)}
NAME={pcbnew.F_Cu:'F.Cu',pcbnew.In1_Cu:'In1.Cu',pcbnew.In2_Cu:'In2.Cu',pcbnew.In3_Cu:'In3.Cu',pcbnew.In4_Cu:'In4.Cu',pcbnew.B_Cu:'B.Cu'}
def P(x,y): return ((x-x0)*S,(y-y0)*S)
def ddr(n): return n.startswith('/CPU-DDR3') or n=='+DDR_VREF'
def draw(layers,fn,title):
    im=Image.new('RGB',(W,H+30),(18,18,24));d=ImageDraw.Draw(im)
    for f in b.GetFootprints():
        for p in f.Pads():
            if not any(p.IsOnLayer(l) for l in layers): continue
            bb=p.GetBoundingBox();a=P(M(bb.GetLeft()),M(bb.GetTop()));c=P(M(bb.GetRight()),M(bb.GetBottom()))
            if c[0]<0 or a[0]>W or c[1]<0 or a[1]>H: continue
            col=(150,150,150) if ddr(p.GetNetname()) else (90,90,90)
            if p.GetShape(layers[0] if p.IsOnLayer(layers[0]) else layers[-1])==pcbnew.PAD_SHAPE_CIRCLE: d.ellipse([a,c],fill=col)
            else: d.rectangle([a,c],fill=col)
    for t in b.GetTracks():
        if t.Type()==pcbnew.PCB_VIA_T: continue
        if t.GetLayer() not in layers: continue
        s,e=t.GetStart(),t.GetEnd();col=COL[t.GetLayer()]
        if not ddr(t.GetNetname()): col=tuple(int(v*0.5) for v in col)
        d.line([P(M(s.x),M(s.y)),P(M(e.x),M(e.y))],fill=col,width=max(1,int(M(t.GetWidth())*S)))
    for t in b.GetTracks():
        if t.Type()!=pcbnew.PCB_VIA_T: continue
        p=t.GetPosition();r=M(t.GetWidth(pcbnew.F_Cu))/2*S;c=P(M(p.x),M(p.y))
        col=(240,240,240) if ddr(t.GetNetname()) else ((60,140,60) if t.GetNetname()=='GND' else (200,140,60))
        d.ellipse([c[0]-r,c[1]-r,c[0]+r,c[1]+r],outline=col,width=2)
    d.text((8,H+8),title+'   (%.0f-%.0f x %.0f-%.0f mm, viewed from top)'%(x0,x1,y0,y1),fill=(230,230,230))
    im.save(fn)
for l in COL:
    if l in (pcbnew.In2_Cu,pcbnew.In3_Cu): continue
    draw([l],'%s_%s.png'%(pre,NAME[l].replace('.','')),NAME[l]+' DDR routing')
draw([pcbnew.B_Cu,pcbnew.In4_Cu,pcbnew.In1_Cu],pre+'_all.png','B.Cu (blue) + In4 (purple) + In1 (yellow)')
print('ok')
