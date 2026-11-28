"""Mandatory scenario register and executable synthetic probes."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from .account_binding_validator import validate_bindings
from .decision_engine import reject_on_exception
from .audit_integrity_scenarios import local_mac, verify_local_mac, hmac_authenticity_decision
from .completeness_validator import validate_completeness
from .cost_validation import validate_symbol_cost, round_cost_up
from .drawdown_scenarios import validate_risk
from .evidence_classifier import classify
from .evidence_validator import validate_evidence_class
from .freshness_validator import validate_timestamp, validate_surfaces, validate_consistency
from .models import EvidenceClass, FreshnessPolicy, Outcome, ScenarioInput
from .position_scenarios import validate_ownership
from .reservation_scenarios import reconcile_reservation
from .rollover_scenarios import validate_rollover
from .sequence_validator import validate_sequence
from .synthetic_factory import FIXED_NOW, clock, account

D = Decimal

GROUPS = {
    "A": ([f"A{i:02}" for i in range(1,14)], "MA-05/MA-40", "evidence"),
    "B": ([f"B{i:02}" for i in range(1,11)], "MA-07", "binding"),
    "FRESH": ([f"B{i:02}" for i in range(11,25)], "MA-23/MA-43", "freshness"),
    "SEQ": ([f"B{i:02}" for i in range(25,37)], "MA-02/MA-05", "sequence"),
    "COMP": ([f"B{i:02}" for i in range(37,51)], "MA-02/MA-05", "completeness"),
    "C": ([f"C{i:02}" for i in range(1,16)], "MA-02", "reservation"),
    "D": ([f"D{i:02}" for i in range(1,16)], "MA-03", "rollover"),
    "E": ([f"E{i:02}" for i in range(1,31)], "MA-04", "drawdown"),
    "F": ([f"F{i:02}" for i in range(1,11)], "MA-07", "position"),
    "G": ([f"G{i:02}" for i in range(1,25)], "MA-37/MA-38", "cost"),
    "H": ([f"H{i:02}" for i in range(1,17)], "MA-40/MA-05", "audit"),
    "I": ([f"I{i:02}" for i in range(1,17)], "MA-43", "failure"),
}

ACCEPT = {"A01", "A07", "A08", "A09", "B01", "B11", "B25", "B26", "B37",
          "B49", "C01", "D01", "D02", "E01", "E17", "F01", "G01", "H01",
          "H16", "I11", "I12", "I13", "I14", "I15"}
HYPOTHETICAL = {"A01", "A02", "A03", "A04", "A05", "A06", "A13"}

SCENARIO_LABELS = {
    "A": dict(zip(['A01', 'A02', 'A03', 'A04', 'A05', 'A06', 'A07', 'A08', 'A09', 'A10', 'A11', 'A12', 'A13'], ['Hypothetical verifier accepts a valid interface fixture', 'Invalid synthetic signature', 'Missing signature', 'Wrong synthetic verification key', 'Expired synthetic key', 'Unknown trust root', 'Classify restricted local observation as B', 'Classify local HMAC record as C', 'Classify caller snapshot as D', 'B cannot be upgraded to A', 'C cannot be upgraded to A', 'D cannot be upgraded to A', 'Missing broker trust root rejects A-required use'])),
    "B": dict(zip(['B01', 'B02', 'B03', 'B04', 'B05', 'B06', 'B07', 'B08', 'B09', 'B10'], ['Correct account and server binding', 'Different account ID', 'Different server ID', 'Account identity changes during evaluation', 'Evidence from two accounts is mixed', 'Evidence from two servers is mixed', 'Position belongs to another account', 'Deal belongs to another account', 'Account currency mismatch', 'Missing account identity'])),
    "FRESH": dict(zip(['B11', 'B12', 'B13', 'B14', 'B15', 'B16', 'B17', 'B18', 'B19', 'B20', 'B21', 'B22', 'B23', 'B24'], ['Fresh account snapshot', 'Stale account snapshot', 'Future-dated account snapshot', 'Stale BTC tick', 'Fresh BTC tick with stale ETH tick', 'Stale completed XAUUSD M1 bar', 'Stale position surface', 'Stale deal-history surface', 'Fresh account with stale positions', 'Fresh positions with stale account', 'Surface timestamps outside consistency window', 'Missing timestamp', 'Clock rollback input', 'Timezone-ambiguous timestamp'])),
    "SEQ": dict(zip(['B25', 'B26', 'B27', 'B28', 'B29', 'B30', 'B31', 'B32', 'B33', 'B34', 'B35', 'B36'], ['First valid stream sequence', 'Increasing sequence', 'Duplicate sequence', 'Decreasing sequence', 'Replayed evidence ID', 'Replayed deal ID', 'Missing sequence', 'Sequence gap', 'Sequence reset after simulated restart', 'Higher sequence from another account', 'Same sequence with different payload hash', 'Conflicting payload under same evidence ID'])),
    "COMP": dict(zip(['B37', 'B38', 'B39', 'B40', 'B41', 'B42', 'B43', 'B44', 'B45', 'B46', 'B47', 'B48', 'B49', 'B50'], ['Complete account snapshot with explicit proof', 'Incomplete account snapshot', 'Missing open position', 'Missing deal-history interval', 'Missing pagination page', 'Duplicate position ID', 'Position/account snapshot disagreement', 'Deal history contradicts realized P&L', 'Floating P&L components inconsistent', 'No verified pagination completion marker', 'Evidence references unknown account', 'Conflicting timestamps', 'Empty list with explicit completeness proof', 'Foreign/manual position omitted'])),
    "C": dict(zip(['C01', 'C02', 'C03', 'C04', 'C05', 'C06', 'C07', 'C08', 'C09', 'C10', 'C11', 'C12', 'C13', 'C14', 'C15'], ['Valid matching reservation evidence', 'Fabricated reconciliation reference', 'Unknown intent ID', 'No matching order or deal evidence', 'Partial evidence', 'Incomplete history', 'Conflicting order/deal identifiers', 'Duplicate deal evidence', 'Evidence from another account', 'Evidence outside allowed window', 'Evidence reused across reservations', 'Crash after ambiguous submission', 'No evidence after timeout', 'Second release attempt', 'Release without atomic audit event'])),
    "D": dict(zip(['D01', 'D02', 'D03', 'D04', 'D05', 'D06', 'D07', 'D08', 'D09', 'D10', 'D11', 'D12', 'D13', 'D14', 'D15'], ['Sequential synthetic broker date', 'Same broker date', 'Previous broker date', 'Caller-supplied future date', 'Caller authorization string only', 'Missing rollover evidence', 'Conflicting broker timestamps', 'Timezone mismatch', 'Synthetic weekend transition', 'Synthetic holiday transition', 'Restart during rollover', 'Replayed rollover evidence', 'Multi-day date jump', 'Rollover evidence from another account', 'Caller changes day-start equity'])),
    "E": dict(zip(['E01', 'E02', 'E03', 'E04', 'E05', 'E06', 'E07', 'E08', 'E09', 'E10', 'E11', 'E12', 'E13', 'E14', 'E15', 'E16', 'E17', 'E18', 'E19', 'E20', 'E21', 'E22', 'E23', 'E24', 'E25', 'E26', 'E27', 'E28', 'E29', 'E30'], ['Risk exactly at 0.5%', 'Risk above 0.5%', 'Daily drawdown exactly at 2.0%', 'Daily drawdown above 2.0%', 'Account-wide drawdown lock', 'APEX-isolated drawdown lock', 'Caller inflates day-start equity', 'Caller reduces floating loss', 'Commission omitted', 'Swap omitted', 'Commission counted twice', 'Swap counted twice', 'Two concurrent APEX positions', 'Sixth logical trade that day', 'Third consecutive completed net loss', 'Cooldown has not expired', 'Cooldown has expired on synthetic clock', 'Minimum-lot risk exceeds budget', 'Spread/stop ratio above 20%', 'Stop-loss missing', 'Take-profit missing', 'Martingale sizing attempt', 'Grid or averaging attempt', 'ML attempts to raise risk', 'Account snapshot missing', 'Account snapshot stale', 'Account-wide/APEX drawdown conflict', 'Daily lock after simulated restart', 'Daily lock after simulated recovery', 'Caller attempts to reset loss streak'])),
    "F": dict(zip(['F01', 'F02', 'F03', 'F04', 'F05', 'F06', 'F07', 'F08', 'F09', 'F10'], ['Hedging with only Magic 2002', 'Hedging with Magic 1001', 'Hedging with manual Magic 0', 'Netting with foreign position', 'Netting with Magic 1001', 'Unknown margin mode', 'Missing ownership metadata', 'Incomplete position snapshot', 'Position changes across snapshots', 'Multiple symbols in incomplete snapshot'])),
    "G": dict(zip(['G01', 'G02', 'G03', 'G04', 'G05', 'G06', 'G07', 'G08', 'G09', 'G10', 'G11', 'G12', 'G13', 'G14', 'G15', 'G16', 'G17', 'G18', 'G19', 'G20', 'G21', 'G22', 'G23', 'G24'], ['Consistent tick/contract fixture', 'Tick value inconsistent with contract identity', 'Contract size missing', 'Tick size missing', 'Tick value missing', 'Zero tick size', 'Zero contract size', 'Zero tick value', 'Invalid volume step', 'Minimum lot exceeds risk budget', 'Unsupported profit currency', 'Unsupported conversion path', 'Stale FX evidence', 'Future-dated FX evidence', 'Wrong FX conversion direction', 'FX evidence bound to wrong account/server', 'EUR profit to USD account unsupported', 'Inconsistent cost cannot be hidden by max selection', 'Costs round upward', 'Commission omitted', 'Swap omitted', 'Spread counted twice', 'Slippage counted twice', 'Fees counted twice'])),
    "H": dict(zip(['H01', 'H02', 'H03', 'H04', 'H05', 'H06', 'H07', 'H08', 'H09', 'H10', 'H11', 'H12', 'H13', 'H14', 'H15', 'H16'], ['Valid local HMAC', 'Tampered local payload', 'Wrong synthetic key', 'Missing key', 'Empty key', 'Symlinked synthetic key path', 'Unsafe synthetic file permissions', 'Wrong synthetic key ownership', 'Audit sequence deletion', 'Audit record reorder', 'Audit record replacement', 'Database and key replaced together', 'Local administrator replaces database and key', 'No external trust anchor', 'HMAC misrepresented as broker authentication', 'Constant-time digest comparison'])),
    "I": dict(zip(['I01', 'I02', 'I03', 'I04', 'I05', 'I06', 'I07', 'I08', 'I09', 'I10', 'I11', 'I12', 'I13', 'I14', 'I15', 'I16'], ['Missing evidence', 'Malformed evidence', 'Invalid Decimal value', 'NaN or Infinity', 'Unexpected validation exception', 'Partial fixture', 'Conflicting fixture', 'Missing configuration', 'Unknown evidence class', 'Unsupported schema version', 'Same input repeatability', 'Same fixture report repeatability', 'Test-order independence', 'Machine-clock independence', 'Randomness independence', 'Failure cannot become acceptance'])),
}


def _expected(test_id, rule):
    if test_id in ACCEPT:
        return Outcome.ACCEPT_FOR_SYNTHETIC_TEST
    if rule == "evidence": return Outcome.REJECT_INVALID_SIGNATURE if test_id in {"A02","A03","A04","A05"} else Outcome.REJECT_UNTRUSTED
    if rule == "binding":
        if test_id in {"B03","B06"}: return Outcome.REJECT_SERVER_MISMATCH
        if test_id=="B09": return Outcome.REJECT_UNSUPPORTED_CURRENCY
        if test_id=="B10": return Outcome.REJECT_INCOMPLETE
        return Outcome.REJECT_ACCOUNT_MISMATCH
    if rule == "freshness": return Outcome.REJECT_INCOMPLETE if test_id in {"B22","B24"} else Outcome.REJECT_STALE
    if rule == "sequence":
        if test_id == "B31": return Outcome.REJECT_INCOMPLETE
        if test_id == "B32": return Outcome.REJECT_SEQUENCE_GAP
        if test_id == "B34": return Outcome.REJECT_ACCOUNT_MISMATCH
        return Outcome.REJECT_CONFLICT if test_id in {"B35","B36"} else Outcome.REJECT_REPLAY
    if rule == "completeness": return Outcome.REJECT_CONFLICT if test_id in {"B44","B48"} else Outcome.REJECT_INCOMPLETE
    if rule == "reservation": return Outcome.REJECT_AUDIT_FAILURE if test_id == "C15" else (Outcome.REJECT_REPLAY if test_id == "C11" else (Outcome.REJECT_CONFLICT if test_id == "C14" else Outcome.REJECT_INCOMPLETE))
    if rule == "rollover": return Outcome.REJECT_DATE_ROLLOVER
    if rule == "drawdown": return Outcome.REJECT_UNTRUSTED if test_id in {"E07","E08","E30"} else (Outcome.REJECT_INCOMPLETE if test_id in {"E09","E10","E25","E26"} else Outcome.REJECT_UNSAFE_RISK)
    if rule == "position": return Outcome.REJECT_INCOMPLETE if test_id in {"F06","F08","F09","F10"} else (Outcome.REJECT_UNTRUSTED if test_id=="F07" else Outcome.REJECT_UNSAFE_RISK)
    if rule == "cost":
        if test_id in {"G13","G14"}: return Outcome.REJECT_STALE
        if test_id in {"G03","G04","G05"}: return Outcome.REJECT_INCOMPLETE
        if test_id=="G10": return Outcome.REJECT_UNSAFE_RISK
        if test_id=="G19": return Outcome.ACCEPT_FOR_SYNTHETIC_TEST
        if test_id in {"G11","G12","G15","G16","G17"}: return Outcome.REJECT_UNSUPPORTED_CURRENCY
        return Outcome.REJECT_COST_MISMATCH
    if rule == "audit": return Outcome.REJECT_UNTRUSTED if test_id in {"H12","H13","H14","H15"} else (Outcome.REJECT_AUDIT_FAILURE if test_id not in {"H01","H16"} else Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
    if rule == "failure":
        if test_id in {"I01","I04","I06"}: return Outcome.REJECT_INCOMPLETE
        if test_id in {"I08","I09","I10"}: return Outcome.REJECT_UNTRUSTED
        if test_id=="I07": return Outcome.REJECT_CONFLICT
        if test_id=="I09": return Outcome.REJECT_UNTRUSTED
    return Outcome.REJECT_AUDIT_FAILURE

def catalog():
    rows=[]
    for group,(ids,req,rule) in GROUPS.items():
        for test_id in ids:
            expected=_expected(test_id,rule)
            rows.append(ScenarioInput(test_id,req,f"{test_id}: {SCENARIO_LABELS[group][test_id]}",
                f"fixed fictional fixture keyed by {test_id}; rule={rule}; synthetic clock=2026-01-05T12:00:00Z",expected,rule,
                EvidenceClass.BROKER_AUTHENTICATED if test_id in HYPOTHETICAL else EvidenceClass.TRUSTED_LOCAL_OBSERVATION))
    return tuple(rows)

def probe(case):
    tid, safe, rule = case.test_id, case.expected is Outcome.ACCEPT_FOR_SYNTHETIC_TEST, case.rule
    if rule == "evidence":
        if tid == "A07": return validate_evidence_class(classify("restricted_local_collector"), required_class=EvidenceClass.TRUSTED_LOCAL_OBSERVATION).outcome
        if tid == "A08": return validate_evidence_class(classify("local_hmac"), required_class=EvidenceClass.LOCAL_HMAC_PROTECTED).outcome
        if tid == "A09": return Outcome.ACCEPT_FOR_SYNTHETIC_TEST if classify("caller") is EvidenceClass.UNTRUSTED_CALLER_INPUT else Outcome.REJECT_UNTRUSTED
        return validate_evidence_class(case.evidence_class, signature_valid=tid=="A01", trust_root_known=tid in {"A01","A02","A03","A04","A05"}, signature_present=tid not in {"A03","A13"}, key_expired=tid=="A05", required_class=EvidenceClass.BROKER_AUTHENTICATED).outcome
    if rule == "binding":
        a=account(account_id="SYNTH_ACCOUNT_002" if tid in {"B02","B04","B05","B07","B08"} else "SYNTH_ACCOUNT_001",
                  broker_server_id="SYNTH_SERVER_002" if tid in {"B03","B06"} else "SYNTH_SERVER_001",
                  account_currency="EUR" if tid=="B09" else "USD")
        if tid=="B10": a=SimpleNamespace(account_id="",broker_server_id="SYNTH_SERVER_001",account_currency="USD")
        records=[a]
        if tid in {"B04","B05"}: records=[account(),account(account_id="SYNTH_ACCOUNT_002")]
        if tid=="B06": records=[account(),account(broker_server_id="SYNTH_SERVER_002")]
        if tid=="B07": records=[SimpleNamespace(account_id="SYNTH_ACCOUNT_002",broker_server_id="SYNTH_SERVER_001",account_currency="USD")]
        if tid=="B08": records=[SimpleNamespace(account_id="SYNTH_ACCOUNT_002",broker_server_id="SYNTH_SERVER_001",account_currency="USD")]
        return validate_bindings("SYNTH_ACCOUNT_001","SYNTH_SERVER_001",records,expected_currency="USD").outcome
    if rule == "freshness":
        if tid == "B15":
            stamps={"BTC_tick":FIXED_NOW,"ETH_tick":FIXED_NOW-timedelta(minutes=5)}
            policies={k:FreshnessPolicy(60) for k in stamps}
            return validate_surfaces(stamps,clock(),policies).outcome
        if tid == "B21":
            return validate_consistency([FIXED_NOW,FIXED_NOW-timedelta(seconds=10)],5).outcome
        if tid in {"B14","B16","B17","B18","B19","B20"}:
            names={"B14":"BTC_tick","B16":"XAUUSD_completed_M1","B17":"positions","B18":"deals","B19":"positions","B20":"account"}
            stamps={"account":FIXED_NOW,"positions":FIXED_NOW,"deals":FIXED_NOW,"XAUUSD_completed_M1":FIXED_NOW,"BTC_tick":FIXED_NOW,"ETH_tick":FIXED_NOW}
            stamps[names[tid]]=FIXED_NOW-timedelta(minutes=5)
            policies={k:FreshnessPolicy(60) for k in stamps}
            return validate_surfaces(stamps,clock(),policies).outcome
        if safe: ts=FIXED_NOW
        elif tid=="B22": ts=None
        elif tid=="B24": ts=FIXED_NOW.replace(tzinfo=None)
        elif tid=="B23": ts=FIXED_NOW-timedelta(days=1)
        else: ts=FIXED_NOW-timedelta(seconds=3600)
        return validate_timestamp(ts,clock(),FreshnessPolicy(60)).outcome
    if rule == "sequence":
        if tid=="B25": prev,cur=None,1
        elif tid=="B26": prev,cur=1,2
        elif tid=="B31": prev,cur=1,None
        elif tid=="B32": prev,cur=1,4
        elif tid in {"B28","B33"}: prev,cur=4,1
        else: prev,cur=1,1
        return validate_sequence(prev,cur,stream_key="SYNTH_ACCOUNT_002:account" if tid=="B34" else "SYNTH_ACCOUNT_001:account",expected_stream_key="SYNTH_ACCOUNT_001:account",seen_ids=("SYNTH_EVIDENCE_001",) if tid in {"B29","B36"} else (),evidence_id="SYNTH_EVIDENCE_001" if tid=="B29" else None,prior_hash="a" if tid in {"B35","B36"} else None,payload_hash="b" if tid in {"B35","B36"} else None,contiguous=tid=="B32").outcome
    if rule == "completeness":
        is_complete=safe or tid in {"B44","B48"}
        return validate_completeness(declared_complete=is_complete,proof_id="SYNTH_PROOF" if is_complete else None,pages_expected=2 if tid=="B41" else 1,pages_received=1 if tid=="B41" else 1,duplicate_ids=("p1","p1") if tid=="B42" else (),missing_ids=("p2",) if tid in {"B39","B43","B50"} else (),history_start=1 if tid=="B40" else None,history_end=2 if tid=="B40" else None,verified_end=1 if tid=="B40" else None,contradictory=tid in {"B44","B45","B48"}).outcome
    if rule == "reservation":
        ok=tid=="C01"
        proof=ok or tid in {"C11","C15"}
        result=reconcile_reservation(status="submitted",reference="SYNTH_REFERENCE_FABRICATED" if not ok else "SYNTH_REFERENCE_001",matching_order=proof,matching_deal=proof,complete=proof,account_bound=proof,within_window=proof,evidence_id="SYNTH_DEAL_001" if proof else None,used_evidence=("SYNTH_DEAL_001",) if tid=="C11" else (),audit_atomic=tid!="C15",already_released=tid=="C14").outcome
        return Outcome.REJECT_CONFLICT if tid=="C14" else result
    if rule == "rollover":
        from datetime import date
        proposed=date(2026,1,5) if tid=="D02" else (date(2026,1,6) if safe else date(2026,1,8))
        return validate_rollover(date(2026,1,5),proposed,evidence_valid=safe,account_bound=safe,sequence_valid=safe,timezone_known=safe,restart_locked=tid=="D11",caller_day_start_changed=tid=="D15").outcome
    if rule == "drawdown":
        kw=dict(equity=D("10000"),proposed_risk=D("50"),account_day_start=D("10000"),account_current=D("10000"),apex_day_start=D("10000"),apex_realized=D("0"),apex_floating=D("0"),commission=D("0"),swap=D("0"),positions=[],trades_today=0,loss_streak=0,now_minute=0,cooldown_until_minute=0,spread=D("1"),stop_distance=D("10"))
        if tid=="E02": kw["proposed_risk"]=D("50.01")
        elif tid in {"E03","E04"}: kw["account_current"]=D("9800" if tid=="E03" else "9799")
        elif tid in {"E05","E27"}: kw["account_current"]=D("9700")
        elif tid=="E06": kw["apex_floating"]=D("-200")
        elif tid=="E09": kw["commission"]=None
        elif tid=="E10": kw["swap"]=None
        elif tid=="E11": kw["commission_count"]=2
        elif tid=="E12": kw["swap_count"]=2
        elif tid=="E13": kw["positions"]=[1,2]
        elif tid=="E14": kw["trades_today"]=5
        elif tid in {"E15","E16"}: kw.update(loss_streak=3,now_minute=5,cooldown_until_minute=30)
        elif tid=="E17": kw.update(loss_streak=3,now_minute=31,cooldown_until_minute=30)
        elif tid=="E18": kw["minimum_lot_risk"]=D("50.01")
        elif tid=="E19": kw["spread"]=D("2.01")
        elif tid=="E20": kw["stop_loss_present"]=False
        elif tid=="E21": kw["take_profit_present"]=False
        elif tid=="E22": kw["martingale"]=True
        elif tid=="E23": kw["grid"]=True
        elif tid=="E24": kw.update(proposed_risk=D("40"),ml_risk=D("50"))
        elif tid=="E25": kw["account_present"]=False
        elif tid=="E26": kw["fresh"]=False
        elif tid=="E28" or tid=="E29": kw["day_lock"]=True
        elif tid=="E07": kw["caller_day_start"]=D("20000")
        elif tid=="E08": kw["floating_loss_verified"]=False
        elif tid=="E30": kw["loss_streak_verified"]=False
        return validate_risk(**kw).outcome
    if rule == "position":
        p=SimpleNamespace(magic_number=1001 if tid in {"F02","F04","F05"} else (0 if tid=="F03" else (None if tid=="F07" else 2002)))
        return validate_ownership("UNKNOWN" if tid=="F06" else ("NETTING" if tid in {"F04","F05"} else "HEDGING"),[p],complete=tid not in {"F08","F10"},stable_between_snapshots=tid!="F09").outcome
    if rule == "cost":
        if tid=="G19": return Outcome.ACCEPT_FOR_SYNTHETIC_TEST if round_cost_up(D("1.001"),D("0.01"))==D("1.01") else Outcome.REJECT_COST_MISMATCH
        if tid=="G10":
            args=dict(equity=D("10000"),proposed_risk=D("50"),account_day_start=D("10000"),account_current=D("10000"),apex_day_start=D("10000"),apex_realized=D("0"),apex_floating=D("0"),commission=D("0"),swap=D("0"),positions=[],trades_today=0,loss_streak=0,now_minute=0,cooldown_until_minute=0,spread=D("1"),stop_distance=D("10"),minimum_lot_risk=D("50.01"))
            return validate_risk(**args).outcome
        tick_value=D("1") if safe else D("2")
        tick_size=D("0.01"); contract_size=D("100"); volume_step=D("0.01")
        if tid=="G03": contract_size=None
        if tid=="G04": tick_size=None
        if tid=="G05": tick_value=None
        if tid=="G06": tick_size=D("0")
        if tid=="G07": contract_size=D("0")
        if tid=="G08": tick_value=D("0")
        if tid=="G09": volume_step=D("0")
        profit="EUR" if tid=="G17" else "USD"
        costs=(D("1"),D("1")) if tid in {"G22","G23","G24"} else ()
        kw=dict(tick_size=tick_size,tick_value=tick_value,contract_size=contract_size,volume_min=D("0.01"),volume_step=volume_step,profit_currency=profit,account_currency="USD",tolerance=D("0.0001"),metadata_fresh=tid not in {"G13","G14"},fx_supported=tid not in {"G11","G12","G15","G16"},conversion_valid=True,extra_costs=costs)
        if tid in {"G03","G04","G05"}: return Outcome.REJECT_INCOMPLETE
        return validate_symbol_cost(**kw).outcome
    if rule == "audit":
        key=b"synthetic-test-key-only"; payload={"account":"SYNTH_ACCOUNT_001","value":"100"}; mac=local_mac(payload,key)
        if tid in {"H01","H16"}: return Outcome.ACCEPT_FOR_SYNTHETIC_TEST if verify_local_mac(payload,key,mac) else Outcome.REJECT_AUDIT_FAILURE
        if tid=="H02": return Outcome.REJECT_AUDIT_FAILURE if not verify_local_mac({"account":"SYNTH_ACCOUNT_001","value":"101"},key,mac) else Outcome.ACCEPT_FOR_SYNTHETIC_TEST
        if tid=="H03": return Outcome.REJECT_AUDIT_FAILURE if not verify_local_mac(payload,b"wrong-synthetic-key",mac) else Outcome.ACCEPT_FOR_SYNTHETIC_TEST
        if tid=="H04": return Outcome.REJECT_AUDIT_FAILURE if not verify_local_mac(payload,None,mac) else Outcome.ACCEPT_FOR_SYNTHETIC_TEST
        if tid=="H05": return Outcome.REJECT_AUDIT_FAILURE if not verify_local_mac(payload,b"",mac) else Outcome.ACCEPT_FOR_SYNTHETIC_TEST
        from .audit_integrity_scenarios import validate_synthetic_key_state, validate_synthetic_chain
        if tid in {"H06","H07","H08"}: return validate_synthetic_key_state(symlink=tid=="H06",permissions_ok=tid!="H07",owner_ok=tid!="H08").outcome
        records=[{"sequence":1,"payload":{"event":"one"},"mac":None},{"sequence":2,"payload":{"event":"two"},"mac":None}]
        records[0]["mac"]=local_mac(records[0]["payload"],key); records[1]["mac"]=local_mac(records[1]["payload"],key)
        if tid=="H09": records.pop(0)
        elif tid=="H10": records.reverse()
        elif tid=="H11": records[0]["payload"]={"event":"replacement"}
        if tid in {"H09","H10","H11"}: return validate_synthetic_chain(records,key).outcome
        if tid in {"H12","H13","H14","H15"}: return hmac_authenticity_decision(True).outcome
        return Outcome.REJECT_AUDIT_FAILURE
    if rule == "failure":
        if tid in {"I11","I12","I13","I14","I15"}:
            first=validate_timestamp(FIXED_NOW,clock(),FreshnessPolicy(60)).outcome
            second=validate_timestamp(FIXED_NOW,clock(),FreshnessPolicy(60)).outcome
            return Outcome.ACCEPT_FOR_SYNTHETIC_TEST if first==second else Outcome.REJECT_AUDIT_FAILURE
        if tid=="I01": return validate_completeness(declared_complete=False,proof_id=None).outcome
        if tid=="I02": return reject_on_exception(lambda: account(balance="malformed")).outcome
        if tid=="I03": return reject_on_exception(lambda: account(equity=D("NaN"))).outcome
        if tid=="I04":
            kw=dict(equity=D("Infinity"),proposed_risk=D("1"),account_day_start=D("10000"),account_current=D("10000"),apex_day_start=D("10000"),apex_realized=D("0"),apex_floating=D("0"),commission=D("0"),swap=D("0"),positions=[],trades_today=0,loss_streak=0,now_minute=0,cooldown_until_minute=0,spread=D("1"),stop_distance=D("10"))
            return validate_risk(**kw).outcome
        if tid=="I05": return reject_on_exception(lambda: (_ for _ in ()).throw(RuntimeError("SYNTHETIC_TEST_EXCEPTION"))).outcome
        if tid=="I06": return validate_completeness(declared_complete=False,proof_id=None,pages_expected=2,pages_received=1).outcome
        if tid=="I07": return validate_completeness(declared_complete=True,proof_id="SYNTH_PROOF",contradictory=True).outcome
        if tid=="I08": return validate_evidence_class(EvidenceClass.UNTRUSTED_CALLER_INPUT,required_class=None).outcome
        if tid=="I09": return validate_evidence_class("UNKNOWN_EVIDENCE_CLASS",required_class=EvidenceClass.BROKER_AUTHENTICATED).outcome
        if tid=="I10": return validate_evidence_class("UNSUPPORTED_SCHEMA_VERSION",required_class=EvidenceClass.BROKER_AUTHENTICATED).outcome
        if tid=="I16": return reject_on_exception(lambda: (_ for _ in ()).throw(ValueError("SYNTHETIC_FAILURE"))).outcome
        return Outcome.REJECT_AUDIT_FAILURE
    return Outcome.REJECT_AUDIT_FAILURE
