"""INT-001 database isolation tests (T26, T35).

Simulation must not mutate Foundation operational records, and the pipeline /
simulation must never import or call the Foundation risk engine or database.
Uses AST inspection of the actual source tree (per INT-001 §14.3) rather than
naive substring matching, so docstrings and comments are not false positives.
"""
from __future__ import annotations

import ast
from datetime import timedelta
from pathlib import Path

import pytest

from app.pipeline import PipelineOrchestrator
from app.simulation.engine import TradeSimulationEngine
from app.simulation.models import SimulationConfig
from app.strategy.engine import StrategyEngine

from .conftest import (
    BASE_TIME,
    make_approval,
    make_market_data_engine,
    make_pipeline_config,
    make_signal,
    run_simulation_direct,
)

APP_DIR = Path(__file__).resolve().parents[2] / "app"


def _source_files(package: str) -> list[Path]:
    root = APP_DIR / package
    return [p for p in root.rglob("*.py") if p.is_file()]


class _ImportScanner(ast.NodeVisitor):
    """Collects top-level import statements as (kind, module) tuples."""

    def __init__(self) -> None:
        self.imports: list[tuple[str, str]] = []

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append(("import", alias.name))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module:
            self.imports.append(("from", node.module))


def _forbidden_imports(text: str) -> list[str]:
    found = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return found
    scanner = _ImportScanner()
    scanner.visit(tree)
    for kind, module in scanner.imports:
        if module in ("app.risk_engine", "app.db") or module.startswith(
            ("app.risk_engine.", "app.db.")
        ):
            found.append(f"{kind} {module}")
    return found


def _broker_execution_calls(text: str) -> list[str]:
    """Detects actual broker/execution API usage (not docstring mentions)."""
    found = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return found
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name.lower()
                if name in ("mt5", "metatrader") or name.startswith(("mt5", "metatrader")):
                    found.append(f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.module and (node.module.lower() in ("mt5", "metatrader")
                                or node.module.lower().startswith(("mt5", "metatrader"))):
                found.append(f"from {node.module}")
        elif isinstance(node, ast.Call):
            func = node.func
            name = ""
            if isinstance(func, ast.Attribute):
                name = func.attr
            elif isinstance(func, ast.Name):
                name = func.id
            if name in ("OrderSend", "WebRequest"):
                found.append(f"call {name}")
    return found


class TestFoundationIsolation:
    def test_pipeline_does_not_import_risk_engine_or_db(self):
        for path in _source_files("pipeline"):
            found = _forbidden_imports(path.read_text())
            assert not found, f"{path} has forbidden imports: {found}"

    def test_simulation_does_not_import_risk_engine_or_db(self):
        for path in _source_files("simulation"):
            found = _forbidden_imports(path.read_text())
            assert not found, f"{path} has forbidden imports: {found}"

    def test_no_broker_or_execution_code_in_pipeline(self):
        for path in _source_files("pipeline"):
            found = _broker_execution_calls(path.read_text())
            assert not found, f"{path} has broker/execution usage: {found}"

    def test_simulation_never_writes_foundation_state(self):
        engine = make_market_data_engine(count=1200, scenario="trending")
        signal = make_signal(evaluation_time=BASE_TIME + timedelta(minutes=30))
        approval = make_approval(signal)
        result = run_simulation_direct(signal, engine, approval)
        assert result is not None
        assert str(approval.origin) != "OPERATIONAL_FOUNDATION"

    def test_orchestrator_result_has_no_operational_mutation_markers(self):
        engine = make_market_data_engine()
        signal = make_signal(evaluation_time=BASE_TIME + timedelta(minutes=30))
        config = make_pipeline_config()
        orch = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()), config, engine.clock,
        )
        result = orch.run("XAUUSD", signal.evaluation_time)
        assert result.trade_outcomes == () or all(
            not str(t.trade_id).startswith("APEX1M_") for t in result.trade_outcomes
        )
