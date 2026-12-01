import csv, tempfile
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
import pytest
from app.db import ApexDB,init_db
from app.market_data import *
from app.market_data.models import CandleStatus
from app.market_data.config import MarketDataConfig
from app.market_data.engine import HistoricalReplay
from app.market_data.providers import CSVMarketDataProvider
from app.market_data.repository import MarketDataRepository

T=datetime(2026,1,1,12,0,tzinfo=timezone.utc)
def meta(symbol="EURUSD"):
 return SymbolMetadata(symbol,symbol,"EUR","USD","USD",Decimal("100000"),Decimal("0.0001"),Decimal("1"),4,Decimal("0.01"),Decimal("100"),Decimal("0.01"),"FOREX","FULL","SYNTHETIC",T,"EUR","1")
def tick(i=0,bid="1.1000",ask="1.1002"):
 return MarketTick("EURUSD",Decimal(bid),Decimal(ask),T+timedelta(seconds=i),"SYNTHETIC_FIXTURE",i)
def engine():
 e=MarketDataEngine(MarketDataConfig(("EURUSD",),tick_stale_seconds=30,candle_stale_seconds=180,gap_seconds=5),clock=lambda:T+timedelta(days=1));e.set_metadata(meta());return e

def test_tick_contract_rejects_invalid_bid_ask_and_naive_time():
 with pytest.raises(ValueError): MarketTick("X",Decimal("1"),Decimal("0.9"),T,"S")
 with pytest.raises(ValueError): MarketTick("X",Decimal("1"),Decimal("2"),datetime(2026,1,1),"S")
def test_spread_units_use_metadata_tick_size():
 e=engine();e.ingest_tick(tick());assert e.spread("EURUSD")=={"spread_price":Decimal("0.0002"),"spread_ticks":Decimal("2"),"spread_points":Decimal("2"),"state":"SPREAD_NORMAL"}
def test_duplicate_and_out_of_order_ticks_are_observable():
 e=engine();assert e.ingest_tick(tick())[0];assert e.ingest_tick(tick())[1]=="DUPLICATE_TICK";assert e.ingest_tick(MarketTick("EURUSD",Decimal("1"),Decimal("1.1"),T-timedelta(seconds=1),"SYNTHETIC_FIXTURE",2))[1]=="OUT_OF_ORDER_TICK";assert "REJECTED_RECORDS" in e.quality_at_replay_time("EURUSD",T).reasons
def test_gap_is_not_healthy():
 e=engine();e.ingest_tick(tick());e.ingest_tick(tick(10));assert e.quality_at_replay_time("EURUSD",T+timedelta(seconds=10)).state==QualityState.DATA_GAP
def test_m1_ohlc_and_m5_requires_exactly_five_consecutive_completed_minutes():
 e=engine()
 for i in range(5): e.ingest_tick(MarketTick("EURUSD",Decimal("1.1")+Decimal(i)/100,Decimal("1.1002")+Decimal(i)/100,T+timedelta(minutes=i),"SYNTHETIC_FIXTURE",i))
 e.complete_candles_at_replay_time(T+timedelta(minutes=6));s=e.snapshot_at_replay_time("EURUSD",T+timedelta(minutes=6));assert s.m1.status==CandleStatus.COMPLETE and s.m5.timeframe=="M5"
def test_missing_minute_prevents_completed_m5():
 e=engine()
 for i in (0,1,3,4,5): e.ingest_tick(MarketTick("EURUSD",Decimal("1.1"),Decimal("1.2"),T+timedelta(minutes=i),"SYNTHETIC_FIXTURE",i))
 e.complete_candles_at_replay_time(T+timedelta(minutes=7));assert not e.m5["EURUSD"] and "M1_GAP" in e.gaps["EURUSD"]
def test_synthetic_seed_and_scenarios_are_deterministic_and_labelled():
 a=SyntheticMarketDataProvider(7,"trending",count=5).ticks();b=SyntheticMarketDataProvider(7,"trending",count=5).ticks();assert a==b and all(x.source=="SYNTHETIC_FIXTURE" for x in a);assert len(SyntheticMarketDataProvider(7,"missing_ticks",count=8).ticks())==6
def test_csv_tick_mapping_rejections_and_deterministic_order(tmp_path):
 p=tmp_path/"ticks.csv";p.write_text("ts,s,b,a\n2026-01-01T12:00:00Z,EURUSD,1.1,1.2\ninvalid,EURUSD,1,2\n2026-01-01T12:00:01Z,EURUSD,1.1,1.2\n",encoding="utf-8")
 provider=CSVMarketDataProvider(p,"tick",columns={"timestamp":"ts","symbol":"s","bid":"b","ask":"a"}).load();assert len(provider.ticks())==2 and len(provider.rejected)==1
def test_csv_candle_incomplete_is_not_complete(tmp_path):
 p=tmp_path/"bars.csv";p.write_text("symbol,timeframe,open,high,low,close,start_time,end_time,status\nEURUSD,M1,1,2,0.5,1.5,2026-01-01T12:00:00Z,2026-01-01T12:01:00Z,INCOMPLETE\n",encoding="utf-8")
 c=CSVMarketDataProvider(p,"candle").load().candles()[0];assert c.status==CandleStatus.INCOMPLETE
def test_quality_is_per_symbol_and_missing_symbol_not_healthy():
 e=engine();e.ingest_tick(tick());assert e.quality_at_replay_time("EURUSD",T).state==QualityState.INCOMPLETE;assert e.quality_at_replay_time("BTCUSD",T).state!=QualityState.HEALTHY
def test_snapshot_preserves_symbol_and_provenance():
 e=engine();e.ingest_tick(tick());s=e.snapshot_at_replay_time("EURUSD",T);assert s.symbol=="EURUSD" and s.source=="SYNTHETIC_FIXTURE" and s.tick.source_timestamp==T
def test_replay_is_timestamp_deterministic_with_pause_resume():
 e=engine();r=HistoricalReplay((tick(2),tick(1)), start=T, end=T+timedelta(seconds=2));assert r.step(e)[0];r.pause();assert r.step(e) is None;r.resume();assert r.step(e)==(False,"OUT_OF_ORDER_SEQUENCE") and r.progress["complete"] and r.rejections[0]["position"]==1
def test_metadata_validation_and_alignment_contract():
 with pytest.raises(ValueError): SymbolMetadata("x","x","E","U","U",None,Decimal("0"),None,4,Decimal("1"),Decimal("2"),Decimal("1"),"X","FULL","S",T)
def test_repository_uses_existing_apex_connection(tmp_path):
 db=str(tmp_path/"core.db");init_db(db)
 with ApexDB(db) as conn:
  repo=MarketDataRepository(conn);repo.save_metadata(meta());repo.save_quality(DataQuality("EURUSD",QualityState.HEALTHY),T);assert conn.execute("select count(*) from market_symbol_metadata").fetchone()[0]==1
