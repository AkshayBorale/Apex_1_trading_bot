"""Opportunity discovery: scanning, generation, scoring, ranking, dedupe."""
from .candidate_generator import CandidateGenerator, GenerationResult
from .candidate_ranker import (
    rank_candidates,
    score_candidate,
    select_candidates,
)
from .deduplicator import DedupeResult, Deduplicator
from .scanner import OpportunityScanner
from .watchlist import Watchlist, WatchlistEntry

__all__ = [
    "CandidateGenerator", "DedupeResult", "Deduplicator", "GenerationResult",
    "OpportunityScanner", "Watchlist", "WatchlistEntry", "rank_candidates",
    "score_candidate", "select_candidates",
]
