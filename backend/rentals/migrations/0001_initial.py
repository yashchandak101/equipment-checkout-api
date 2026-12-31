import datetime
import django.core.validators
import django.db.models.deletion
import django.utils.timezone
import uuid
from django.db import migrations, models

from companies.rls import protect, same_company, unique_with_company


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("companies", "0004_alter_apikey_permissions"),
        ("core", "0007_asset_label_code"),
    ]

    operations = [
        migrations.CreateModel(
            name="Customer",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("full_name", models.CharField(max_length=120)),
                ("email", models.EmailField(max_length=254)),
                ("phone", models.CharField(max_length=20)),
                ("address", models.TextField(blank=True, max_length=500)),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("JK", "Jammu and Kashmir"),
                            ("HP", "Himachal Pradesh"),
                            ("PB", "Punjab"),
                            ("CH", "Chandigarh"),
                            ("UK", "Uttarakhand"),
                            ("HR", "Haryana"),
                            ("DL", "Delhi"),
                            ("RJ", "Rajasthan"),
                            ("UP", "Uttar Pradesh"),
                            ("BR", "Bihar"),
                            ("SK", "Sikkim"),
                            ("AR", "Arunachal Pradesh"),
                            ("NL", "Nagaland"),
                            ("MN", "Manipur"),
                            ("MZ", "Mizoram"),
                            ("TR", "Tripura"),
                            ("ML", "Meghalaya"),
                            ("AS", "Assam"),
                            ("WB", "West Bengal"),
                            ("JH", "Jharkhand"),
                            ("OD", "Odisha"),
                            ("CG", "Chhattisgarh"),
                            ("MP", "Madhya Pradesh"),
                            ("GJ", "Gujarat"),
                            ("DH", "Dadra and Nagar Haveli and Daman and Diu"),
                            ("MH", "Maharashtra"),
                            ("KA", "Karnataka"),
                            ("GA", "Goa"),
                            ("LD", "Lakshadweep"),
                            ("KL", "Kerala"),
                            ("TN", "Tamil Nadu"),
                            ("PY", "Puducherry"),
                            ("AN", "Andaman and Nicobar Islands"),
                            ("TS", "Telangana"),
                            ("AP", "Andhra Pradesh"),
                            ("LA", "Ladakh"),
                        ],
                        max_length=2,
                    ),
                ),
                (
                    "gstin",
                    models.CharField(
                        blank=True,
                        max_length=15,
                        validators=[
                            django.core.validators.RegexValidator(
                                "^\\d{2}[A-Z]{5}\\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$",
                                "This isn't a valid GST number.",
                            )
                        ],
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(
                        default=django.utils.timezone.now, editable=False
                    ),
                ),
                (
                    "company",
                    models.ForeignKey(
                        db_index=False,
                        editable=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="companies.company",
                    ),
                ),
            ],
            options={
                "ordering": ["full_name", "id"],
            },
        ),
        migrations.CreateModel(
            name="Product",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("name", models.CharField(max_length=120)),
                ("slug", models.SlugField(max_length=80)),
                ("description", models.TextField(blank=True, max_length=4000)),
                (
                    "daily_price",
                    models.PositiveBigIntegerField(
                        validators=[django.core.validators.MinValueValidator(100)]
                    ),
                ),
                (
                    "weekly_price",
                    models.PositiveBigIntegerField(
                        blank=True,
                        help_text="For seven days. Leave it out for no discount.",
                        null=True,
                    ),
                ),
                (
                    "deposit",
                    models.PositiveBigIntegerField(
                        default=0, help_text="For each item. Paid back."
                    ),
                ),
                ("is_published", models.BooleanField(default=False)),
                (
                    "created_at",
                    models.DateTimeField(
                        default=django.utils.timezone.now, editable=False
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "category",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="products",
                        to="core.category",
                    ),
                ),
                (
                    "company",
                    models.ForeignKey(
                        db_index=False,
                        editable=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="companies.company",
                    ),
                ),
            ],
            options={
                "ordering": ["name", "id"],
            },
        ),
        migrations.CreateModel(
            name="Rental",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "public_id",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("reference", models.CharField(editable=False, max_length=12)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("HELD", "Waiting for payment"),
                            ("CONFIRMED", "Confirmed"),
                            ("OUT", "With the customer"),
                            ("BACK", "Everything is back"),
                            ("CLOSED", "Closed"),
                            ("CANCELLED", "Cancelled"),
                            ("EXPIRED", "Not paid in time"),
                        ],
                        default="HELD",
                        max_length=12,
                    ),
                ),
                ("first_day", models.DateField()),
                ("last_day", models.DateField()),
                ("starts_at", models.DateTimeField()),
                ("ends_at", models.DateTimeField()),
                ("rent", models.PositiveBigIntegerField()),
                ("cgst", models.PositiveBigIntegerField(default=0)),
                ("sgst", models.PositiveBigIntegerField(default=0)),
                ("igst", models.PositiveBigIntegerField(default=0)),
                ("deposit", models.PositiveBigIntegerField()),
                ("late_fee", models.PositiveBigIntegerField(default=0)),
                ("damage_fee", models.PositiveBigIntegerField(default=0)),
                ("fee_gst", models.PositiveBigIntegerField(default=0)),
                ("request_key", models.CharField(editable=False, max_length=64)),
                ("held_until", models.DateTimeField()),
                ("reminded_at", models.DateTimeField(editable=False, null=True)),
                (
                    "created_at",
                    models.DateTimeField(
                        default=django.utils.timezone.now, editable=False
                    ),
                ),
                ("handed_over_at", models.DateTimeField(blank=True, null=True)),
                ("returned_at", models.DateTimeField(blank=True, null=True)),
                ("ended_at", models.DateTimeField(blank=True, null=True)),
                (
                    "company",
                    models.ForeignKey(
                        db_index=False,
                        editable=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="companies.company",
                    ),
                ),
                (
                    "customer",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="rentals",
                        to="rentals.customer",
                    ),
                ),
            ],
            options={
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="RentalLine",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "quantity",
                    models.PositiveSmallIntegerField(
                        validators=[django.core.validators.MinValueValidator(1)]
                    ),
                ),
                ("daily_price", models.PositiveBigIntegerField()),
                ("rent", models.PositiveBigIntegerField()),
                ("deposit", models.PositiveBigIntegerField()),
                (
                    "company",
                    models.ForeignKey(
                        db_index=False,
                        editable=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="companies.company",
                    ),
                ),
                (
                    "product",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="lines",
                        to="rentals.product",
                    ),
                ),
                (
                    "rental",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="lines",
                        to="rentals.rental",
                    ),
                ),
            ],
            options={
                "ordering": ["id"],
            },
        ),
        migrations.CreateModel(
            name="Shop",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "is_open",
                    models.BooleanField(
                        default=False, help_text="Customers can see it and rent."
                    ),
                ),
                ("about", models.TextField(blank=True, max_length=2000)),
                (
                    "address",
                    models.TextField(
                        blank=True, help_text="Where to pick items up.", max_length=500
                    ),
                ),
                ("phone", models.CharField(blank=True, max_length=20)),
                ("opens_at", models.TimeField(default=datetime.time(10, 0))),
                ("closes_at", models.TimeField(default=datetime.time(19, 0))),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("JK", "Jammu and Kashmir"),
                            ("HP", "Himachal Pradesh"),
                            ("PB", "Punjab"),
                            ("CH", "Chandigarh"),
                            ("UK", "Uttarakhand"),
                            ("HR", "Haryana"),
                            ("DL", "Delhi"),
                            ("RJ", "Rajasthan"),
                            ("UP", "Uttar Pradesh"),
                            ("BR", "Bihar"),
                            ("SK", "Sikkim"),
                            ("AR", "Arunachal Pradesh"),
                            ("NL", "Nagaland"),
                            ("MN", "Manipur"),
                            ("MZ", "Mizoram"),
                            ("TR", "Tripura"),
                            ("ML", "Meghalaya"),
                            ("AS", "Assam"),
                            ("WB", "West Bengal"),
                            ("JH", "Jharkhand"),
                            ("OD", "Odisha"),
                            ("CG", "Chhattisgarh"),
                            ("MP", "Madhya Pradesh"),
                            ("GJ", "Gujarat"),
                            ("DH", "Dadra and Nagar Haveli and Daman and Diu"),
                            ("MH", "Maharashtra"),
                            ("KA", "Karnataka"),
                            ("GA", "Goa"),
                            ("LD", "Lakshadweep"),
                            ("KL", "Kerala"),
                            ("TN", "Tamil Nadu"),
                            ("PY", "Puducherry"),
                            ("AN", "Andaman and Nicobar Islands"),
                            ("TS", "Telangana"),
                            ("AP", "Andhra Pradesh"),
                            ("LA", "Ladakh"),
                        ],
                        default="MP",
                        max_length=2,
                    ),
                ),
                (
                    "gstin",
                    models.CharField(
                        blank=True,
                        max_length=15,
                        validators=[
                            django.core.validators.RegexValidator(
                                "^\\d{2}[A-Z]{5}\\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$",
                                "This isn't a valid GST number.",
                            )
                        ],
                    ),
                ),
                (
                    "legal_name",
                    models.CharField(
                        blank=True, help_text="For invoices.", max_length=120
                    ),
                ),
                (
                    "free_cancellation_hours",
                    models.PositiveSmallIntegerField(
                        default=24,
                        help_text="Cancelling later than this before the pickup costs one day.",
                        validators=[django.core.validators.MaxValueValidator(720)],
                    ),
                ),
                (
                    "company",
                    models.ForeignKey(
                        db_index=False,
                        editable=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="companies.company",
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="customer",
            constraint=models.UniqueConstraint(
                fields=("company", "email"), name="customer_email_per_company"
            ),
        ),
        migrations.AddConstraint(
            model_name="product",
            constraint=models.UniqueConstraint(
                fields=("company", "slug"), name="product_slug_per_company"
            ),
        ),
        migrations.AddConstraint(
            model_name="product",
            constraint=models.CheckConstraint(
                condition=models.Q(("daily_price__gt", 0)), name="product_has_a_price"
            ),
        ),
        migrations.AddIndex(
            model_name="rental",
            index=models.Index(fields=["company", "-id"], name="rental_newest"),
        ),
        migrations.AddIndex(
            model_name="rental",
            index=models.Index(
                fields=["company", "status", "starts_at"], name="rental_by_status"
            ),
        ),
        migrations.AddIndex(
            model_name="rental",
            index=models.Index(
                condition=models.Q(("status", "HELD")),
                fields=["held_until"],
                name="rental_unpaid_hold",
            ),
        ),
        migrations.AddConstraint(
            model_name="rental",
            constraint=models.UniqueConstraint(
                fields=("company", "reference"), name="rental_reference_per_company"
            ),
        ),
        migrations.AddConstraint(
            model_name="rental",
            constraint=models.UniqueConstraint(
                fields=("company", "request_key"), name="rental_request_per_company"
            ),
        ),
        migrations.AddConstraint(
            model_name="rental",
            constraint=models.CheckConstraint(
                condition=models.Q(("last_day__gte", models.F("first_day"))),
                name="rental_ends_after_it_starts",
            ),
        ),
        migrations.AddConstraint(
            model_name="rental",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("igst", 0), models.Q(("cgst", 0), ("sgst", 0)), _connector="OR"
                ),
                name="rental_has_one_kind_of_gst",
            ),
        ),
        migrations.AddConstraint(
            model_name="rentalline",
            constraint=models.UniqueConstraint(
                fields=("rental", "product"), name="product_once_per_rental"
            ),
        ),
        migrations.AddConstraint(
            model_name="rentalline",
            constraint=models.CheckConstraint(
                condition=models.Q(("quantity__gt", 0)), name="line_has_items"
            ),
        ),
        migrations.AddConstraint(
            model_name="shop",
            constraint=models.UniqueConstraint(
                fields=("company",), name="one_shop_per_company"
            ),
        ),
        migrations.AddConstraint(
            model_name="shop",
            constraint=models.CheckConstraint(
                condition=models.Q(("closes_at__gt", models.F("opens_at"))),
                name="shop_closes_after_it_opens",
            ),
        ),
            *[
            unique_with_company(f"rentals_{table}")
            for table in ["product", "customer", "rental"]
        ],
        same_company("rentals_product", "category_id", "core_category"),
        same_company("rentals_rental", "customer_id", "rentals_customer"),
        same_company("rentals_rentalline", "rental_id", "rentals_rental", on_delete="CASCADE"),
        same_company("rentals_rentalline", "product_id", "rentals_product"),
        *[
            protect(f"rentals_{table}")
            for table in ["shop", "product", "customer", "rental", "rentalline"]
        ],
    ]
