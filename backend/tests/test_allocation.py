"""Which items a rental gets. Hypothesis looks for calendars that break it."""

from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from rentals.allocation import Busy, Period, plan
from rentals.prices import gst_on, rent_for

MONDAY = datetime(2026, 6, 1, tzinfo=UTC)


def days(first: int, last: int) -> Period:
    """From the morning of one day until the evening of another. Monday is 0."""
    return Period(MONDAY + timedelta(days=first, hours=10), MONDAY + timedelta(days=last, hours=19))


def test_the_tightest_gap_goes_first():
    busy = [Busy(1, days(0, 1)), Busy(1, days(4, 5)), Busy(2, days(0, 1))]
    assert plan([1, 2, 3], busy, 1, days(2, 3)).items == [1]
    assert plan([1, 2, 3], busy, 3, days(2, 3)).items == [1, 2, 3]


def test_bookings_swap_places_when_that_makes_room():
    busy = [Busy(1, days(0, 1), 11), Busy(1, days(4, 4), 12), Busy(2, days(2, 4), 21)]
    found = plan([1, 2], busy, 1, days(0, 1))
    assert (found.items, found.moves) == ([2], {})

    # Monday to Thursday is free on neither. It fits if Friday's booking moves over.
    busy = [Busy(1, days(0, 1), 11), Busy(2, days(0, 0), 21), Busy(2, days(3, 4), 22)]
    found = plan([1, 2], busy, 1, days(1, 2))
    assert found.items == [2]
    found = plan([1, 2], busy, 1, days(2, 6))
    assert found.items == [1]


def test_an_item_that_is_out_already_stays_where_it_is():
    out = Busy(1, days(0, 3))
    later = Busy(2, days(4, 5), 21)
    found = plan([1, 2], [out, later], 1, days(2, 5))
    assert (found.items, found.moves) == ([2], {21: 1})
    assert plan([1, 2], [out, Busy(2, days(4, 5))], 1, days(2, 5)) is None


periods = st.tuples(st.integers(0, 20), st.integers(0, 6)).map(lambda p: days(p[0], sum(p)))


@settings(max_examples=400, deadline=None)
@given(
    count=st.integers(1, 5),
    requests=st.lists(periods, max_size=14),
    wanted=st.integers(1, 3),
    period=periods,
)
def test_it_never_overlaps_and_never_gives_up_too_early(count, requests, wanted, period):
    items = list(range(1, count + 1))
    busy: dict[int, Busy] = {}
    # Fill the calendar the way customers do: one after the other.
    for booking, request in enumerate(requests, 1):
        found = plan(items, busy.values(), 1, request)
        if found:
            for moved, item in found.moves.items():
                busy[moved] = Busy(item, busy[moved].period, moved)
            busy[booking] = Busy(found.items[0], request, booking)

    found = plan(items, busy.values(), wanted, period)

    # On the fullest day, how many are taken?
    moments = [period.start, *(b.period.start for b in busy.values())]
    fullest = max(
        sum(b.period.start <= moment < b.period.end for b in busy.values())
        for moment in moments
        if period.start <= moment < period.end
    )
    assert (found is not None) == (fullest + wanted <= count)
    if found:
        after = [Busy(found.moves.get(b.booking or 0, b.item), b.period) for b in busy.values()] + [
            Busy(item, period) for item in found.items
        ]
        assert len(found.items) == wanted
        for index, one in enumerate(after):
            for other in after[index + 1 :]:
                assert one.item != other.item or not one.period.overlaps(other.period)


@given(
    count=st.integers(1, 90),
    daily=st.integers(100, 10_000_00),
    weekly=st.none() | st.integers(100, 50_000_00),
)
def test_a_longer_rental_never_costs_less(count, daily, weekly):
    assert 0 < rent_for(count, daily, weekly) <= rent_for(count + 1, daily, weekly)
    assert rent_for(count, daily, weekly) <= count * daily


def test_a_week_is_cheaper_and_so_are_six_days():
    assert rent_for(3, 1000_00, 5000_00) == 3000_00
    assert rent_for(6, 1000_00, 5000_00) == 5000_00
    assert rent_for(9, 1000_00, 5000_00) == 7000_00


def test_gst_depends_on_where_the_customer_is():
    here = gst_on(1000_05, 18, is_same_state=True)
    assert (here.cgst, here.sgst, here.igst) == (90_00, 90_00, 0)
    elsewhere = gst_on(1000_05, 18, is_same_state=False)
    assert (elsewhere.igst, elsewhere.total) == (180_01, 180_01)
    assert gst_on(1000_05, 0, is_same_state=True).total == 0


def test_half_of_five_percent_is_rounded_to_the_paisa():
    """2.5% of ₹10.01 is 25.025 paise, and of ₹10.20 it's 25.5."""
    assert gst_on(10_01, 5, is_same_state=True).cgst == 25
    assert gst_on(10_20, 5, is_same_state=True).cgst == 26
