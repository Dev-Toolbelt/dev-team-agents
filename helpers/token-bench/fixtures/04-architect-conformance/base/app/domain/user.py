from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    id: int
    active: bool
