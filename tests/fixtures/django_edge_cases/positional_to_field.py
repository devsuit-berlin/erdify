"""Django's two relation constructors take to_field in different positions."""

from django.db import models


class Product(models.Model):
    sku = models.CharField(max_length=20, unique=True, db_column="product_code")


class Manual(models.Model):
    product = models.OneToOneField(Product, models.CASCADE, "sku", primary_key=True)


class Revision(models.Model):
    manual = models.ForeignKey(Manual, models.CASCADE)
    product = models.ForeignKey(Product, models.CASCADE, "revisions", None, None, False, "sku")
