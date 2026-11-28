# Market Data configuration

`MarketDataConfig` is frozen. It defensively copies a list/tuple of symbols to a tuple. Symbols must be unique, non-empty strings without surrounding whitespace. Matching is exact and case-sensitive; configuration does not trim, uppercase or otherwise normalize a symbol.

| Field | Type and unit | Valid range / behavior |
|---|---|---|
| `symbols` | tuple/list of strings | non-empty, unique, exact case |
| `tick_stale_seconds` | exact `int`, seconds | greater than 0 |
| `candle_stale_seconds` | exact `int`, seconds | greater than 0 |
| `gap_seconds` | exact `int`, seconds | greater than 0 |
| `clock_skew_seconds` | exact `int`, seconds | 0 or greater |
| `retention_days` | exact `int`, days | 0 or greater; 0 retains current observations only |
| `price_basis` | string | `BID`, `ASK`, `MID` |
| `spread_warning_ticks` | finite `Decimal`, ticks | 0 or greater |
| `spread_reject_ticks` | finite `Decimal`, ticks | at least the warning threshold |
| `duplicate_policy` | string | currently only `REJECT` |
| `require_m5` | exact `bool` | controls healthy-quality requirement |

`bool` is rejected for integer fields. Float thresholds are rejected; spread thresholds must be exact Decimals. Freshness/gap and skew units are seconds. Spread comparisons use tick count; display points are `10^-digits` from metadata.

`MarketDataEngine(config, clock=...)` accepts a shared `Clock` object with `now()` or a deterministic callable used by tests. The default is `SystemClock`, aware UTC host time. Live public evaluation methods take no caller time. Replay speed is a positive `int` or finite positive `Decimal` multiplier; `advance(elapsed_seconds)` multiplies source-time advancement by speed without sleeping. Strict source-order replay is the default; normalization must be explicitly requested and is reported.

`CSVMarketDataProvider` uses an injected `Clock` or callable, nonnegative integer skew, an optional immutable symbol allowlist and a copied column map. `load(replay_clock=...)` is explicitly replay/import test scope. No credentials or external provider settings are accepted.

## Live API and snapshot integrity additions

Live calls always use the engine clock, including legacy compatibility names. Caller time on `quality`, `snapshot`, `spread`, or `complete_candles` raises `ValueError`; explicit replay time is available only on the corresponding `*_at_replay_time` or replay-completion method. The engine passes `require_m5`, tick/candle freshness seconds, and spread tick thresholds into `MarketSnapshot`, which checks component identity, completeness, timestamps, prices, quality evidence and provenance before exposing strategy eligibility.
