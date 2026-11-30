from pathlib import Path
from src.ingestion import parse_pdf
from src.portfolio import Portfolio
from src.query_understanding import understand
from src.stock_data import quote, symbol_for
import json
ROOT=Path(__file__).resolve().parents[1]
def test_pdf_counts():
 d=parse_pdf(ROOT/'data'/'holdings.pdf'); assert len(d['fund_houses'])==11; assert all(len(x['holdings'])==25 for x in d['fund_houses'].values())
def test_exact_matching():
 p=Portfolio(); assert p.stock_name('Who holds Infosys?')=='Infosys'; assert 'SBI' in p.funds_holding('Infosys'); assert p.resolve_funds('Compare Motilal Oswal and Quant')==['Motilal Oswal','Quant']
 assert p.stock_name('Does Paytm appear?')=='One 97 Communications (Paytm)'; assert p.stock_name('Who holds IndiGo?')=='InterGlobe Aviation (IndiGo)'; assert p.stock_name('Does DMart appear?')=='Avenue Supermarts (DMart)'
def test_common_holdings():
 p=Portfolio(); r=p.common('SBI','Nippon India'); assert 'Infosys' in r and 'Eternal' in r
def test_intents():
 p=Portfolio(); assert understand('What is Infosys price?',p)['intent']=='stock_price'; assert understand('Who holds Infosys?',p)['intent']=='stock_fund_houses'
def test_market_symbol_and_unknown_fallback():
 assert symbol_for('Infosys')=='INFY.NS'; assert quote('Definitely Not A Listed Stock')['error'].startswith('No Yahoo Finance symbol mapping')
def test_evaluation_queries():
 p=Portfolio(); cases=json.loads((ROOT/'data'/'evaluation.json').read_text())
 assert all(understand(x['query'],p)['intent']==x['expected_intent'] for x in cases)
