"""Required external monotonic anchor protocol. No production anchor is supplied."""
from dataclasses import dataclass
from typing import Protocol, Optional


@dataclass(frozen=True)
class AnchorState:
    generation: int
    database_sha256: str


class MonotonicAnchor(Protocol):
    """Must live outside the rollback domain of the evidence database and sidecar."""
    def read(self) -> Optional[AnchorState]: ...
    def initialize(self, database_sha256: str) -> bool: ...
    def advance(self, expected_generation: int, expected_sha256: str, new_sha256: str) -> bool: ...

