"""Reproduces audit findings F-01..F-06 against whichever tree is on sys.path[0] (argv[1]).
In-memory spies only: no network, no credentials, no exchange object."""
import sys, os, tempfile, types, threading, time
root = sys.argv[1]; sys.path.insert(0, root); os.chdir(tempfile.mkdtemp())
import numpy as np, pandas as pd
import quantex_engine as qe, multi_symbol as ms
from datetime import datetime, timezone, timedelta
out = {}
class Spy:
    def __init__(self): self.calls=[]
    def __getattr__(self,n):
        if n.startswith("__"): raise AttributeError(n)
        def f(*a,**k): self.calls.append(n); return {"id":"S","filled":1,"average":1.0}
        return f
# ---- F-01: hostile subclass through the order helper
try:
    Base = qe.SimulatedOrderGateway; Sub = qe.IdempotentOrderSubmitter
    spy = Spy()
    class Hostile(Base):
        def create_market_order(self, symbol, side, qty, params=None): return spy.create_market_order(symbol, side, qty)
        def fetch_order(self, *a, **k): return {}
    r = Sub(Hostile(), qe.PendingOrderLedger(), {}).submit("BTC/USDT","buy",1.0,"market",100.0)
    out["F-01"] = f"REPRODUCED: hostile subclass accepted; spy saw {spy.calls}; result.is_dry_run={r.is_dry_run}"
except AttributeError as e:
    out["F-01"] = f"NOT REPRODUCIBLE: no submitter/gateway exists in the runtime ({e})"
# ---- scaffolding for _execute
class Counter:
    def __init__(self): self.calls=[]
    def __getattr__(self,n):
        if n.startswith("__"): raise AttributeError(n)
        def f(*a,**k): self.calls.append(n)
        return f
class Meta(Counter):
    def record_signal(self,*a,**k): self.calls.append("record_signal"); return "SIG"
SIG_TS = pd.Timestamp(datetime.now(timezone.utc).replace(second=0,microsecond=0)-timedelta(minutes=5))
def bot(cfg=None, atr_pct=0.002, atr_ratio=3.0, fetcher=None):
    b = qe.QuantexUltimate.__new__(qe.QuantexUltimate)
    b.cfg = {**qe.CONFIG,"asset":"BTC/USDT","timeframe":"5m","simulate_entry_delay":False,**(cfg or {})}
    b._active_trade=None; b._active_signal_id=None; b._last_alert=None
    b.bayes_sizer=b.session_analyzer=b.model=b.model_registry=b.alerts=None
    b.exec_sim=qe.ExecutionSimulator("optimistic"); b.broker=qe.BrokerAdapter("paper"); b.executor=Counter(); b.fetcher=fetcher
    idx=pd.DatetimeIndex([SIG_TS-pd.Timedelta(minutes=5*k) for k in (3,2,1,0)])
    b._last_df=pd.DataFrame({"close":[50000.0]*4,"atr_pct":[atr_pct]*4,"atr_ratio":[atr_ratio]*4},index=idx)
    b.meta_labeler=Meta(); b.port_guardian=Counter(); b.risk=Counter(); b.journal=Counter(); b.trade_db=Counter()
    b._persist_active_trade=lambda:None
    return b
risk = types.SimpleNamespace(trade_allowed=True,entry_price=50000.0,stop_price=49500.0,target_price=51500.0,position_size_units=0.01,risk_reward_ratio=3.0,risk_score=0.1)
expert={"final_signal":"BUY","risk_multiplier":1.0,"exec_size_factor":1.0,"confidence":70.0,"direction":1,"ensemble_prob":0.6,"regime":"trend"}
np.random.uniform = lambda a,b,*x,**k: 1.0
# ---- F-04: which volatility drives slippage?
b=bot(atr_pct=0.002, atr_ratio=3.0); b._execute(expert, risk)
slip=(b._active_trade["entry"]/50000.0-1)*100 if b._active_trade else None
exp_fixed=0.01+0.002*0.05*100; exp_old=0.01+(3.0*0.01)*0.05*100
out["F-04"]=f"slippage applied = {slip:.4f}%  (correct ATR/close model: {exp_fixed:.4f}% ; old atr_ratio*0.01 model: {exp_old:.4f}%)"
# ---- F-02: does a post-delay price move the fill?
class Fetch:
    def fetch(self,*a,**k):  # real DataFetcher.fetch signature requires symbol,timeframe,limit
        raise TypeError("fetch() missing required arguments") if not a else None
    def fetch_latest_observation(self,s,tf): return {"price":50400.0,"candle_ts":SIG_TS+pd.Timedelta(minutes=5)}
import inspect
class RealSigFetch:
    def fetch(self, symbol, timeframe, limit): return pd.DataFrame({"close":[50400.0]},index=[SIG_TS+pd.Timedelta(minutes=5)])
    def fetch_latest_observation(self,s,tf): return {"price":50400.0,"candle_ts":SIG_TS+pd.Timedelta(minutes=5)}
b=bot({"simulate_entry_delay":True}, fetcher=RealSigFetch()); b._execute(expert, risk)
e=b._active_trade["entry"] if b._active_trade else None
out["F-02"]=f"delayed entry (observed 50400): fill={e}  -> {'uses the observed price' if e and e>50300 else 'IGNORES the observed price (fill stays near the signal price 50000)'}"
# ---- F-03: simulator exception
b=bot(); b.exec_sim.simulate_fill=lambda *a,**k:(_ for _ in ()).throw(RuntimeError("sim crash")); b._execute(expert, risk)
t=b._active_trade
out["F-03"]=("FILLED at ideal price "+str(t["entry"])+" with zero simulated slippage (fail-OPEN)") if t else "no fill, no position (fail-closed); rejection="+str(getattr(b,"last_execution_rejection",None) and b.last_execution_rejection["stage"])
# ---- F-06: kill switch via ExecutionEngine vs the strategy's BrokerAdapter path
eng=qe.ExecutionEngine({**qe.CONFIG,"dry_run":True}); eng.emergency_kill()
b=bot(); b._execute(expert, risk)
r2=qe.BrokerAdapter("paper").place_order("BTC/USDT","buy",1.0,100.0,95.0,110.0)
out["F-06"]=f"after ExecutionEngine.emergency_kill(): strategy fill {'ACCEPTED (not blocked)' if b._active_trade else 'refused'}; BrokerAdapter paper fill {'ACCEPTED (not blocked)' if r2.get('success') else 'refused'}"
try: eng.release_kill("repro cleanup")
except TypeError: eng.release_kill()
# ---- F-05: worker 1 starts, worker 2 raises during startup
class W:
    def __init__(s,fail=False): s.fail=fail; s.shut=0; s.error=None; s.bot=None
    def startup(s,*a):
        if s.fail: raise RuntimeError("worker 2 exploded")
        return True
    def shutdown(s): s.shut+=1
class DB:
    def __init__(s): s.b=0
    def backup_rotate(s,max_backups=5): s.b+=1
sc=ms.MultiSymbolScanner.__new__(ms.MultiSymbolScanner)
sc._stop_flag=threading.Event(); sc._thread=None; sc._scanner_status="idle"; sc._finalize_lock=threading.Lock(); sc._finalized=False
sc._lifecycle_lock=threading.RLock(); sc._session=0; sc.last_error=None
sc.workers={"A":W(),"B":W(True)}; sc.trade_db=DB(); sc.journal=None; sc.port_guardian=None; ev=[]; sc._emit=lambda e:ev.append(e)
sc.start(); time.sleep(0.6)
out["F-05"]=f"status={sc._scanner_status}; worker A shutdowns={sc.workers['A'].shut}; backups={sc.trade_db.b}; events={[e.get('type') for e in ev]}"
for k in ("F-01","F-02","F-03","F-04","F-05","F-06"): print(k, "|", out[k])
