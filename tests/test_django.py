"""Tests for parsing Django ORM models (#36)."""

from pathlib import Path

import pytest

from erdify.generator import PlantUMLGenerator
from erdify.parser import parse_models_directory


def _edges(output: str) -> list[frozenset[str]]:
    """Return the endpoint pairs of every PlantUML connector line."""
    pairs: list[frozenset[str]] = []
    for line in output.splitlines():
        if "--" not in line or ":" not in line:
            continue
        tokens = line.split(":", 1)[0].split()
        if len(tokens) >= 3:
            pairs.append(frozenset((tokens[0], tokens[-1])))
    return pairs


class TestDjangoEntities:
    def test_models_detected_as_entities(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir)

        for name in ("Author", "Profile", "Tag", "Post", "Group", "Membership", "Category"):
            assert name in entities

    def test_entities_have_django_source(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir)
        assert entities["Author"].source == "django"

    def test_abstract_base_not_an_entity(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir)
        assert "TimestampedModel" not in entities

    def test_abstract_base_fields_inherited(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir)
        author_fields = {f.name for f in entities["Author"].fields}
        assert "created_at" in author_fields
        assert "updated_at" in author_fields


class TestDjangoColumns:
    def test_column_types_mapped_to_python(self, django_models_dir: Path):
        """By default Django field types are mapped to readable Python types."""
        entities, _ = parse_models_directory(django_models_dir)
        author_fields = {f.name: f for f in entities["Author"].fields}
        assert author_fields["name"].type_str == "str"  # CharField
        assert author_fields["bio"].type_str == "str"  # TextField
        assert author_fields["created_at"].type_str == "datetime"  # DateTimeField

    def test_unmapped_field_falls_back_to_django_name(self, django_models_dir: Path):
        """Ambiguous/unknown fields keep their Django name rather than fake a type."""
        entities, _ = parse_models_directory(django_models_dir)
        profile_fields = {f.name: f for f in entities["Profile"].fields}
        assert profile_fields["preferences"].type_str == "JSONField"

    def test_implicit_id_primary_key_is_int(self, django_models_dir: Path):
        """Django's implicit id is a BigAutoField -> rendered as int by default."""
        entities, _ = parse_models_directory(django_models_dir)
        author_fields = {f.name: f for f in entities["Author"].fields}
        assert "id" in author_fields
        assert author_fields["id"].is_primary_key is True
        assert author_fields["id"].type_str == "int"


class TestDjangoRawTypes:
    """--django-raw-types keeps the original Django field class names."""

    def test_raw_column_types(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir, django_raw_types=True)
        author_fields = {f.name: f for f in entities["Author"].fields}
        assert author_fields["name"].type_str == "CharField"
        assert author_fields["bio"].type_str == "TextField"

    def test_raw_implicit_id_is_bigautofield(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir, django_raw_types=True)
        author_fields = {f.name: f for f in entities["Author"].fields}
        assert author_fields["id"].type_str == "BigAutoField"

    def test_db_table_override(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir)
        assert entities["Post"].table_name == "blog_post"

    def test_default_table_name_is_app_label_and_lower_case_name(self, django_models_dir: Path):
        """Django's ``<app_label>_<model name>``; the app is the fixture package (#271)."""
        entities, _ = parse_models_directory(django_models_dir)
        assert entities["Author"].table_name == "django_author"


class TestDjangoForeignKey:
    def test_foreign_key_is_modeled_as_id_column(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir)
        post_fields = {f.name: f for f in entities["Post"].fields}
        assert "author_id" in post_fields
        assert post_fields["author_id"].is_foreign_key is True
        assert post_fields["author_id"].foreign_table == "django_author.id"

    def test_foreign_key_renders_n_to_one(self, django_models_dir: Path):
        entities, enums = parse_models_directory(django_models_dir)
        output = PlantUMLGenerator(entities, enums).generate()
        assert 'Post }o--|| Author : "author_id"' in output

    def test_self_reference_foreign_key(self, django_models_dir: Path):
        entities, enums = parse_models_directory(django_models_dir)
        output = PlantUMLGenerator(entities, enums).generate()
        assert frozenset(("Category",)) in [frozenset(p) for p in _edges(output)] or any(
            "Category" in line and "--" in line for line in output.splitlines()
        )


class TestDjangoOneToOne:
    def test_one_to_one_renders_with_one_to_one_cardinality(self, django_models_dir: Path):
        """A OneToOneField is a unique ``<name>_id`` FK column, drawn 1:1 (#223)."""
        entities, enums = parse_models_directory(django_models_dir)
        output = PlantUMLGenerator(entities, enums).generate()
        assert 'Profile |o--|| Author : "author_id"' in output


class TestDjangoManyToMany:
    def test_plain_m2m_renders_direct_m2m_edge(self, django_models_dir: Path):
        entities, enums = parse_models_directory(django_models_dir)
        output = PlantUMLGenerator(entities, enums).generate()
        assert 'Post }o--o{ Tag : "tags"' in output

    def test_through_model_is_a_regular_entity(self, django_models_dir: Path):
        entities, enums = parse_models_directory(django_models_dir)
        output = PlantUMLGenerator(entities, enums).generate()
        # Membership is drawn with FK edges to both endpoints.
        assert frozenset(("Membership", "Author")) in _edges(output)
        assert frozenset(("Membership", "Group")) in _edges(output)

    def test_m2m_through_has_no_spurious_direct_edge(self, django_models_dir: Path):
        entities, enums = parse_models_directory(django_models_dir)
        output = PlantUMLGenerator(entities, enums).generate()
        # The Group<->Author M:N goes through Membership, not as a direct edge.
        assert frozenset(("Group", "Author")) not in _edges(output)


class TestDjangoChoices:
    """TextChoices/IntegerChoices render as enums and link via choices=."""

    def test_text_choices_detected_as_enum(self, django_models_dir: Path):
        _, enums = parse_models_directory(django_models_dir)

        assert "Status" in enums
        assert set(enums["Status"].values) == {"DRAFT", "PUBLISHED"}

    def test_integer_choices_detected_as_enum(self, django_models_dir: Path):
        _, enums = parse_models_directory(django_models_dir)

        assert "Priority" in enums
        assert set(enums["Priority"].values) == {"LOW", "HIGH"}

    def test_choices_field_linked_to_enum(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir)
        post_fields = {f.name: f for f in entities["Post"].fields}

        assert post_fields["status"].type_str == "Status"
        assert post_fields["priority"].type_str == "Priority"

    def test_choices_enum_rendered_and_linked(self, django_models_dir: Path):
        entities, enums = parse_models_directory(django_models_dir)
        output = PlantUMLGenerator(entities, enums).generate()

        assert "enum Status" in output
        assert "column(status) : Status" in output


class TestDjangoSourcesFilter:
    def test_django_can_be_selected_via_sources(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir, sources=["django"])
        assert "Author" in entities

    def test_excluding_django_yields_no_entities(self, django_models_dir: Path):
        entities, _ = parse_models_directory(django_models_dir, sources=["sqlmodel"])
        assert entities == {}


class TestDjangoDefaultTableNames:
    """#271: a table without Meta.db_table is ``<app_label>_<model name, lower-cased>``."""

    MODELS = "from django.db import models\n\n\nclass OrderItem(models.Model):\n    pass\n"

    def _tables(self, root: Path) -> dict[str, str]:
        entities, _ = parse_models_directory(root)
        return {name: entity.table_name for name, entity in entities.items()}

    def _app(self, root: Path, name: str, apps_py: str | None = None) -> Path:
        app = root / name
        app.mkdir(parents=True)
        (app / "models.py").write_text(self.MODELS, encoding="utf-8")
        if apps_py is not None:
            (app / "apps.py").write_text(apps_py, encoding="utf-8")
        return app

    def test_package_name_and_lower_case_model_name(self, tmp_path: Path):
        self._app(tmp_path, "shop")
        assert self._tables(tmp_path) == {"OrderItem": "shop_orderitem"}

    def test_app_config_label(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n\n\n"
            "class ShopConfig(AppConfig):\n"
            '    name = "project.shop"\n'
            '    label = "store"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "store_orderitem"}

    @pytest.mark.parametrize(
        ("imports", "base", "expected"),
        [
            ("from django.apps import AppConfig as Config", "Config", "store"),
            ("import django.apps as apps", "apps.AppConfig", "store"),
            ("from core.base import AppConfig", "AppConfig", "store"),
            ("from .base import AppConfig as AppConfig", "AppConfig", "store"),
            ("from other import Base as AppConfig", "AppConfig", "shop"),
            ("from .django.apps import AppConfig as Config", "Config", "shop"),
            ("from other import AppConfig as Config", "Config", "shop"),
        ],
    )
    def test_app_config_alias(self, tmp_path: Path, imports: str, base: str, expected: str):
        apps_py = (
            f"{imports}\n\nclass ShopConfig({base}):\n"
            '    name = "shop"\n'
            '    label = "store"\n'
            "    default = True\n"
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": f"{expected}_orderitem"}

    @pytest.mark.parametrize(
        ("label", "expected"), [('"right"', "right"), ("compute_label()", "shop"), ("None", "shop")]
    )
    def test_app_config_diamond(self, tmp_path: Path, label: str, expected: str):
        apps_py = (
            "from django.apps import AppConfig\n\n"
            "class Root(AppConfig):\n"
            '    label = "root"\n'
            "class Left(Root):\n"
            "    pass\n"
            "class Right(Root):\n"
            f"    label = {label}\n"
            "class Selected(Left, Right):\n"
            "    default = True\n"
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": f"{expected}_orderitem"}

    def test_app_config_label_from_plain_mixin(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n"
            "class Labels:\n"
            '    label = "sales"\n'
            "class ShopConfig(Labels, AppConfig):\n"
            '    name = "shop"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "sales_orderitem"}

    def test_only_configs_can_be_default_candidates(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n"
            "class Preferred:\n"
            "    default = True\n"
            "class Other(AppConfig):\n"
            '    name = "shop"\n'
            "class ShopConfig(Preferred, AppConfig):\n"
            '    name = "shop"\n'
            '    label = "retail"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "retail_orderitem"}

    def test_plain_mixin_is_not_an_app_config(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n"
            "class Labels:\n"
            "    default = True\n"
            '    label = "shop"\n'
            "class ShopConfig(AppConfig):\n"
            '    name = "shop"\n'
            '    label = "store"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "store_orderitem"}

    def test_import_hides_plain_class_before_config(self, tmp_path: Path):
        apps_py = (
            "class Alias:\n"
            '    label = "wrong"\n'
            "from django.apps import AppConfig as Alias\n"
            "class ShopConfig(Alias):\n"
            '    name = "shop"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "shop_orderitem"}

    def test_redefined_mixin_after_config(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n"
            "class Labels:\n"
            '    label = "sales"\n'
            "class ShopConfig(Labels, AppConfig):\n"
            '    name = "shop"\n'
            "class Labels:\n"
            '    label = "wrong"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "sales_orderitem"}

    def test_import_after_config_definition(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n"
            "class Base(AppConfig):\n"
            '    label = "store"\n'
            "    default = False\n"
            "class Shop(Base):\n"
            "    default = True\n"
            "from pathlib import Path as Base\n"
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "store_orderitem"}

    @pytest.mark.parametrize(
        "imports",
        [
            "from django.apps import AppConfig as Config\nfrom other import Config",
            "from django.apps import AppConfig as Config\nclass Config: pass",
        ],
    )
    def test_shadowed_app_config_alias(self, tmp_path: Path, imports: str):
        apps_py = f'{imports}\n\nclass Unrelated(Config):\n    label = "other"\n'
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "shop_orderitem"}

    def test_app_config_name_without_label(self, tmp_path: Path):
        apps_py = (
            "from django import apps\n\n\n"
            "class ShopConfig(apps.AppConfig):\n"
            '    name = "project.retail"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "retail_orderitem"}

    def test_several_configs_use_the_default_one(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n\n\n"
            "class First(AppConfig):\n"
            '    label = "first"\n\n\n'
            "class Second(AppConfig):\n"
            "    default = True\n"
            '    label = "second"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "second_orderitem"}

    def test_several_configs_without_default_fall_back_to_the_package(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n\n\n"
            "class First(AppConfig):\n"
            '    label = "first"\n\n\n'
            "class Second(AppConfig):\n"
            '    label = "second"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "shop_orderitem"}

    @pytest.mark.parametrize("apps_py", ["class Broken(:\n", "label = 1\x00\n"])
    def test_unreadable_apps_py_falls_back_to_the_package(self, tmp_path: Path, apps_py: str):
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "shop_orderitem"}

    def test_config_marked_not_default_is_ignored(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n\n\n"
            "class ShopConfig(AppConfig):\n"
            "    default = False\n"
            '    label = "store"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "shop_orderitem"}

    def test_remaining_config_after_dropping_non_defaults(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n\n\n"
            "class First(AppConfig):\n"
            "    default = False\n"
            '    label = "first"\n\n\n'
            "class Second(AppConfig):\n"
            '    label = "second"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "second_orderitem"}

    @pytest.mark.parametrize("arg", [".", "models.py"])
    def test_relative_input_path(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, arg: str):
        app = self._app(tmp_path, "shop")
        monkeypatch.chdir(app)
        assert self._tables(Path(arg)) == {"OrderItem": "shop_orderitem"}

    def _package(self, *parts: Path) -> None:
        for part in parts:
            part.mkdir(parents=True, exist_ok=True)
            (part / "__init__.py").write_text("", encoding="utf-8")

    def test_nested_models_package_belongs_to_the_app(self, tmp_path: Path):
        shop = tmp_path / "shop"
        nested = shop / "models" / "billing"
        self._package(shop, shop / "models", nested)
        (nested / "invoice.py").write_text(self.MODELS, encoding="utf-8")
        entities, _ = parse_models_directory(tmp_path, include_patterns=["**/models/**/*.py"])
        assert entities["OrderItem"].table_name == "shop_orderitem"

    @pytest.mark.parametrize("inner", [("models",), ("models", "billing")])
    def test_models_py_inside_a_models_package(self, tmp_path: Path, inner: tuple[str, ...]):
        shop = tmp_path / "shop"
        directory = shop.joinpath(*inner)
        self._package(shop, *(shop.joinpath(*inner[: i + 1]) for i in range(len(inner))))
        (directory / "models.py").write_text(self.MODELS, encoding="utf-8")
        entities, _ = parse_models_directory(tmp_path, include_patterns=["**/models.py"])
        assert entities["OrderItem"].table_name == "shop_orderitem"

    def test_app_named_models(self, tmp_path: Path):
        app = self._app(
            tmp_path,
            "models",
            "from django.apps import AppConfig\n\n\nclass C(AppConfig):\n    pass\n",
        )
        self._package(app)
        assert self._tables(tmp_path) == {"OrderItem": "models_orderitem"}

    def test_models_directory_above_the_project_is_ignored(self, tmp_path: Path):
        project = tmp_path / "models" / "project"
        self._app(project, "shop")
        self._package(project, project / "shop")
        assert self._tables(project) == {"OrderItem": "shop_orderitem"}

    def test_apps_py_above_the_package_is_ignored(self, tmp_path: Path):
        (tmp_path / "apps.py").write_text(
            "from django.apps import AppConfig\n\n\n"
            "class Unrelated(AppConfig):\n"
            '    label = "unrelated"\n',
            encoding="utf-8",
        )
        project = tmp_path / "project"
        self._app(project, "shop")
        self._package(project, project / "shop")
        assert self._tables(project) == {"OrderItem": "shop_orderitem"}

    def test_app_config_attributes_from_a_local_base(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n\n\n"
            "class BaseConfig(AppConfig):\n"
            "    default = False\n"
            '    label = "store"\n\n\n'
            "class ShopConfig(BaseConfig):\n"
            "    default = True\n"
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "store_orderitem"}

    def test_last_assignment_wins(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n\n\n"
            "class ShopConfig(AppConfig):\n"
            '    label = "shop"\n'
            '    label = "store"\n'
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "store_orderitem"}

    def test_non_literal_last_assignment_falls_back(self, tmp_path: Path):
        apps_py = (
            "from django.apps import AppConfig\n\n\n"
            "class ShopConfig(AppConfig):\n"
            '    label = "store"\n'
            "    label = compute_label()\n"
        )
        self._app(tmp_path, "shop", apps_py)
        assert self._tables(tmp_path) == {"OrderItem": "shop_orderitem"}

    def test_models_package_belongs_to_its_parent_app(self, tmp_path: Path):
        models_pkg = tmp_path / "shop" / "models"
        models_pkg.mkdir(parents=True)
        (models_pkg / "order.py").write_text(self.MODELS, encoding="utf-8")
        entities, _ = parse_models_directory(tmp_path, include_patterns=["**/models/*.py"])
        assert entities["OrderItem"].table_name == "shop_orderitem"

    ANNOTATED_APP_LABEL = """
from django.db import models


class OrderItem(models.Model):
    class Meta:
        app_label: str = "sales"
"""

    REASSIGNED_APP_LABEL = """
from django.db import models


class OrderItem(models.Model):
    class Meta:
        app_label = "shop"
        app_label = "sales"
"""

    @pytest.mark.parametrize("source", [ANNOTATED_APP_LABEL, REASSIGNED_APP_LABEL])
    def test_meta_app_label_annotated_or_reassigned(self, tmp_path: Path, source: str):
        app = self._app(tmp_path, "shop")
        (app / "models.py").write_text(source, encoding="utf-8")
        assert self._tables(tmp_path) == {"OrderItem": "sales_orderitem"}

    def test_meta_app_label_wins(self, tmp_path: Path):
        app = self._app(tmp_path, "shop")
        (app / "models.py").write_text(
            "from django.db import models\n\n\n"
            "class OrderItem(models.Model):\n"
            "    class Meta:\n"
            '        app_label = "sales"\n',
            encoding="utf-8",
        )
        assert self._tables(tmp_path) == {"OrderItem": "sales_orderitem"}

    def test_foreign_key_uses_the_target_app(self, tmp_path: Path):
        self._app(tmp_path, "shop")
        billing = tmp_path / "billing"
        billing.mkdir()
        (billing / "models.py").write_text(
            "from django.db import models\n\n\n"
            "class Invoice(models.Model):\n"
            '    item = models.ForeignKey("shop.OrderItem", on_delete=models.CASCADE)\n',
            encoding="utf-8",
        )
        entities, _ = parse_models_directory(tmp_path)
        assert entities["Invoice"].table_name == "billing_invoice"
        fk = next(f for f in entities["Invoice"].fields if f.name == "item_id")
        assert fk.foreign_table == "shop_orderitem.id"


class TestDjangoContribAuth:
    """#277 / #278: django.contrib.auth bases and relation targets."""

    def _parse(self, tmp_path: Path, source: str) -> dict:
        app = tmp_path / "shop"
        app.mkdir()
        (app / "models.py").write_text(source, encoding="utf-8")
        entities, _ = parse_models_directory(tmp_path)
        return entities

    def _fk(self, entities: dict, model: str, column: str) -> str | None:
        return next(f for f in entities[model].fields if f.name == column).foreign_table

    CUSTOM_USER = """
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class Member(AbstractUser):
    pass


class Order(models.Model):
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
"""

    def test_custom_user_inherits_the_abstract_user_fields(self, tmp_path: Path):
        member = self._parse(tmp_path, self.CUSTOM_USER)["Member"]
        assert [f.name for f in member.fields] == [
            "id",
            "password",
            "last_login",
            "is_superuser",
            "username",
            "first_name",
            "last_name",
            "email",
            "is_staff",
            "is_active",
            "date_joined",
        ]
        assert sorted(member.relationships) == [
            ("auth.Group", "many_to_many", "groups"),
            ("auth.Permission", "many_to_many", "user_permissions"),
        ]

    def test_auth_user_model_resolves_to_the_only_custom_user(self, tmp_path: Path):
        entities = self._parse(tmp_path, self.CUSTOM_USER)
        assert self._fk(entities, "Order", "buyer_id") == "shop_member.id"

    def test_auth_user_model_without_a_custom_user_is_auth_user(self, tmp_path: Path):
        source = self.CUSTOM_USER.replace("class Member(AbstractUser):\n    pass\n", "")
        entities = self._parse(tmp_path, source)
        assert self._fk(entities, "Order", "buyer_id") == "auth_user.id"

    def test_auth_user_model_with_several_custom_users_is_auth_user(self, tmp_path: Path):
        source = self.CUSTOM_USER.replace(
            "class Member(AbstractUser):\n    pass\n",
            "class Member(AbstractUser):\n    pass\n\n\nclass Staff(AbstractUser):\n    pass\n",
        )
        entities = self._parse(tmp_path, source)
        assert self._fk(entities, "Order", "buyer_id") == "auth_user.id"

    def test_locally_defined_base_is_not_replaced(self, tmp_path: Path):
        source = """
from django.db import models


class AbstractUser(models.Model):
    handle = models.CharField(max_length=20)

    class Meta:
        abstract = True


class Member(AbstractUser):
    pass
"""
        member = self._parse(tmp_path, source)["Member"]
        assert [f.name for f in member.fields] == ["id", "handle"]

    def test_bases_are_only_added_when_imported_from_contrib(self, tmp_path: Path):
        source = """
from accounts.base import AbstractUser


class Member(AbstractUser):
    pass
"""
        assert "Member" not in self._parse(tmp_path, source)

    @pytest.mark.parametrize(
        "child",
        [
            "class StaffMember(Member):\n    class Meta:\n        proxy = True\n",
            "class Customer(Member):\n    loyalty = models.IntegerField()\n",
        ],
    )
    def test_auth_user_model_ignores_proxy_and_child_models(self, tmp_path: Path, child: str):
        source = self.CUSTOM_USER.replace(
            "class Member(AbstractUser):\n    pass\n",
            "class Member(AbstractUser):\n    pass\n\n\n" + child,
        )
        entities = self._parse(tmp_path, source)
        assert self._fk(entities, "Order", "buyer_id") == "shop_member.id"

    def test_project_model_named_group_gets_no_contrib_edge(self, tmp_path: Path):
        source = (
            self.CUSTOM_USER
            + "\n\nclass Group(models.Model):\n    name = models.CharField(max_length=20)\n"
        )
        entities = self._parse(tmp_path, source)
        out = PlantUMLGenerator(entities, {}).generate()
        assert "Group" in entities
        assert '"groups"' not in out

    def test_raw_types_show_auto_field_for_contrib_targets(self, tmp_path: Path):
        app = tmp_path / "shop"
        app.mkdir()
        (app / "models.py").write_text(
            "from django.db import models\n\n\n"
            "class Note(models.Model):\n"
            '    author = models.ForeignKey("auth.User", on_delete=models.CASCADE)\n',
            encoding="utf-8",
        )
        entities, _ = parse_models_directory(tmp_path, django_raw_types=True)
        fk = next(f for f in entities["Note"].fields if f.name == "author_id")
        assert (fk.foreign_table, fk.type_str) == ("auth_user.id", "AutoField")

    def _apps(self, tmp_path: Path, files: dict[str, str]) -> dict:
        for app, source in files.items():
            (tmp_path / app).mkdir()
            (tmp_path / app / "models.py").write_text(source, encoding="utf-8")
        entities, _ = parse_models_directory(tmp_path)
        return entities

    def test_contrib_import_wins_over_a_project_model_of_that_name(self, tmp_path: Path):
        entities = self._apps(
            tmp_path,
            {
                "teams": "from django.db import models\n\n\nclass Group(models.Model):\n    pass\n",
                "shop": "from django.contrib.auth.models import Group\n"
                "from django.db import models\n\n\n"
                "class Membership(models.Model):\n"
                "    group = models.ForeignKey(Group, on_delete=models.CASCADE)\n",
            },
        )
        assert self._fk(entities, "Membership", "group_id") == "auth_group.id"

    def test_another_modules_contrib_import_does_not_leak(self, tmp_path: Path):
        entities = self._apps(
            tmp_path,
            {
                "accounts": "from django.contrib.auth.models import Group\n"
                "from django.db import models\n\n\n"
                "class Profile(models.Model):\n"
                "    group = models.ForeignKey(Group, on_delete=models.CASCADE)\n",
                "billing": "from directory.models import Group\n"
                "from django.db import models\n\n\n"
                "class Invoice(models.Model):\n"
                "    group = models.ForeignKey(Group, on_delete=models.CASCADE)\n",
            },
        )
        assert self._fk(entities, "Profile", "group_id") == "auth_group.id"
        assert self._fk(entities, "Invoice", "group_id") == "group.id"

    def test_aliased_contrib_import(self, tmp_path: Path):
        entities = self._parse(
            tmp_path,
            "from django.contrib.auth.models import Group as AuthGroup\n"
            "from django.db import models\n\n\n"
            "class Membership(models.Model):\n"
            "    group = models.ForeignKey(AuthGroup, on_delete=models.CASCADE)\n",
        )
        assert self._fk(entities, "Membership", "group_id") == "auth_group.id"

    def test_inherited_field_uses_the_declaring_modules_imports(self, tmp_path: Path):
        entities = self._apps(
            tmp_path,
            {
                "core": "from django.contrib.auth.models import User\n"
                "from django.db import models\n\n\n"
                "class Owned(models.Model):\n"
                "    owner = models.ForeignKey(User, on_delete=models.CASCADE)\n\n"
                "    class Meta:\n"
                "        abstract = True\n",
                "shop": "from core.models import Owned\n\n\nclass Document(Owned):\n    pass\n",
            },
        )
        assert self._fk(entities, "Document", "owner_id") == "auth_user.id"

    @pytest.mark.parametrize(
        "source",
        [
            # imported only inside a function: not a module binding
            "from django.db import models\n\n\n"
            "def helper():\n"
            "    from django.contrib.auth.models import Group\n"
            "    return Group\n\n\n"
            "class Group(models.Model):\n    pass\n\n\n"
            "class Membership(models.Model):\n"
            "    group = models.ForeignKey(Group, on_delete=models.CASCADE)\n",
            # imported, then redefined locally: the local class wins
            "from django.contrib.auth.models import Group\n"
            "from django.db import models\n\n\n"
            "class Group(models.Model):\n    pass\n\n\n"
            "class Membership(models.Model):\n"
            "    group = models.ForeignKey(Group, on_delete=models.CASCADE)\n",
        ],
        ids=["function_scope_import", "redefined_after_import"],
    )
    def test_local_group_is_not_overridden(self, tmp_path: Path, source: str):
        entities = self._parse(tmp_path, source)
        assert self._fk(entities, "Membership", "group_id") == "shop_group.id"

    def test_import_in_try_block_with_fallback(self, tmp_path: Path):
        entities = self._parse(
            tmp_path,
            "try:\n"
            "    from django.contrib.auth.models import Group\n"
            "except ImportError:\n"
            "    Group = None\n\n"
            "import logging\n"
            "from django.db import models\n\n"
            "log: logging.Logger = logging.getLogger(__name__)\n\n\n"
            "class Membership(models.Model):\n"
            "    group = models.ForeignKey(Group, on_delete=models.CASCADE)\n",
        )
        assert self._fk(entities, "Membership", "group_id") == "auth_group.id"

    REDEFINED_AFTER_USE = """
from django.contrib.auth.models import Group
from django.db import models


class Membership(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE)


class Group(models.Model):
    pass


class Team(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE)
"""

    def test_field_keeps_the_binding_from_its_declaration(self, tmp_path: Path):
        entities = self._parse(tmp_path, self.REDEFINED_AFTER_USE)
        assert self._fk(entities, "Membership", "group_id") == "auth_group.id"
        assert self._fk(entities, "Team", "group_id") == "shop_group.id"


class TestDjangoDbColumn:
    """#275: a literal db_column names the column, and FKs to it follow."""

    def test_columns_and_references_use_db_column(self, tmp_path: Path):
        app = tmp_path / "shop"
        app.mkdir()
        (app / "models.py").write_text(
            "from django.db import models\n\n\n"
            "class Author(models.Model):\n"
            '    key = models.IntegerField(primary_key=True, db_column="AUTHOR_ID")\n'
            '    name = models.CharField(max_length=50, db_column="author_name")\n\n\n'
            "class Book(models.Model):\n"
            '    author = models.ForeignKey(Author, on_delete=models.CASCADE, db_column="writer")\n'
            "    editor = models.ForeignKey(Author, on_delete=models.CASCADE, related_name='+')\n",
            encoding="utf-8",
        )
        entities, _ = parse_models_directory(tmp_path)
        assert [f.name for f in entities["Author"].fields] == ["AUTHOR_ID", "author_name"]
        book = {f.name: f.foreign_table for f in entities["Book"].fields}
        assert book == {
            "id": None,
            "writer": "shop_author.AUTHOR_ID",
            "editor_id": "shop_author.AUTHOR_ID",
        }

    REDECLARED = """
from django.db import models


class Owned(models.Model):
    owner = models.ForeignKey("Person", on_delete=models.CASCADE, db_column="OWNER")

    class Meta:
        abstract = True


class Person(models.Model):
    name = models.CharField(max_length=10, db_column="first")
    name = models.CharField(max_length=10)


class Note(Owned):
    owner = None
    owner_id = models.IntegerField()
"""

    def test_overridden_and_removed_declarations_keep_their_own_column(self, tmp_path: Path):
        app = tmp_path / "shop"
        app.mkdir()
        (app / "models.py").write_text(self.REDECLARED, encoding="utf-8")
        entities, _ = parse_models_directory(tmp_path)
        assert [f.name for f in entities["Person"].fields] == ["id", "name"]
        assert [f.name for f in entities["Note"].fields] == ["id", "owner_id"]

    SHARED_TABLE = """
from django.db import models


class LegacyCustomer(models.Model):
    number = models.IntegerField(primary_key=True, db_column="LEGACY_ID")

    class Meta:
        managed = False
        db_table = "crm_customer"


class CustomerView(models.Model):
    external_id = models.IntegerField(primary_key=True, db_column="LEGACY_ID")

    class Meta:
        managed = False
        db_table = "crm_customer"


class Ticket(models.Model):
    customer = models.ForeignKey(LegacyCustomer, on_delete=models.DO_NOTHING)
    view = models.ForeignKey(CustomerView, on_delete=models.DO_NOTHING, related_name="+")
"""

    EMPTY_DB_COLUMN = """
from django.db import models


class Author(models.Model):
    key = models.IntegerField(primary_key=True, db_column="")


class Book(models.Model):
    author = models.ForeignKey(Author, on_delete=models.CASCADE, db_column="")
"""

    def _fks(self, tmp_path: Path, source: str, model: str) -> dict[str, str | None]:
        app = tmp_path / "shop"
        app.mkdir()
        (app / "models.py").write_text(source, encoding="utf-8")
        entities, _ = parse_models_directory(tmp_path)
        return {f.name: f.foreign_table for f in entities[model].fields}

    def test_models_sharing_a_table_keep_their_renames(self, tmp_path: Path):
        fks = self._fks(tmp_path, self.SHARED_TABLE, "Ticket")
        assert fks["customer_id"] == "crm_customer.LEGACY_ID"
        assert fks["view_id"] == "crm_customer.LEGACY_ID"

    def test_empty_db_column_is_unset(self, tmp_path: Path):
        fks = self._fks(tmp_path, self.EMPTY_DB_COLUMN, "Book")
        assert fks == {"id": None, "author_id": "shop_author.key"}

    SHARED_TABLE_SAME_ATTRIBUTE = """
from django.db import models


class LegacyCustomer(models.Model):
    id = models.IntegerField(primary_key=True, db_column="LEGACY_ID")

    class Meta:
        managed = False
        db_table = "crm_customer"


class CustomerView(models.Model):
    id = models.IntegerField(primary_key=True)

    class Meta:
        managed = False
        db_table = "crm_customer"


class Archive(models.Model):
    id = models.IntegerField(primary_key=True, db_column="ARCHIVE_ID")

    class Meta:
        managed = False
        db_table = "crm_customer"


class Ticket(models.Model):
    legacy = models.ForeignKey(LegacyCustomer, on_delete=models.DO_NOTHING, related_name="+")
    view = models.ForeignKey(CustomerView, on_delete=models.DO_NOTHING, related_name="+")
    archive = models.ForeignKey(Archive, on_delete=models.DO_NOTHING, related_name="+")
"""

    def test_shared_table_renames_follow_the_target_model(self, tmp_path: Path):
        fks = self._fks(tmp_path, self.SHARED_TABLE_SAME_ATTRIBUTE, "Ticket")
        assert fks["legacy_id"] == "crm_customer.LEGACY_ID"
        assert fks["view_id"] == "crm_customer.id"
        assert fks["archive_id"] == "crm_customer.ARCHIVE_ID"


def _parse_app(tmp_path: Path, src: str) -> dict:
    """Parse ``src`` as ``app/models.py`` (app label ``app``)."""
    app = tmp_path / "app"
    app.mkdir()
    (app / "models.py").write_text(src, encoding="utf-8")
    entities, _ = parse_models_directory(tmp_path)
    return entities


class TestDjangoCompositePrimaryKey:
    """Django 5.2's ``CompositePrimaryKey`` (#276)."""

    def test_named_columns_are_the_key_and_no_id_is_added(self, tmp_path: Path):
        src = """
from django.db import models


class Order(models.Model):
    pass


class OrderLine(models.Model):
    pk = models.CompositePrimaryKey("order", "line_no")
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    line_no = models.PositiveIntegerField(unique=True)
"""
        line = _parse_app(tmp_path, src)["OrderLine"]
        assert [(f.name, f.is_primary_key) for f in line.fields] == [
            ("order_id", True),
            ("line_no", True),
        ]
        assert not any(f.is_nullable for f in line.fields)
        # A member is no key on its own: Django keeps its UNIQUE constraint.
        assert [f.is_unique for f in line.fields] == [False, True]

    def test_removed_in_a_subclass(self, tmp_path: Path):
        src = """
from django.db import models


class Order(models.Model):
    pass


class Base(models.Model):
    pk = models.CompositePrimaryKey("order_id", "line_no")
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    line_no = models.PositiveIntegerField()

    class Meta:
        abstract = True


class OrderLine(Base):
    pk = None
"""
        line = _parse_app(tmp_path, src)["OrderLine"]
        assert [(f.name, f.is_primary_key) for f in line.fields] == [
            ("id", True),
            ("order_id", False),
            ("line_no", False),
        ]

    def test_non_literal_key_adds_no_id(self, tmp_path: Path):
        src = """
from django.db import models

KEY = ("order_id", "line_no")


class Order(models.Model):
    pass


class OrderLine(models.Model):
    pk = models.CompositePrimaryKey(*KEY)
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    line_no = models.PositiveIntegerField()
"""
        line = _parse_app(tmp_path, src)["OrderLine"]
        assert [f.name for f in line.fields] == ["order_id", "line_no"]


class TestDjangoInheritedMeta:
    """A model without its own ``Meta`` takes its abstract base's (#279)."""

    def test_db_table_and_app_label(self, tmp_path: Path):
        src = """
from django.db import models


class Filed(models.Model):
    class Meta:
        abstract = True
        db_table = "filed"


class Copied(models.Model):
    class Meta:
        abstract = True
        db_table = "copied"


class Labelled(models.Model):
    class Meta:
        abstract = True
        app_label = "core"


class Memo(Filed):
    pass


class Copy(Copied):
    class Meta(Copied.Meta):
        ordering = ["id"]


class Draft(Filed):
    class Meta:
        ordering = ["id"]


class Tag(Labelled):
    pass


class Ref(models.Model):
    memo = models.ForeignKey(Memo, on_delete=models.CASCADE)
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)
"""
        entities = _parse_app(tmp_path, src)
        tables = {name: e.table_name for name, e in entities.items()}
        assert tables["Memo"] == "filed"
        assert tables["Copy"] == "copied"
        assert tables["Draft"] == "app_draft"
        assert tables["Tag"] == "core_tag"
        fks = {f.name: f.foreign_table for f in entities["Ref"].fields if f.is_foreign_key}
        assert fks == {"memo_id": "filed.id", "tag_id": "core_tag.id"}

    def test_concrete_parent_meta_is_not_inherited(self, tmp_path: Path):
        """Django pops a concrete model's ``Meta``: a multi-table child has its own name."""
        src = """
from django.db import models


class Place(models.Model):
    class Meta:
        db_table = "places"


class Restaurant(Place):
    pass
"""
        assert _parse_app(tmp_path, src)["Restaurant"].table_name == "app_restaurant"


class TestDjangoMetaUniqueness:
    """``Meta.constraints`` / ``unique_together`` instead of ``__table_args__`` (#274)."""

    def test_single_field_groups_only(self, tmp_path: Path):
        src = """
from django.db import models
from django.db.models.functions import Lower


class Owner(models.Model):
    pass


class Account(models.Model):
    owner = models.ForeignKey(Owner, on_delete=models.CASCADE)
    email = models.CharField(max_length=50)
    handle = models.CharField(max_length=50)
    code = models.CharField(max_length=10)
    tenant = models.IntegerField()
    slug = models.SlugField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner_id"], name="u_owner"),
            models.UniqueConstraint(fields=("email",), name="u_email", condition=None),
            models.UniqueConstraint(Lower("handle"), name="u_handle"),
            models.UniqueConstraint(fields=["code"], name="u_code", condition=models.Q(tenant=1)),
            models.CheckConstraint(condition=models.Q(tenant__gte=0), name="c_tenant"),
        ]
        unique_together = [("tenant", "slug"), ("handle",)]
"""
        account = _parse_app(tmp_path, src)["Account"]
        unique = {f.name for f in account.fields if f.is_unique}
        assert unique == {"owner_id", "email", "handle"}


class TestDjangoMixinBases:
    """Only Django models contribute fields (#280)."""

    def test_unknown_base_is_still_read(self, tmp_path: Path):
        """A base built on a class outside the scanned files may be a model."""
        src = """
from django.db import models
from somewhere import Base


class Stamped(Base):
    created = models.DateTimeField()


class Post(Stamped, models.Model):
    title = models.CharField(max_length=50)
"""
        post = _parse_app(tmp_path, src)["Post"]
        assert [f.name for f in post.fields] == ["id", "created", "title"]
