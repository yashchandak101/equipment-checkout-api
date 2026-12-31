import django.db.models.deletion
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeBoundary, RangeOperators
from django.contrib.postgres.operations import (
    AddConstraintNotValid,
    AddIndexConcurrently,
    ValidateConstraint,
)
from django.db import migrations, models
from django.db.models import Q

import core.models
from companies.rls import same_company

STAFF = Q(employee__isnull=False, rental__isnull=True)
CUSTOMER = Q(employee__isnull=True, rental__isnull=False)


def link_to(target, related_name):
    return models.ForeignKey(
        db_constraint=False,
        db_index=False,
        null=True,
        on_delete=django.db.models.deletion.PROTECT,
        related_name=related_name,
        to=target,
        blank=target == "rentals.product",
    )


def no_overlap(**options):
    return ExclusionConstraint(
        name="no_overlapping_reservations",
        condition=Q(status="ACTIVE"),
        expressions=[
            ("asset", RangeOperators.EQUAL),
            (
                core.models.TimeRange("starts_at", "ends_at", RangeBoundary()),
                RangeOperators.OVERLAPS,
            ),
        ],
        **options,
    )


class Migration(migrations.Migration):
    """An item can now be with a customer who rents it, instead of with an employee.

    Like 0003, this doesn't block anyone: new columns start empty, indexes are built
    CONCURRENTLY, and the new rule is only checked afterwards. The one exception is the rule
    against overlapping bookings. PostgreSQL can't change it in place, so bookings wait while
    it's built again. It only covers active bookings, so that takes milliseconds.
    """

    atomic = False

    dependencies = [("core", "0007_asset_label_code"), ("rentals", "0001_initial")]

    operations = [
        migrations.AddField("asset", "product", link_to("rentals.product", "items")),
        migrations.AddField("checkout", "rental", link_to("rentals.rental", "checkouts")),
        migrations.AddField("reservation", "rental", link_to("rentals.rental", "reservations")),
        *[
            migrations.AlterField(
                name,
                "employee",
                models.ForeignKey(
                    db_constraint=False,
                    db_index=False,
                    null=True,
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name=related_name,
                    to="core.employee",
                ),
            )
            for name, related_name in [("checkout", "checkouts"), ("reservation", "reservations")]
        ],
        *[
            AddIndexConcurrently(
                model,
                models.Index(fields=[field], condition=Q(**{f"{field}__isnull": False}), name=name),
            )
            for model, field, name in [
                ("asset", "product", "asset_by_product"),
                ("checkout", "rental", "checkout_by_rental"),
                ("reservation", "rental", "reservation_by_rental"),
            ]
        ],
        *[
            step
            for model in ["checkout", "reservation"]
            for step in (
                AddConstraintNotValid(
                    model,
                    models.CheckConstraint(
                        condition=STAFF | CUSTOMER, name=f"{model}_has_one_holder"
                    ),
                ),
                ValidateConstraint(model, f"{model}_has_one_holder"),
            )
        ],
        same_company("core_asset", "product_id", "rentals_product"),
        same_company("core_checkout", "rental_id", "rentals_rental"),
        same_company("core_reservation", "rental_id", "rentals_rental"),
        migrations.RemoveConstraint("reservation", "no_overlapping_reservations"),
        migrations.AddConstraint(
            "reservation", no_overlap(deferrable=models.Deferrable.IMMEDIATE)
        ),
    ]
