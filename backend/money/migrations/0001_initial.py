import django.db.models.deletion
import django.utils.timezone
import uuid
from django.db import migrations, models

from companies.rls import protect, same_company, unique_with_company


TABLES = [
    "entry",
    "posting",
    "paymentaccount",
    "payment",
    "refund",
    "invoice",
    "invoicecounter",
    "payout",
    "mismatch",
    "practiceorder",
    "practicerefund",
]

# Runs when the transaction ends, because an entry's postings are added one after the other.
# It has to see them even if the connection already works for another company by then.
ENTRIES_BALANCE = """
CREATE FUNCTION entry_must_balance() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    scope text := COALESCE(current_setting('app.all_companies', true), '');
    checked uuid;
    parts integer;
    total bigint;
BEGIN
    IF TG_TABLE_NAME = 'money_entry' THEN
        checked := NEW.id;
    ELSE
        checked := NEW.entry_id;
    END IF;
    PERFORM set_config('app.all_companies', 'on', true);
    SELECT count(*), COALESCE(sum(amount), 0) INTO parts, total
        FROM money_posting WHERE entry_id = checked;
    PERFORM set_config('app.all_companies', scope, true);
    IF parts = 0 AND current_setting('app.erase_company', true) = NEW.company_id::text THEN
        RETURN NULL;  -- The company was erased in the same transaction, with its books.
    END IF;
    IF parts < 2 OR total <> 0 THEN
        RAISE EXCEPTION 'entry % has % postings that add up to %, not to zero', checked, parts, total
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER entries_balance AFTER INSERT ON money_entry
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION entry_must_balance();
CREATE CONSTRAINT TRIGGER entries_balance AFTER INSERT ON money_posting
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION entry_must_balance();
"""
DROP_ENTRIES_BALANCE = """
DROP TRIGGER entries_balance ON money_posting;
DROP TRIGGER entries_balance ON money_entry;
DROP FUNCTION entry_must_balance();
"""

# Like the history of equipment: only erasing the whole company deletes these.
THE_PAST_STAYS = """
CREATE FUNCTION refuse_ledger_changes() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE'
       AND current_setting('app.erase_company', true) = OLD.company_id::text THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'the books are append-only, so % was refused', TG_OP
        USING ERRCODE = 'restrict_violation';
END $$;
CREATE TRIGGER the_past_stays BEFORE UPDATE OR DELETE ON money_entry
    FOR EACH ROW EXECUTE FUNCTION refuse_ledger_changes();
CREATE TRIGGER the_past_stays BEFORE UPDATE OR DELETE ON money_posting
    FOR EACH ROW EXECUTE FUNCTION refuse_ledger_changes();
CREATE TRIGGER the_past_stays BEFORE UPDATE OR DELETE ON money_invoice
    FOR EACH ROW EXECUTE FUNCTION refuse_ledger_changes();
"""
DROP_THE_PAST_STAYS = """
DROP TRIGGER the_past_stays ON money_invoice;
DROP TRIGGER the_past_stays ON money_posting;
DROP TRIGGER the_past_stays ON money_entry;
DROP FUNCTION refuse_ledger_changes();
"""

class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("companies", "0004_alter_apikey_permissions"),
        ("rentals", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Entry",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid7,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("PAID", "Payment received"),
                            ("HANDED_OVER", "Rental started"),
                            ("SETTLED", "Fees at the end"),
                            ("CANCELLED", "Rental cancelled"),
                            ("REFUND", "Refund started"),
                            ("REFUNDED", "Refund done"),
                            ("PAYOUT", "Paid out to the bank"),
                        ],
                        max_length=16,
                    ),
                ),
                ("source", models.CharField(max_length=80)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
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
                    "rental",
                    models.ForeignKey(
                        db_constraint=False,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="entries",
                        to="rentals.rental",
                    ),
                ),
            ],
            options={
                "verbose_name_plural": "entries",
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="Invoice",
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
                ("year", models.CharField(help_text="Such as 26-27.", max_length=5)),
                ("number", models.PositiveIntegerField()),
                ("content", models.JSONField()),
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
                (
                    "rental",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="invoices",
                        to="rentals.rental",
                    ),
                ),
            ],
            options={
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="InvoiceCounter",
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
                ("year", models.CharField(max_length=5)),
                ("last", models.PositiveIntegerField(default=0)),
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
        migrations.CreateModel(
            name="Mismatch",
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
                    "kind",
                    models.CharField(
                        choices=[
                            ("UNKNOWN_HERE", "The provider has it, and we don't"),
                            ("UNKNOWN_THERE", "We have it, and the provider doesn't"),
                            ("OTHER_AMOUNT", "The amounts are different"),
                        ],
                        max_length=16,
                    ),
                ),
                ("number", models.CharField(max_length=64)),
                ("ours", models.BigIntegerField(null=True)),
                ("theirs", models.BigIntegerField(null=True)),
                (
                    "found_at",
                    models.DateTimeField(
                        default=django.utils.timezone.now, editable=False
                    ),
                ),
                ("solved_at", models.DateTimeField(blank=True, null=True)),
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
                "verbose_name_plural": "mismatches",
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="PaymentAccount",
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
                    "provider",
                    models.CharField(
                        choices=[
                            ("practice", "Practice bank"),
                            ("razorpay", "Razorpay"),
                        ],
                        max_length=16,
                    ),
                ),
                ("key_id", models.CharField(max_length=64)),
                ("key_secret", models.TextField(editable=False)),
                ("webhook_secret", models.TextField(editable=False)),
                (
                    "connected_at",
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
        ),
        migrations.CreateModel(
            name="Payout",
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
                    "provider",
                    models.CharField(
                        choices=[
                            ("practice", "Practice bank"),
                            ("razorpay", "Razorpay"),
                        ],
                        max_length=16,
                    ),
                ),
                ("payout_number", models.CharField(max_length=64)),
                (
                    "amount",
                    models.BigIntegerField(help_text="What arrives in the bank."),
                ),
                ("charges", models.PositiveBigIntegerField()),
                ("paid_on", models.DateField()),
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
                "ordering": ["-paid_on", "-id"],
            },
        ),
        migrations.CreateModel(
            name="Payment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid7,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "purpose",
                    models.CharField(
                        choices=[
                            ("RENTAL", "Rent and deposit"),
                            ("REST", "What the deposit didn't cover"),
                        ],
                        default="RENTAL",
                        max_length=8,
                    ),
                ),
                (
                    "provider",
                    models.CharField(
                        choices=[
                            ("practice", "Practice bank"),
                            ("razorpay", "Razorpay"),
                        ],
                        max_length=16,
                    ),
                ),
                ("order_number", models.CharField(max_length=64)),
                ("payment_number", models.CharField(blank=True, max_length=64)),
                ("amount", models.PositiveBigIntegerField()),
                ("refunded", models.PositiveBigIntegerField(default=0)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("PENDING", "Not paid yet"),
                            ("PAID", "Paid"),
                            ("FAILED", "Failed"),
                        ],
                        default="PENDING",
                        max_length=8,
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(
                        default=django.utils.timezone.now, editable=False
                    ),
                ),
                ("paid_at", models.DateTimeField(blank=True, null=True)),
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
                    "rental",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="payments",
                        to="rentals.rental",
                    ),
                ),
                (
                    "payout",
                    models.ForeignKey(
                        db_constraint=False,
                        help_text="With which payout it reached the bank.",
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="payments",
                        to="money.payout",
                    ),
                ),
            ],
            options={
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="Posting",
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
                    "account",
                    models.CharField(
                        choices=[
                            ("provider", "At the payment provider"),
                            ("bank", "In the bank"),
                            ("receivable", "Owed by customers"),
                            ("advances", "Paid ahead by customers"),
                            ("deposits", "Deposits"),
                            ("refunds", "Refunds on their way"),
                            ("cgst", "CGST to pay"),
                            ("sgst", "SGST to pay"),
                            ("igst", "IGST to pay"),
                            ("rent", "Rent"),
                            ("fees", "Late and cancellation fees"),
                            ("damages", "Paid for damage"),
                            ("provider_cost", "Payment provider's charges"),
                        ],
                        max_length=16,
                    ),
                ),
                ("amount", models.BigIntegerField()),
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
                    "entry",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="postings",
                        to="money.entry",
                    ),
                ),
            ],
            options={
                "ordering": ["id"],
            },
        ),
        migrations.CreateModel(
            name="PracticeOrder",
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
                ("order_number", models.CharField(max_length=64, unique=True)),
                ("payment_number", models.CharField(blank=True, max_length=64)),
                ("amount", models.PositiveBigIntegerField()),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("OPEN", "Open"),
                            ("PAID", "Paid"),
                            ("DECLINED", "Declined"),
                        ],
                        default="OPEN",
                        max_length=8,
                    ),
                ),
                ("paid_at", models.DateTimeField(null=True)),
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
                "abstract": False,
            },
        ),
        migrations.CreateModel(
            name="PracticeRefund",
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
                ("key", models.CharField(max_length=64, unique=True)),
                ("refund_number", models.CharField(max_length=64, unique=True)),
                ("amount", models.PositiveBigIntegerField()),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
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
                    "order",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="refunds",
                        to="money.practiceorder",
                    ),
                ),
            ],
            options={
                "abstract": False,
            },
        ),
        migrations.CreateModel(
            name="Refund",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid7,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("amount", models.PositiveBigIntegerField()),
                (
                    "reason",
                    models.CharField(
                        choices=[
                            ("DEPOSIT", "Deposit"),
                            ("CANCELLED", "Cancelled"),
                            ("NOT_NEEDED", "Paid too late, or twice"),
                        ],
                        max_length=12,
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("PENDING", "On its way"),
                            ("DONE", "Paid back"),
                            ("FAILED", "Needs someone to look at it"),
                        ],
                        default="PENDING",
                        max_length=8,
                    ),
                ),
                ("refund_number", models.CharField(blank=True, max_length=64)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                (
                    "next_attempt_at",
                    models.DateTimeField(default=django.utils.timezone.now),
                ),
                ("last_error", models.CharField(blank=True, max_length=300)),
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
                (
                    "payment",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="refunds",
                        to="money.payment",
                    ),
                ),
            ],
            options={
                "ordering": ["-id"],
            },
        ),
        migrations.AddIndex(
            model_name="entry",
            index=models.Index(fields=["company", "-id"], name="entry_newest"),
        ),
        migrations.AddConstraint(
            model_name="entry",
            constraint=models.UniqueConstraint(
                fields=("company", "source"), name="entry_once_per_source"
            ),
        ),
        migrations.AddConstraint(
            model_name="invoice",
            constraint=models.UniqueConstraint(
                fields=("company", "year", "number"), name="invoice_number_per_year"
            ),
        ),
        migrations.AddConstraint(
            model_name="invoicecounter",
            constraint=models.UniqueConstraint(
                fields=("company", "year"), name="one_counter_per_year"
            ),
        ),
        migrations.AddConstraint(
            model_name="mismatch",
            constraint=models.UniqueConstraint(
                fields=("company", "kind", "number"), name="mismatch_once"
            ),
        ),
        migrations.AddConstraint(
            model_name="paymentaccount",
            constraint=models.UniqueConstraint(
                fields=("company",), name="one_payment_account_per_company"
            ),
        ),
        migrations.AddConstraint(
            model_name="payout",
            constraint=models.UniqueConstraint(
                fields=("company", "provider", "payout_number"), name="payout_once"
            ),
        ),
        migrations.AddIndex(
            model_name="payment",
            index=models.Index(
                condition=models.Q(("status", "PENDING")),
                fields=["created_at"],
                name="payment_pending",
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.UniqueConstraint(
                fields=("provider", "order_number"), name="payment_order_number"
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.UniqueConstraint(
                condition=models.Q(("payment_number", ""), _negated=True),
                fields=("provider", "payment_number"),
                name="payment_number_once",
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.CheckConstraint(
                condition=models.Q(("amount__gt", 0)), name="payment_is_for_something"
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.CheckConstraint(
                condition=models.Q(("refunded__lte", models.F("amount"))),
                name="never_refund_more_than_was_paid",
            ),
        ),
        migrations.AddIndex(
            model_name="posting",
            index=models.Index(
                fields=["company", "account"],
                include=("amount",),
                name="posting_balance",
            ),
        ),
        migrations.AddConstraint(
            model_name="posting",
            constraint=models.CheckConstraint(
                condition=models.Q(("amount", 0), _negated=True),
                name="posting_moves_money",
            ),
        ),
        migrations.AddIndex(
            model_name="refund",
            index=models.Index(
                condition=models.Q(("status", "PENDING")),
                fields=["next_attempt_at"],
                name="refund_due",
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=models.Q(("amount__gt", 0)), name="refund_is_something"
            ),
        ),
            *[
            unique_with_company(f"money_{table}")
            for table in ["entry", "payment", "payout", "practiceorder"]
        ],
        *[
            same_company(f"money_{table}", "rental_id", "rentals_rental")
            for table in ["entry", "payment", "invoice"]
        ],
        same_company("money_posting", "entry_id", "money_entry"),
        same_company("money_payment", "payout_id", "money_payout"),
        same_company("money_refund", "payment_id", "money_payment"),
        same_company("money_practicerefund", "order_id", "money_practiceorder"),
        *[protect(f"money_{table}") for table in TABLES],
        migrations.RunSQL(ENTRIES_BALANCE, DROP_ENTRIES_BALANCE),
        migrations.RunSQL(THE_PAST_STAYS, DROP_THE_PAST_STAYS),
    ]
