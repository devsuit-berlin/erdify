"""A dataclass field whose name starts with an underscore is still a field."""

from dataclasses import KW_ONLY, InitVar, dataclass
from typing import ClassVar


@dataclass
class Account:
    id: int
    _balance: int = 0
    _: KW_ONLY
    _seed: InitVar[int] = 0


@dataclass
class Summary(Account):
    # A pseudo-field still hides the inherited field.
    _balance: ClassVar[int] = 0


@dataclass
class Statement:
    _account: Account
