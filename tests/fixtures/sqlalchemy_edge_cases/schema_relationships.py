"""A self-reference to core.customer is not a reference to mart.customer."""

from sqlalchemy import Column, ForeignKey, Integer, MetaData, Table
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    metadata = MetaData(schema="core")


class Customer(Base):
    __tablename__ = "customer"

    id: Mapped[int] = mapped_column(primary_key=True)
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("customer.id"))
    # A customer need not have a corresponding row in the mart.
    snapshot: Mapped["Snapshot"] = relationship()


class Snapshot(Base):
    __tablename__ = "customer"
    __table_args__ = {"schema": "mart"}

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("core.customer.id"), unique=True)


class Account:
    pass


class Replica:
    pass


account = Table(
    "account",
    Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("parent_id", ForeignKey("core.account.id")),
    schema="core",
)
replica = Table(
    "account",
    Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("account_id", ForeignKey("core.account.id"), nullable=False),
    schema="mart",
)

Base.registry.map_imperatively(
    Account, account, properties={"replicas": relationship(Replica, back_populates="account")}
)
Base.registry.map_imperatively(
    Replica, replica, properties={"account": relationship(Account, back_populates="replicas")}
)
