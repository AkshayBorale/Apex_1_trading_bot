"""Consumer-supplied identity binding; envelope values never define expectations."""
import re
from .enums import FailureCode

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def valid_identifier(value):
    return isinstance(value, str) and bool(_ID.fullmatch(value))


def identity_failures(envelope, expected, contract):
    failures = []
    required = (expected.broker_id, expected.server_id, expected.account_id, expected.surface_id)
    if any(not valid_identifier(value) for value in required):
        return [FailureCode.SOURCE_IDENTITY_MISSING]
    if contract.requires_symbol and not valid_identifier(expected.symbol_id):
        failures.append(FailureCode.SOURCE_IDENTITY_MISSING)
    if expected.broker_id != envelope.broker_id:
        failures.append(FailureCode.BROKER_MISMATCH)
    if expected.server_id != envelope.server_id:
        failures.append(FailureCode.SERVER_MISMATCH)
    if expected.account_id != envelope.account_id:
        failures.append(FailureCode.ACCOUNT_MISMATCH)
    if expected.surface_id != envelope.surface_id or contract.surface_id != envelope.surface_id:
        failures.append(FailureCode.SURFACE_MISMATCH)
    if contract.requires_symbol and expected.symbol_id != envelope.symbol_id:
        failures.append(FailureCode.SYMBOL_MISMATCH)
    if not valid_identifier(expected.capture_id):
        failures.append(FailureCode.SOURCE_IDENTITY_MISSING)
    elif expected.capture_id != envelope.capture_id:
        failures.append(FailureCode.CAPTURE_MISMATCH)
    if envelope.evidence_class.value == "B_TRUSTED_LOCAL_PROCESS_OBSERVATION":
        if not valid_identifier(expected.collector_id):
            failures.append(FailureCode.SOURCE_IDENTITY_MISSING)
        elif expected.collector_id != envelope.collector_id:
            failures.append(FailureCode.COLLECTOR_MISMATCH)
    return failures

