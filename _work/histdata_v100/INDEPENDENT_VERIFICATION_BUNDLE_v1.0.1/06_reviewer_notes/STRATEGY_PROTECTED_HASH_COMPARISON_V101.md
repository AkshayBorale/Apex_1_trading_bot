# APEX-1M Strategy Engine — Protected File Hash Comparison (v1.0.0 → v1.0.1)

Baseline captured before any v1.0.1 edit; current values re-hashed after the
final code state. Every file is **byte-identical**. The same 13 hashes are
asserted by `tests/strategy/test_safety_boundaries.py`.

| File | SHA-256 (baseline = current) | Status |
|---|---|---|
| `app/config.py` | `9aaa7aaa48e49374da8ff152e30b426750674f29ae350745165d8464c359ff1f` | UNCHANGED |
| `app/models.py` | `c52d062805c0acafea68aa659bafc114a1c6801fc7f17b307be06405d8f5c9d2` | UNCHANGED |
| `app/db.py` | `dd736483106f3efbd511a4e89bf26927dea39f163be4aa42e2cbf3fbd3d6bd7c` | UNCHANGED |
| `app/risk_engine.py` | `990d240df07f0e84743d391f4f7437ceaac735639a323dde5e135b67ebf3b550` | UNCHANGED |
| `app/symbol_validator.py` | `2b04d70f384fe1be6dfc81360b3f06260aabc8219282f59300084a78f0d71089` | UNCHANGED |
| `app/market_data/__init__.py` | `5fd5c81a44318bd5101efebee2cfacccf2a7984abfdcdf598bdcea312c242f05` | UNCHANGED |
| `app/market_data/clock.py` | `f81ea613accd7683ee00f200d02bfa9bc85246ec6a7f35167ad8ec48d33289cf` | UNCHANGED |
| `app/market_data/config.py` | `e97e24cc29d78c7334136ac8e5731e86344623c9decc1449a19538c65ca79c87` | UNCHANGED |
| `app/market_data/engine.py` | `8ef6151f63533dd2bab731c4e24a5199507750965bb63e93ffa3188cc3cc62bf` | UNCHANGED |
| `app/market_data/models.py` | `ae3dc40e1bc112514c4e03d5c2a7efc4f898cfe044a7888d9cebb4c90182bf14` | UNCHANGED |
| `app/market_data/providers.py` | `177573aeffbdd77abd31cf0952f4fb7a74020df382574f79b5dd0d6c0c94aae4` | UNCHANGED |
| `app/market_data/repository.py` | `2fe027ca9ae4131e0964a812a31477ada104dc721af58063da234068727f1d78` | UNCHANGED |
| `app/market_data/validation.py` | `f89071695468302c230970800da4cb691509633bf0987f0d5b876e85a735b522` | UNCHANGED |

No protected hash was updated to legitimise a change. The risk engine, capital
constants, models, database layer, symbol validator, trust harness and the
whole Market Data Foundation package are untouched. No execution, broker or
network code was introduced; `tools/static_audit.py` passes.

Pre-existing unrelated working-tree entries were also left untouched:
`.DS_Store` (modified before this milestone) and
`APEX-1M-Foundation-Remediated-v0.3.0.zip` (deleted before this milestone).
