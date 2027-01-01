"""The rules for checking out, returning and booking equipment.

Each function is one transaction. They all lock the asset row first and the
employee row second. Because the order never changes, two requests can't end up
waiting for each other.

The locks let us explain why a request was refused. The constraints in
models.py are the safety net: even code that skips this module can't create a
second open check-out for an asset, or bookings that overlap.

Every change also records an event, in the same transaction.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db import IntegrityError, connection, transaction
from django.db.models import Max, Q
from django.dispatch import Signal
from django.utils import timezone
from psycopg.errors import ExclusionViolation

from common import clock
from companies.models import Company
from events.models import Event
from events.services import new_event, record
from photos.models import Photo
from photos.services import attach

from . import exceptions
from .models import Asset, CheckOut, Employee, Reservation
from .tags import new_tags

MAX_ACTIVE_RESERVATIONS = 5
MAX_BOOKING_AHEAD = timedelta(days=90)
# A booking that nobody collects is released this long after it starts.
PICKUP_WINDOW = timedelta(hours=24)

# How long a phone can be offline and still tell us what happened in the meantime.
OFFLINE_FOR = timedelta(days=3)
# Clocks are never exactly the same. Without this, handing an item to the next person could look
# as if they took it a few seconds before it was returned.
CLOCKS_DIFFER_BY = timedelta(minutes=1)

BATCH_SIZE = 1000


# For other parts of the product that care, such as rentals. It's sent in the transaction that
# returns the item, so if they fail, nothing was returned.
item_returned = Signal()


def holder_of(record: CheckOut | Reservation) -> dict[str, str | None]:
    """An employee, or the rental of a customer."""
    return {
        "employee_code": record.employee.employee_code if record.employee else None,
        "employee_name": record.employee.full_name if record.employee else None,
        "rental": record.rental.reference if record.rental else None,
    }


def checkout_event(
    event_type: Event.Type, checkout: CheckOut, actor: Employee | None = None
) -> Event:
    data = {
        "checkout_id": checkout.pk,
        "asset_tag": checkout.asset.asset_tag,
        **holder_of(checkout),
        "checked_out_at": checkout.checked_out_at,
        "due_at": checkout.due_at,
        "returned_at": checkout.returned_at,
        "condition_note": checkout.condition_note,
        "missing": checkout.missing,
        "asset_status": checkout.asset.status,
    }
    return new_event(event_type, checkout.company_id, data, actor, asset_id=checkout.asset_id)


def asset_event(event_type: Event.Type, asset: Asset, actor: Employee | None = None) -> Event:
    data = {"asset_tag": asset.asset_tag, "name": asset.name, "asset_status": asset.status}
    return new_event(event_type, asset.company_id, data, actor, asset_id=asset.pk)


def reservation_event(
    event_type: Event.Type, booking: Reservation, actor: Employee | None = None
) -> Event:
    data = {
        "reservation_id": booking.pk,
        "asset_tag": booking.asset.asset_tag,
        **holder_of(booking),
        "starts_at": booking.starts_at,
        "ends_at": booking.ends_at,
    }
    return new_event(event_type, booking.company_id, data, actor, asset_id=booking.asset_id)


@transaction.atomic
def add_asset(
    company_id: int, *, actor: Employee | None = None, asset_tag: str = "", **fields: Any
) -> Asset:
    """Without a tag, it gets the next number of its category."""
    for tries_left in reversed(range(3)):
        tag = asset_tag or new_tags(company_id)(fields["category"].name)
        try:
            with transaction.atomic():
                asset = Asset.objects.create(company_id=company_id, asset_tag=tag, **fields)
            break
        except IntegrityError as error:
            # Two people who add something at once can get the same number. One of them gets
            # the next one then.
            if asset_tag or not tries_left:
                raise exceptions.AssetTagTaken() from error
    record([asset_event(Event.Type.ASSET_ADDED, asset, actor)])
    return asset


@transaction.atomic
def change_asset(asset_id: int, *, actor: Employee | None = None, **changes: Any) -> Asset:
    asset = lock_asset(pk=asset_id)
    for name, value in changes.items():
        setattr(asset, name, value)
    try:
        with transaction.atomic():
            asset.save(update_fields=[*changes, "updated_at"])
    except IntegrityError as error:
        raise exceptions.AssetTagTaken() from error
    record([asset_event(Event.Type.ASSET_CHANGED, asset, actor)])
    return asset


def lock_asset(**lookup: object) -> Asset:
    # NO KEY UPDATE still makes other writers wait, but not inserts that only
    # reference the asset, such as a row in its history.
    asset = Asset.objects.select_for_update(no_key=True).filter(**lookup).first()
    if asset is None:
        raise exceptions.NotFound("There's no item with that tag.")
    return asset


def lock_employee(company_id: int, employee_code: str) -> Employee:
    employees = Employee.objects.select_for_update(no_key=True)
    employee = employees.filter(company_id=company_id, employee_code=employee_code).first()
    if employee is None:
        raise exceptions.NotFound("There's no employee with that code.")
    if not employee.is_active:
        raise exceptions.EmployeeInactive()
    return employee


def real_time(happened_at: datetime | None) -> datetime:
    """When something happened. A phone that was offline tells us afterwards."""
    now = clock.now()
    if happened_at is None or happened_at >= now - CLOCKS_DIFFER_BY:
        return now
    if happened_at < now - OFFLINE_FOR:
        raise exceptions.TooLongAgo()
    return happened_at


def on_their_clock(company: Company, moment: datetime) -> str:
    """For messages. People expect their company's time, not UTC."""
    return f"{moment.astimezone(ZoneInfo(company.timezone)):%-d %b, %-I:%M %p}"


@transaction.atomic
def check_out(
    company_id: int,
    *,
    asset_tag: str,
    employee_code: str,
    due_at: datetime,
    happened_at: datetime | None = None,
    photos: Sequence[UUID] = (),
    actor: Employee | None = None,
) -> CheckOut:
    taken_at = real_time(happened_at)
    company = Company.objects.get(pk=company_id)
    if not taken_at < due_at <= taken_at + timedelta(days=company.longest_loan_days):
        raise exceptions.InvalidPeriod(
            "The return time has to be in the future, and at most"
            f" {company.longest_loan_days} days away."
        )

    asset = lock_asset(company_id=company_id, asset_tag=asset_tag)
    employee = lock_employee(company_id, employee_code)
    if asset.status != Asset.Status.AVAILABLE:
        raise exceptions.AssetUnavailable()
    if happened_at:
        last_return = asset.checkouts.aggregate(last=Max("returned_at"))["last"] or taken_at
        if last_return > taken_at + CLOCKS_DIFFER_BY:
            raise exceptions.AssetUnavailable("Someone else had this item at that time.")
        taken_at = max(taken_at, last_return)
    still_out = employee.checkouts.filter(returned_at=None).count()
    if still_out >= company.items_per_person:
        raise exceptions.CheckoutLimitReached(
            f"{employee.full_name} already has {still_out} items. One has to come back first."
        )

    bookings = list(asset.reservations.active().overlapping(taken_at, due_at))
    for booking in bookings:
        if booking.employee_id != employee.pk:
            raise exceptions.AssetReserved(
                f"Someone booked this item from {on_their_clock(company, booking.starts_at)}."
            )

    checkout = CheckOut.objects.create(
        company_id=company_id,
        asset=asset,
        employee=employee,
        checked_out_at=taken_at,
        due_at=due_at,
    )
    asset.status = Asset.Status.CHECKED_OUT
    asset.save(update_fields=["status", "updated_at"])
    for booking in bookings:
        booking.status = Reservation.Status.FULFILLED
        booking.checkout = checkout
    Reservation.objects.bulk_update(bookings, ["status", "checkout"])
    attach(checkout, photos, Photo.Moment.TAKEN, actor)
    record([checkout_event(Event.Type.CHECKED_OUT, checkout, actor)])
    return checkout


@transaction.atomic
def return_checkout(
    checkout_id: int,
    *,
    condition_note: str = "",
    needs_maintenance: bool = False,
    missing: Sequence[str] = (),
    happened_at: datetime | None = None,
    photos: Sequence[UUID] = (),
    actor: Employee | None = None,
) -> CheckOut:
    checkout = CheckOut.objects.select_related("employee", "rental").get(pk=checkout_id)
    asset = lock_asset(pk=checkout.asset_id)
    # Read it again now that we hold the lock. Someone may have just returned it.
    checkout.refresh_from_db(fields=["returned_at"])
    if checkout.returned_at is not None:
        raise exceptions.AlreadyReturned()
    if unknown := set(missing) - set(checkout.parts):
        raise exceptions.UnknownPart(f"{min(unknown)} didn't go along with this item.")

    checkout.asset = asset
    checkout.returned_at = max(real_time(happened_at), checkout.checked_out_at)
    checkout.condition_note = condition_note
    checkout.missing = [part for part in checkout.parts if part in missing]
    checkout.save(update_fields=["returned_at", "condition_note", "missing"])
    attach(checkout, photos, Photo.Moment.RETURNED, actor)
    asset.status = Asset.Status.MAINTENANCE if needs_maintenance else Asset.Status.AVAILABLE
    asset.save(update_fields=["status", "updated_at"])
    record([checkout_event(Event.Type.RETURNED, checkout, actor)])
    item_returned.send(sender=CheckOut, checkout=checkout)
    return checkout


@transaction.atomic
def finish_maintenance(asset_id: int, *, actor: Employee | None = None) -> Asset:
    asset = lock_asset(pk=asset_id)
    if asset.status != Asset.Status.MAINTENANCE:
        raise exceptions.NotInMaintenance()
    asset.status = Asset.Status.AVAILABLE
    asset.save(update_fields=["status", "updated_at"])
    record([asset_event(Event.Type.MAINTENANCE_FINISHED, asset, actor)])
    return asset


@transaction.atomic
def reserve(
    company_id: int,
    *,
    asset_tag: str,
    employee_code: str,
    starts_at: datetime,
    ends_at: datetime,
    actor: Employee | None = None,
) -> Reservation:
    now = timezone.now()
    if not now < starts_at <= now + MAX_BOOKING_AHEAD:
        raise exceptions.InvalidPeriod(
            f"A booking has to start in the future, and at most {MAX_BOOKING_AHEAD.days} days away."
        )
    longest = Company.objects.get(pk=company_id).longest_loan_days
    if not starts_at < ends_at <= starts_at + timedelta(days=longest):
        raise exceptions.InvalidPeriod(
            f"A booking has to end after it starts, and can take at most {longest} days."
        )

    asset = lock_asset(company_id=company_id, asset_tag=asset_tag)
    employee = lock_employee(company_id, employee_code)
    if employee.reservations.active().count() >= MAX_ACTIVE_RESERVATIONS:
        raise exceptions.ReservationLimitReached(
            f"{employee.full_name} already has {MAX_ACTIVE_RESERVATIONS} bookings coming up."
        )
    if asset.checkouts.filter(returned_at=None, due_at__gt=starts_at).exists():
        raise exceptions.ReservationClash()

    try:
        with transaction.atomic():
            booking = Reservation.objects.create(
                company_id=company_id,
                asset=asset,
                employee=employee,
                starts_at=starts_at,
                ends_at=ends_at,
            )
    except IntegrityError as error:
        if isinstance(error.__cause__, ExclusionViolation):
            raise exceptions.ReservationClash() from error
        raise
    record([reservation_event(Event.Type.RESERVED, booking, actor)])
    return booking


@transaction.atomic
def cancel_reservation(reservation_id: int, *, actor: Employee | None = None) -> Reservation:
    booking = (
        Reservation.objects.select_for_update(of=("self",), no_key=True)
        .select_related("asset", "employee")
        .get(pk=reservation_id)
    )
    if booking.status != Reservation.Status.ACTIVE:
        raise exceptions.ReservationClosed()
    if booking.rental_id:
        raise exceptions.BelongsToRental()
    booking.status = Reservation.Status.CANCELLED
    booking.save(update_fields=["status"])
    record([reservation_event(Event.Type.RESERVATION_CANCELLED, booking, actor)])
    return booking


def flag_overdue() -> int:
    """Records one notice per overdue check-out per day. Returns how many were new.

    It works in batches and commits after each one, so stopping halfway loses
    nothing. The unique constraint makes a second run, or two runs at once, harmless.
    """
    total = 0
    while True:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO core_overduenotice (company_id, checkout_id, notice_date, created_at)
                SELECT c.company_id, c.id, %(today)s, %(now)s
                FROM core_checkout c
                WHERE c.returned_at IS NULL
                  AND c.due_at < %(now)s
                  AND NOT EXISTS (
                      SELECT 1 FROM core_overduenotice n
                      WHERE n.checkout_id = c.id AND n.notice_date = %(today)s
                  )
                ORDER BY c.id
                LIMIT %(batch)s
                ON CONFLICT ON CONSTRAINT uniq_notice_per_checkout_per_day DO NOTHING
                RETURNING checkout_id
                """,
                {"today": timezone.localdate(), "now": timezone.now(), "batch": BATCH_SIZE},
            )
            flagged = [row[0] for row in cursor.fetchall()]
            late = CheckOut.objects.filter(pk__in=flagged)
            late = late.select_related("asset", "employee", "rental")
            record([checkout_event(Event.Type.OVERDUE, checkout) for checkout in late])
        total += len(flagged)
        if not flagged:
            return total


def release_uncollected_reservations() -> int:
    """Frees assets that were booked but never picked up."""
    now = timezone.now()
    total = 0
    while True:
        with transaction.atomic():
            missed = list(
                Reservation.objects.active()
                .select_for_update(of=("self",), no_key=True, skip_locked=True)
                # Customers have paid, so theirs wait until the last day. See rentals/.
                .filter(Q(starts_at__lt=now - PICKUP_WINDOW) | Q(ends_at__lt=now), rental=None)
                .select_related("asset", "employee")
                .order_by("id")[:BATCH_SIZE]
            )
            for booking in missed:
                booking.status = Reservation.Status.EXPIRED
            Reservation.objects.bulk_update(missed, ["status"])
            record([reservation_event(Event.Type.RESERVATION_EXPIRED, b) for b in missed])
        total += len(missed)
        if not missed:
            return total
