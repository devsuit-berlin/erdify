"""Annotated Pydantic configuration stays out of inherited model fields."""

from pydantic import BaseModel, ConfigDict


class Record(BaseModel):
    model_config: ConfigDict = ConfigDict(frozen=True)
    id: int


class Invoice(Record):
    total: int
