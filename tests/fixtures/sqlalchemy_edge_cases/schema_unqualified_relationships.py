"""An unqualified self-reference belongs to the table without a schema (#372)."""

from sqlalchemy import Column, ForeignKey, Integer, Table
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Customer(Base):
    __tablename__ = "customer"

    id: Mapped[int] = mapped_column(primary_key=True)
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("customer.id"))
    snapshot: Mapped["Snapshot"] = relationship()


class Snapshot(Base):
    __tablename__ = "customer"
    __table_args__ = {"schema": "mart"}

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customer.id"), unique=True)


class Account:
    pass


class Replica:
    pass


account = Table(
    "account",
    Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("parent_id", ForeignKey("account.id")),
)
replica = Table(
    "account",
    Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("account_id", ForeignKey("account.id"), nullable=False),
    schema="mart",
)

Base.registry.map_imperatively(Account, account, properties={"replicas": relationship(Replica)})
Base.registry.map_imperatively(Replica, replica)


class Parent(Base):
    __tablename__ = "parent"
    __table_args__ = {"schema": "core"}

    id: Mapped[int] = mapped_column(primary_key=True)
    child: Mapped["Child"] = relationship()


class Child(Base):
    __tablename__ = "child"
    __table_args__ = {"schema": "core"}

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("core.parent.id"), unique=True)
