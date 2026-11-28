"""Signal generation and independent validation."""
from .signal_generator import build_signal
from .signal_models import ScoreComponent, StrategySignal, make_signal_id
from .signal_validator import validate_signal

__all__ = ["ScoreComponent", "StrategySignal", "build_signal", "make_signal_id",
           "validate_signal"]
