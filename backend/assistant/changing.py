"""Tools that change something. The assistant prepares these, and a person decides."""

from pydantic import Field

from companies.roles import Can
from core import services
from core.access import employee_code_for, visible_to
from core.exceptions import NotAllowed, NotFound
from core.models import Asset, CheckOut, Employee, Reservation

from .looking import PERSON, TAG, holder_for, item_with, person_called
from .tools import End, Input, Start, Tool, Work, register


class CheckOutItem(Input):
    tag: str = TAG
    until: End = Field(
        description="When it has to be back, in local time, as YYYY-MM-DDTHH:MM. Take 18:00 if"
        " they only say a day."
    )
    person: str = PERSON


def target(work: Work, tag: str, name: str) -> tuple[Asset, Employee]:
    item, person = item_with(work, tag), person_called(work, name)
    employee_code_for(work.access, person.employee_code)  # Members can't act for others.
    return item, person


def for_whom(work: Work, person: Employee) -> str:
    return "" if person.pk == work.access.person.pk else f" for {person.full_name}"


def plan_check_out(work: Work, wanted: CheckOutItem) -> str:
    item, person = target(work, wanted.tag, wanted.person)
    until = work.text(work.moment(wanted.until))
    return f"Check out {work.name_of(item)}{for_whom(work, person)} until {until}"


def check_out(work: Work, wanted: CheckOutItem) -> str:
    item, person = target(work, wanted.tag, wanted.person)
    checkout = services.check_out(
        work.access.company_id,
        asset_tag=item.asset_tag,
        employee_code=person.employee_code,
        due_at=work.moment(wanted.until),
        actor=work.access.person,
    )
    until = work.text(checkout.due_at)
    return f"Checked out {work.name_of(item)}{for_whom(work, person)} until {until}."


class ReturnItem(Input):
    tag: str = TAG
    note: str = Field(
        default="", max_length=500, description="What's wrong with it, in the person's words."
    )
    is_broken: bool = Field(
        default=False, description="It has to be repaired before the next person can take it."
    )


def open_check_out(work: Work, tag: str) -> CheckOut:
    item = item_with(work, tag)
    records = CheckOut.objects.filter(asset=item, returned_at=None)
    checkout = visible_to(work.access, records).select_related("employee", "rental").first()
    if checkout:
        checkout.asset = item
        return checkout
    if work.access.can(Can.ACT_FOR_OTHERS) or not records.exists():
        raise NotFound(f"Nobody has {work.name_of(item)} at the moment.")
    raise NotAllowed(f"Someone else has {work.name_of(item)}. Only they or a manager return it.")


def plan_return(work: Work, wanted: ReturnItem) -> str:
    checkout = open_check_out(work, wanted.tag)
    holder = holder_for(work, checkout)
    whose = "" if holder == "you" else f", which {holder} has"
    note = f' Note: "{wanted.note}"' if wanted.note else ""
    repair = ", and send it to be repaired" if wanted.is_broken else ""
    return f"Return {work.name_of(checkout.asset)}{whose}{repair}.{note}"[:300]


def return_item(work: Work, wanted: ReturnItem) -> str:
    checkout = services.return_checkout(
        open_check_out(work, wanted.tag).pk,
        condition_note=wanted.note,
        needs_maintenance=wanted.is_broken,
        actor=work.access.person,
    )
    repair = " Nobody can take it until it's repaired." if wanted.is_broken else ""
    return f"Returned {work.name_of(checkout.asset)}.{repair}"


class BookItem(Input):
    tag: str = TAG
    start: Start = Field(
        description="When it starts, in local time, as YYYY-MM-DDTHH:MM. Take 09:00 if they only"
        " say a day."
    )
    end: End = Field(
        description="When it ends, in local time, as YYYY-MM-DDTHH:MM. Take 18:00 if they only"
        " say a day."
    )
    person: str = PERSON


def plan_booking(work: Work, wanted: BookItem) -> str:
    item, person = target(work, wanted.tag, wanted.person)
    period = work.period(work.moment(wanted.start), work.moment(wanted.end))
    return f"Book {work.name_of(item)}{for_whom(work, person)} {period}"


def book(work: Work, wanted: BookItem) -> str:
    item, person = target(work, wanted.tag, wanted.person)
    booking = services.reserve(
        work.access.company_id,
        asset_tag=item.asset_tag,
        employee_code=person.employee_code,
        starts_at=work.moment(wanted.start),
        ends_at=work.moment(wanted.end),
        actor=work.access.person,
    )
    period = work.period(booking.starts_at, booking.ends_at)
    return f"Booked {work.name_of(item)}{for_whom(work, person)} {period}."


class CancelBooking(Input):
    booking_id: int = Field(description="From list_bookings.")


def booking_with(work: Work, number: int) -> Reservation:
    records = visible_to(work.access, Reservation.objects.filter(company_id=work.access.company_id))
    booking = records.select_related("asset", "employee", "rental__customer").filter(pk=number)
    if not (found := booking.first()):
        raise NotFound("There's no such booking. Look at the list of bookings again.")
    return found


def what(work: Work, booking: Reservation) -> str:
    holder = holder_for(work, booking)
    whose = "" if holder == "you" else f" for {holder}"
    period = work.period(booking.starts_at, booking.ends_at)
    return f"the booking of {work.name_of(booking.asset)}{whose} {period}"


def plan_cancelling(work: Work, wanted: CancelBooking) -> str:
    return f"Cancel {what(work, booking_with(work, wanted.booking_id))}"


def cancel_booking(work: Work, wanted: CancelBooking) -> str:
    booking = booking_with(work, wanted.booking_id)
    services.cancel_reservation(booking.pk, actor=work.access.person)
    return f"Cancelled {what(work, booking)}."


register(
    Tool(
        name="check_out_item",
        title="Check out an item",
        description="Someone takes an item now, until a certain time. For a later day, book it"
        " instead.",
        input=CheckOutItem,
        run=check_out,
        plan=plan_check_out,
        says=lambda i: f"Prepared to check out {i.tag}",
    )
)
register(
    Tool(
        name="return_item",
        title="Return an item",
        description="An item is back in the storeroom. If something is wrong with it, say what.",
        input=ReturnItem,
        run=return_item,
        plan=plan_return,
        says=lambda i: f"Prepared to return {i.tag}",
    )
)
register(
    Tool(
        name="book_item",
        title="Book an item",
        description="Keeps an item for someone on a later day, so that nobody else takes it.",
        input=BookItem,
        run=book,
        plan=plan_booking,
        says=lambda i: f"Prepared to book {i.tag}",
    )
)
register(
    Tool(
        name="cancel_booking",
        title="Cancel a booking",
        description="Gives up a booking, so that others can have the item.",
        input=CancelBooking,
        run=cancel_booking,
        plan=plan_cancelling,
        says=lambda i: "Prepared to cancel a booking",
    )
)
