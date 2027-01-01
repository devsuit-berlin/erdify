"""Class members of a Pydantic model that are not fields."""

from typing import Annotated, ClassVar

from pydantic import BaseModel, ConfigDict, PrivateAttr, computed_field


class Order(BaseModel):
    model_config = ConfigDict(frozen=True)

    registry: ClassVar[dict[str, int]] = {}
    version: 'Annotated[ClassVar[int], "version"]' = 1
    _cache: dict[str, int] = PrivateAttr(default_factory=dict)
    _secret: int = 0

    id: Annotated[int, "ClassVar"]
    amount: float

    @computed_field
    @property
    def doubled(self) -> float:
        return self.amount * 2

    @property
    def label(self) -> str:
        return f"#{self.id}"

    def total(self) -> float:
        return self.amount


class Shadowed(Order):
    # A class variable redeclaring an inherited field removes it.
    amount: ClassVar[float] = 1.0


class Grand(Shadowed):
    extra: int = 0


class Mixin:
    id: ClassVar[int] = 0


class MixedFirst(Mixin, Order):
    # The mixin's class variable comes first in the MRO: id is no field.
    pass
