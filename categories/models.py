"""Kinds of services, the same for all businesses, so that customers can compare and search."""

import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _


class Category(models.Model):
    """Two levels: "Hair" and in it "Haircut". Administrators make the list in the admin site."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(_("name"), max_length=100)
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="subcategories",
        limit_choices_to={"parent": None}, verbose_name=_("main category"),
        help_text=_("Empty: this is a main category itself."),
    )

    class Meta:
        ordering = ["name"]
        verbose_name_plural = _("categories")
        constraints = [
            models.UniqueConstraint(
                Lower("name"), "parent", name="categories_unique_name", nulls_distinct=False,
                violation_error_message=_("There is already a category with this name."),
            ),
        ]

    def __str__(self):
        return f"{self.parent.name} › {self.name}" if self.parent else self.name

    def clean(self):
        if self.parent is None:
            return
        if self.parent.parent_id or self.parent == self:
            raise ValidationError({"parent": _("Choose a main category.")})
        if self.subcategories.exists():
            raise ValidationError({"parent": _("It has subcategories, so it must stay a main category.")})
