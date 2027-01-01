"""Annotated relationships on an abstract base and its concrete subclass."""

from django.db import models


class Owner(models.Model):
    pass


class Owned(models.Model):
    owner: models.ForeignKey = models.ForeignKey(
        Owner, on_delete=models.SET_NULL, null=True, db_column="owned_by"
    )

    class Meta:
        abstract = True


class Item(Owned):
    watchers: models.ManyToManyField = models.ManyToManyField(Owner, related_name="watched")
