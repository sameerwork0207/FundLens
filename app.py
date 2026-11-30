import streamlit as st
from pathlib import Path
from dotenv import load_dotenv
from src.ingestion import build
from src.portfolio import Portfolio
from src.query_understanding import understand
from src.retrieval import Retriever
from src.stock_data import quote, performance
from src.llm import generate
ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT/'.env')
st.set_page_config(page_title='FundLens AI',page_icon='📈',layout='wide')
st.markdown('''<style>
:root{color-scheme:light;--fl-ink:#172b4d;--fl-muted:#53657f;--fl-border:#d6dfeb;--fl-surface:#fff;--fl-canvas:#f4f7fb;--fl-accent:#1769aa}
html,body,[data-testid="stAppViewContainer"],.stApp{background:var(--fl-canvas);color:var(--fl-ink)}
.block-container{max-width:1180px;padding-top:2rem}
h1,h2,h3,h4,h5,h6{color:var(--fl-ink)}
p,li,label,.stMarkdown,[data-testid="stMarkdownContainer"]{color:var(--fl-ink)}
[data-testid="stCaptionContainer"]{color:var(--fl-muted)}
[data-testid="stSidebar"]{background:#eef3f9;border-right:1px solid var(--fl-border);color:var(--fl-ink)}
[data-testid="stSidebar"] p,[data-testid="stSidebar"] span,[data-testid="stSidebar"] label{color:var(--fl-ink)}
[data-testid="stMetric"]{background:var(--fl-surface);color:var(--fl-ink);padding:16px;border:1px solid var(--fl-border);border-radius:12px}
[data-testid="stMetricLabel"],[data-testid="stMetricLabel"] *,[data-testid="stMetricValue"],[data-testid="stMetricValue"] *,[data-testid="stMetricDelta"],[data-testid="stMetricDelta"] *{color:var(--fl-ink)}
[data-testid="stChatMessage"]{background:var(--fl-surface);color:var(--fl-ink);border:1px solid var(--fl-border);border-radius:12px;padding:.75rem 1rem}
[data-testid="stChatMessage"] p,[data-testid="stChatMessage"] li{color:var(--fl-ink)}
[data-testid="stChatInput"] textarea,input,textarea,[contenteditable="true"]{color:var(--fl-ink)!important;background:#fff!important;border-color:#9aabc1!important;caret-color:var(--fl-accent)}
input::placeholder,textarea::placeholder,[contenteditable="true"]::placeholder{color:#64748b!important;opacity:1}
div[data-testid="stButton"]>button,[data-testid="stDownloadButton"]>button,[data-testid="stFormSubmitButton"]>button{color:#12304f!important;background:#fff!important;border:1px solid #9aabc1!important;border-radius:8px}
div[data-testid="stButton"]>button:hover,[data-testid="stDownloadButton"]>button:hover,[data-testid="stFormSubmitButton"]>button:hover{color:#0b3d66!important;background:#e8f2fb!important;border-color:var(--fl-accent)!important}
div[data-testid="stButton"]>button:active,[data-testid="stDownloadButton"]>button:active{background:#d6e8f8!important}
div[data-testid="stButton"]>button:focus-visible,[data-testid="stDownloadButton"]>button:focus-visible,input:focus-visible,textarea:focus-visible,[contenteditable="true"]:focus-visible{outline:3px solid #4b9de0!important;outline-offset:2px}
div[data-testid="stButton"]>button:disabled,[data-testid="stDownloadButton"]>button:disabled{color:#64748b!important;background:#e8edf3!important;border-color:#cbd5e1!important;opacity:1}
[data-testid="stDataFrame"],[data-testid="stTable"],[role="grid"],table{color:var(--fl-ink);background:#fff;border-color:var(--fl-border)}
th,td,[role="columnheader"],[role="gridcell"]{color:var(--fl-ink)}
[data-testid="stAlert"]{color:var(--fl-ink);border:1px solid var(--fl-border)}
[data-testid="stAlert"] p,[data-testid="stAlert"] span{color:var(--fl-ink)}
[data-testid="stExpander"]{background:#fff;border:1px solid var(--fl-border);border-radius:10px}
[data-testid="stExpander"] summary{color:var(--fl-ink)}
</style>''',unsafe_allow_html=True)
@st.cache_resource
def load():
 data_path=ROOT/'data'/'holdings.json'
 if not data_path.exists():build(ROOT/'data'/'holdings.pdf',data_path)
 p=Portfolio(); return p,Retriever(p.data,ROOT/'chroma_db')
p,retriever=load()
st.title('📈 FundLens AI')
st.caption('Context aware investment research · October 2026 AMC portfolio disclosures · Market data via Yahoo Finance')
with st.sidebar:
 st.header('System status')
 st.success(f"Portfolio data ready · {len(p.houses)} fund houses / {sum(len(p.by_fund(f)) for f in p.houses)} holdings")
 import os
 st.write('Groq LLM:', 'Connected' if os.getenv('GROQ_API_KEY') else 'Not configured (deterministic answers available)')
 st.write('Retrieval:',retriever.mode)
 st.write('Source:',p.data['source_document'])
 if st.button('Rebuild knowledge base'):
  build(ROOT/'data'/'holdings.pdf',ROOT/'data'/'holdings.json'); st.cache_resource.clear(); st.rerun()
 st.caption('Portfolio list reflects disclosed holdings, not monthly purchases. Yahoo data may be delayed.')
if 'messages' not in st.session_state: st.session_state.messages=[]
examples=['Which stocks do SBI and Nippon India both hold?','Who holds Infosys?','Compare Motilal Oswal and Quant.','What are the holdings of HDFC?','What is Infosys current price?','How did Reliance perform over the last year?']
with st.expander('Try a sample question'):
 cols=st.columns(3)
 for i,q in enumerate(examples):
  if cols[i%3].button(q,key='ex'+str(i)): st.session_state.pending=q
if st.button('Clear conversation'):st.session_state.messages=[]; st.rerun()
for msg in st.session_state.messages:
 with st.chat_message(msg['role']):st.markdown(msg['content'])
pending=st.session_state.pop('pending',None)
query=st.chat_input('Ask about holdings, comparisons, or stock performance') or pending
if query:
 st.session_state.messages.append({'role':'user','content':query})
 intent=understand(query,p); answer=''
 if intent['intent']=='common_holdings' and len(intent['fund_houses'])>=2:
  a,b=intent['fund_houses'][:2]; common=p.common(a,b)
  answer=f"### Shared holdings: {a} and {b}\n\n"+(', '.join(common) if common else 'No common holdings found.')+f"\n\n**Source:** {p.data['disclosure_period']} holdings disclosure, pages {p.data['fund_houses'][a]['page']} and {p.data['fund_houses'][b]['page']}."
 elif intent['intent']=='fund_holdings' and intent['fund_houses']:
  f=intent['fund_houses'][0]; answer=f"### {f} disclosed holdings\n\n"+'\n'.join(f'{i}. {s}' for i,s in enumerate(p.by_fund(f),1))+f"\n\n**Source:** {p.data['disclosure_period']} holdings disclosure, page {p.data['fund_houses'][f]['page']}."
 elif intent['intent']=='stock_fund_houses' and intent['stock_name']:
  s=intent['stock_name']; funds=p.funds_holding(s)
  answer=f"### {s} across fund houses\n\n"+(', '.join(funds) if funds else 'Not found in the disclosed portfolios.')+f"\n\n**Source:** {p.data['disclosure_period']} holdings disclosure."
 elif intent['intent'] in ('stock_price','stock_performance','combined_research') and intent['stock_name']:
  s=intent['stock_name']; data=performance(s,intent['period'] or '1y') if intent['intent']=='stock_performance' or (intent['intent']=='combined_research' and intent['period']) else quote(s)
  if 'error' in data: answer=data['error']
  elif 'return_pct' in data: answer=f"### {s} performance\n\n**Adjusted return:** {data['return_pct']:.2f}% ({data['start_date']} to {data['end_date']})\n\n**Source:** Yahoo Finance via yfinance · {data['symbol']}"
  else: answer=f"### {s} latest available price\n\n**Price:** ₹{data['price']:,.2f} {data['currency']}\n\n**Previous close:** {('₹{:,.2f}'.format(data['previous_close'])) if data['previous_close'] else 'Unavailable'} · **Daily change:** {('{:+.2f}%'.format(data['change_pct'])) if data['change_pct'] is not None else 'Unavailable'}\n\nData date: {data['timestamp']} (may be delayed). **Source:** {data['source']} · {data['symbol']}"
  if intent['intent']=='combined_research': answer+=f"\n\n**Held by:** {', '.join(p.funds_holding(s)) or 'No matching portfolio entry'} (October 2026 disclosure)."
 else:
  docs=retriever.search(query)
  answer=generate(query,'\n'.join(docs)) or ('I can answer exact portfolio questions for the 11 disclosed fund houses and market questions for mapped Indian stocks. Please name a fund house or company.' + ('\n\nRetrieved context: '+ '\n'.join(docs) if docs else ''))
 st.session_state.messages.append({'role':'assistant','content':answer})
 with st.chat_message('assistant'):st.markdown(answer)
