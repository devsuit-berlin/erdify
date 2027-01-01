---
description: "How erdify detects SQLModel, SQLAlchemy 2.0, Django, Pydantic and dataclass models, side by side, with a worked example."
---

# Frameworks Overview

erdify recognizes five Python model frameworks from source and renders them into
the same ERD format. This page shows the five frameworks side by side, how each
is detected, and a worked example with the generated PlantUML. For Django-specific
parsing details see [Django ORM](django.md).

erdify also supports SQL DDL files (`.sql`) via the optional `erdify[sql]` extra —
see [SQL DDL](sql.md) for details. For a dbt project it reads
`target/manifest.json`, see [dbt Projects](dbt.md). Both work for
[Snowflake](snowflake.md).

The framework versions erdify follows, and which of them CI checks, are listed
under [Supported framework versions](../installation.md#supported-framework-versions).

## One Schema, Five Frameworks

The snippets below all describe the **same** `User` / `Order` schema — only the
syntax differs. Each one produces the **identical** diagram:

![The same User/Order schema in SQLModel, SQLAlchemy, Django, Pydantic and dataclasses, all producing one ERD](../examples/frameworks.png "Five frameworks, one diagram")

!!! info

    The SQLModel, SQLAlchemy and Django versions declare keys explicitly (Django
    via its implicit `id` and `ForeignKey`). Pydantic and dataclasses have no key
    concept, so they are rendered with [`--infer-keys`](../usage/filtering.md)
    (`id` → PK, `<x>_id` → FK) to match. The runnable sources live in
    [`docs/examples/`](https://github.com/devsuit-berlin/erdify/tree/main/docs/examples).

<table>
<tr><th>SQLModel</th><th>SQLAlchemy 2.0</th></tr>
<tr><td markdown="1">

```python
from sqlmodel import (
    Field, Relationship, SQLModel,
)


class User(SQLModel, table=True):
    __tablename__: str = "user"
    id: int = Field(primary_key=True)
    name: str
    email: str
    orders: list["Order"] = Relationship(
        back_populates="user")


class Order(SQLModel, table=True):
    __tablename__: str = "order"
    id: int = Field(primary_key=True)
    user_id: int = Field(
        foreign_key="user.id")
    total: float
    user: "User" = Relationship(
        back_populates="orders")
```

</td><td markdown="1">

```python
from sqlalchemy import ForeignKey
from sqlalchemy.orm import (
    DeclarativeBase, Mapped,
    mapped_column, relationship,
)


class Base(DeclarativeBase): ...


class User(Base):
    __tablename__ = "user"
    id: Mapped[int] = mapped_column(
        primary_key=True)
    name: Mapped[str] = mapped_column()
    email: Mapped[str] = mapped_column()
    orders: Mapped[list["Order"]] = (
        relationship(back_populates="user"))


class Order(Base):
    __tablename__ = "order"
    id: Mapped[int] = mapped_column(
        primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.id"))
    total: Mapped[float] = mapped_column()
    user: Mapped["User"] = relationship(
        back_populates="orders")
```

</td></tr>
<tr><th>Pydantic <code>--infer-keys</code></th><th>Dataclass <code>--infer-keys</code></th></tr>
<tr><td markdown="1">

```python
from pydantic import BaseModel


class User(BaseModel):
    id: int
    name: str
    email: str
    orders: list["Order"] = []


class Order(BaseModel):
    id: int
    user_id: int
    total: float
    user: "User"
```

</td><td markdown="1">

```python
from dataclasses import dataclass, field


@dataclass
class User:
    id: int
    name: str
    email: str
    orders: list["Order"] = field(
        default_factory=list)


@dataclass
class Order:
    id: int
    user_id: int
    total: float
    user: "User" = None
```

</td></tr>
<tr><th colspan="2">Django ORM</th></tr>
<tr><td colspan="2" markdown="1">

```python
from django.db import models


class User(models.Model):       # implicit `id` PK; CharField/EmailField -> str
    name = models.CharField(max_length=100)
    email = models.EmailField()

    class Meta:
        db_table = "user"


class Order(models.Model):
    user = models.ForeignKey(    # -> user_id : int foreign key column
        User, on_delete=models.CASCADE)
    total = models.FloatField()  # -> float

    class Meta:
        db_table = "order"
```

</td></tr>
</table>

### How each framework is detected & parsed

| Framework | Detected by | Keys | Relationships |
| --------- | ----------- | ---- | ------------- |
| SQLModel | `table=True` | `Field(primary_key=…, foreign_key=…)` | `Relationship()`; `back_populates=` pairs both sides |
| SQLAlchemy 2.0 | `__tablename__` + `Mapped[...]` members (also qualified, `orm.Mapped[...]`, and `WriteOnlyMapped` / `DynamicMapped`), under `DeclarativeBase`, `declarative_base()` or `@registry.mapped`; `__table__ = Table(...)`; `registry.map_imperatively()`; module-level Core `Table(...)` | `mapped_column(primary_key=…)`, `ForeignKey(...)` | `relationship()` (lowercase), also in `map_imperatively(properties=...)`; `back_populates=` pairs both sides |
| Django ORM | `models.Model` subclass | `primary_key=True` or implicit `id`, `ForeignKey`/`OneToOneField` | `ForeignKey` (N:1), `OneToOneField` (1:1), `ManyToManyField` (M:N, incl. `through=`) |
| Pydantic | `BaseModel` subclass (incl. transitive) | `--infer-keys` only | nested model refs (`user: User`, optional `user: User \| None` / `Optional[User]` / `Union[User, None]`, collections such as `list["Order"]` / `set[...]` / `tuple[X, ...]`, also inside `Annotated[...]`) |
| Dataclass | `@dataclass` decorator | `--infer-keys` only | nested model refs |

!!! info

    Mixins / abstract bases (e.g. a SQLAlchemy mixin without `__tablename__`, or a
    Django `class Meta: abstract = True` base) are not drawn as tables, but their
    columns are inherited into concrete entities. In Django only abstract models
    pass fields on: a plain mixin that isn't a `models.Model` adds none; likewise only
    `@dataclass` bases pass fields on to a dataclass. A Django model subclassing a
    *concrete* model is the exception: it gets its own table linked 1:1 to the
    parent ([multi-table inheritance](django.md#inheritance)). SQLAlchemy works the
    same way for a subclass of a mapped class: with a `__tablename__` of its own
    (joined-table inheritance) it gets only its own columns, and without one
    (or with `__tablename__ = None`: single-table inheritance) it is not drawn
    and its columns are added to the parent's table. An attribute declared in
    more than one base resolves like Python's MRO: the class body wins, then the
    first base that declares it. Django resolves it as its `ModelBase` builds
    the model: the class body wins, then, along the MRO, the first copy a
    direct abstract base passes on, unless a class earlier in the MRO already
    binds the name ([Django inheritance](django.md#inheritance)). Pydantic and
    dataclasses merge the fields of every class in reverse MRO order, each
    class's own merged set: in `Post(Left, Right)` a field that `Left` merely
    inherits from a shared base still wins over `Right`'s redeclaration, as
    `Model.model_fields` and `dataclasses.fields()` report it. A plain
    (undecorated) mixin's annotations are not dataclass fields; in Pydantic they
    are, unless a model base declares the field, even one later in the MRO
    (but where the mixin also gives it a default, the first annotation along
    the MRO is the field, as in Pydantic).
    `ClassVar` and `InitVar` members are not fields, nor is a dataclass's
    `KW_ONLY` sentinel (which hides no inherited field). In a dataclass, a
    `ClassVar` / `InitVar` redeclaring a field hides it in every subclass; in
    Pydantic, the annotation found first along the MRO decides whether a name
    is a class variable. Pydantic recognises `Annotated[ClassVar[int], "version"]`
    as a class variable, while a dataclass treats it as a field.
    In SQLAlchemy, a mapped parent's column also
    wins over an annotation-only mixin attribute (`x: Mapped[str]`, no value)
    of its subclass, as in SQLAlchemy.

SQL DDL (`.sql` files parsed via sqlglot) uses a separate file-based detection
mechanism and is not listed in the AST-detection table above. See [SQL DDL](sql.md).
A dbt project is read only when its `manifest.json` is named as the input.

## Worked example

Given these SQLModel definitions:

```python
from enum import Enum
from sqlmodel import SQLModel, Field, Relationship

class UserRole(Enum):
    ADMIN = "admin"
    USER = "user"

class User(SQLModel, table=True):
    __tablename__: str = "user"

    id: int = Field(primary_key=True)
    name: str
    email: str = Field(index=True)
    role: UserRole = Field(default=UserRole.USER)

    orders: list["Order"] = Relationship(back_populates="user")

class Order(SQLModel, table=True):
    __tablename__: str = "order"

    id: int = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id")
    total: float

    user: "User" = Relationship(back_populates="orders")
```

The tool generates:

![Example ERD Image](../examples/example_erd.png "Example ERD Image")

with following code:

```plantuml
@startuml Database ERD
!define Table(name,desc) class name as "desc" << (T,#FFAAAA) >>
!define primary_key(x) <b><color:#b8861b><&key></color> x</b>
!define foreign_key(x) <color:#aaaaaa><&key></color> x
!define column(x) <color:#efefef><&media-record></color> x

skinparam linetype ortho
skinparam roundcorner 5
skinparam class {
    BackgroundColor White
    ArrowColor Gray
    BorderColor Gray
}

' Enums

enum UserRole << (E,#FFCC00) >> {
  ADMIN
  USER
}

' Entities

entity "user" as User {
  primary_key(id) : int
  column(name) : str
  column(email) : str
  column(role) : UserRole = USER
}

entity "order" as Order {
  primary_key(id) : int
  foreign_key(user_id) : int
  column(total) : float
}

' Relationships

Order }o--|| User : "user_id"

@enduml
```
