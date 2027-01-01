"""Only an explicit intermediary replaces a direct many-to-many edge."""

from django.db import models


class Person(models.Model):
    pass


class Team(models.Model):
    members = models.ManyToManyField(Person, "teams", None, None, False, "Membership")
    guests = models.ManyToManyField(Person, related_name="visits", through=None)
    fans = models.ManyToManyField(Person, "favorites", None, None, False, None)


class Membership(models.Model):
    person = models.ForeignKey(Person, on_delete=models.CASCADE)
    team = models.ForeignKey(Team, on_delete=models.CASCADE)
