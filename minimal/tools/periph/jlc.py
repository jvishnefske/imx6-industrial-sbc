import sys,json,urllib.request
def q(kw,n=8):
    req=urllib.request.Request('https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList',
        data=json.dumps({"keyword":kw,"currentPage":1,"pageSize":n}).encode(),headers={'Content-Type':'application/json'})
    d=json.load(urllib.request.urlopen(req,timeout=40))
    L=((d.get('data') or {}).get('componentPageInfo') or {}).get('list') or []
    return [dict(code=c['componentCode'],model=c.get('componentModelEn'),brand=c.get('componentBrandEn'),pkg=c.get('componentSpecificationEn'),
                 stock=c.get('stockCount'),type=c.get('componentLibraryType'),ds=c.get('dataManualUrl'),desc=(c.get('describe') or '')[:110]) for c in L]
if __name__=='__main__':
    for kw in sys.argv[1:]:
        for r in q(kw): print(r['code'],'|',r['model'],'|',r['brand'],'|',r['pkg'],'| stock',r['stock'],'|',r['type'],'|',r['desc'])
        print('---')
