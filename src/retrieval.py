"""Compact Chroma RAG index with deterministic lexical fallback."""
from pathlib import Path
import hashlib
class Retriever:
 def __init__(self,data,db_dir='chroma_db'):
  self.data=data; self.db_dir=db_dir; self.collection=None; self.mode='lexical'
  try:
   import chromadb
   from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
   client=chromadb.PersistentClient(path=str(db_dir)); ef=SentenceTransformerEmbeddingFunction(model_name='all-MiniLM-L6-v2')
   self.collection=client.get_or_create_collection('fundlens_holdings',embedding_function=ef); self.mode='chroma + sentence-transformers'
   ids=[]; docs=[]; metas=[]
   for fund,record in data['fund_houses'].items():
    doc=f"{fund} holdings, {data['disclosure_period']}: " + ', '.join(x['stock_name'] for x in record['holdings'])
    ids.append(hashlib.sha1(fund.encode()).hexdigest()); docs.append(doc); metas.append({'fund_house':fund,'source_document':data['source_document'],'disclosure_period':data['disclosure_period']})
   self.collection.upsert(ids=ids,documents=docs,metadatas=metas)
  except Exception as e: self.error=str(e)
 def search(self,query,k=4):
  if self.collection:
   try: return self.collection.query(query_texts=[query],n_results=min(k,self.collection.count())).get('documents',[[]])[0]
   except Exception: pass
  tokens=set(query.lower().split()); ranked=[]
  for fund,r in self.data['fund_houses'].items():
   doc=f"{fund} holdings: " + ', '.join(x['stock_name'] for x in r['holdings'])
   ranked.append((len(tokens & set(doc.lower().split())),doc))
  return [d for score,d in sorted(ranked,reverse=True)[:k] if score]
