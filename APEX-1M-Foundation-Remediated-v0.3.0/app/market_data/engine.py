"""Tick processing, interval construction, live quality and deterministic replay."""
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR

from .clock import ReplayClock, SystemClock, require_utc
from .config import MarketDataConfig
from .models import (
    CandleStatus, DataQuality, MarketCandle, MarketMode, MarketSnapshot,
    MarketTick, QualityState, SpreadMetrics, SymbolMetadata,
)
from .validation import validate_candle_interval, validate_observation_timestamp


_SEVERITY = {
    QualityState.HEALTHY: 0,
    QualityState.DEGRADED: 1,
    QualityState.INCOMPLETE: 2,
    QualityState.STALE: 3,
    QualityState.DATA_GAP: 4,
    QualityState.INVALID: 5,
    QualityState.RECOVERY_REQUIRED: 6,
}
_SEQUENCE_WINDOW = 2048


class MarketDataEngine:
    """Single-writer engine. Concurrent ingestion/snapshot calls are unsupported."""

    def __init__(self, config, clock=None):
        if not isinstance(config, MarketDataConfig):
            raise ValueError("MarketDataConfig required")
        self.config = config
        self.clock = SystemClock() if clock is None else clock
        if not callable(self.clock) and not callable(getattr(self.clock, "now", None)):
            raise ValueError("clock must be callable or implement now()")
        self.latest = {}
        self.metadata = {}  # latest registered version, retained for compatibility
        self.metadata_versions = defaultdict(list)
        self.m1 = defaultdict(dict)
        self.m5 = defaultdict(dict)
        self.counters = defaultdict(Counter)
        self.gaps = defaultdict(list)
        self.last = {}
        self.recovery_required = set()
        self.accepted_ticks = defaultdict(list)
        self.observation_issues = defaultdict(dict)
        self.validated_metadata_versions = defaultdict(dict)
        self.observation_times = defaultdict(dict)
        self.rejection_reasons = defaultdict(list)
        self.rejection_events = defaultdict(list)
        self.global_rejection_events = []
        self.global_rejections = Counter()
        self.counter_events = defaultdict(list)
        self._active_time = None
        self.sequence_state = {}
        self.last_by_stream = {}
        self.gap_events = defaultdict(list)
        self.candle_latest = {}
        self.incomplete_candles = defaultdict(dict)
        self.sequence_seen = defaultdict(OrderedDict)
        self.fingerprint_seen = defaultdict(OrderedDict)
        self._replay_mode = False

    def _now(self):
        value = self.clock.now() if hasattr(self.clock, "now") else self.clock()
        return require_utc(value)

    def set_metadata(self, metadata):
        """Register a metadata version and revalidate retained observations."""
        if not isinstance(metadata, SymbolMetadata):
            raise ValueError("SymbolMetadata required")
        symbol = metadata.canonical_symbol
        if symbol not in self.config.symbols:
            raise ValueError("SYMBOL_NOT_ENABLED")
        versions = self.metadata_versions[symbol]
        same_version = next((item for item in versions if item.version == metadata.version), None)
        if same_version is not None and same_version != metadata:
            raise ValueError("METADATA_VERSION_CONFLICT")
        if same_version is None:
            if any(item.effective_timestamp == metadata.effective_timestamp for item in versions):
                raise ValueError("METADATA_EFFECTIVE_TIME_CONFLICT")
            versions.append(metadata)
            versions.sort(key=lambda item: (require_utc(item.effective_timestamp), item.version))
        self.metadata[symbol] = max(versions, key=lambda item: (require_utc(item.effective_timestamp), item.version))
        self._revalidate_symbol(symbol)

    def _metadata_at(self, symbol, at_time):
        at_time = require_utc(at_time)
        applicable = [m for m in self.metadata_versions.get(symbol, ()) if require_utc(m.effective_timestamp) <= at_time]
        return max(applicable, key=lambda item: (require_utc(item.effective_timestamp), item.version)) if applicable else None

    def _revalidate_symbol(self, symbol):
        issues = {}
        versions = {}
        observation_times = {}
        for tick in self.accepted_ticks[symbol]:
            observation_times[id(tick)] = require_utc(tick.source_timestamp)
            metadata = self._metadata_at(symbol, tick.source_timestamp)
            if metadata is None:
                issues[("tick", id(tick))] = "METADATA_NOT_EFFECTIVE"
                continue
            versions[id(tick)] = metadata.version
            if tick.metadata_version is not None and tick.metadata_version != metadata.version:
                issues[("tick", id(tick))] = "METADATA_VERSION_MISMATCH"
                continue
            try:
                metadata.validate_price(tick.bid)
                metadata.validate_price(tick.ask)
            except ValueError:
                issues[("tick", id(tick))] = "PRICE_MISALIGNED"
        for timeframe, rows in (("M1", self.m1[symbol]), ("M5", self.m5[symbol])):
            for candle in rows.values():
                if not isinstance(candle, MarketCandle):
                    continue
                observation_times[id(candle)] = require_utc(candle.end_time)
                metadata = self._metadata_at(symbol, candle.start_time)
                if metadata is None:
                    issues[(timeframe, id(candle))] = "METADATA_NOT_EFFECTIVE"
                    continue
                versions[id(candle)] = metadata.version
                try:
                    for price in (candle.open, candle.high, candle.low, candle.close):
                        metadata.validate_price(price)
                except ValueError:
                    issues[(timeframe, id(candle))] = "CANDLE_PRICE_MISALIGNED"
        self.observation_issues[symbol] = issues
        self.validated_metadata_versions[symbol] = versions
        self.observation_times[symbol] = observation_times

    def _basis(self, tick):
        if self.config.price_basis == "BID":
            return tick.bid
        if self.config.price_basis == "ASK":
            return tick.ask
        return (tick.bid + tick.ask) / Decimal(2)

    @staticmethod
    def _fingerprint(tick):
        return (tick.source, tick.symbol, tick.source_timestamp, tick.bid, tick.ask, tick.source_sequence)

    @staticmethod
    def _bounded_add(cache, key, value=None):
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > _SEQUENCE_WINDOW:
            cache.popitem(last=False)

    def _reject(self, symbol, reason):
        observed_at = self._active_time
        if symbol in self.config.symbols:
            self._count(symbol, "rejected")
            self.rejection_reasons[symbol].append(reason)
            self.rejection_events[symbol].append((observed_at, reason))
        else:
            self.global_rejections.update([reason])
            self.global_rejection_events.append((observed_at, reason))
        return False, reason

    def _count(self, symbol, *names):
        self.counters[symbol].update(names)
        for name in names:
            self.counter_events[symbol].append((self._active_time, name))

    def _record_rejection(self, symbol, reason, observed_at):
        """Record a provider row rejection on its configured symbol's quality path."""
        if type(reason) is not str or not reason:
            raise ValueError("rejection reason required")
        self._active_time = None if observed_at is None else require_utc(observed_at)
        return self._reject(symbol, reason)

    def record_rejection(self, symbol, reason):
        """Record a live/provider rejection at trusted engine time."""
        return self._record_rejection(symbol, reason, self._now())

    def record_replay_rejection(self, symbol, reason, replay_time):
        """Record a rejection at explicit replay virtual time."""
        self._replay_mode = True
        return self._record_rejection(symbol, reason, replay_time)

    def ingest_tick(self, tick):
        """Live ingestion; its clock is always the constructor-injected authority."""
        return self._ingest_tick(tick, self._now(), MarketMode.LIVE)

    def ingest_replay_tick(self, tick, replay_time):
        """Replay-only ingestion against explicit virtual time."""
        self._replay_mode = True
        return self._ingest_tick(tick, require_utc(replay_time), MarketMode.REPLAY)

    def ingest_candle_live(self, candle):
        return self._ingest_candle(candle, self._now(), MarketMode.LIVE)

    def ingest_replay_candle(self, candle, replay_time):
        self._replay_mode = True
        return self._ingest_candle(candle, require_utc(replay_time), MarketMode.REPLAY)

    def _ingest_candle(self, candle, reference_time, mode):
        self._active_time = reference_time
        if not isinstance(candle, MarketCandle):
            self.global_rejections.update(["INVALID_CANDLE"])
            self.global_rejection_events.append((reference_time, "INVALID_CANDLE"))
            return False, "INVALID_CANDLE"
        # Attribute validation failures to trusted ingestion/replay time. The
        # provider's candle timestamps become eligible for event attribution
        # only after both boundaries pass the timestamp policy.
        symbol = candle.symbol
        if symbol not in self.config.symbols:
            return self._reject(symbol, "SYMBOL_NOT_ENABLED")
        for timestamp in (candle.start_time, candle.end_time):
            result = validate_observation_timestamp(timestamp, reference_time, self.config.clock_skew_seconds)
            if not result.valid:
                return self._reject(symbol, result.code)
        self._active_time = require_utc(candle.end_time)
        interval = validate_candle_interval(candle.start_time, candle.end_time, candle.timeframe)
        if not interval.valid:
            return self._reject(symbol, interval.code)
        key = (symbol, candle.timeframe, require_utc(candle.start_time))
        prior_incomplete = self.incomplete_candles[symbol].get(key)
        if prior_incomplete is not None and candle.status == CandleStatus.COMPLETE:
            if (prior_incomplete.source != candle.source or prior_incomplete.end_time != candle.end_time):
                return self._reject(symbol, "CANDLE_COMPLETION_MISMATCH")
        elif prior_incomplete is not None or key in self.m1[symbol] or key in self.m5[symbol]:
            return self._reject(symbol, "DUPLICATE_CANDLE")
        prior = self.candle_latest.get((symbol, candle.timeframe))
        if prior is not None and prior_incomplete is None:
            if require_utc(candle.start_time) < prior[0]:
                return self._reject(symbol, "OUT_OF_ORDER_CANDLE")
            if require_utc(candle.start_time) < prior[1]:
                return self._reject(symbol, "OVERLAPPING_CANDLE")
        metadata = self._metadata_at(symbol, candle.start_time)
        if metadata is not None:
            try:
                for price in (candle.open, candle.high, candle.low, candle.close):
                    metadata.validate_price(price)
            except ValueError:
                return self._reject(symbol, "CANDLE_PRICE_MISALIGNED")
        self.candle_latest[(symbol, candle.timeframe)] = (require_utc(candle.start_time), require_utc(candle.end_time))
        if candle.status == CandleStatus.INCOMPLETE:
            self.incomplete_candles[symbol][key] = candle
        else:
            self.incomplete_candles[symbol].pop(key, None)
        if candle.status == CandleStatus.COMPLETE and candle.timeframe == "M1":
            self.m1[symbol][require_utc(candle.start_time)] = candle
        elif candle.status == CandleStatus.COMPLETE:
            self.m5[symbol][require_utc(candle.start_time)] = candle
        self._count(symbol, "candles_received", "candles_accepted")
        self._revalidate_symbol(symbol)
        return True, None

    def _ingest_tick(self, tick, reference_time, mode):
        self._active_time = reference_time
        if not isinstance(tick, MarketTick):
            self._count("?", "invalid", "rejected")
            self.global_rejections.update(["INVALID_TICK"])
            self.global_rejection_events.append((reference_time, "INVALID_TICK"))
            return False, "INVALID_TICK"
        # Until the provider timestamp passes validation, diagnostics must use
        # the trusted ingestion reference time, never the untrusted source time.
        symbol = tick.symbol
        self._count(symbol, "received")
        if symbol not in self.config.symbols:
            return self._reject(symbol, "SYMBOL_NOT_ENABLED")
        time_result = validate_observation_timestamp(tick.source_timestamp, reference_time, self.config.clock_skew_seconds)
        if not time_result.valid:
            self._count(symbol, "future_timestamp")
            return self._reject(symbol, time_result.code)
        self._active_time = require_utc(tick.source_timestamp)

        stream = (tick.source, symbol)
        sequence = tick.source_sequence
        fingerprint = self._fingerprint(tick)
        if sequence is not None:
            accepted = self.sequence_seen[stream]
            state = self.sequence_state.get(stream)
            if sequence in accepted:
                self._count(symbol, "duplicate")
                return self._reject(symbol, "DUPLICATE_TICK" if accepted[sequence] == fingerprint else "DUPLICATE_SEQUENCE")
            if state is not None and state[0] is not None and sequence < state[0]:
                self._count(symbol, "out_of_order")
                return self._reject(symbol, "OUT_OF_ORDER_SEQUENCE")
            if state is not None and tick.source_timestamp < state[1]:
                self._count(symbol, "out_of_order")
                return self._reject(symbol, "OUT_OF_ORDER_TICK")
            if state is not None and state[0] is not None and tick.source_timestamp == state[1] and sequence <= state[0]:
                self._count(symbol, "out_of_order")
                return self._reject(symbol, "OUT_OF_ORDER_SEQUENCE")
        else:
            seen = self.fingerprint_seen[stream]
            if fingerprint in seen:
                self._count(symbol, "duplicate")
                return self._reject(symbol, "DUPLICATE_TICK")
            state = self.sequence_state.get(stream)
            if state is not None and tick.source_timestamp < state[1]:
                self._count(symbol, "out_of_order")
                return self._reject(symbol, "OUT_OF_ORDER_TICK")

        metadata = self._metadata_at(symbol, tick.source_timestamp)
        if metadata is not None:
            if tick.metadata_version is not None and tick.metadata_version != metadata.version:
                return self._reject(symbol, "METADATA_VERSION_MISMATCH")
            try:
                metadata.validate_price(tick.bid)
                metadata.validate_price(tick.ask)
            except ValueError:
                return self._reject(symbol, "PRICE_MISALIGNED")

        previous_time = self.last_by_stream.get(stream)
        if previous_time is not None and (tick.source_timestamp - previous_time).total_seconds() > self.config.gap_seconds:
            self.gaps[symbol].append("TICK_GAP")
            self.gap_events[symbol].append((require_utc(tick.source_timestamp), "TICK_GAP"))
        self.last_by_stream[stream] = tick.source_timestamp
        if sequence is not None:
            self.sequence_state[stream] = (sequence, tick.source_timestamp)
            self._bounded_add(self.sequence_seen[stream], sequence, fingerprint)
        else:
            prior_seq = self.sequence_state.get(stream, (None, None))[0]
            self.sequence_state[stream] = (prior_seq, tick.source_timestamp)
            self._bounded_add(self.fingerprint_seen[stream], fingerprint)
        self.accepted_ticks[symbol].append(tick)
        retention_limit = reference_time - timedelta(days=self.config.retention_days)
        self.accepted_ticks[symbol] = [item for item in self.accepted_ticks[symbol] if item.source_timestamp >= retention_limit or item is tick]
        self.latest[symbol] = max(self.accepted_ticks[symbol], key=lambda item: (
            require_utc(item.source_timestamp), item.source,
            item.source_sequence if item.source_sequence is not None else -1,
        ))
        self.last[symbol] = self.latest[symbol].source_timestamp
        self._count(symbol, "accepted")
        self._add_to_m1(tick)
        self._revalidate_symbol(symbol)
        return True, None

    def _add_to_m1(self, tick):
        start = require_utc(tick.source_timestamp).replace(second=0, microsecond=0)
        end = start + timedelta(minutes=1)
        if not validate_candle_interval(start, end, "M1").valid:
            raise ValueError("INVALID_CANDLE_INTERVAL")
        bucket = self.m1[tick.symbol].get(start)
        price = self._basis(tick)
        order_key = (require_utc(tick.source_timestamp), tick.source,
                     tick.source_sequence if tick.source_sequence is not None else -1)
        if bucket is None:
            bucket = [price, price, price, price, None, tick.source, {tick.source}, [(order_key, price)]]
            self.m1[tick.symbol][start] = bucket
        else:
            bucket[7].append((order_key, price))
            ordered = sorted(bucket[7], key=lambda item: item[0])
            bucket[0] = ordered[0][1]
            bucket[1] = max(value for _, value in ordered)
            bucket[2] = min(value for _, value in ordered)
            bucket[3] = ordered[-1][1]
            bucket[6].add(tick.source)

    def _complete_candles(self, now):
        now = require_utc(now)
        self._active_time = now
        for symbol, buckets in self.m1.items():
            for start, vals in list(buckets.items()):
                end = start + timedelta(minutes=1)
                if end > now or isinstance(vals, MarketCandle):
                    continue
                source = vals[5] if len(vals) < 7 or len(vals[6]) == 1 else "MIXED"
                candle = MarketCandle(symbol, "M1", vals[0], vals[1], vals[2], vals[3], start, end,
                                      source, CandleStatus.COMPLETE, vals[4], self.config.price_basis,
                                      tuple(sorted(vals[6])) if len(vals) >= 7 else (source,))
                buckets[start] = candle
                self._count(symbol, "candles_completed")
            self._build_m5(symbol, now)
            cutoff = now - timedelta(days=self.config.retention_days)
            self.m1[symbol] = {key: value for key, value in self.m1[symbol].items()
                               if (value.end_time if isinstance(value, MarketCandle) else key) >= cutoff}
            self.m5[symbol] = {key: value for key, value in self.m5[symbol].items() if value.end_time >= cutoff}
            self.incomplete_candles[symbol] = {key: value for key, value in self.incomplete_candles[symbol].items() if value.end_time >= cutoff}
        for symbol in self.config.symbols:
            self._revalidate_symbol(symbol)

    def complete_live_candles(self):
        now = self._now()
        self._complete_candles(now)
        return now

    def complete_candles_live(self):
        """Named live alias; time always comes from the injected clock."""
        return self.complete_live_candles()

    def complete_replay_candles(self, replay_time):
        now = require_utc(replay_time)
        self._replay_mode = True
        self._complete_candles(now)
        return now

    def complete_candles_at_replay_time(self, replay_time):
        return self.complete_replay_candles(replay_time)

    def complete_candles(self, now=None):
        """Compatibility live method; caller timestamps are never accepted."""
        if now is not None:
            raise ValueError("caller time is not accepted; use complete_candles_at_replay_time")
        return self.complete_live_candles()

    def _build_m5(self, symbol, evaluation_time=None):
        completed = sorted((x for x in self.m1[symbol].values()
                            if isinstance(x, MarketCandle) and x.status == CandleStatus.COMPLETE
                            and (evaluation_time is None or require_utc(x.end_time) <= require_utc(evaluation_time))),
                           key=lambda x: x.start_time)
        groups = defaultdict(list)
        for candle in completed:
            utc_start = require_utc(candle.start_time)
            start = utc_start.replace(minute=utc_start.minute - utc_start.minute % 5)
            groups[start].append(candle)
        for start, group in groups.items():
            if len(group) != 5 or any(group[i].start_time != start + timedelta(minutes=i) for i in range(5)):
                if group and evaluation_time is not None and start + timedelta(minutes=5) <= require_utc(evaluation_time):
                    if "M1_GAP" not in self.gaps[symbol]:
                        self.gaps[symbol].append("M1_GAP")
                    self.gap_events[symbol].append((require_utc(max(c.end_time for c in group)), "M1_GAP"))
                continue
            if start in self.m5[symbol]:
                continue
            sources = {candle.source for candle in group}
            source = next(iter(sources)) if len(sources) == 1 else "MIXED"
            provenance = tuple(sorted({source for candle in group for source in candle.source_provenance}))
            volume = sum((c.volume for c in group), Decimal(0)) if all(c.volume is not None for c in group) else None
            candle = MarketCandle(symbol, "M5", group[0].open, max(c.high for c in group), min(c.low for c in group),
                                  group[-1].close, start, start + timedelta(minutes=5), source,
                                  CandleStatus.COMPLETE, volume, self.config.price_basis, provenance)
            self.m5[symbol][start] = candle

    def _tick_at(self, symbol, now, mode):
        candidates = [(index, tick) for index, tick in enumerate(self.accepted_ticks[symbol]) if require_utc(tick.source_timestamp) <= now]
        return max(candidates, key=lambda pair: (require_utc(pair[1].source_timestamp), pair[0]))[1] if candidates else None

    def _gaps_at(self, symbol, now, mode):
        future_filtered = [reason for when, reason in self.gap_events[symbol] if when <= now]
        natural = {reason for _, reason in self.gap_events[symbol]}
        manual = set(self.gaps[symbol]) - natural
        return tuple(sorted(set(future_filtered) | manual))

    def _rejections_at(self, symbol, now, mode):
        return tuple(reason for when, reason in self.rejection_events[symbol] if when is None or when <= now) + tuple(
            reason for when, reason in self.global_rejection_events if when is None or when <= now
        )

    def _counters_at(self, symbol, now, mode):
        values = Counter()
        recorded = Counter()
        for when, name in self.counter_events[symbol]:
            recorded[name] += 1
            if when is None or when <= now:
                values[name] += 1
        for name, count in self.counters[symbol].items():
            if count > recorded[name]:
                values[name] += count - recorded[name]
        return tuple(sorted(values.items()))

    def _quality(self, symbol, now, mode=MarketMode.LIVE):
        now = require_utc(now)
        reasons = []
        issues = []
        tick = self._tick_at(symbol, now, mode)
        metadata = self._metadata_at(symbol, now)
        if tick is None:
            reasons.append("MISSING_TICK")
            issues.append(QualityState.INCOMPLETE)
        elif (now - require_utc(tick.source_timestamp)).total_seconds() > self.config.tick_stale_seconds:
            reasons.append("STALE_TICK")
            issues.append(QualityState.STALE)
        if metadata is None:
            reasons.append("MISSING_METADATA")
            issues.append(QualityState.INVALID)
        if metadata is not None and tick is not None and self._spread(symbol, now, tick, mode).state == "SPREAD_REJECTED":
            reasons.append("SPREAD_REJECTED")
            issues.append(QualityState.INVALID)
        m1 = [item for item in self.m1[symbol].values() if isinstance(item, MarketCandle) and item.status == CandleStatus.COMPLETE and require_utc(item.end_time) <= now]
        m5 = [item for item in self.m5[symbol].values() if item.status == CandleStatus.COMPLETE and require_utc(item.end_time) <= now]
        if not m1:
            reasons.append("MISSING_M1")
            issues.append(QualityState.INCOMPLETE)
        elif (now - max(m1, key=lambda item: item.end_time).end_time).total_seconds() > self.config.candle_stale_seconds:
            reasons.append("STALE_M1")
            issues.append(QualityState.STALE)
        if self.config.require_m5:
            if not m5:
                reasons.append("MISSING_M5")
                issues.append(QualityState.INCOMPLETE)
            elif (now - max(m5, key=lambda item: item.end_time).end_time).total_seconds() > self.config.candle_stale_seconds:
                reasons.append("STALE_M5")
                issues.append(QualityState.STALE)
        active_gaps = self._gaps_at(symbol, now, mode)
        reasons.extend(active_gaps)
        if active_gaps:
            issues.append(QualityState.DATA_GAP)
        for issue_key, issue in self.observation_issues[symbol].items():
            # Replay evaluation cannot see validation outcomes from later observations.
            if mode != MarketMode.REPLAY or self.observation_times[symbol].get(issue_key[1], now) <= now:
                reasons.append(issue)
                issues.append(QualityState.INVALID)
        counters = dict(self._counters_at(symbol, now, mode))
        if counters.get("rejected", 0):
            reasons.append("REJECTED_RECORDS")
            issues.append(QualityState.DEGRADED)
        rejection_reasons = list(dict.fromkeys(self._rejections_at(symbol, now, mode)))
        reasons.extend(rejection_reasons)
        if rejection_reasons:
            issues.append(QualityState.INVALID)
        if symbol in self.recovery_required:
            reasons.append("RECOVERY_REQUIRED")
            issues.append(QualityState.RECOVERY_REQUIRED)
        state = max(issues, key=_SEVERITY.get) if issues else QualityState.HEALTHY
        return DataQuality(symbol, state, tuple(dict.fromkeys(reasons)), self._counters_at(symbol, now, mode))

    def quality_live(self, symbol):
        return self._quality(symbol, self._now(), MarketMode.LIVE)

    def quality_at_replay_time(self, symbol, replay_time):
        self._replay_mode = True
        return self._quality(symbol, replay_time, MarketMode.REPLAY)

    def quality(self, symbol, now=None):
        """Compatibility live method; caller timestamps are never accepted."""
        if now is not None:
            raise ValueError("caller time is not accepted; use quality_at_replay_time")
        return self.quality_live(symbol)

    def mark_recovery_required(self, symbol):
        if symbol not in self.config.symbols:
            raise ValueError("SYMBOL_NOT_ENABLED")
        self.recovery_required.add(symbol)

    def _spread(self, symbol, now, tick=None, mode=MarketMode.LIVE):
        tick = self._tick_at(symbol, now, mode) if tick is None else tick
        metadata = self._metadata_at(symbol, now)
        if tick is None or metadata is None or require_utc(tick.source_timestamp) < require_utc(metadata.effective_timestamp):
            return SpreadMetrics(Decimal(0), Decimal(0), Decimal(0), "SPREAD_METADATA_UNAVAILABLE", "unknown")
        price = tick.spread_price
        ticks = price / metadata.tick_size
        point = Decimal(1).scaleb(-metadata.digits)
        state = ("SPREAD_REJECTED" if ticks >= self.config.spread_reject_ticks else
                 "SPREAD_WARNING" if ticks >= self.config.spread_warning_ticks else "SPREAD_NORMAL")
        return SpreadMetrics(price, ticks, price / point, state, metadata.quote_currency)

    def spread(self, symbol, now=None):
        if now is not None:
            raise ValueError("caller time is not accepted; use spread_at_replay_time")
        return self.spread_live(symbol)

    @staticmethod
    def _spread_dict(result):
        return {
            "spread_price": result.price,
            "spread_ticks": result.ticks,
            "spread_points": result.points,
            "state": result.state,
        }

    def spread_live(self, symbol):
        now = self._now()
        return self._spread_dict(self._spread(symbol, now, mode=MarketMode.LIVE))

    def spread_at_replay_time(self, symbol, replay_time):
        self._replay_mode = True
        now = require_utc(replay_time)
        return self._spread_dict(self._spread(symbol, now, mode=MarketMode.REPLAY))

    def _snapshot(self, symbol, now, mode):
        now = require_utc(now)
        quality = self._quality(symbol, now, mode)
        m1_values = [item for item in self.m1[symbol].values() if isinstance(item, MarketCandle) and item.status == CandleStatus.COMPLETE and require_utc(item.end_time) <= now]
        m5_values = [item for item in self.m5[symbol].values() if item.status == CandleStatus.COMPLETE and require_utc(item.end_time) <= now]
        tick = self._tick_at(symbol, now, mode)
        metadata = self._metadata_at(symbol, now)
        selected_m1 = max(m1_values, key=lambda item: item.end_time) if m1_values else None
        selected_m5 = max(m5_values, key=lambda item: item.end_time) if m5_values else None
        components = (tick, selected_m1, selected_m5)
        sources = tuple(dict.fromkeys(
            [source for component in components if component is not None
             for source in (component.source_provenance if isinstance(component, MarketCandle) else (component.source,))]
            + ([metadata.source] if metadata is not None else [])
        ))
        return MarketSnapshot(
            symbol=symbol, tick=tick, m1=selected_m1, m5=selected_m5, metadata=metadata,
            quality=quality, source=tick.source if tick else "NONE", snapshot_timestamp=now,
            last_successful_update=tick.source_timestamp if tick is not None else None,
            rejections=self._counters_at(symbol, now, mode),
            gaps=self._gaps_at(symbol, now, mode),
            spread=self._spread(symbol, now, tick, mode), mode=mode, source_provenance=sources,
            metadata_version=metadata.version if metadata else None,
            observation_metadata_version=self.validated_metadata_versions[symbol].get(id(tick)) if tick is not None else None,
            clock_skew_seconds=self.config.clock_skew_seconds,
            require_m5=self.config.require_m5,
            tick_stale_seconds=self.config.tick_stale_seconds,
            candle_stale_seconds=self.config.candle_stale_seconds,
            spread_warning_ticks=self.config.spread_warning_ticks,
            spread_reject_ticks=self.config.spread_reject_ticks,
        )

    def snapshot_live(self, symbol):
        now = self._now()
        return self._snapshot(symbol, now, MarketMode.LIVE)

    def snapshot_at_replay_time(self, symbol, replay_time):
        self._replay_mode = True
        now = require_utc(replay_time)
        return self._snapshot(symbol, now, MarketMode.REPLAY)

    def snapshot(self, symbol, now=None):
        """Compatibility live method; caller timestamps are never accepted."""
        if now is not None:
            raise ValueError("caller time is not accepted; use snapshot_at_replay_time")
        return self.snapshot_live(symbol)


class _ReplayHorizon:
    """Immutable authorized replay horizon: the single source of truth for the
    inclusive [start, end] boundary.  Once bound to a replay it cannot be
    replaced, resized, or removed through ordinary attribute access.

    Slotted: instances expose no ``__dict__``, so the horizon cannot be
    mutated or replaced through ordinary instance-dictionary manipulation.
    Arbitrary in-process code execution (object.__setattr__, ctypes, etc.)
    remains outside this protection boundary and is documented as such.
    """

    __slots__ = ("start_time", "end_time")

    def __init__(self, start_time: datetime, end_time: datetime) -> None:
        object.__setattr__(self, "start_time", require_utc(start_time))
        object.__setattr__(self, "end_time", require_utc(end_time))

    def __setattr__(self, name, value):
        raise AttributeError(f"{name} is immutable after horizon construction")

    def __delattr__(self, name):
        raise AttributeError(f"{name} is immutable after horizon construction")

    def __repr__(self):
        return f"_ReplayHorizon({self.start_time!r}, {self.end_time!r})"


class HistoricalReplay:
    """Strict source-order replay with deterministic source-time scaling.

    The authorized horizon is captured in an immutable _ReplayHorizon value
    at construction and can never be enlarged, shrunk, replaced, or deleted
    through ordinary Python attribute operations afterwards.  Arbitrary
    in-process code execution (object.__setattr__, monkey-patching) remains
    outside this    protection boundary and is documented as such.
    """

    __slots__ = (
        "symbols",
        "speed",
        "normalize_order",
        "records",
        "ticks",
        "original_positions",
        "index",
        "paused",
        "stopped",
        "_horizon",
        "replay_clock",
        "replay_time",
        "rejections",
        "results",
        "_seen_full",
        "_initialized",
        "_frozen",
        "reordered_count",
        "_failed",
        "_failure_reason",
    )

    def __init__(self, ticks, start, end, symbols=None, speed=1, *, normalize_order=False):
        if getattr(self, "_initialized", False):
            raise RuntimeError(
                "HistoricalReplay is initialized exactly once; "
                "reinitialization after construction is not supported"
            )
        if isinstance(speed, bool) or not isinstance(speed, (int, Decimal)) or not Decimal(speed).is_finite() or Decimal(speed) <= 0:
            raise ValueError("speed must be a positive int or Decimal multiplier")
        if type(normalize_order) is not bool:
            raise ValueError("normalize_order must be bool")
        # Authorized replay horizon is mandatory and is validated before any
        # tick is inspected, consistent with build_market_data_engine().
        start_time = require_utc(start)
        end_time = require_utc(end)
        if start_time > end_time:
            raise ValueError("replay start must not exceed end")
        if symbols is None:
            selected_symbols = None
        else:
            if isinstance(symbols, (str, bytes, bytearray, dict)) or not isinstance(symbols, Collection):
                raise ValueError("symbols must be a collection of symbol identifiers")
            raw_symbols = tuple(symbols)
            if not raw_symbols:
                raise ValueError("symbols collection must not be empty")
            if any(type(symbol) is not str or not symbol or symbol.strip() != symbol for symbol in raw_symbols):
                raise ValueError("symbols must contain non-empty identifiers without surrounding whitespace")
            if len(set(raw_symbols)) != len(raw_symbols):
                raise ValueError("duplicate replay symbols are not allowed")
            selected_symbols = tuple(sorted(raw_symbols))
        self.symbols = selected_symbols
        self.speed = Decimal(speed)
        self.normalize_order = bool(normalize_order)
        selected = []
        for ordinal, tick in enumerate(ticks):
            if not isinstance(tick, MarketTick):
                selected.append((ordinal, tick))
                continue
            if require_utc(tick.source_timestamp) < start_time:
                continue
            if require_utc(tick.source_timestamp) > end_time:
                continue
            if selected_symbols is not None and tick.symbol not in selected_symbols:
                continue
            selected.append((ordinal, tick))
        if self.normalize_order:
            input_positions = [ordinal for ordinal, _ in selected]
            def normalization_key(item):
                ordinal, record = item
                if not isinstance(record, MarketTick):
                    return (datetime.min.replace(tzinfo=timezone.utc), "", "", -1, ordinal)
                return (require_utc(record.source_timestamp), record.source, record.symbol,
                        record.source_sequence if record.source_sequence is not None else -1, ordinal)
            ordered = sorted(selected, key=normalization_key)
            output_positions = [ordinal for ordinal, _ in ordered]
            self.reordered_count = sum(before != after for before, after in zip(input_positions, output_positions))
            selected = ordered
        else:
            self.reordered_count = 0
        self.records = tuple(selected)
        self.ticks = tuple(tick for _, tick in self.records)
        self.original_positions = tuple(ordinal for ordinal, _ in self.records)
        self.index = 0
        self.paused = False
        self.stopped = False
        self._horizon = _ReplayHorizon(start_time, end_time)
        self.replay_clock = ReplayClock(start_time, owner=self)
        self.replay_time = self.replay_clock.now()
        self.rejections = []
        self.results = []
        self._seen_full = defaultdict(set)
        self._failed = False
        self._failure_reason = None
        # The horizon is now immutable: block reassignment and deletion of the
        # frozen configuration object, the public/private boundary surfaces,
        # and the freeze/initialization flags themselves.
        self._initialized = True
        self._frozen = True

    _HORIZON_ATTRS = (
        "_horizon",
        "_start_time",
        "_end_time",
        "start_time",
        "end_time",
        "_frozen",
        "_initialized",
        "replay_clock",
        "replay_time",
    )

    def __setattr__(self, name, value):
        # Block reassignment of the authorized horizon (frozen configuration
        # object, public property, or private backing field) after
        # construction, and protect the replay-clock reference and terminal
        # failure state from being cleared or replaced through ordinary
        # attribute operations.  The _frozen flag itself is part of the
        # boundary, so disabling it through ordinary assignment is rejected as
        # well.  Arbitrary in-process code execution (object.__setattr__,
        # monkey-patching) remains outside this boundary and is documented as
        # such.
        if getattr(self, "_frozen", False):
            if name in self._HORIZON_ATTRS:
                raise AttributeError(f"{name} is immutable after replay construction")
            if name == "_failed":
                # Terminal failure is internal state: only _terminal() may bind
                # it (once, to True) via object.__setattr__.  Ordinary
                # assignment or clearing is rejected so a failed replay can
                # never be un-failed through ordinary operations (HIGH-1).
                raise AttributeError("terminal failure state is immutable; cannot set or clear a failed replay")
            if name == "_failure_reason":
                raise AttributeError("terminal failure reason is immutable; only _terminal() may bind it")
        super().__setattr__(name, value)

    def __delattr__(self, name):
        # Deleting protected state would silently weaken the boundary; reject
        # it outright after construction.
        if getattr(self, "_frozen", False):
            if name in self._HORIZON_ATTRS or name in ("_failed", "_failure_reason"):
                raise AttributeError(f"{name} is immutable after replay construction")
        super().__delattr__(name)

    @property
    def start_time(self):
        """Authorized replay start (inclusive). Immutable after construction."""
        return self._horizon.start_time

    @property
    def end_time(self):
        """Authorized replay end (inclusive). Immutable after construction."""
        return self._horizon.end_time

    @property
    def _start_time(self):
        """Authorized replay start (inclusive). Immutable after construction."""
        return self._horizon.start_time

    @property
    def _end_time(self):
        """Authorized replay end (inclusive). Immutable after construction."""
        return self._horizon.end_time

    def _set_clock_time(self, value):
        """Advance the owned virtual clock through its sole authorized writer."""
        if self.replay_clock._owner is not self:
            raise RuntimeError("replay clock ownership does not match this replay")
        if getattr(self, "_failed", False):
            raise RuntimeError("terminal failed state cannot advance the replay clock")
        if self.paused or self.stopped:
            raise RuntimeError("paused or stopped replay cannot advance its clock")
        value = require_utc(value)
        current = self.replay_clock.now()
        if self.replay_time != current:
            raise RuntimeError("replay_time and owned replay clock are inconsistent")
        if value < current:
            raise ValueError("replay clock cannot move backwards")
        if value > self._horizon.end_time:
            raise ValueError("replay time exceeds authorized end boundary")
        # ReplayClock blocks ordinary writes while owned. This sanctioned
        # transition is the only supported mutation path for its clock value.
        object.__setattr__(self.replay_clock, "_now", value)
        object.__setattr__(self, "replay_time", value)
        return value

    def start(self):
        self.paused = False
        self.stopped = False
        return self.progress

    def _commit_consumption(self, ordinal, tick, result, *, stream=None, fingerprint=None):
        """Commit replay accounting as one rollback-capable state transition."""
        results_len = len(self.results)
        rejections_len = len(self.rejections)
        index_before = self.index
        seen_set = self._seen_full.get(stream) if stream is not None else None
        seen_before = fingerprint in seen_set if seen_set is not None else None
        try:
            if not result[0]:
                self.rejections.append(
                    {"position": ordinal, "tick": tick, "reason": result[1]}
                )
            self.results.append(result)
            if seen_set is not None and fingerprint is not None:
                seen_set.add(fingerprint)
            self.index = index_before + 1
        except BaseException as exc:
            # An append/add may mutate and then raise. Restore every replay
            # accounting structure to its pre-operation state before terminal
            # diagnostics are attempted.
            try:
                del self.results[results_len:]
            except BaseException:
                pass
            try:
                del self.rejections[rejections_len:]
            except BaseException:
                pass
            if seen_set is not None and fingerprint is not None and not seen_before:
                try:
                    seen_set.discard(fingerprint)
                except BaseException:
                    pass
            object.__setattr__(self, "index", index_before)
            if not getattr(self, "_failed", False):
                self._terminal(ordinal, tick, "RESULT_RECORDING_EXCEPTION", exc)
            raise

    def _process_one(self, engine):
        # Fail closed: once the replay enters a terminal failed state no
        # further advancement is permitted (prevents ambiguous retry and
        # duplicate processing of a tick that may have partially mutated state).
        if getattr(self, "_failed", False):
            raise RuntimeError(
                "replay is in terminal failed state; no further advancement permitted"
            )
        if self.index >= len(self.records):
            return None
        # Validate clock/horizon consistency before any state-changing
        # operation: the clock must be initialized and cannot already be
        # beyond the authorized end boundary (MEDIUM-1).
        if self.replay_clock is None:
            raise RuntimeError("replay clock is not initialized")
        if self.replay_clock.now() > self._horizon.end_time:
            raise ValueError("replay time exceeds authorized end boundary")
        ordinal, tick = self.records[self.index]
        if not isinstance(tick, MarketTick):
            result = (False, "INVALID_TICK")
            try:
                engine.record_replay_rejection("?", result[1], self.replay_time)
            except BaseException as exc:
                self._terminal(ordinal, tick, "REJECTION_RECORDING_EXCEPTION", exc)
                raise
            self._commit_consumption(ordinal, tick, result)
            return result
        ts = require_utc(tick.source_timestamp)
        # Boundary consistency and per-tick horizon checks happen before any
        # state mutation for this tick.
        if self._horizon.start_time > self._horizon.end_time:
            raise ValueError("replay horizon is inconsistent: start exceeds end")
        if ts < self._horizon.start_time:
            raise ValueError(
                f"tick at {ts} precedes authorized replay start {self._horizon.start_time}"
            )
        if ts > self._horizon.end_time:
            raise ValueError(
                f"tick at {ts} exceeds authorized replay end {self._horizon.end_time}"
            )
        # Advance the replay clock to the tick's source time; the clock never
        # moves backwards.  Replay time is validated against the frozen end
        # boundary before the tick is presented to the engine.
        self._set_clock_time(max(self.replay_clock.now(), ts))
        if self.replay_time > self._horizon.end_time:
            raise ValueError("replay time exceeds authorized end boundary")
        try:
            stream = (tick.source, tick.symbol)
            fingerprint = engine._fingerprint(tick)
            if fingerprint in self._seen_full[stream]:
                result = (False, "DUPLICATE_TICK")
                try:
                    engine.record_replay_rejection(tick.symbol, result[1], self.replay_clock.now())
                except BaseException as exc:
                    self._terminal(ordinal, tick, "REJECTION_RECORDING_EXCEPTION", exc)
                    raise
            else:
                try:
                    result = engine.ingest_replay_tick(tick, self.replay_clock.now())
                except BaseException as exc:
                    self._terminal(ordinal, tick, "ENGINE_EXCEPTION", exc)
                    raise
            # Candle completion is fallible and runs before any replay
            # accounting is committed.
            try:
                if self.replay_clock is not None:
                    engine.complete_replay_candles(self.replay_clock.now())
            except BaseException as exc:
                self._terminal(ordinal, tick, "CANDLE_COMPLETION_EXCEPTION", exc)
                raise
            self._commit_consumption(ordinal, tick, result, stream=stream, fingerprint=fingerprint)
            return result
        except BaseException as exc:
            if not getattr(self, "_failed", False):
                self._terminal(ordinal, tick, "REPLAY_PROCESSING_EXCEPTION", exc)
            raise

    def _terminal(self, ordinal, tick, reason, exc):
        """Record diagnostic evidence and enter the permanent terminal failed state.

        Engine, candle, or result state may already be mutated and cannot be
        rolled back, so the failure is made terminal instead of retried.  The
        original exception remains on the stack for diagnosis.
        """
        if getattr(self, "_failed", False):
            return
        # Establish fail-stop state before best-effort diagnostic writes. A
        # failing result/rejection recorder must never leave progress marked
        # complete or permit the replay to resume.
        object.__setattr__(self, "_failure_reason", reason)
        object.__setattr__(self, "_failed", True)
        rejection_len = len(self.rejections)
        try:
            self.rejections.append(
                {
                    "position": ordinal,
                    "tick": tick,
                    "reason": reason,
                    "error": repr(exc),
                }
            )
        except BaseException:
            try:
                del self.rejections[rejection_len:]
            except BaseException:
                pass
        results_len = len(self.results)
        try:
            self.results.append((False, reason))
        except BaseException:
            try:
                del self.results[results_len:]
            except BaseException:
                pass

    def step(self, engine, now=None):
        """Process one original-order record; `now` is ignored for compatibility."""
        if getattr(self, "_failed", False):
            raise RuntimeError(
                "replay is in terminal failed state; no further advancement permitted"
            )
        if self.paused or self.stopped or self.index >= len(self.records):
            return None
        return self._process_one(engine)

    def advance(self, engine, elapsed_seconds):
        """Advance virtual playback by wall-duration units times the speed multiplier."""
        if getattr(self, "_failed", False):
            raise RuntimeError(
                "replay is in terminal failed state; no further advancement permitted"
            )
        if isinstance(elapsed_seconds, bool):
            raise ValueError("elapsed_seconds must be nonnegative numeric")
        elapsed = Decimal(str(elapsed_seconds))
        if not elapsed.is_finite() or elapsed < 0:
            raise ValueError("elapsed_seconds must be nonnegative numeric")
        if self.paused or self.stopped or self.replay_clock is None:
            return ()
        virtual_microseconds = int((elapsed * self.speed * Decimal(1_000_000)).to_integral_value(rounding=ROUND_FLOOR))
        target = min(self.end_time, self.replay_clock.now() + timedelta(microseconds=virtual_microseconds))
        outcomes = []
        while self.index < len(self.records):
            _, next_tick = self.records[self.index]
            if isinstance(next_tick, MarketTick) and next_tick.source_timestamp > target:
                break
            outcomes.append(self._process_one(engine))
        self._set_clock_time(max(self.replay_clock.now(), target))
        # Explicit runtime invariant: replay_time cannot exceed the authorized
        # end boundary (defense in depth beyond the frozen horizon attributes).
        if self.replay_time > self.end_time:
            raise ValueError("replay time exceeds authorized end boundary")
        # The end-of-step candle completion is fallible; run it while the
        # replay is still consistent and promote any failure to the terminal
        # failed state so it cannot be mistaken for successful processing.
        try:
            engine.complete_replay_candles(self.replay_time)
        except BaseException as exc:
            self._terminal(self.index, None, "CANDLE_COMPLETION_EXCEPTION", exc)
            raise
        return tuple(outcomes)

    @property
    def progress(self):
        total = len(self.records)
        return {
            "processed": self.index,
            "total": total,
            "complete": self.index == total and not self._failed,
            "failed": bool(self._failed),
            "failure_reason": getattr(self, "_failure_reason", None),
            "virtual_time": self.replay_time,
            "rejected": len(self.rejections),
            "reordered": self.reordered_count,
        }

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def stop(self):
        self.stopped = True
