import sys;sys.path.insert(0,'tools/pipeline/bin')
import add_country as a
ix=a.load_index()
for l in ('Großbritannien','Schweden','Frankreich','Norwegen','Spanien'):
    try:
        r=a.skeleton(ix,l); print('PLAN',l,len(r),sum(x['pbfMB'] for x in r),max(x['pbfMB'] for x in r),[(x['id'],x['source'],x['pbfMB']) for x in r],r[0]['country'],flush=True)
    except BaseException as e: print('PLAN-FEHLER',l,repr(e)[:200],flush=True)
print('KINDER',[(p['id'],p.get('parent')) for p in ix.values() if 'britain' in str(p.get('parent')) or 'kingdom' in str(p.get('parent')) or 'kingdom' in p['id'] or 'britain' in p['id'] or p.get('parent') in('england','sweden')])
