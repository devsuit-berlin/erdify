"""Inherited members resolve like Python's MRO (#228).

Each test parses real model source, so it covers the base-class merge in the
parser and, where relevant, the edges the generator draws from it.
"""

import time
from pathlib import Path

from erdify.generator import generate_mermaid
from erdify.parser import parse_models_directory


def _app(tmp_path: Path) -> Path:
    """A Django app package named ``app``: default table names are ``app_<model>``."""
    app = tmp_path / "app"
    app.mkdir(exist_ok=True)
    return app


def _parse(tmp_path: Path, source: str) -> dict:
    (_app(tmp_path) / "models.py").write_text(source)
    entities, _ = parse_models_directory(tmp_path / "app")
    return entities


def _field(entities: dict, entity: str, name: str):
    return next(f for f in entities[entity].fields if f.name == name)


DJANGO_DIAMOND = """
from django.db import models


class Account(models.Model):
    pass


class Other(models.Model):
    pass


class Root(models.Model):
    owner = models.OneToOneField(Account, on_delete=models.CASCADE)

    class Meta:
        abstract = True


class Left(Root):
    class Meta:
        abstract = True


class Right(Root):
    owner = models.OneToOneField(Other, on_delete=models.CASCADE, primary_key=True)

    class Meta:
        abstract = True


class Settings(Left, Right):
    pass
"""


class TestDiamond:
    """A sibling base's redeclaration replaces what the shared root declared.

    Except in Django, which keeps the first copy it inherits (#272), and in
    Pydantic and dataclasses, which merge the bases' fields (#267).
    """

    def test_django_keeps_the_first_copy(self, tmp_path: Path):
        """``Left`` already copied ``Root.owner``, so ``Right.owner`` is never applied."""
        entities = _parse(tmp_path, DJANGO_DIAMOND)
        settings = entities["Settings"]
        assert [f.name for f in settings.fields] == ["id", "owner_id"]
        assert settings.relationships == []
        owner = _field(entities, "Settings", "owner_id")
        assert not owner.is_primary_key and owner.is_unique
        assert owner.foreign_table == "app_account.id"

    def test_django_single_edge(self, tmp_path: Path):
        out = generate_mermaid(_parse(tmp_path, DJANGO_DIAMOND))
        assert 'Settings |o--|| Account : "owner_id"' in out
        assert "Other :" not in out

    def test_pydantic_keeps_the_first_base_s_inherited_field(self, tmp_path: Path):
        """Pydantic merges ``Left.model_fields`` last: its ``user`` from ``Root`` wins."""
        src = """
from pydantic import BaseModel


class User(BaseModel):
    id: int


class Root(BaseModel):
    user: User


class Left(Root):
    pass


class Right(Root):
    user: int


class Post(Left, Right):
    id: int
"""
        post = _parse(tmp_path, src)["Post"]
        assert post.relationships == [("User", "one", "user")]
        assert [f.name for f in post.fields] == ["id"]


class TestBasePrecedence:
    """The first base in the MRO wins, as in Python."""

    def test_django(self, tmp_path: Path):
        src = """
from django.db import models


class Left(models.Model):
    name = models.CharField(max_length=10)

    class Meta:
        abstract = True


class Right(models.Model):
    name = models.IntegerField()

    class Meta:
        abstract = True


class Child(Left, Right):
    pass
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Child", "name").type_str == "str"

    def test_sqlmodel_mixins(self, tmp_path: Path):
        src = """
from sqlmodel import Field, SQLModel


class LeftMixin:
    code: str


class RightMixin:
    code: int


class Item(LeftMixin, RightMixin, SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Item", "code").type_str == "str"

    def test_class_body_still_wins(self, tmp_path: Path):
        src = """
from sqlmodel import Field, SQLModel


class LeftMixin:
    code: str


class Item(LeftMixin, SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    code: bytes
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Item", "code").type_str == "bytes"

    def test_explicit_column_name_follows_mro(self, tmp_path: Path):
        """A constraint matches the DB name of the base that wins (#221)."""
        src = """
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class LeftMixin:
    code: Mapped[str] = mapped_column("left_code")


class RightMixin:
    code: Mapped[str] = mapped_column("right_code")


class Item(LeftMixin, RightMixin, Base):
    __tablename__ = "item"
    __table_args__ = (UniqueConstraint("left_code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Item", "left_code").is_unique
        assert "right_code" not in [f.name for f in entities["Item"].fields]


class TestFieldOrder:
    """Resolving by MRO must not reorder fields."""

    def test_diamond_order_is_unchanged(self, tmp_path: Path):
        src = """
from sqlmodel import Field, SQLModel


class Root:
    id: int | None = Field(default=None, primary_key=True)
    root: str


class Left(Root):
    left: str


class Right(Root):
    right: str
    root: int


class Item(Left, Right, SQLModel, table=True):
    own: str
"""
        entities = _parse(tmp_path, src)
        assert [f.name for f in entities["Item"].fields] == ["id", "root", "left", "right", "own"]
        # Right precedes Root in the MRO, so its redeclaration wins.
        assert _field(entities, "Item", "root").type_str == "int"


class TestInconsistentHierarchy:
    """A hierarchy without a valid MRO still parses (Python itself rejects it)."""

    def test_falls_back_without_crashing(self, tmp_path: Path):
        src = """
from sqlmodel import Field, SQLModel


class A:
    a: str


class B:
    b: str


class X(A, B):
    pass


class Y(B, A):
    pass


class Item(X, Y, SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
"""
        entities = _parse(tmp_path, src)
        assert {f.name for f in entities["Item"].fields} == {"id", "a", "b"}

    def test_self_named_base(self, tmp_path: Path):
        """``class Item(Item)`` extends the earlier ``Item`` and inherits its fields (#300)."""
        src = """
from sqlmodel import Field, SQLModel


class Item(SQLModel):
    name: str


class Item(Item, SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
"""
        entities = _parse(tmp_path, src)
        assert list(entities) == ["Item"]
        assert [f.name for f in entities["Item"].fields] == ["name", "id"]

    def test_chain_of_namesakes(self, tmp_path: Path):
        """Each redefinition extends the one before it."""
        src = """
from pydantic import BaseModel


class Item(BaseModel):
    a: str


class Item(Item):
    b: str


class Item(Item):
    c: str
"""
        entities = _parse(tmp_path, src)
        assert list(entities) == ["Item"]
        assert [f.name for f in entities["Item"].fields] == ["a", "b", "c"]

    def test_namesake_from_another_file(self, tmp_path: Path):
        """``from .base import Item`` then ``class Item(Item)`` in the next file."""
        (tmp_path / "a").mkdir()
        (tmp_path / "a" / "models.py").write_text(
            "from pydantic import BaseModel\n\n\nclass Item(BaseModel):\n    name: str\n",
            encoding="utf-8",
        )
        (tmp_path / "b").mkdir()
        (tmp_path / "b" / "models.py").write_text(
            "from a.models import Item\n\n\nclass Item(Item):\n    id: int\n",
            encoding="utf-8",
        )
        entities, _ = parse_models_directory(tmp_path)
        assert [f.name for f in entities["Item"].fields] == ["name", "id"]

    def test_namesake_from_a_later_file(self, tmp_path: Path):
        """The extending class is discovered before the file that defines its base."""
        (tmp_path / "app").mkdir()
        (tmp_path / "app" / "models.py").write_text(
            "from core.models import Item\n\n\nclass Item(Item):\n    id: int\n",
            encoding="utf-8",
        )
        (tmp_path / "core").mkdir()
        (tmp_path / "core" / "models.py").write_text(
            "from pydantic import BaseModel\n\n\nclass Item(BaseModel):\n    name: str\n",
            encoding="utf-8",
        )
        entities, _ = parse_models_directory(tmp_path)
        assert list(entities) == ["Item"]
        assert [f.name for f in entities["Item"].fields] == ["name", "id"]


class TestOrderWhenKindChanges:
    def test_column_keeps_its_position(self, tmp_path: Path):
        """An attribute that is a column in one base and a reference in another."""
        src = """
from pydantic import BaseModel


class Addon(BaseModel):
    id: int


class A(BaseModel):
    x: int
    y: int


class B(BaseModel):
    x: Addon


class C(A, B):
    z: int
"""
        c = _parse(tmp_path, src)["C"]
        assert [f.name for f in c.fields] == ["x", "y", "z"]
        assert c.relationships == []


class TestDjangoFieldRemoval:
    def test_none_removes_inherited_field(self, tmp_path: Path):
        """``owner = None`` removes a field inherited from an abstract base."""
        src = """
from django.db import models


class Tag(models.Model):
    pass


class Base(models.Model):
    owner = models.ForeignKey(Tag, on_delete=models.CASCADE)
    note = models.CharField(max_length=10)

    class Meta:
        abstract = True


class Item(Base):
    owner = None
"""
        entities = _parse(tmp_path, src)
        assert [f.name for f in entities["Item"].fields] == ["id", "note"]
        out = generate_mermaid(entities)
        assert not any(
            line.strip().startswith("Item ") and "Tag :" in line for line in out.splitlines()
        )

    def test_annotated_field_override(self, tmp_path: Path):
        """Only an annotation with a value replaces an abstract base's field."""
        src = """
from django.db import models


class Base(models.Model):
    code = models.IntegerField()
    label: models.TextField = models.TextField(null=True)
    obsolete = models.IntegerField()

    class Meta:
        abstract = True


class Item(Base):
    code: models.IntegerField = models.IntegerField(unique=True)
    label: models.TextField
    obsolete: None = None
"""
        fields = {f.name: f for f in _parse(tmp_path, src)["Item"].fields}
        assert set(fields) == {"id", "code", "label"}
        assert fields["code"].is_unique
        assert fields["label"].is_nullable


class TestDeepDiamonds:
    def test_stacked_diamonds_parse_quickly(self, tmp_path: Path):
        """The MRO is memoized; stacked diamonds must not blow up exponentially.

        Memoized, this takes milliseconds; unmemoized, 29 stacked diamonds take on
        the order of 2**29 steps. The bound leaves ample room for slow runners.
        """
        lines = [
            "from pydantic import BaseModel",
            "",
            "",
            "class L0(BaseModel):",
            "    f0: int",
            "",
        ]
        for i in range(1, 30):
            lines += [
                f"class A{i}(L{i - 1}):",
                f"    a{i}: int",
                f"class B{i}(L{i - 1}):",
                f"    b{i}: int",
                f"class L{i}(A{i}, B{i}):",
                f"    l{i}: int",
                "",
            ]
        start = time.perf_counter()
        entities = _parse(tmp_path, "\n".join(lines))
        assert time.perf_counter() - start < 10
        assert len(entities["L29"].fields) == 1 + 3 * 29


class TestDjangoSiblingOrder:
    """Sibling bases never displace each other's fields (order as before #228)."""

    def test_same_kind_in_both_siblings(self, tmp_path: Path):
        src = """
from django.db import models


class Left(models.Model):
    code = models.CharField(max_length=5)
    left_only = models.IntegerField()

    class Meta:
        abstract = True


class Right(models.Model):
    code = models.IntegerField()
    right_only = models.IntegerField()

    class Meta:
        abstract = True


class Child(Left, Right):
    pass
"""
        entities = _parse(tmp_path, src)
        assert [f.name for f in entities["Child"].fields] == [
            "id",
            "code",
            "left_only",
            "right_only",
        ]
        assert _field(entities, "Child", "code").type_str == "str"

    def test_mixed_kind_in_siblings(self, tmp_path: Path):
        """A losing sibling's M2M neither survives nor moves the winning FK column."""
        src = """
from django.db import models


class Tag(models.Model):
    pass


class Left(models.Model):
    owner = models.ForeignKey(Tag, on_delete=models.CASCADE)

    class Meta:
        abstract = True


class Right(models.Model):
    owner = models.ManyToManyField(Tag)

    class Meta:
        abstract = True


class Child(Left, Right):
    note = models.IntegerField()
"""
        child = _parse(tmp_path, src)["Child"]
        assert [f.name for f in child.fields] == ["id", "owner_id", "note"]
        assert child.relationships == []

    def test_body_redeclaration_still_moves(self, tmp_path: Path):
        """A Django body redeclaring an inherited field lists it at the body (as before)."""
        src = """
from django.db import models


class Base(models.Model):
    code = models.CharField(max_length=5)
    other = models.IntegerField()

    class Meta:
        abstract = True


class Child(Base):
    code = models.IntegerField()
"""
        child = _parse(tmp_path, src)["Child"]
        assert [f.name for f in child.fields] == ["id", "other", "code"]


class TestBodyKindChange:
    """A body redeclaring an inherited attribute as another kind replaces it."""

    def test_column_to_reference(self, tmp_path: Path):
        src = """
from pydantic import BaseModel


class User(BaseModel):
    id: int


class Base(BaseModel):
    user: int


class Post(Base):
    user: User
"""
        post = _parse(tmp_path, src)["Post"]
        assert post.fields == []
        assert post.relationships == [("User", "one", "user")]

    def test_reference_to_column(self, tmp_path: Path):
        src = """
from pydantic import BaseModel


class User(BaseModel):
    id: int


class Base(BaseModel):
    user: User


class Post(Base):
    user: int
"""
        post = _parse(tmp_path, src)["Post"]
        assert [f.name for f in post.fields] == ["user"]
        assert post.relationships == []


class TestDjangoInheritedSelfReference:
    """``"self"`` in an abstract base points at each concrete subclass, as in Django."""

    SRC = """
from django.db import models


class TreeBase(models.Model):
    parent = models.ForeignKey("self", null=True, on_delete=models.CASCADE)
    peers = models.ManyToManyField("self")

    class Meta:
        abstract = True


class Node(TreeBase):
    code = models.CharField(max_length=5, primary_key=True)


class Leaf(TreeBase):
    pass
"""

    def test_foreign_key(self, tmp_path: Path):
        entities = _parse(tmp_path, self.SRC)
        node = _field(entities, "Node", "parent_id")
        assert node.foreign_table == "app_node.code"
        assert node.type_str == "str"
        assert _field(entities, "Leaf", "parent_id").foreign_table == "app_leaf.id"
        out = generate_mermaid(entities)
        assert 'Node }o--o| Node : "parent_id"' in out
        assert 'Leaf }o--o| Leaf : "parent_id"' in out

    def test_many_to_many(self, tmp_path: Path):
        entities = _parse(tmp_path, self.SRC)
        assert entities["Node"].relationships == [("Node", "many_to_many", "peers")]
        assert entities["Leaf"].relationships == [("Leaf", "many_to_many", "peers")]


class TestDjangoConcreteParentSelfReference:
    """``"self"`` on a concrete parent stays on the parent's table (multi-table, #233)."""

    def test_concrete_parent(self, tmp_path: Path):
        src = """
from django.db import models


class Parent(models.Model):
    parent = models.ForeignKey(
        "self", null=True, on_delete=models.CASCADE, related_name="children"
    )
    peers = models.ManyToManyField("self")


class Child(Parent):
    extra = models.IntegerField()
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Parent", "parent_id").foreign_table == "app_parent.id"
        assert entities["Parent"].relationships == [("Parent", "many_to_many", "peers")]
        # The child's table holds only its own field and the parent link.
        assert [f.name for f in entities["Child"].fields] == ["parent_ptr_id", "extra"]
        assert entities["Child"].relationships == []

    def test_abstract_base_under_concrete_parent(self, tmp_path: Path):
        """An abstract base's ``"self"`` binds to the first concrete model that copies it."""
        src = """
from django.db import models


class TreeBase(models.Model):
    parent = models.ForeignKey("self", null=True, on_delete=models.CASCADE)

    class Meta:
        abstract = True


class Node(TreeBase):
    pass


class SpecialNode(Node):
    extra = models.IntegerField()
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Node", "parent_id").foreign_table == "app_node.id"
        assert [f.name for f in entities["SpecialNode"].fields] == ["node_ptr_id", "extra"]


class TestDataclassFieldMerge:
    """Dataclasses merge each base's effective fields, like ``dataclasses.fields()``."""

    def test_inherited_field_of_earlier_base_wins(self, tmp_path: Path):
        src = """
from dataclasses import dataclass


@dataclass
class Root:
    value: str


@dataclass
class Left(Root):
    pass


@dataclass
class Middle(Root):
    value: int


@dataclass
class Right(Root):
    value: str


@dataclass
class Child(Left, Middle, Right):
    id: int
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Child", "value").type_str == "str"
        assert [f.name for f in entities["Child"].fields] == ["value", "id"]

    def test_redeclared_in_first_base_wins(self, tmp_path: Path):
        src = """
from dataclasses import dataclass


@dataclass
class Root:
    value: str


@dataclass
class Left(Root):
    value: bytes


@dataclass
class Right(Root):
    value: int


@dataclass
class Child(Left, Right):
    id: int
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Child", "value").type_str == "bytes"


class TestDataclassUndecoratedAncestors:
    """Undecorated classes contribute no dataclass fields, as in ``dataclasses.fields()``."""

    def test_plain_mixin_does_not_override_a_dataclass_field(self, tmp_path: Path):
        src = """
from dataclasses import dataclass


class Mixin:
    value: bytes


@dataclass
class Base:
    value: int


@dataclass
class Child(Mixin, Base):
    id: int
"""
        assert _field(_parse(tmp_path, src), "Child", "value").type_str == "int"

    def test_undecorated_subclass_exposes_inherited_fields(self, tmp_path: Path):
        src = """
from dataclasses import dataclass


@dataclass
class Root:
    value: str


class Left(Root):
    value: bytes


@dataclass
class Right(Root):
    value: int


@dataclass
class Child(Left, Right):
    id: int
"""
        # dataclasses.fields(Child) reports value: str (Left exposes Root's fields).
        assert _field(_parse(tmp_path, src), "Child", "value").type_str == "str"

    def test_mixin_only_attribute_is_not_a_field(self, tmp_path: Path):
        """The stdlib ignores an undecorated base's annotations (#267)."""
        src = """
from dataclasses import dataclass


class AuditMixin:
    created: str


@dataclass
class Child(AuditMixin):
    id: int
"""
        child = _parse(tmp_path, src)["Child"]
        assert [f.name for f in child.fields] == ["id"]


class TestDjangoSelfOwnerEdgeCases:
    def test_plain_mixin_field_is_not_a_column(self, tmp_path: Path):
        """Django ignores a field on a non-Model mixin: it stays a class attribute (#280)."""
        src = """
from django.db import models


class TreeMixin:
    parent = models.ForeignKey("self", null=True, on_delete=models.CASCADE)


class Node(TreeMixin, models.Model):
    pass
"""
        entities = _parse(tmp_path, src)
        assert [f.name for f in entities["Node"].fields] == ["id"]

    def test_target_column_binds_self_like_the_entity(self, tmp_path: Path):
        """``to_field`` through an inherited ``"self"`` FK follows the same owner."""
        src = """
from django.db import models


class TreeBase(models.Model):
    parent = models.ForeignKey("self", null=True, unique=True, on_delete=models.CASCADE)

    class Meta:
        abstract = True


class Node(TreeBase):
    pass


class Ref(models.Model):
    x = models.ForeignKey(Node, on_delete=models.CASCADE, to_field="parent")
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Node", "parent_id").foreign_table == "app_node.id"
        fk = _field(entities, "Ref", "x_id")
        assert fk.foreign_table == "app_node.parent_id"
        assert fk.type_str == "int"


class TestDataclassCacheIsolation:
    def test_entity_changes_do_not_leak_between_entities(self, tmp_path: Path):
        """A child's unique constraint must not mark the base's or a sibling's field."""
        src = """
from dataclasses import dataclass

from sqlalchemy import UniqueConstraint


@dataclass
class Base:
    account_id: int


@dataclass
class Unique(Base):
    __table_args__ = (UniqueConstraint("account_id"),)
    id: int


@dataclass
class Plain(Base):
    id: int
"""
        entities = _parse(tmp_path, src)
        assert _field(entities, "Unique", "account_id").is_unique
        assert not _field(entities, "Plain", "account_id").is_unique
        assert not _field(entities, "Base", "account_id").is_unique


class TestNamesakeGuards:
    """Where ``class Item(Item)`` is not linked to a namesake base (#300)."""

    @staticmethod
    def _write(tmp_path: Path, files: dict[str, str]) -> dict:
        for rel, text in files.items():
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        entities, _ = parse_models_directory(tmp_path)
        return entities

    def test_base_classes_keep_the_written_name(self, tmp_path: Path):
        entities = self._write(
            tmp_path,
            {
                "models.py": "from pydantic import BaseModel\n\n\n"
                "class Item(BaseModel):\n    name: str\n\n\n"
                "class Item(Item):\n    id: int\n"
            },
        )
        assert entities["Item"].base_classes == ["Item"]

    def test_unrelated_namesake_in_another_file_is_not_the_base(self, tmp_path: Path):
        """The base is imported from an unscanned module: the other file's Item is unrelated."""
        entities = self._write(
            tmp_path,
            {
                "a/models.py": "from vendor_lib import Item\n\n\nclass Item(Item):\n    x: int\n",
                "b/models.py": "from pydantic import BaseModel\n\n\n"
                "class Item(BaseModel):\n    name: str\n",
            },
        )
        assert [f.name for f in entities["Item"].fields] == ["name"]

    def test_django_concrete_base_is_left_as_before(self, tmp_path: Path):
        """Multi-table inheritance needs the parent's own table: no ``Item@<line>`` names."""
        entities = self._write(
            tmp_path,
            {
                "core/models.py": "from django.db import models\n\n\n"
                "class Item(models.Model):\n    name = models.CharField(max_length=10)\n",
                "shop/models.py": "from django.db import models\n\n"
                "from core.models import Item\n\n\n"
                "class Item(Item):\n    extra = models.CharField(max_length=10)\n",
            },
        )
        names = [f.name for e in entities.values() for f in e.fields] + [
            e.table_name for e in entities.values()
        ]
        assert not any("@" in name for name in names)

    def test_chain_across_files_extends_the_module_binding(self, tmp_path: Path):
        """``from a.models import Item`` binds a's last ``Item``, itself a namesake extension."""
        entities = self._write(
            tmp_path,
            {
                "a/models.py": "from pydantic import BaseModel\n\n\n"
                "class Item(BaseModel):\n    name: str\n\n\n"
                "class Item(Item):\n    extra: str\n",
                "b/models.py": "from a.models import Item\n\n\nclass Item(Item):\n    id: int\n",
            },
        )
        assert [f.name for f in entities["Item"].fields] == ["name", "extra", "id"]

    def test_ambiguous_module_is_not_linked(self, tmp_path: Path):
        """Two scanned files match ``from models import Item``: no base is guessed."""
        entities = self._write(
            tmp_path,
            {
                "a/models.py": "from pydantic import BaseModel\n\n\n"
                "class Item(BaseModel):\n    a: str\n",
                "b/models.py": "from pydantic import BaseModel\n\n\n"
                "class Item(BaseModel):\n    b: str\n",
                "shop/models.py": "from models import Item\n\n\nclass Item(Item):\n    id: int\n",
            },
        )
        fields = [{f.name for f in e.fields} for e in entities.values()]
        assert not any("id" in names and names & {"a", "b"} for names in fields)

    def test_django_abstract_base_with_a_self_reference(self, tmp_path: Path):
        entities = self._write(
            tmp_path,
            {
                "shop/models.py": """
from django.db import models


class Item(models.Model):
    parent = models.ForeignKey("self", null=True, on_delete=models.CASCADE)

    class Meta:
        abstract = True


class Item(Item):
    name = models.CharField(max_length=10)
"""
            },
        )
        item = entities["Item"]
        texts = [item.table_name, *(f.name for f in item.fields)]
        texts += [str(f.foreign_table) for f in item.fields]
        texts += [t for t, _, _ in item.relationships]
        assert not any("@" in text for text in texts), texts
