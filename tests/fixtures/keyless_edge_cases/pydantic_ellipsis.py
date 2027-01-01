"""A required Pydantic field can still admit None and be inherited."""

from pydantic import BaseModel, Field


class Item(BaseModel):
    code: str = ...
    amount: int = Field(...)


class Order(Item):
    note: str | None = Field(default=...)
    label: str = "Ellipsis"
