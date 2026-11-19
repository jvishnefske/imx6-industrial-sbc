# Routed U1->U2 path length per DDR net (track length along the shortest path + via barrel span), skew per group.
import pcbnew,sys,math,heapq,collections,json
b=pcbnew.LoadBoard(sys.argv[1]);M=pcbnew.ToMM
P='/CPU-DDR3, DDR3 MEM/'
Z={pcbnew.F_Cu:0,pcbnew.In1_Cu:0.2175,pcbnew.In2_Cu:0.535,pcbnew.In3_Cu:1.0275,pcbnew.In4_Cu:1.345,pcbnew.B_Cu:1.5625}
u1=b.FindFootprintByReference('U1');u2=b.FindFootprintByReference('U2')
def key(v,l): return (round(M(v.x),3),round(M(v.y),3),l)
def netlen(net):
    g=collections.defaultdict(list)
    tr=[t for t in b.GetTracks() if t.GetNetname()==net]
    pts=collections.defaultdict(set)  # (x,y)->layers
    for t in tr:
        if t.Type()==pcbnew.PCB_VIA_T: continue
        a,c=key(t.GetStart(),t.GetLayer()),key(t.GetEnd(),t.GetLayer())
        L=M(t.GetLength());g[a].append((c,L));g[c].append((a,L))
        pts[a[:2]].add(t.GetLayer());pts[c[:2]].add(t.GetLayer())
    for v in [t for t in tr if t.Type()==pcbnew.PCB_VIA_T]:
        x,y=round(M(v.GetPosition().x),3),round(M(v.GetPosition().y),3)
        ls=[l for (px,py),s in pts.items() if math.hypot(px-x,py-y)<0.005 for l in s]
        for l1 in ls:
            for l2 in ls:
                if l1!=l2:
                    h=abs(Z[l1]-Z[l2]);a=(x,y,l1);c=(x,y,l2);g[a].append((c,h))
        # also via pad catches endpoints not exactly at centre
    def padnodes(fp):
        pad=[p for p in fp.Pads() if p.GetNetname()==net][0];bb=pad.GetBoundingBox()
        return [k for k in g if k[2]==pcbnew.B_Cu and M(bb.GetLeft())-1e-3<=k[0]<=M(bb.GetRight())+1e-3 and M(bb.GetTop())-1e-3<=k[1]<=M(bb.GetBottom())+1e-3]
    s=padnodes(u1);t=set(padnodes(u2))
    dist={};h=[(0,n) for n in s]
    while h:
        d,n=heapq.heappop(h)
        if n in dist: continue
        dist[n]=d
        if n in t: return d,len([x for x in tr if x.Type()==pcbnew.PCB_VIA_T]),{pcbnew.LayerName(l) if hasattr(pcbnew,'LayerName') else l for l in {t_.GetLayer() for t_ in tr if t_.Type()!=pcbnew.PCB_VIA_T}}
        for m,w in g[n]:
            if m not in dist: heapq.heappush(h,(d+w,m))
    return None,0,set()
G={'LANE0':['D%d'%i for i in range(8)]+['DQM0','DQS0_N'],'LANE1':['D%d'%i for i in range(8,16)]+['DQM1','DQS1_N'],
   'ADDR/CMD':['A%d'%i for i in range(16)]+['SDBA0','SDBA1','SDBA2','RAS_B','CAS_B','WE_B','CS0_B','SDCKE0','SDODT0','CLK1_N']}
REF={'LANE0':'DQS0_P','LANE1':'DQS1_P','ADDR/CMD':'CLK1_P'}
TOL={'LANE0':0.635,'LANE1':0.635,'ADDR/CMD':2.54}
out={};allok=True
for g,ns in G.items():
    ref,_,_=netlen(P+'DRAM_'+REF[g])
    rows=[]
    for n in [REF[g]]+ns:
        L,nv,ls=netlen(P+'DRAM_'+n)
        rows.append((n,L,nv))
    print('== %s  (ref %s = %.2f mm, tol ±%.3f mm)'%(g,REF[g],ref or -1,TOL[g]))
    worst=0
    for n,L,nv in rows:
        if L is None: print('  %-8s UNROUTED'%n);allok=False;continue
        sk=L-ref;worst=max(worst,abs(sk))
        print('  %-8s %7.2f mm  skew %+6.2f mm (%+5.0f mil) vias %d %s'%(n,L,sk,sk/0.0254,nv,'' if abs(sk)<=TOL[g] else 'FAIL'))
    print('  worst |skew| %.2f mm (%.0f mil) -> %s'%(worst,worst/0.0254,'PASS' if worst<=TOL[g] else 'FAIL'))
    out[g]={n:L for n,L,_ in rows}
L,_,_=netlen(P+'DRAM_RESET_B');print('RESET_B (async, not matched) %.2f'%(L or -1))
json.dump(out,open(sys.argv[1]+'.len.json','w'),indent=1)
