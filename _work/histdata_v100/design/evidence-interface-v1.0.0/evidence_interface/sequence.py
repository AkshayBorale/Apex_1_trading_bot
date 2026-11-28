"""Per-stream monotonic sequence validation; gaps fail closed."""
from .canonicalization import parse_timestamp
from .enums import FailureCode


def stream_identity(envelope):
    return "|".join((envelope.broker_id, envelope.server_id, envelope.account_id,
        envelope.collector_id or "-", envelope.symbol_id or "-", envelope.surface_id))


def sequence_failures(envelope, prior_state, policy, now):
    failures = []
    sid = stream_identity(envelope)
    if envelope.sequence_number < 1 or envelope.high_watermark != envelope.sequence_number:
        failures.append(FailureCode.SEQUENCE_ROLLBACK)
    if prior_state is None:
        if envelope.sequence_number != 1:
            failures.append(FailureCode.SEQUENCE_GAP)
        return failures
    if prior_state.stream_id != sid:
        return [FailureCode.CROSS_SURFACE_INCONSISTENCY]
    if prior_state.high_watermark == 0:
        if envelope.sequence_number != 1:
            failures.append(FailureCode.SEQUENCE_GAP)
        return failures
    if envelope.sequence_number <= prior_state.high_watermark:
        failures.append(FailureCode.SEQUENCE_ROLLBACK)
    elif envelope.sequence_number != prior_state.high_watermark + 1:
        failures.append(FailureCode.SEQUENCE_GAP)
    if envelope.evidence_id in prior_state.evidence_ids:
        failures.append(FailureCode.DUPLICATE_EVIDENCE_ID)
    if envelope.capture_id in prior_state.capture_ids:
        failures.append(FailureCode.DUPLICATE_CAPTURE_ID)
    if envelope.content_hash in prior_state.content_hashes:
        failures.append(FailureCode.REPLAY_DETECTED)
    try:
        prior_ts = parse_timestamp(prior_state.last_timestamp)
        now_ts = parse_timestamp(envelope.capture_timestamp)
        if now_ts <= prior_ts:
            failures.append(FailureCode.SEQUENCE_ROLLBACK)
        if envelope.broker_trade_date < prior_state.last_broker_trade_date:
            failures.append(FailureCode.SEQUENCE_ROLLBACK)
        if prior_state.last_validation_timestamp:
            previous_clock = parse_timestamp(prior_state.last_validation_timestamp)
            current_clock = now.astimezone(previous_clock.tzinfo)
            if current_clock <= previous_clock:
                failures.append(FailureCode.SEQUENCE_ROLLBACK)
    except (ValueError, TypeError, AttributeError):
        failures.append(FailureCode.INVALID_TIMESTAMP)
    return list(dict.fromkeys(failures))

