from .decision_engine import decide
from .models import Outcome


def validate_bindings(expected_account, expected_server, records, expected_currency=None):
    reasons = []
    if not expected_account or not expected_server or not records:
        return decide((Outcome.REJECT_INCOMPLETE,))
    for record in records:
        if not getattr(record, "account_id", None) or not getattr(record, "broker_server_id", None):
            reasons.append(Outcome.REJECT_INCOMPLETE)
        elif record.account_id != expected_account:
            reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
        if expected_currency is not None and getattr(record, "account_currency", None) != expected_currency:
            reasons.append(Outcome.REJECT_UNSUPPORTED_CURRENCY)
        if getattr(record, "broker_server_id", None) and record.broker_server_id != expected_server:
            reasons.append(Outcome.REJECT_SERVER_MISMATCH)
    return decide(reasons)
