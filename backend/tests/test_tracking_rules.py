"""Distances, lines and rules. None of these need a database."""

from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tracking.geometry import Circle, Place, is_outside, meters_between, meters_from_line, simplify
from tracking.rules import Rules, Strikes, Worry, judge

INDORE = Place(22.7196, 75.8577)
BHOPAL = Place(23.2599, 77.4126)


def north_of(place, meters):
    return Place(place.lat + meters / 111_195, place.lon)


class TestDistances:
    def test_two_cities(self):
        assert meters_between(INDORE, BHOPAL) == pytest.approx(170_400, rel=0.01)
        assert meters_between(INDORE, INDORE) == 0

    def test_across_the_date_line(self):
        assert meters_between(Place(0, 179.9), Place(0, -179.9)) == pytest.approx(22_239, rel=0.01)

    def test_a_circle_has_a_doubtful_edge(self):
        circle = Circle(INDORE, 1000)
        assert circle.has(north_of(INDORE, 900), accuracy=50) is True
        assert circle.has(north_of(INDORE, 980), accuracy=50) is None
        assert circle.has(north_of(INDORE, 1020), accuracy=50) is None
        assert circle.has(north_of(INDORE, 1100), accuracy=50) is False

    def test_outside_means_outside_of_all(self):
        here, there = Circle(INDORE, 1000), Circle(BHOPAL, 1000)
        assert is_outside(BHOPAL, 10, [here, there]) is False
        assert is_outside(north_of(INDORE, 5000), 10, [here, there]) is True
        assert is_outside(north_of(INDORE, 1005), 10, [here, there]) is None


places = st.builds(Place, st.floats(22, 23), st.floats(75, 76))


class TestSimplerLines:
    def test_keeps_the_corners(self):
        line = [Place(22, 75 + n / 100) for n in range(50)]
        line += [Place(22 + n / 100, 75.49) for n in range(1, 50)]
        assert simplify(line, 3) == [0, 49, 98]

    def test_a_straight_line_needs_two_points(self):
        # Along the equator. Elsewhere, the shortest way isn't straight on a flat map.
        assert simplify([Place(0, 75 + n / 100) for n in range(100)], 50)[-1] == 99
        assert len(simplify([Place(0, 75 + n / 100) for n in range(100)], 50)) <= 50

    @given(st.lists(places, max_size=60), st.integers(2, 20))
    def test_never_too_many_and_always_both_ends(self, line, most):
        kept = simplify(line, most)
        assert kept == sorted(set(kept))
        assert len(kept) <= max(most, 0)
        if line:
            assert (kept[0], kept[-1]) == (0, len(line) - 1)

    @given(st.lists(places, min_size=3, max_size=40))
    def test_more_points_never_make_the_line_worse(self, line):
        def worst(most):
            kept = simplify(line, most)
            return max(
                min(
                    meters_from_line(place, line[a], line[b])
                    for a, b in pairwise(kept)
                    if a <= index <= b
                )
                for index, place in enumerate(line)
            )

        assert worst(len(line)) == 0
        assert worst(len(line) - 1) >= 0


HOME = Circle(INDORE, 1000)
CITY = Circle(INDORE, 20_000)
RULES = Rules(home=[HOME], limits=[CITY])
FAR = north_of(INDORE, 5000)
VERY_FAR = north_of(INDORE, 50_000)


def judge_all(places, *, is_out, rules=RULES, batteries=None):
    """Runs positions through the rules, and gives back what's wrong after each one."""
    strikes, open_worries, answers = Strikes(), set(), []
    for index, place in enumerate(places):
        battery = batteries[index] if batteries else None
        verdict = judge(strikes, place, 10, battery, is_out=is_out, rules=rules)
        strikes = verdict.strikes
        open_worries = (open_worries | verdict.starts) - verdict.ends
        answers.append(set(open_worries))
    return answers


class TestRules:
    def test_an_item_that_nobody_has_must_stay_at_home(self):
        assert judge_all([INDORE, FAR, FAR, FAR, INDORE], is_out=False) == [
            set(),
            set(),  # Once can be a mistake.
            {Worry.TAKEN},
            {Worry.TAKEN},
            set(),
        ]

    def test_one_wrong_position_is_no_alarm(self):
        assert judge_all([INDORE, FAR, INDORE, FAR, INDORE], is_out=False) == [set()] * 5

    def test_whoever_has_it_may_go_as_far_as_the_limit(self):
        assert judge_all([FAR, FAR, FAR], is_out=True) == [set()] * 3
        assert judge_all([FAR, VERY_FAR, VERY_FAR], is_out=True)[-1] == {Worry.TOO_FAR}

    def test_a_position_at_the_edge_changes_nothing(self):
        edge = north_of(INDORE, 1005)
        answers = judge_all([FAR, edge, FAR, edge, edge, INDORE], is_out=False)
        assert answers == [set(), set(), {Worry.TAKEN}, {Worry.TAKEN}, {Worry.TAKEN}, set()]

    def test_without_zones_there_is_nothing_to_break(self):
        assert judge_all([FAR, VERY_FAR, FAR], is_out=False, rules=Rules()) == [set()] * 3

    def test_a_battery_has_to_be_really_charged_again(self):
        answers = judge_all([INDORE] * 7, is_out=False, batteries=[20, 14, 16, 24, None, 25, 24])
        low = {Worry.BATTERY}
        assert answers == [set(), low, low, low, low, set(), set()]

    @given(st.lists(st.sampled_from([INDORE, FAR, VERY_FAR]), max_size=30), st.booleans())
    def test_the_last_two_positions_decide(self, places, is_out):
        if len(places) < 2:
            return
        answer = judge_all(places, is_out=is_out)[-1]
        last_two = places[-2:]
        if all(place == VERY_FAR for place in last_two):
            assert Worry.TOO_FAR in answer
        if last_two[-1] == INDORE:
            assert answer == set()
