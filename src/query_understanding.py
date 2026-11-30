import re
from .portfolio import Portfolio

def understand(query, portfolio=None):
 p=portfolio or Portfolio(); q=query.lower(); funds=p.resolve_funds(query); stock=p.stock_name(query)
 market=any(x in q for x in ('price','performance','perform','return','historical','market','how has','how did'))
 if len(funds)>=2 and any(x in q for x in ('common','both','compare','between','overlap','shared')): intent='common_holdings'
 elif market and stock and (funds or 'who holds' in q or 'which funds hold' in q): intent='combined_research'
 elif market and stock: intent='stock_performance' if any(x in q for x in ('performance','perform','return','how has','how did')) else 'stock_price'
 elif stock and any(x in q for x in ('who','which fund','fund houses','houses hold','held by')): intent='stock_fund_houses'
 elif funds: intent='fund_holdings'
 else: intent='general_question'
 period='5y' if any(x in q for x in ('5 year','five year','5 years')) else 'ytd' if 'ytd' in q or 'year to date' in q else '1y' if any(x in q for x in ('year','12 month','12-month')) else '6mo' if '6 month' in q else '3mo' if '3 month' in q else '1mo' if 'month' in q else None
 return {'intent':intent,'fund_houses':funds,'stock_name':stock,'period':period,'needs_market_data':market}
