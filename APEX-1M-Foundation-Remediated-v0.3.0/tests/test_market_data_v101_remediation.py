"""Independent regression cases MD-01 through MD-09."""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
import subprocess,sys
import pytest
from app.market_data import *
from app.market_data.config import MarketDataConfig
from app.market_data.engine import HistoricalReplay
from app.market_data.providers import CSVMarketDataProvider
T=datetime(2026,1,1,12,0,tzinfo=timezone.utc)
def m(symbol="EURUSD",digits=4,tick=Decimal(".0001"),profit="USD",account="USD"):
 return SymbolMetadata(symbol,symbol,"EUR", "USD",profit,Decimal("100000"),tick,Decimal("1"),digits,Decimal(".01"),Decimal("100"),Decimal(".01"),"FOREX","FULL","SYNTHETIC",T,account)
def e(*,skew=2,warning=Decimal("3"),reject=Decimal("5"),symbols=("EURUSD",),m5=True,clock=lambda:T+timedelta(days=1)):
 x=MarketDataEngine(MarketDataConfig(symbols,clock_skew_seconds=skew,spread_warning_ticks=warning,spread_reject_ticks=reject,require_m5=m5),clock=clock);x.set_metadata(m());return x
def t(seconds=0,bid="1.1000",ask="1.1002"):
 return MarketTick("EURUSD",Decimal(bid),Decimal(ask),T+timedelta(seconds=seconds),"SYNTHETIC_FIXTURE",seconds)
def complete(e0):
 for i in range(5): e0.ingest_tick(MarketTick("EURUSD",Decimal("1.1000"),Decimal("1.1002"),T+timedelta(minutes=i),"SYNTHETIC_FIXTURE",i))
 e0.complete_candles_at_replay_time(T+timedelta(minutes=6))

def test_md01_future_tick_and_replay_clock_are_explicit():
 x=e(skew=1,m5=False,clock=lambda:T);assert x.ingest_tick(t(3))[1]=="FUTURE_TIMESTAMP";assert x.ingest_tick(t(1))[0]
 old=MarketTick("EURUSD",Decimal("1"),Decimal("1.1"),datetime(2000,1,1,tzinfo=timezone.utc),"SYNTHETIC_FIXTURE",1);r=HistoricalReplay((old,), start=old.source_timestamp, end=old.source_timestamp);assert r.step(e(skew=0,m5=False))[0]
def test_md02_decimal_alignment_volume_and_valuation_contracts():
 with pytest.raises(ValueError): MarketTick("X",1.0,Decimal("1"),T,"S")
 with pytest.raises(ValueError): m().validate_price(Decimal("1.10001"))
 with pytest.raises(ValueError): m().validate_volume(Decimal(".015"))
 with pytest.raises(ValueError): m().validate_valuation(Decimal("2"))
 assert m(profit="EUR",account="JPY").profit_currency=="EUR"
def test_md03_spread_threshold_boundaries_and_metadata_unavailable():
 x=e(warning=Decimal("2"),reject=Decimal("3"),m5=False);x.ingest_tick(t(0,"1.1000","1.1002"));assert x.spread("EURUSD")["state"]=="SPREAD_WARNING"
 x.ingest_tick(t(1,"1.1000","1.1003"));assert x.spread("EURUSD")["state"]=="SPREAD_REJECTED";assert MarketDataEngine(MarketDataConfig(("EURUSD",))).spread("EURUSD")["state"]=="SPREAD_METADATA_UNAVAILABLE"
def test_md04_candle_freshness_and_missing_reasons_are_explicit():
 x=e();x.ingest_tick(t());q=x.quality_at_replay_time("EURUSD",T);assert "MISSING_M1" in q.reasons and "MISSING_M5" in q.reasons
 x=e();complete(x);x.ingest_tick(t(360));assert x.quality_at_replay_time("EURUSD",T+timedelta(minutes=6)).state==QualityState.HEALTHY;assert "STALE_M1" in x.quality_at_replay_time("EURUSD",T+timedelta(minutes=20)).reasons
def test_md05_tick_candle_volume_is_not_tick_count():
 x=e();complete(x);assert all(c.volume is None for c in x.m1["EURUSD"].values() if isinstance(c,MarketCandle));assert all(c.volume is None for c in x.m5["EURUSD"].values())
def test_md06_csv_candle_order_is_per_symbol_timeframe(tmp_path):
 p=tmp_path/"c.csv";p.write_text("symbol,timeframe,open,high,low,close,start_time,end_time,status\nEURUSD,M1,1,2,.5,1,2026-01-01T12:01:00Z,2026-01-01T12:02:00Z,COMPLETE\nEURUSD,M1,1,2,.5,1,2026-01-01T12:00:00Z,2026-01-01T12:01:00Z,COMPLETE\n",encoding="utf-8");v=CSVMarketDataProvider(p,"candle").load();assert len(v.candles())==1 and "OUT_OF_ORDER_CANDLE" in v.rejected[0][1]
def test_md07_unconfigured_symbol_and_metadata_are_rejected():
 x=e(symbols=("EURUSD",),m5=False);assert x.ingest_tick(MarketTick("BTCUSD",Decimal("1"),Decimal("2"),T,"S"))[1]=="SYMBOL_NOT_ENABLED"
 with pytest.raises(ValueError): x.set_metadata(m("BTCUSD"))
def test_md08_replay_range_symbols_controls_and_speed_are_deterministic():
 rows=(t(0),t(1),MarketTick("BTCUSD",Decimal("1"),Decimal("2"),T+timedelta(seconds=2),"S",2));r=HistoricalReplay(rows,start=T,end=T+timedelta(seconds=1),symbols=("EURUSD",),speed=10);assert r.progress["total"]==2;r.pause();assert r.step(e(m5=False)) is None;r.resume();assert r.step(e(m5=False))[0];r.stop();assert r.step(e(m5=False)) is None
def test_md09_recursive_audit_detects_nested_forbidden_import(tmp_path):
 root=Path(__file__).resolve().parents[1]; fixture=tmp_path/"app"/"nested";fixture.mkdir(parents=True);(fixture/"bad.py").write_text("import socket\n");(tmp_path/"app"/"db.py").write_text((root/"app/db.py").read_text())
 audit=(root/"tools/static_audit.py").read_text().replace('APP = ROOT / "app"','APP = Path('+repr(str(tmp_path/"app"))+')')
 script=tmp_path/"audit.py";script.write_text(audit);run=subprocess.run([sys.executable,str(script)],text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
 assert run.returncode==1 and "forbidden import socket" in run.stdout
