"""Trace rendering for review and persistence."""
from __future__ import annotations

from typing import Dict, List

from ..models import Candidate, DecisionTrace, ScanResult


def trace_to_dict(trace: DecisionTrace) -> Dict:
    return {
        "symbol": trace.symbol,
        "evaluation_time": trace.evaluation_time.isoformat(),
        "strategy": trace.strategy.value if trace.strategy else None,
        "passed": list(trace.passed_codes),
        "failed": list(trace.failed_codes),
        "rejection_reasons": [reason.value for reason in trace.rejection_reasons],
        "notes": list(trace.notes),
        "evidence": [
            {
                "code": item.code,
                "requirement": item.requirement.value,
                "outcome": item.outcome.value,
                "detail": item.detail,
            }
            for item in trace.evidence
        ],
    }


def format_trace(trace: DecisionTrace) -> str:
    lines: List[str] = [
        f"{trace.symbol} @ {trace.evaluation_time.isoformat()} "
        f"[{trace.strategy.value if trace.strategy else 'NO_STRATEGY'}]"
    ]
    for item in trace.evidence:
        lines.append(f"  {item.outcome.value:<8} {item.requirement.value:<13} {item.code} {item.detail}")
    if trace.rejection_reasons:
        lines.append("  REJECTED: " + ", ".join(reason.value for reason in trace.rejection_reasons))
    else:
        lines.append("  no rejection at strategy layer")
    return "\n".join(lines)


def scan_to_dict(result: ScanResult) -> Dict:
    return {
        "symbol": result.symbol,
        "evaluation_time": result.evaluation_time.isoformat(),
        "regime": result.regime.regime.value,
        "regime_confidence": str(result.regime.confidence),
        "volatility": result.regime.volatility.classification.value,
        "no_trade": result.no_trade,
        "no_trade_reasons": [reason.value for reason in result.no_trade_reasons],
        "selected": [candidate.candidate_id for candidate in result.selected],
        "candidates": [
            {
                "candidate_id": item.candidate_id,
                "strategy": item.strategy.value,
                "direction": item.direction.value,
                "status": item.status.value,
                "grade": item.quality_grade.value,
                "score": str(item.quality_score),
                "gross_rr": str(item.reward_risk_ratio),
                "net_rr": str(item.net_reward_risk_ratio),
                "entry": str(item.entry_reference),
                "stop": str(item.stop_loss),
                "target": str(item.take_profit),
                "rejection_reasons": [reason.value for reason in item.rejection_reasons],
            }
            for item in result.candidates
        ],
        "traces": [trace_to_dict(trace) for trace in result.traces],
    }


__all__ = ["format_trace", "scan_to_dict", "trace_to_dict"]
