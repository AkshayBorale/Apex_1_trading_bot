"""Single public, fail-closed APEX proposal approval gate. No execution code."""
from __future__ import annotations
import inspect
import math
import numbers
import hashlib
import json
from typing import Optional, List
from . import config as _config
from .models import ApexPosition, ForeignPosition, TradeProposal, RiskDecision, get_staleness_threshold
from .db import (ApexDB, get_daily_risk_state, get_unresolved_logical_trades,
                 update_daily_equity_only, validate_database_identity,
                 DB_ROLE_PRODUCTION)
from .symbol_validator import validate_symbol_properties


def _finite(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return False
    try:
        return value is not None and math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _decision(proposal, approved, reason, equity=0.0, dd=0.0, positions=0, trades=0, streak=0,
              pause=False, foreign=False, min_lot=False, spread=False, symbol=False):
    risk_pct = 0.0
    if approved and equity > 0:
        risk_pct = float(getattr(proposal, "_calculated_risk_pct", 0.0))
    return RiskDecision(approved, reason, risk_pct, dd, positions, trades, streak,
                        pause, foreign, min_lot, spread, symbol, getattr(proposal, "intent_id", ""))


def _legacy_disabled(*args, **kwargs):
    raise NotImplementedError("Legacy risk helper disabled; use evaluate_risk_proposal")

_risk_level_1_symbol_validation = _legacy_disabled
_risk_level_2_concurrent_positions = _legacy_disabled
_risk_level_3_daily_trade_cap = _legacy_disabled
_risk_level_4_daily_drawdown_lock = _legacy_disabled
_risk_level_5_min_lot_overflow = _legacy_disabled
_risk_level_6_spread_guard = _legacy_disabled
_risk_level_7_netting_guard = _legacy_disabled
_risk_level_8_loss_streak_cooldown = _legacy_disabled


def _evaluate_risk_proposal_impl(
    proposal: TradeProposal,
    account_equity: float,
    current_spread: float,
    apex_positions: List[ApexPosition],
    foreign_positions: List[ForeignPosition],
    account_margin_mode: str,
    loss_streak: int = None,
    last_loss_ts: float = None,
    trades_today: int = None,
    db_path: str = None,
    *,
    broker_trade_date: str = None,
    broker_properties: dict = None,
    account_currency: str = None,
    apex_floating_pnl: float = None,
    commission_per_lot_rt: float = None,
    expected_slippage_distance: float = None,
    swap_cost_per_lot_rt: float = None,
    fees_per_lot_rt: float = None,
    account_day_start_equity: float = None,
    apex_day_start_equity: float = None,
    broker_ts: float = None,
    tick_broker_ts: float = None,
    completed_m1_bar_broker_ts: float = None,
    position_snapshot_ts: float = None,
    account_snapshot_ts: float = None,
    account_trade_mode: str = None,
    stop_distance: float = None,
) -> RiskDecision:
    """Sole public approval API. apex_floating_pnl and persisted realized P&L must be NET
    of commission, swap, and applicable fees exactly once; this module never estimates them.
    """
    def reject(reason, **flags):
        trades = int(flags.pop("trades", 0))
        streak = int(flags.pop("streak", 0))
        count = len(apex_positions) if isinstance(apex_positions, list) else 0
        return _decision(proposal, False, reason, positions=count,
                         trades=trades, streak=streak, **flags)

    if not isinstance(proposal, TradeProposal):
        return reject("P0: TradeProposal instance is required")
    # An approval must name the database that records it; there is no implicit or
    # default state target, so approval can never escape without an audit trail.
    if db_path is None or (isinstance(db_path, str) and not db_path.strip()):
        return reject("P0: explicit db_path is required for auditable state access")
    # Highest-priority persisted daily lock is checked before all other gates.
    if broker_trade_date is not None and _finite(account_equity) and _finite(apex_floating_pnl):
        try:
            from .db import _validate_broker_date
            _validate_broker_date(broker_trade_date)
            with ApexDB(db_path) as conn:
                # Production risk evaluation must validate PRODUCTION identity
                # before any risk-state read (Finding A closure).
                validate_database_identity(conn, db_path, expected_role=DB_ROLE_PRODUCTION)
                early_state = get_daily_risk_state(conn, broker_trade_date,
                                                   expected_role=DB_ROLE_PRODUCTION)
            if early_state is not None:
                if int(early_state["locked"]):
                    return reject("P0: persistent daily drawdown lock active: " + str(early_state["lock_reason"]))
                a0 = float(early_state["account_day_start_equity"])
                p0 = float(early_state["apex_day_start_equity"])
                if a0 > 0 and p0 > 0:
                    early_account_dd = (a0 - float(account_equity)) / a0
                    early_apex_dd = -(float(early_state["apex_realized_net_pnl"]) + float(apex_floating_pnl)) / p0
                    if early_account_dd >= _config.RISK_LIMITS.max_daily_drawdown / 100.0 or early_apex_dd >= _config.RISK_LIMITS.max_daily_drawdown / 100.0:
                        early_reason = ("P0: account-wide daily drawdown lock >= 2.0%" if early_account_dd >= _config.RISK_LIMITS.max_daily_drawdown / 100.0
                                        else "P0: APEX-isolated daily drawdown lock >= 2.0%")
                        update_daily_equity_only(broker_trade_date, account_equity, apex_floating_pnl, True, early_reason, db_path)
                        return reject(early_reason)
        except Exception as exc:
            return reject(f"P0: unable to verify highest-priority daily lock: {type(exc).__name__}: {exc}")

    # Other unconditional rejection gates follow the daily lock.
    if account_trade_mode is not None and str(account_trade_mode).strip().upper() == "REAL":
        return reject("P0: REAL account mode structurally blocked")
    # Mandatory explicit context: no defaults are used as a substitute for broker data.
    required = {
        "broker_trade_date": broker_trade_date, "broker_properties": broker_properties,
        "account_currency": account_currency, "apex_floating_pnl": apex_floating_pnl,
        "commission_per_lot_rt": commission_per_lot_rt,
        "expected_slippage_distance": expected_slippage_distance,
        "swap_cost_per_lot_rt": swap_cost_per_lot_rt, "fees_per_lot_rt": fees_per_lot_rt,
        "account_day_start_equity": account_day_start_equity,
        "apex_day_start_equity": apex_day_start_equity, "broker_ts": broker_ts,
        "tick_broker_ts": tick_broker_ts, "completed_m1_bar_broker_ts": completed_m1_bar_broker_ts,
        "position_snapshot_ts": position_snapshot_ts, "account_snapshot_ts": account_snapshot_ts,
        "account_trade_mode": account_trade_mode, "stop_distance": stop_distance,
        "account_margin_mode": account_margin_mode, "apex_positions": apex_positions,
        "foreign_positions": foreign_positions, "current_spread": current_spread,
        "account_equity": account_equity,
    }
    missing = [k for k, v in required.items() if v is None]
    if missing:
        return reject("P0: missing mandatory broker context: " + ", ".join(missing))
    if not isinstance(apex_positions, list) or not isinstance(foreign_positions, list):
        return reject("P0: position snapshots must be explicit lists")
    if len(apex_positions) >= _config.RISK_LIMITS.max_concurrent_positions:
        return reject("P1: maximum one APEX position already open")
    for position, expected_type in [(p, ApexPosition) for p in apex_positions] + [(p, ForeignPosition) for p in foreign_positions]:
        if not isinstance(position, expected_type):
            return reject("P0: position snapshot contains an invalid model type")
        magic = getattr(position, "magic", None)
        if isinstance(magic, bool) or not isinstance(magic, numbers.Integral):
            return reject("P0: position magic must be an integer identifier, not bool")
        if (isinstance(position.ticket, bool) or not isinstance(position.ticket, int) or position.ticket <= 0
                or not isinstance(position.symbol, str) or not position.symbol.strip()
                or position.direction not in {"BUY", "SELL"}
                or not all(_finite(v) for v in (position.volume, position.open_price, position.sl, position.tp))
                or position.volume <= 0 or position.open_price <= 0 or position.sl < 0 or position.tp < 0
                or (position.open_time is not None and not _finite(position.open_time))):
            return reject("P0: malformed position snapshot")
        if expected_type is ApexPosition:
            if (position.magic != 2002 or position.sl <= 0 or position.tp <= 0
                    or position.direction == "BUY" and not position.sl < position.open_price < position.tp
                    or position.direction == "SELL" and not position.tp < position.open_price < position.sl):
                return reject("P0: malformed APEX position protection or direction")
        elif position.magic == 2002:
            return reject("P0: APEX position was supplied as a foreign position")
    numeric = (account_equity, current_spread, apex_floating_pnl, commission_per_lot_rt,
               expected_slippage_distance, swap_cost_per_lot_rt, fees_per_lot_rt,
               account_day_start_equity, apex_day_start_equity, broker_ts, tick_broker_ts,
               completed_m1_bar_broker_ts, position_snapshot_ts, account_snapshot_ts,
               stop_distance, proposal.entry_price, proposal.sl, proposal.tp, proposal.volume)
    if not all(_finite(v) for v in numeric):
        return reject("P0: all monetary, price, volume, and broker timestamp inputs must be finite")
    if account_equity <= 0 or account_day_start_equity <= 0 or apex_day_start_equity <= 0:
        return reject("P0: account equity and day-start equity must be positive")
    if (current_spread < 0 or commission_per_lot_rt < 0 or expected_slippage_distance < 0
            or swap_cost_per_lot_rt < 0 or fees_per_lot_rt < 0 or proposal.volume <= 0):
        return reject("P0: spread, commission, and proposed volume are invalid")
    if broker_ts <= 0 or any(float(ts) <= 0 for ts in (tick_broker_ts, completed_m1_bar_broker_ts, position_snapshot_ts, account_snapshot_ts)):
        return reject("P0: broker timestamps must be positive")
    if any(float(ts) > float(broker_ts) for ts in (tick_broker_ts, completed_m1_bar_broker_ts, position_snapshot_ts, account_snapshot_ts)):
        return reject("P0: future-dated broker snapshot rejected")

    trade_mode = str(account_trade_mode).strip().upper()
    if trade_mode == "REAL":
        return reject("P0: REAL account mode structurally blocked")
    if trade_mode not in {"DEMO", "SHADOW_SIM"}:
        return reject("P0: unsupported or unknown account_trade_mode")
    margin_mode = str(account_margin_mode).strip().upper()
    if margin_mode not in {"RETAIL_HEDGING", "HEDGING", "RETAIL_NETTING", "NETTING"}:
        return reject("P0: unknown or unsupported account margin mode")

    # Bind the caller's canonical asset to the exact broker-returned symbol identity
    # and its independently supplied base currency. Suffixes remain broker-defined.
    asset_base = {"XAUUSD": "XAU", "BTCUSD": "BTC", "ETHUSD": "ETH"}.get(str(proposal.asset).upper())
    broker_symbol = broker_properties.get("symbol") if isinstance(broker_properties, dict) else None
    if asset_base is None or not isinstance(broker_symbol, str):
        return reject("P0: supported asset and explicit broker symbol identity required", symbol=True)
    vr = validate_symbol_properties(broker_symbol, broker_properties, account_currency, asset_base)
    if not vr.valid:
        return reject("P0: broker symbol validation failed: " + str(vr.reason), symbol=True)
    max_age = get_staleness_threshold(vr.base_currency)
    for label, stamp in (("tick", tick_broker_ts),
                         ("account snapshot", account_snapshot_ts), ("position snapshot", position_snapshot_ts)):
        age = float(broker_ts) - float(stamp)
        if age < 0 or age > max_age:
            return reject(f"P0: {label} snapshot stale or future-dated (age={age:.3f}s, limit={max_age:.1f}s)")
    bar_age = float(broker_ts) - float(completed_m1_bar_broker_ts)
    if bar_age > _config.M1_BAR_STALE_AFTER_SECONDS:
        return reject(f"P0: completed M1 bar stale (age={bar_age:.3f}s; timestamp means bar-close time)")

    # Persisted state is authoritative; caller-supplied start values must match it.
    try:
        from .db import _validate_broker_date
        _validate_broker_date(broker_trade_date)
        with ApexDB(db_path) as conn:
            # Production risk evaluation must validate PRODUCTION identity
            # before any risk-state read (Finding A closure).
            validate_database_identity(conn, db_path, expected_role=DB_ROLE_PRODUCTION)
            state = get_daily_risk_state(conn, broker_trade_date,
                                         expected_role=DB_ROLE_PRODUCTION)
            unresolved_outcomes = get_unresolved_logical_trades(conn,
                                                                expected_role=DB_ROLE_PRODUCTION)
    except Exception as exc:
        return reject(f"P0: unable to read persisted broker-date risk state: {type(exc).__name__}: {exc}")
    if state is None:
        return reject("P0: persisted daily state missing for broker_trade_date")
    persisted_account_start = float(state["account_day_start_equity"])
    persisted_apex_start = float(state["apex_day_start_equity"])
    if persisted_account_start <= 0 or persisted_apex_start <= 0:
        return reject("P0: persisted positive account and APEX day-start equity required")
    if not math.isclose(float(account_day_start_equity), persisted_account_start, rel_tol=0, abs_tol=1e-8):
        return reject("P0: supplied account_day_start_equity disagrees with persisted state")
    if not math.isclose(float(apex_day_start_equity), persisted_apex_start, rel_tol=0, abs_tol=1e-8):
        return reject("P0: supplied apex_day_start_equity disagrees with persisted state")
    trades = int(state["trades_today"])
    streak = int(state["loss_streak"])
    if int(state["locked"]):
        return reject("P0: persistent daily drawdown lock active: " + str(state["lock_reason"]), trades=trades, streak=streak)
    # Drawdown denominators are risk-critical inputs. APEX-isolated capital can never
    # exceed the account, and the persisted day-start equity must remain plausible
    # against observed equity, so an inflated denominator cannot mask a breach.
    if persisted_apex_start > persisted_account_start + 1e-9:
        return reject("P0: persisted APEX day-start equity exceeds account day-start equity",
                      trades=trades, streak=streak)
    if (abs(persisted_account_start - float(account_equity)) >
            float(account_equity) * _config.MAX_DAY_START_EQUITY_DEVIATION_RATIO):
        return reject("P0: persisted account day-start equity is inconsistent with observed account equity",
                      trades=trades, streak=streak)

    account_dd = (persisted_account_start - float(account_equity)) / persisted_account_start
    apex_net_pnl = float(state["apex_realized_net_pnl"]) + float(apex_floating_pnl)
    apex_dd = -apex_net_pnl / persisted_apex_start
    dd_pct = max(0.0, account_dd, apex_dd) * 100.0
    threshold = _config.RISK_LIMITS.max_daily_drawdown / 100.0
    if account_dd >= threshold or apex_dd >= threshold:
        reason = ("P0: account-wide daily drawdown lock >= 2.0%" if account_dd >= threshold
                  else "P0: APEX-isolated daily drawdown lock >= 2.0%")
        try:
            update_daily_equity_only(broker_trade_date, account_equity, apex_floating_pnl, True, reason, db_path)
        except Exception as exc:
            return reject("P0: drawdown breached but persistent lock write failed: " + str(exc), trades=trades, streak=streak)
        return reject(reason, trades=trades, streak=streak)

    # A partial close is not a settled outcome. Pending losses count toward the loss-streak
    # breaker and stale partial closes block new entries, so a missing completion flag
    # cannot be used to keep the breaker disarmed. A completed deal clears both conditions.
    stale_unresolved = [
        row for row in unresolved_outcomes
        if float(row["last_deal_broker_ts"]) > 0 and
        (str(row["opened_broker_trade_date"] or "") < broker_trade_date or
         float(broker_ts) - float(row["last_deal_broker_ts"]) > _config.UNRESOLVED_DEAL_MAX_AGE_SECONDS)
    ]
    if stale_unresolved:
        return reject("P1: unresolved closing deals exceed the reconciliation window; new entries blocked",
                      trades=trades, streak=streak, pause=True)
    unresolved_losses = [row for row in unresolved_outcomes
                         if float(row["accumulated_net_pnl"]) < 0.0]
    if unresolved_losses:
        return reject("P1: unresolved losing closing deals count toward the 3-loss breaker; "
                      "broker reconciliation required", trades=trades, streak=streak, pause=True)

    if trades >= _config.RISK_LIMITS.max_daily_trades:
        return reject("P1: daily executed-trade cap reached (5)", trades=trades, streak=streak)
    if streak >= _config.RISK_LIMITS.loss_streak_breaker and float(broker_ts) < float(state["cooldown_until_broker_ts"]):
        return reject("P1: 3-loss cooldown active", trades=trades, streak=streak, pause=True)
    if len(apex_positions) >= _config.RISK_LIMITS.max_concurrent_positions:
        return reject("P1: maximum one APEX position already open", trades=trades, streak=streak)
    if margin_mode in {"RETAIL_NETTING", "NETTING"} and any(
        str(getattr(pos, "symbol", "")).upper() == broker_symbol.upper() and int(getattr(pos, "magic", 0)) != 2002
        for pos in foreign_positions
    ):
        return reject("P1: netting account has foreign/manual position on target symbol", trades=trades,
                      streak=streak, foreign=True)

    expected_stop = abs(float(proposal.entry_price) - float(proposal.sl))
    if expected_stop <= 0 or float(stop_distance) <= 0 or not math.isclose(expected_stop, float(stop_distance), rel_tol=1e-9, abs_tol=1e-9):
        return reject("P0: stop_distance must equal abs(entry_price - sl_price)", trades=trades, streak=streak)
    direction = str(proposal.direction).upper()
    if direction == "BUY" and not (proposal.sl < proposal.entry_price < proposal.tp):
        return reject("P0: BUY requires SL < entry < TP", trades=trades, streak=streak)
    if direction == "SELL" and not (proposal.tp < proposal.entry_price < proposal.sl):
        return reject("P0: SELL requires TP < entry < SL", trades=trades, streak=streak)
    if direction not in {"BUY", "SELL"}:
        return reject("P0: direction must be BUY or SELL", trades=trades, streak=streak)
    if float(proposal.sl) <= 0 or float(proposal.tp) <= 0:
        return reject("P0: mandatory positive SL and TP required", trades=trades, streak=streak)
    minimum_stop = float(vr.stops_level) * float(vr.point)
    if expected_stop + 1e-12 < minimum_stop or abs(float(proposal.tp) - float(proposal.entry_price)) + 1e-12 < minimum_stop:
        return reject("P0: SL/TP distance violates broker stops_level", trades=trades, streak=streak)
    tick_size = float(vr.tick_size)
    for label, price in (("entry", proposal.entry_price), ("SL", proposal.sl), ("TP", proposal.tp)):
        units = float(price) / tick_size
        if abs(units - round(units)) > 1e-6:
            return reject(f"P0: {label} price is not aligned to broker tick_size",
                          trades=trades, streak=streak)

    ratio = float(current_spread) / expected_stop
    if ratio > _config.RISK_LIMITS.spread_sl_guard_ratio:
        return reject(f"P1: spread guard failed: ratio {ratio:.6f} > {_config.RISK_LIMITS.spread_sl_guard_ratio}",
                      trades=trades, streak=streak, spread=True)
    # Entry and stop are represented on a mid-price basis; current spread is added
    # once as a conservative executable-side allowance for either direction.
    protected_price_distance = expected_stop + float(current_spread) + float(expected_slippage_distance)
    # For the supported USD-quoted base assets, contract_size is the broker-supplied
    # number of base units per lot. Cross-check it against tick economics and size from
    # the more conservative exposure so neither broker field can understate the loss.
    contract_loss_per_lot = protected_price_distance * vr.contract_size
    tick_loss_per_lot = protected_price_distance / vr.tick_size * vr.tick_value
    loss_per_lot = (max(contract_loss_per_lot, tick_loss_per_lot)
                    + float(commission_per_lot_rt) + float(swap_cost_per_lot_rt) + float(fees_per_lot_rt))
    if not _finite(loss_per_lot) or loss_per_lot <= 0:
        return reject("P0: invalid calculated loss_per_lot", trades=trades, streak=streak)
    risk_budget = float(account_equity) * (_config.RISK_LIMITS.risk_fixed_percent / 100.0)
    max_risk_volume = risk_budget / loss_per_lot
    safe_steps = math.floor((max_risk_volume - vr.volume_min) / vr.volume_step + 1e-12)
    max_safe_lots = vr.volume_min + safe_steps * vr.volume_step
    if max_safe_lots < vr.volume_min - 1e-9:
        return reject("P0: minimum-lot overflow; minimum volume stop-loss risk exceeds 0.5%",
                      trades=trades, streak=streak, min_lot=True)
    if proposal.volume < vr.volume_min - 1e-9 or proposal.volume > vr.volume_max + 1e-9:
        return reject("P0: proposed volume outside broker min/max bounds", trades=trades, streak=streak)
    units = (proposal.volume - vr.volume_min) / vr.volume_step
    if abs(units - round(units)) > 1e-8:
        return reject("P0: proposed volume is not aligned to broker volume_step", trades=trades, streak=streak)
    if proposal.volume > max_safe_lots + 1e-9:
        return reject("P0: proposed volume exceeds broker-step-aligned 0.5% maximum", trades=trades, streak=streak)
    actual_risk = proposal.volume * loss_per_lot
    if actual_risk > risk_budget + 1e-9:
        return reject("P0: proposed volume exceeds fixed 0.5% risk budget", trades=trades, streak=streak)
    try:
        proposal._calculated_risk_pct = actual_risk / float(account_equity) * 100.0
    except Exception:
        pass
    try:
        from .db import reserve_apex_position
        fingerprint = hashlib.sha256(json.dumps({
            "asset": proposal.asset, "direction": direction, "entry": proposal.entry_price,
            "sl": proposal.sl, "tp": proposal.tp, "volume": proposal.volume,
            "bar_ts": proposal.bar_ts, "playbook": proposal.playbook,
        }, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
        reserved = reserve_apex_position(
            proposal.intent_id, proposal.asset, direction, fingerprint, broker_trade_date, broker_ts,
            float(broker_ts) + _config.POSITION_RESERVATION_TTL_SECONDS, db_path,
            expected_role=DB_ROLE_PRODUCTION)
    except Exception as exc:
        return reject("P0: atomic position reservation failed: " + type(exc).__name__, trades=trades, streak=streak)
    if not reserved:
        return reject("P1: portfolio position slot is reserved by another intent", trades=trades, streak=streak)
    return RiskDecision(True, "All fail-closed risk gates passed; approval only (no execution)",
                        actual_risk / float(account_equity) * 100.0, dd_pct,
                        len(apex_positions), trades, streak, False, False, False, False, False, proposal.intent_id)


_IMPL_SIGNATURE = inspect.signature(_evaluate_risk_proposal_impl)


def evaluate_risk_proposal(*args, **kwargs) -> RiskDecision:
    """Public fail-closed boundary: malformed external snapshots never escape as errors."""
    proposal = args[0] if args else kwargs.get("proposal")
    try:
        # db_path may be supplied positionally or by keyword; an approval must never
        # escape without an auditable database target.
        try:
            db_path = _IMPL_SIGNATURE.bind_partial(*args, **kwargs).arguments.get("db_path")
        except TypeError:
            db_path = kwargs.get("db_path")
        decision = _evaluate_risk_proposal_impl(*args, **kwargs)
        if decision.approved and not db_path:
            return RiskDecision(False, "P0: approval requires an explicit db_path for audit persistence",
                                0.0, decision.daily_drawn_percent, decision.concurrent_positions,
                                decision.trades_today, decision.loss_streak, False, False, False,
                                False, False, proposal.intent_id if isinstance(proposal, TradeProposal) else "")
        if isinstance(proposal, TradeProposal) and db_path:
            try:
                from .db import ApexDB, log_audit_event
                with ApexDB(db_path) as conn:
                    # Audit writes enforce the production identity boundary.
                    validate_database_identity(conn, db_path, expected_role=DB_ROLE_PRODUCTION)
                    log_audit_event(conn, "RISK_APPROVED" if decision.approved else "RISK_REJECTED",
                                    proposal.asset, None, "SUCCESS" if decision.approved else "REJECTED",
                                    decision.reason, intent_id=proposal.intent_id,
                                    expected_role=DB_ROLE_PRODUCTION)
            except Exception:
                if decision.approved:
                    from .db import release_unsubmitted_reservation
                    release_unsubmitted_reservation(proposal.intent_id, db_path,
                                                    expected_role=DB_ROLE_PRODUCTION)
                    return RiskDecision(False, "P0: audit persistence failed; approval revoked",
                        0.0, decision.daily_drawn_percent, decision.concurrent_positions,
                        decision.trades_today, decision.loss_streak, False, False, False,
                        False, False, proposal.intent_id)
        return decision
    except Exception as exc:
        intent_id = getattr(proposal, "intent_id", "")
        return RiskDecision(False, f"P0: malformed or unverifiable risk input ({type(exc).__name__})",
                            0.0, 0.0, 0, 0, 0, False, False, False, False, True,
                            intent_id if isinstance(intent_id, str) else "")


__all__ = ["evaluate_risk_proposal"]
