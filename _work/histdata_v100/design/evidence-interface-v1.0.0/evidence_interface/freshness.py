"""Independent clock, source-time, broker-date and bundle-coherence checks."""
from datetime import datetime
from .canonicalization import CanonicalizationError, parse_timestamp
from .enums import FailureCode


def freshness_failures(envelope, expected, policy, now):
    failures = []
    try:
        capture = parse_timestamp(envelope.capture_timestamp)
        current = now
        if current.tzinfo is None or current.utcoffset() is None:
            return [FailureCode.INVALID_TIMESTAMP]
        current = current.astimezone(capture.tzinfo)
    except (CanonicalizationError, AttributeError, TypeError, ValueError):
        return [FailureCode.INVALID_TIMESTAMP]
    skew = (capture - current).total_seconds()
    if skew > policy.future_skew_seconds:
        failures.append(FailureCode.FUTURE_TIMESTAMP)
    if envelope.source_timestamp is None:
        if envelope.evidence_type in ("account_snapshot", "position_snapshot", "deal_history", "market_tick", "completed_m1_bar", "symbol_properties", "fx_conversion"):
            failures.append(FailureCode.INVALID_TIMESTAMP)
        source = capture
    else:
        try:
            source = parse_timestamp(envelope.source_timestamp)
        except CanonicalizationError:
            return [FailureCode.INVALID_TIMESTAMP]
        if source > capture:
            failures.append(FailureCode.FUTURE_TIMESTAMP)
        if (source - current).total_seconds() > policy.future_skew_seconds:
            failures.append(FailureCode.FUTURE_TIMESTAMP)
        age = (current - source).total_seconds()
        max_age = policy.max_age_seconds_by_surface.get(envelope.evidence_type)
        if max_age is None or age > max_age:
            failures.append(FailureCode.STALE_EVIDENCE)
    if envelope.broker_trade_date is None:
        failures.append(FailureCode.INVALID_TIMESTAMP)
    else:
        try:
            from datetime import date
            broker_date = date.fromisoformat(envelope.broker_trade_date)
            expected_date = expected.expected_broker_trade_date
            if not isinstance(expected_date, date) or broker_date > expected_date:
                failures.append(FailureCode.FUTURE_TIMESTAMP)
        except (TypeError, ValueError):
            failures.append(FailureCode.INVALID_TIMESTAMP)
    return list(dict.fromkeys(failures))


def bundle_failures(envelopes, policy):
    if not isinstance(envelopes, (tuple, list)) or not envelopes:
        return [FailureCode.CROSS_SURFACE_INCONSISTENCY]
    from .canonicalization import parse_timestamp
    first = envelopes[0]
    try:
        first_time = parse_timestamp(first.capture_timestamp)
        for env in envelopes[1:]:
            if env.capture_id != first.capture_id:
                return [FailureCode.CAPTURE_MISMATCH]
            if (env.account_id, env.broker_id, env.server_id) != (first.account_id, first.broker_id, first.server_id):
                return [FailureCode.CROSS_SURFACE_INCONSISTENCY]
            delta = abs((parse_timestamp(env.capture_timestamp) - first_time).total_seconds())
            if delta > policy.max_cross_surface_skew_seconds:
                return [FailureCode.CROSS_SURFACE_INCONSISTENCY]
    except (AttributeError, TypeError, ValueError):
        return [FailureCode.INVALID_TIMESTAMP]
    return []

