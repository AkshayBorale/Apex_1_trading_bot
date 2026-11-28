# Scenario traceability

Each row maps an independent ID to its single intended threat, typed fixture, validator, and test. Positive cases mean only `ACCEPT_FOR_SYNTHETIC_TEST`.

| ID | Intended threat / fixture change | Validator | Test |
|---|---|---|---|
| B15 | Fresh BTC and stale ETH snapshots coexist; only ETH age is invalid | `validate_freshness` | `tests/test_scenarios.py::test_B15_fresh_btc_does_not_mask_stale_eth` |
| B33 | Write seq 1, restart, accept seq 2, restart, then replay seq 1 | `accept_record` + JSON store | `::test_B33_restart_accepts_higher_then_rejects_replayed_lower_sequence` |
| C02 | Valid reservation, complete empty streams and replay state; only caller reference is fabricated | `reconcile` | `::test_C02_only_fabricated_reference_is_rejected` |
| D04 | Valid account/server, allowed transition, fresh sequenced evidence; caller date alone differs | `validate_rollover` | `::test_D04_caller_date_cannot_override_valid_rollover` |
| E08 | Valid account snapshot and complete positions; caller float alone differs from derived float | `validate_drawdown` | `::test_E08_caller_floating_value_cannot_override_derived_value` |
| H12 | Synthetic DB and key are both replaced and local MAC recomputed | `broker_origin_decision` | `::test_H12_replacing_db_and_key_does_not_establish_origin` |
| HED01 | Only Magic 2002 on target | `classify_positions` | `::test_HED01_hedging_apex_only_is_owned` |
| HED02 | Only Magic 1001 on target | `classify_positions` | `::test_HED02_hedging_magic_1001_target_is_foreign_not_apex` |
| HED03 | Only Magic 0 on target | `classify_positions` | `::test_HED03_hedging_magic_zero_target_is_foreign_not_apex` |
| HED04 | Foreign Magic 1001 only on another symbol | `classify_positions` | `::test_HED04_hedging_foreign_other_symbol_does_not_block` |
| NET01 | Magic 1001 only on target symbol | `classify_positions` | `::test_NET01_netting_magic_1001_target_rejects` |
| NET02 | Magic 0 only on target symbol | `classify_positions` | `::test_NET02_netting_magic_zero_target_rejects` |
| NET03 | Foreign position only on another symbol | `classify_positions` | `::test_NET03_netting_foreign_other_symbol_does_not_reject_target` |
| HED05 | Target position has missing magic metadata | `classify_positions` | `::test_HED05_missing_ownership_metadata_rejects` |
| COST01 | Same commission component ID and provenance included twice | `validate_costs` | `::test_cost_same_commission_twice_rejects_by_component_identity` |
| COST02 | Same swap component ID and provenance included twice | `validate_costs` | `::test_cost_same_swap_twice_rejects_by_component_identity` |
| COST03 | Spread marked already included in execution price | `validate_costs` | `test_costs_enforce_identity_without_rejecting_equal_amounts` |
| COST04 | Slippage marked already included in execution price | `validate_costs` | `::test_slippage_already_in_execution_price_is_not_double_counted` |
| SEQ01 | Same seq with changed payload hash | `accept_record` | `::test_sequence_same_sequence_different_hash_rejects_conflict` |
| SEQ02 | Duplicate evidence ID and same sequence | `accept_record` | `::test_sequence_duplicate_id_and_cross_account_state_reject` |
| SEQ03 | Sequence state belongs to another account | `accept_record` | `::test_sequence_duplicate_id_and_cross_account_state_reject` |
| SEQ04 | State disappears after restart | `accept_record` | `::test_sequence_missing_state_after_restart_and_old_backup_reject` |
| SEQ05 | Recovery points to an older backup | `accept_record` | `::test_sequence_missing_state_after_restart_and_old_backup_reject` |

Other focused tests cover missing/duplicate completeness pages, requested/returned ranges, markers, reservation matches and account/server identity, rollover transition and replay, cost ID equality with equal numeric amounts, FX conversion, stale/future evidence, drawdown threshold, and incomplete position capture. They each call the relevant validator and assert the rejection outcome.

The existing design does not define broker-authenticated position ownership metadata or actual broker pagination semantics. This package tests fail-closed synthetic contracts and does not infer execution behavior beyond the stated hedging/netting distinction.
