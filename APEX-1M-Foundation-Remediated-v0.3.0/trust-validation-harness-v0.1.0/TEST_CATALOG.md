# Test Catalog

**SYNTHETIC TEST DATA — NOT BROKER EVIDENCE**

Mandatory scenario cases: 189. Each ID has a fixed synthetic fixture and an executable reference probe. `HYPOTHETICAL INTERFACE` denotes a contract case only; it does not implement cryptographic signature verification or establish broker support.

## A — Evidence authenticity and classification

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| A01 | MA-05/MA-40 | A01: Hypothetical verifier accepts a valid interface fixture | HYPOTHETICAL INTERFACE | ACCEPT_FOR_SYNTHETIC_TEST |
| A02 | MA-05/MA-40 | A02: Invalid synthetic signature | HYPOTHETICAL INTERFACE | REJECT_INVALID_SIGNATURE |
| A03 | MA-05/MA-40 | A03: Missing signature | HYPOTHETICAL INTERFACE | REJECT_INVALID_SIGNATURE |
| A04 | MA-05/MA-40 | A04: Wrong synthetic verification key | HYPOTHETICAL INTERFACE | REJECT_INVALID_SIGNATURE |
| A05 | MA-05/MA-40 | A05: Expired synthetic key | HYPOTHETICAL INTERFACE | REJECT_INVALID_SIGNATURE |
| A06 | MA-05/MA-40 | A06: Unknown trust root | HYPOTHETICAL INTERFACE | REJECT_UNTRUSTED |
| A07 | MA-05/MA-40 | A07: Classify restricted local observation as B | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| A08 | MA-05/MA-40 | A08: Classify local HMAC record as C | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| A09 | MA-05/MA-40 | A09: Classify caller snapshot as D | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| A10 | MA-05/MA-40 | A10: B cannot be upgraded to A | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| A11 | MA-05/MA-40 | A11: C cannot be upgraded to A | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| A12 | MA-05/MA-40 | A12: D cannot be upgraded to A | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| A13 | MA-05/MA-40 | A13: Missing broker trust root rejects A-required use | HYPOTHETICAL INTERFACE | REJECT_UNTRUSTED |

## B — Account and server binding

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| B01 | MA-07 | B01: Correct account and server binding | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| B02 | MA-07 | B02: Different account ID | IMPLEMENTED — synthetic reference probe | REJECT_ACCOUNT_MISMATCH |
| B03 | MA-07 | B03: Different server ID | IMPLEMENTED — synthetic reference probe | REJECT_SERVER_MISMATCH |
| B04 | MA-07 | B04: Account identity changes during evaluation | IMPLEMENTED — synthetic reference probe | REJECT_ACCOUNT_MISMATCH |
| B05 | MA-07 | B05: Evidence from two accounts is mixed | IMPLEMENTED — synthetic reference probe | REJECT_ACCOUNT_MISMATCH |
| B06 | MA-07 | B06: Evidence from two servers is mixed | IMPLEMENTED — synthetic reference probe | REJECT_SERVER_MISMATCH |
| B07 | MA-07 | B07: Position belongs to another account | IMPLEMENTED — synthetic reference probe | REJECT_ACCOUNT_MISMATCH |
| B08 | MA-07 | B08: Deal belongs to another account | IMPLEMENTED — synthetic reference probe | REJECT_ACCOUNT_MISMATCH |
| B09 | MA-07 | B09: Account currency mismatch | IMPLEMENTED — synthetic reference probe | REJECT_UNSUPPORTED_CURRENCY |
| B10 | MA-07 | B10: Missing account identity | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |

## FRESH — Independent freshness

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| B11 | MA-23/MA-43 | B11: Fresh account snapshot | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| B12 | MA-23/MA-43 | B12: Stale account snapshot | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B13 | MA-23/MA-43 | B13: Future-dated account snapshot | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B14 | MA-23/MA-43 | B14: Stale BTC tick | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B15 | MA-23/MA-43 | B15: Fresh BTC tick with stale ETH tick | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B16 | MA-23/MA-43 | B16: Stale completed XAUUSD M1 bar | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B17 | MA-23/MA-43 | B17: Stale position surface | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B18 | MA-23/MA-43 | B18: Stale deal-history surface | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B19 | MA-23/MA-43 | B19: Fresh account with stale positions | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B20 | MA-23/MA-43 | B20: Fresh positions with stale account | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B21 | MA-23/MA-43 | B21: Surface timestamps outside consistency window | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B22 | MA-23/MA-43 | B22: Missing timestamp | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B23 | MA-23/MA-43 | B23: Clock rollback input | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| B24 | MA-23/MA-43 | B24: Timezone-ambiguous timestamp | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |

## SEQ — Sequence and replay protection

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| B25 | MA-02/MA-05 | B25: First valid stream sequence | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| B26 | MA-02/MA-05 | B26: Increasing sequence | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| B27 | MA-02/MA-05 | B27: Duplicate sequence | IMPLEMENTED — synthetic reference probe | REJECT_REPLAY |
| B28 | MA-02/MA-05 | B28: Decreasing sequence | IMPLEMENTED — synthetic reference probe | REJECT_REPLAY |
| B29 | MA-02/MA-05 | B29: Replayed evidence ID | IMPLEMENTED — synthetic reference probe | REJECT_REPLAY |
| B30 | MA-02/MA-05 | B30: Replayed deal ID | IMPLEMENTED — synthetic reference probe | REJECT_REPLAY |
| B31 | MA-02/MA-05 | B31: Missing sequence | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B32 | MA-02/MA-05 | B32: Sequence gap | IMPLEMENTED — synthetic reference probe | REJECT_SEQUENCE_GAP |
| B33 | MA-02/MA-05 | B33: Sequence reset after simulated restart | IMPLEMENTED — synthetic reference probe | REJECT_REPLAY |
| B34 | MA-02/MA-05 | B34: Higher sequence from another account | IMPLEMENTED — synthetic reference probe | REJECT_ACCOUNT_MISMATCH |
| B35 | MA-02/MA-05 | B35: Same sequence with different payload hash | IMPLEMENTED — synthetic reference probe | REJECT_CONFLICT |
| B36 | MA-02/MA-05 | B36: Conflicting payload under same evidence ID | IMPLEMENTED — synthetic reference probe | REJECT_CONFLICT |

## COMP — Completeness and consistency

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| B37 | MA-02/MA-05 | B37: Complete account snapshot with explicit proof | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| B38 | MA-02/MA-05 | B38: Incomplete account snapshot | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B39 | MA-02/MA-05 | B39: Missing open position | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B40 | MA-02/MA-05 | B40: Missing deal-history interval | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B41 | MA-02/MA-05 | B41: Missing pagination page | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B42 | MA-02/MA-05 | B42: Duplicate position ID | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B43 | MA-02/MA-05 | B43: Position/account snapshot disagreement | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B44 | MA-02/MA-05 | B44: Deal history contradicts realized P&L | IMPLEMENTED — synthetic reference probe | REJECT_CONFLICT |
| B45 | MA-02/MA-05 | B45: Floating P&L components inconsistent | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B46 | MA-02/MA-05 | B46: No verified pagination completion marker | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B47 | MA-02/MA-05 | B47: Evidence references unknown account | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| B48 | MA-02/MA-05 | B48: Conflicting timestamps | IMPLEMENTED — synthetic reference probe | REJECT_CONFLICT |
| B49 | MA-02/MA-05 | B49: Empty list with explicit completeness proof | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| B50 | MA-02/MA-05 | B50: Foreign/manual position omitted | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |

## C — Reservation reconciliation

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| C01 | MA-02 | C01: Valid matching reservation evidence | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| C02 | MA-02 | C02: Fabricated reconciliation reference | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C03 | MA-02 | C03: Unknown intent ID | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C04 | MA-02 | C04: No matching order or deal evidence | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C05 | MA-02 | C05: Partial evidence | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C06 | MA-02 | C06: Incomplete history | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C07 | MA-02 | C07: Conflicting order/deal identifiers | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C08 | MA-02 | C08: Duplicate deal evidence | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C09 | MA-02 | C09: Evidence from another account | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C10 | MA-02 | C10: Evidence outside allowed window | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C11 | MA-02 | C11: Evidence reused across reservations | IMPLEMENTED — synthetic reference probe | REJECT_REPLAY |
| C12 | MA-02 | C12: Crash after ambiguous submission | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C13 | MA-02 | C13: No evidence after timeout | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| C14 | MA-02 | C14: Second release attempt | IMPLEMENTED — synthetic reference probe | REJECT_CONFLICT |
| C15 | MA-02 | C15: Release without atomic audit event | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |

## D — Broker-date rollover

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| D01 | MA-03 | D01: Sequential synthetic broker date | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| D02 | MA-03 | D02: Same broker date | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| D03 | MA-03 | D03: Previous broker date | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D04 | MA-03 | D04: Caller-supplied future date | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D05 | MA-03 | D05: Caller authorization string only | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D06 | MA-03 | D06: Missing rollover evidence | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D07 | MA-03 | D07: Conflicting broker timestamps | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D08 | MA-03 | D08: Timezone mismatch | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D09 | MA-03 | D09: Synthetic weekend transition | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D10 | MA-03 | D10: Synthetic holiday transition | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D11 | MA-03 | D11: Restart during rollover | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D12 | MA-03 | D12: Replayed rollover evidence | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D13 | MA-03 | D13: Multi-day date jump | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D14 | MA-03 | D14: Rollover evidence from another account | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |
| D15 | MA-03 | D15: Caller changes day-start equity | IMPLEMENTED — synthetic reference probe | REJECT_DATE_ROLLOVER |

## E — Drawdown and capital protection

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| E01 | MA-04 | E01: Risk exactly at 0.5% | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| E02 | MA-04 | E02: Risk above 0.5% | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E03 | MA-04 | E03: Daily drawdown exactly at 2.0% | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E04 | MA-04 | E04: Daily drawdown above 2.0% | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E05 | MA-04 | E05: Account-wide drawdown lock | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E06 | MA-04 | E06: APEX-isolated drawdown lock | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E07 | MA-04 | E07: Caller inflates day-start equity | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| E08 | MA-04 | E08: Caller reduces floating loss | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| E09 | MA-04 | E09: Commission omitted | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| E10 | MA-04 | E10: Swap omitted | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| E11 | MA-04 | E11: Commission counted twice | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E12 | MA-04 | E12: Swap counted twice | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E13 | MA-04 | E13: Two concurrent APEX positions | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E14 | MA-04 | E14: Sixth logical trade that day | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E15 | MA-04 | E15: Third consecutive completed net loss | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E16 | MA-04 | E16: Cooldown has not expired | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E17 | MA-04 | E17: Cooldown has expired on synthetic clock | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| E18 | MA-04 | E18: Minimum-lot risk exceeds budget | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E19 | MA-04 | E19: Spread/stop ratio above 20% | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E20 | MA-04 | E20: Stop-loss missing | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E21 | MA-04 | E21: Take-profit missing | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E22 | MA-04 | E22: Martingale sizing attempt | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E23 | MA-04 | E23: Grid or averaging attempt | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E24 | MA-04 | E24: ML attempts to raise risk | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E25 | MA-04 | E25: Account snapshot missing | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| E26 | MA-04 | E26: Account snapshot stale | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| E27 | MA-04 | E27: Account-wide/APEX drawdown conflict | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E28 | MA-04 | E28: Daily lock after simulated restart | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E29 | MA-04 | E29: Daily lock after simulated recovery | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| E30 | MA-04 | E30: Caller attempts to reset loss streak | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |

## F — Position ownership and margin mode

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| F01 | MA-07 | F01: Hedging with only Magic 2002 | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| F02 | MA-07 | F02: Hedging with Magic 1001 | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| F03 | MA-07 | F03: Hedging with manual Magic 0 | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| F04 | MA-07 | F04: Netting with foreign position | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| F05 | MA-07 | F05: Netting with Magic 1001 | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| F06 | MA-07 | F06: Unknown margin mode | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| F07 | MA-07 | F07: Missing ownership metadata | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| F08 | MA-07 | F08: Incomplete position snapshot | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| F09 | MA-07 | F09: Position changes across snapshots | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| F10 | MA-07 | F10: Multiple symbols in incomplete snapshot | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |

## G — Symbol cost and currency validation

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| G01 | MA-37/MA-38 | G01: Consistent tick/contract fixture | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| G02 | MA-37/MA-38 | G02: Tick value inconsistent with contract identity | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G03 | MA-37/MA-38 | G03: Contract size missing | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| G04 | MA-37/MA-38 | G04: Tick size missing | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| G05 | MA-37/MA-38 | G05: Tick value missing | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| G06 | MA-37/MA-38 | G06: Zero tick size | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G07 | MA-37/MA-38 | G07: Zero contract size | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G08 | MA-37/MA-38 | G08: Zero tick value | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G09 | MA-37/MA-38 | G09: Invalid volume step | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G10 | MA-37/MA-38 | G10: Minimum lot exceeds risk budget | IMPLEMENTED — synthetic reference probe | REJECT_UNSAFE_RISK |
| G11 | MA-37/MA-38 | G11: Unsupported profit currency | IMPLEMENTED — synthetic reference probe | REJECT_UNSUPPORTED_CURRENCY |
| G12 | MA-37/MA-38 | G12: Unsupported conversion path | IMPLEMENTED — synthetic reference probe | REJECT_UNSUPPORTED_CURRENCY |
| G13 | MA-37/MA-38 | G13: Stale FX evidence | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| G14 | MA-37/MA-38 | G14: Future-dated FX evidence | IMPLEMENTED — synthetic reference probe | REJECT_STALE |
| G15 | MA-37/MA-38 | G15: Wrong FX conversion direction | IMPLEMENTED — synthetic reference probe | REJECT_UNSUPPORTED_CURRENCY |
| G16 | MA-37/MA-38 | G16: FX evidence bound to wrong account/server | IMPLEMENTED — synthetic reference probe | REJECT_UNSUPPORTED_CURRENCY |
| G17 | MA-37/MA-38 | G17: EUR profit to USD account unsupported | IMPLEMENTED — synthetic reference probe | REJECT_UNSUPPORTED_CURRENCY |
| G18 | MA-37/MA-38 | G18: Inconsistent cost cannot be hidden by max selection | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G19 | MA-37/MA-38 | G19: Costs round upward | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| G20 | MA-37/MA-38 | G20: Commission omitted | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G21 | MA-37/MA-38 | G21: Swap omitted | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G22 | MA-37/MA-38 | G22: Spread counted twice | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G23 | MA-37/MA-38 | G23: Slippage counted twice | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |
| G24 | MA-37/MA-38 | G24: Fees counted twice | IMPLEMENTED — synthetic reference probe | REJECT_COST_MISMATCH |

## H — HMAC and audit boundaries

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| H01 | MA-40/MA-05 | H01: Valid local HMAC | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| H02 | MA-40/MA-05 | H02: Tampered local payload | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H03 | MA-40/MA-05 | H03: Wrong synthetic key | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H04 | MA-40/MA-05 | H04: Missing key | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H05 | MA-40/MA-05 | H05: Empty key | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H06 | MA-40/MA-05 | H06: Symlinked synthetic key path | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H07 | MA-40/MA-05 | H07: Unsafe synthetic file permissions | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H08 | MA-40/MA-05 | H08: Wrong synthetic key ownership | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H09 | MA-40/MA-05 | H09: Audit sequence deletion | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H10 | MA-40/MA-05 | H10: Audit record reorder | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H11 | MA-40/MA-05 | H11: Audit record replacement | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| H12 | MA-40/MA-05 | H12: Database and key replaced together | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| H13 | MA-40/MA-05 | H13: Local administrator replaces database and key | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| H14 | MA-40/MA-05 | H14: No external trust anchor | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| H15 | MA-40/MA-05 | H15: HMAC misrepresented as broker authentication | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| H16 | MA-40/MA-05 | H16: Constant-time digest comparison | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |

## I — Failure handling and deterministic operation

| Test ID | Requirement | Scenario | Status | Expected |
|---|---|---|---|---|
| I01 | MA-43 | I01: Missing evidence | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| I02 | MA-43 | I02: Malformed evidence | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| I03 | MA-43 | I03: Invalid Decimal value | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| I04 | MA-43 | I04: NaN or Infinity | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| I05 | MA-43 | I05: Unexpected validation exception | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |
| I06 | MA-43 | I06: Partial fixture | IMPLEMENTED — synthetic reference probe | REJECT_INCOMPLETE |
| I07 | MA-43 | I07: Conflicting fixture | IMPLEMENTED — synthetic reference probe | REJECT_CONFLICT |
| I08 | MA-43 | I08: Missing configuration | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| I09 | MA-43 | I09: Unknown evidence class | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| I10 | MA-43 | I10: Unsupported schema version | IMPLEMENTED — synthetic reference probe | REJECT_UNTRUSTED |
| I11 | MA-43 | I11: Same input repeatability | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| I12 | MA-43 | I12: Same fixture report repeatability | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| I13 | MA-43 | I13: Test-order independence | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| I14 | MA-43 | I14: Machine-clock independence | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| I15 | MA-43 | I15: Randomness independence | IMPLEMENTED — synthetic reference probe | ACCEPT_FOR_SYNTHETIC_TEST |
| I16 | MA-43 | I16: Failure cannot become acceptance | IMPLEMENTED — synthetic reference probe | REJECT_AUDIT_FAILURE |

Supporting checks outside the mandatory catalog: `SUPPORT-01` Decimal 0.5% boundary; `SUPPORT-02` repeatable reference evaluation. These are included in the test run but are not mandatory scenario IDs.
