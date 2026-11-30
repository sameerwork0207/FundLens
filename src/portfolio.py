import json, re, unicodedata
from pathlib import Path

ALIASES = {
 "zomato":"eternal", "one 97":"one 97 communications", "paytm":"one 97 communications",
 "mcx":"multi commodity exchange of india", "tcs":"tata consultancy services",
 "sbi":"state bank of india", "indigo":"interglobe aviation", "d mart":"avenue supermarts",
 "reliance":"reliance industries",
 "dmart":"avenue supermarts", "ppfas":"parag parikh", "l&t":"larsen toubro",
 "l and t":"larsen and toubro", "l&t finance":"l t finance", "lt foods":"lt foods",
}
FUND_ALIASES={"ppfas":"Parag Parikh (PPFAS)","parag parikh":"Parag Parikh (PPFAS)","icici":"ICICI Prudential","kotak":"Kotak Mahindra"}
def norm(s):
 s=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower().replace('&',' and ')
 return re.sub(r'[^a-z0-9]+',' ',s).strip()
def load_holdings(path=None):
 p=Path(path) if path else Path(__file__).resolve().parents[1]/'data'/'holdings.json'
 if not p.exists():
  from .ingestion import build
  build(p.parent/'holdings.pdf',p)
 return json.loads(p.read_text(encoding='utf-8'))
class Portfolio:
 def __init__(self,data=None): self.data=data or load_holdings()
 @property
 def houses(self): return list(self.data['fund_houses'])
 def resolve_funds(self,query):
  q=norm(query); found=[]
  for alias,name in FUND_ALIASES.items():
   if norm(alias) in q and name not in found: found.append(name)
  for name in self.houses:
   if norm(name) in q and name not in found: found.append(name)
  return found
 def stock_name(self,query):
  q=norm(query)
  names={h['stock_name'] for f in self.data['fund_houses'].values() for h in f['holdings']}
  for name in sorted(names,key=lambda x:len(norm(x)),reverse=True):
   n=norm(name)
   if n and n in q: return name
  for alias,target in sorted(ALIASES.items(),key=lambda kv:-len(kv[0])):
   if norm(alias) in q:
    for name in names:
     if norm(name)==norm(target) or norm(name).startswith(norm(target)+' '): return name
  return None
 def by_fund(self,fund):
  if fund not in self.data['fund_houses']: raise KeyError(fund)
  return [h['stock_name'] for h in self.data['fund_houses'][fund]['holdings']]
 def funds_holding(self,stock):
  target=norm(stock); return [f for f in self.houses if any(norm(h['stock_name'])==target for h in self.data['fund_houses'][f]['holdings'])]
 def common(self,a,b): return [s for s in self.by_fund(a) if norm(s) in {norm(x) for x in self.by_fund(b)}]
 def all_holdings(self): return {f:self.by_fund(f) for f in self.houses}
