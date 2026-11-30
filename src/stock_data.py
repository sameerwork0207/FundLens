from datetime import datetime
SYMBOLS={'infosys':'INFY.NS','hdfc bank':'HDFCBANK.NS','icici bank':'ICICIBANK.NS','reliance industries':'RELIANCE.NS','eternal':'ETERNAL.NS','tata consultancy services':'TCS.NS','state bank of india':'SBIN.NS','bharti airtel':'BHARTIARTL.NS','larsen and toubro':'LT.NS','axis bank':'AXISBANK.NS','one 97 communications (paytm)':'PAYTM.NS','multi commodity exchange of india':'MCX.NS','interglobe aviation (indigo)':'INDIGO.NS','avenue supermarts (dmart)':'DMART.NS','adani enterprises':'ADANIENT.NS','adani green energy':'ADANIGREEN.NS','adani power':'ADANIPOWER.NS','ntpc':'NTPC.NS','itc':'ITC.NS','bajaj finance':'BAJFINANCE.NS','mahindra & mahindra':'M&M.NS','sun pharmaceutical industries':'SUNPHARMA.NS','coal india':'COALINDIA.NS','hindustan unilever':'HINDUNILVR.NS','power grid corporation of india':'POWERGRID.NS','tata steel':'TATASTEEL.NS','maruti suzuki india':'MARUTI.NS','asian paints':'ASIANPAINT.NS','tech mahindra':'TECHM.NS','titan company':'TITAN.NS','ultratech cement':'ULTRACEMCO.NS','dr. reddy’s laboratories':'DRREDDY.NS','dr. reddy\'s laboratories':'DRREDDY.NS','hcl technologies':'HCLTECH.NS','kotak mahindra bank':'KOTAKBANK.NS','cipla':'CIPLA.NS','bse':'BSE.NS','trent':'TRENT.NS','indusind bank':'INDUSINDBK.NS','solar industries india':'SOLARINDS.NS','shriram finance':'SHRIRAMFIN.NS','bharat electronics':'BEL.NS','persistent systems':'PERSISTENT.NS','coforge':'COFORGE.NS','dixon technologies':'DIXON.NS','eicher motors':'EICHERMOT.NS','bosch':'BOSCHLTD.NS','hero motocorp':'HEROMOTOCO.NS','fortis healthcare':'FORTIS.NS'}
def symbol_for(stock):
 import re
 key=re.sub(r'[^a-z0-9]+',' ',stock.lower()).strip()
 for name,symbol in SYMBOLS.items():
  if key==re.sub(r'[^a-z0-9]+',' ',name).strip(): return symbol
 return None
def quote(stock):
 import yfinance as yf
 symbol=symbol_for(stock)
 if not symbol:return {'error':f'No Yahoo Finance symbol mapping for {stock}.'}
 try:
  t=yf.Ticker(symbol); hist=t.history(period='5d',interval='1d',auto_adjust=True)
  if hist.empty:return {'error':f'No Yahoo Finance price data returned for {symbol}.'}
  close=hist['Close'].dropna(); last=float(close.iloc[-1]); prev=float(close.iloc[-2]) if len(close)>1 else None
  return {'symbol':symbol,'price':last,'previous_close':prev,'change':last-prev if prev else None,'change_pct':(last/prev-1)*100 if prev else None,'currency':'INR','timestamp':str(close.index[-1]),'source':'Yahoo Finance via yfinance','delayed_note':'Latest available daily data; may be delayed.'}
 except Exception as e:return {'error':f'Market data unavailable: {e}'}
def performance(stock,period='1y'):
 import yfinance as yf
 symbol=symbol_for(stock)
 if not symbol:return {'error':f'No Yahoo Finance symbol mapping for {stock}.'}
 try:
  h=yf.Ticker(symbol).history(period=period,auto_adjust=True)['Close'].dropna()
  if len(h)<2:return {'error':f'Insufficient historical data for {symbol}.'}
  a,b=float(h.iloc[0]),float(h.iloc[-1])
  return {'symbol':symbol,'start_date':str(h.index[0].date()),'end_date':str(h.index[-1].date()),'start_price':a,'end_price':b,'return_pct':(b-a)/a*100,'source':'Yahoo Finance via yfinance','timestamp':datetime.now().astimezone().isoformat()}
 except Exception as e:return {'error':f'Historical market data unavailable: {e}'}
