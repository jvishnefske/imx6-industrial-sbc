import pcbnew,sys,collections,math
b=pcbnew.LoadBoard(sys.argv[1]); mm=pcbnew.ToMM
def segs(layer):
    out=[]
    for t in b.GetTracks():
        if t.GetClass()=='PCB_TRACK' and t.GetLayer()==layer:
            out.append((t.GetNetname(),mm(t.GetStart().x),mm(t.GetStart().y),mm(t.GetEnd().x),mm(t.GetEnd().y)))
    return out
def inter(p,q,r,s):
    def o(a,b,c): return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    return o(p,q,r)*o(p,q,s)<0 and o(r,s,p)*o(r,s,q)<0
vias=[(mm(v.GetPosition().x),mm(v.GetPosition().y)) for v in b.GetTracks() if v.GetClass()=='PCB_VIA']
res=collections.Counter(); ex={}
for ref in ('U1','U2'):
    fp=b.FindFootprintByReference(ref)
    balls=[(mm(p.GetPosition().x),mm(p.GetPosition().y)) for p in fp.Pads()]
    bs=set((round(x,2),round(y,2)) for x,y in balls)
    for lname,layer,pts in (('B.Cu pads',pcbnew.B_Cu,balls),('In1 vias',pcbnew.In1_Cu,vias),('In4 vias',pcbnew.In4_Cu,vias)):
        S_=segs(layer); P=set((round(x,2),round(y,2)) for x,y in pts)
        if layer!=pcbnew.B_Cu:   # only vias inside this BGA's area
            bb=fp.GetBoundingBox(False,False); P={p for p in P if mm(bb.GetLeft())-1<p[0]<mm(bb.GetRight())+1 and mm(bb.GetTop())-1<p[1]<mm(bb.GetBottom())+1}
        for (x,y) in P:
            for dx,dy in ((0.8,0),(0,0.8)):
                q=(round(x+dx,2),round(y+dy,2))
                if q in P:
                    nets={n for n,a,c,d,e in S_ if inter((x,y),q,(a,c),(d,e))}
                    k=len(nets); res[(ref,lname,k)]+=1
                    if k>=2: ex.setdefault((ref,lname),((x,y),q,sorted(nets)))
for k in sorted(res): print(k,res[k])
print('examples',ex)
