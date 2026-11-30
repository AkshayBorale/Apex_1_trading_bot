"""Fail-fast compatibility checks for the initial Market Data -> INT-001 seam."""
from dataclasses import replace

import pytest

from .conftest import make_pipeline_config


def test_pipeline_requires_mid_price_basis():
    config = make_pipeline_config()
    incompatible = replace(
        config,
        market_data_config=replace(config.market_data_config, price_basis="BID"),
    )
    with pytest.raises(ValueError, match="MID price basis"):
        # dataclasses.replace validates during construction; this line is
        # intentionally unreachable when validation is correctly enforced.
        incompatible


def test_pipeline_requires_m5_history():
    config = make_pipeline_config()
    with pytest.raises(ValueError, match="M5 history"):
        replace(
            config,
            market_data_config=replace(config.market_data_config, require_m5=False),
        )


def test_pipeline_market_data_symbols_must_match():
    config = make_pipeline_config()
    with pytest.raises(ValueError, match="exactly match"):
        replace(
            config,
            symbols=("XAUUSD", "BTCUSD"),
        )
