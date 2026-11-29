"""R-03: broker dates are bound to explicit current-day or historical consumer context."""
import unittest
from dataclasses import replace
from datetime import date, datetime, timezone

from evidence_interface.enums import FailureCode
from evidence_interface.models import BrokerDateContext, HistoricalQueryAuthorization
from evidence_interface.validation import validate_evidence
from tests.support import NOW, create_test_keys, expected, initial_prior, make_mapping, registry, seal, set_test_clock


class BrokerDatePolicyTests(unittest.TestCase):
    def validate(self,mapping,kind,ident=None,context=None,now=NOW):
        set_test_clock(now)
        _,_,trust=create_test_keys()
        return validate_evidence(seal(mapping),expected_identity=ident or expected(kind),policy_registry=registry(),
            policy_version="offline-synthetic-v1",prior_state=initial_prior(kind),trust_material=trust,
            broker_date_context=context)

    def test_current_date_match_passes_and_any_previous_day_fails(self):
        m=make_mapping("account_snapshot")
        self.assertTrue(self.validate(m,"account_snapshot").accepted)
        for old in ("2026-01-04","2024-01-05"):
            m=make_mapping("account_snapshot"); m["broker_trade_date"]=old
            self.assertIn(FailureCode.BROKER_DATE_MISMATCH,self.validate(m,"account_snapshot").failed_checks)

    def test_future_missing_malformed_and_invalid_calendar_dates_fail(self):
        for value in ("2026-01-06",None,"2026-1-05","2026-02-30"):
            m=make_mapping(); m["broker_trade_date"]=value
            result=self.validate(m,"account_snapshot")
            self.assertFalse(result.accepted)
            self.assertTrue({FailureCode.INVALID_BROKER_DATE,FailureCode.INVALID_TIMESTAMP,FailureCode.BROKER_DATE_MISMATCH}.intersection(result.failed_checks))

    def auth(self,*,start=date(2024,1,1),end=date(2024,1,31),account="account-1",server="server-1",surface="deal_history",capture="capture-1"):
        return HistoricalQueryAuthorization("history-auth-1","offline-history-policy-v1","BrokerSynthetic",server,
            account,surface,capture,start,end)

    def historical_context(self,authorization,consumer="HISTORICAL_ANALYSIS"):
        return BrokerDateContext("HISTORICAL_QUERY",date(2026,1,5),authorization,consumer)

    def test_historical_query_within_authorized_window_is_explicit_and_accepted(self):
        m=make_mapping("deal_history"); m["broker_trade_date"]="2024-01-15"
        result=self.validate(m,"deal_history",context=self.historical_context(self.auth()))
        self.assertTrue(result.accepted,result.failed_checks)

    def test_historical_date_outside_window_requires_rejection(self):
        m=make_mapping("deal_history"); m["broker_trade_date"]="2023-12-31"
        result=self.validate(m,"deal_history",context=self.historical_context(self.auth()))
        self.assertIn(FailureCode.HISTORICAL_WINDOW_VIOLATION,result.failed_checks)
        future=make_mapping("deal_history");future["broker_trade_date"]="2026-01-06"
        wide=self.auth(start=date(2024,1,1),end=date(2026,1,7))
        result=self.validate(future,"deal_history",context=self.historical_context(wide))
        self.assertIn(FailureCode.BROKER_DATE_MISMATCH,result.failed_checks)

    def test_historical_data_cannot_authorize_current_risk_or_current_surfaces(self):
        m=make_mapping("deal_history"); m["broker_trade_date"]="2024-01-15"
        result=self.validate(m,"deal_history",context=self.historical_context(self.auth(),"CURRENT_RISK"))
        self.assertIn(FailureCode.HISTORICAL_EVIDENCE_NOT_ALLOWED_FOR_CURRENT_RISK,result.failed_checks)
        account=make_mapping("account_snapshot"); account["broker_trade_date"]="2024-01-15"
        result=self.validate(account,"account_snapshot",context=self.historical_context(self.auth(surface="account_snapshot")))
        self.assertIn(FailureCode.HISTORICAL_EVIDENCE_NOT_ALLOWED_FOR_CURRENT_RISK,result.failed_checks)

    def test_historical_context_is_bound_to_account_server_surface_capture_and_authorization(self):
        m=make_mapping("deal_history"); m["broker_trade_date"]="2024-01-15"
        for auth in (self.auth(account="account-other"),self.auth(server="server-other"),
                     self.auth(surface="account_snapshot"),self.auth(capture="capture-other"),
                     replace(self.auth(),authorization_id=""),replace(self.auth(),policy_id="")):
            result=self.validate(m,"deal_history",context=self.historical_context(auth))
            self.assertIn(FailureCode.HISTORICAL_CONTEXT_REQUIRED,result.failed_checks)

    def test_historical_context_cannot_be_selected_by_envelope_and_unknown_context_fails(self):
        m=make_mapping("deal_history"); m["broker_trade_date"]="2024-01-15"
        self.assertIn(FailureCode.BROKER_DATE_MISMATCH,self.validate(m,"deal_history").failed_checks)
        unknown=BrokerDateContext("UNKNOWN",None,None,"HISTORICAL_ANALYSIS")
        self.assertIn(FailureCode.INVALID_BROKER_DATE,self.validate(m,"deal_history",context=unknown).failed_checks)

    def test_broker_day_timezone_boundary_uses_consumer_broker_date_not_utc_calendar(self):
        m=make_mapping("account_snapshot")
        stamp="2026-01-01T00:30:00.000000Z"
        start="2026-01-01T00:29:00.000000Z"
        m["capture_timestamp"]=m["source_timestamp"]=stamp
        m["query_window_start"]=m["completion_metadata"]["query_window_start"]=start
        m["query_window_end"]=m["completion_metadata"]["query_window_end"]=stamp
        m["completion_metadata"]["pages"][0]["covered_start"]=start
        m["completion_metadata"]["pages"][0]["covered_end"]=stamp
        m["broker_trade_date"]="2025-12-31"
        ident=expected("account_snapshot",broker_date=date(2025,12,31))
        context=BrokerDateContext("CURRENT_DAY",date(2025,12,31),None,"CURRENT_RISK")
        now=datetime(2026,1,1,0,30,tzinfo=timezone.utc)
        from tests.unit.test_completeness import finish
        _,_,trust=create_test_keys()
        set_test_clock(now)
        result=validate_evidence(finish(m),expected_identity=ident,policy_registry=registry(),
            policy_version="offline-synthetic-v1",prior_state=initial_prior(),trust_material=trust,
            broker_date_context=context)
        self.assertTrue(result.accepted,result.failed_checks)


if __name__=="__main__": unittest.main()
