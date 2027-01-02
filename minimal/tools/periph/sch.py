import re,math
TOK = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')
def parse_top(text):
    """returns root list; top-level children get (node, start, end) spans in root_spans.
    ValueError if the text holds no list or its parentheses do not balance."""
    stack=[[]]; starts=[]; spans=[]
    for m in TOK.finditer(text):
        t=m.group(0)
        if t=='(':
            stack.append([]); starts.append(m.start())
        elif t==')':
            if len(stack)==1: raise ValueError('unbalanced s-expression: ")" at %d closes nothing' % m.start())
            x=stack.pop(); s=starts.pop(); stack[-1].append(x)
            if len(stack)==2: spans.append((x,s,m.end()))
        else: stack[-1].append(t)
    if len(stack)!=1: raise ValueError('unbalanced s-expression: "(" at %d is never closed' % starts[-1])
    if not stack[0] or not isinstance(stack[0][0], list): raise ValueError('no s-expression list in the text')
    return stack[0][0], spans
def unq(s): return s[1:-1].replace('\\"','"').replace('\\\\','\\') if s.startswith('"') else s
def find(n,key): return [c for c in n if isinstance(c,list) and c and c[0]==key]
def first(n,key):
    r=find(n,key); return r[0] if r else None
def prop(n,name):
    for p in find(n,'property'):
        if unq(p[1])==name: return unq(p[2])
    return None
def R(v): return round(float(v)*100)  # 0.01mm grid key
def libpins(root):
    """lib_id -> {unit: [(num,x,y)]}  (unit 0 = common)"""
    out={}
    for ls in find(first(root,'lib_symbols'),'symbol'):
        name=unq(ls[1]); d={}
        for sub in find(ls,'symbol'):
            m=re.search(r'_(\d+)_(\d+)$',unq(sub[1])); unit=int(m.group(1))
            for p in find(sub,'pin'):
                at=first(p,'at'); num=unq(first(p,'number')[1])
                d.setdefault(unit,[]).append((num,float(at[1]),float(at[2])))
        out[name]=d
    return out
def sym_pins(sym,lp,variant=0):
    ln=first(sym,'lib_name'); lib=unq((ln or first(sym,'lib_id'))[1])
    at=first(sym,'at'); x,y,rot=float(at[1]),float(at[2]),float(at[3]) if len(at)>3 else 0
    mir=first(sym,'mirror'); mir=mir[1] if mir else None
    unit=int(first(sym,'unit')[1]) if first(sym,'unit') else 1
    d=lp[lib]; res=[]
    for num,px,py in d.get(0,[])+d.get(unit,[]):
        # KiCad: lib y up -> y down; transform matrix
        a=math.radians(rot)
        c,s=round(math.cos(a)),round(math.sin(a))
        # rotation (counter-clockwise on screen) in y-down coords
        X= c*px + s*py
        Y= -(-s*px + c*py)
        if variant==1: X=c*px - s*py; Y=-( s*px + c*py)
        if mir=='x': Y=-Y
        if mir=='y': X=-X
        res.append((num,(R(x+X),R(y+Y))))
    return res
