//! What trackers send, and which of it makes sense.

use jiff::{SignedDuration, Timestamp};
use serde::{Deserialize, Serialize};

/// A tracker that was in a tunnel or a garage sends everything it saved at once.
pub const MOST_AT_ONCE: usize = 500;
/// Longer than any trip through a dead zone. Older ones are from a tracker with a broken clock.
const OLDEST: SignedDuration = SignedDuration::from_hours(7 * 24);
/// Clocks differ a little.
const NEWEST: SignedDuration = SignedDuration::from_mins(5);

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Report {
    pub positions: Vec<Position>,
}

/// Where a tracker was, and when, by its own clock.
#[derive(Debug, Clone, Copy, PartialEq, Deserialize, Serialize)]
pub struct Position {
    pub at: Timestamp,
    pub lat: f64,
    pub lon: f64,
    /// Meters. The real place is probably within this distance.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub accuracy: Option<f32>,
    /// Kilometers per hour.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub speed: Option<f32>,
    /// Percent.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub battery: Option<u8>,
}

/// Why a position is left out. The tracker shouldn't send it again.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    NoSuchPlace,
    /// Zero and zero is a place in the ocean. Trackers send it when they don't know where they are.
    NoSignal,
    TooOld,
    InTheFuture,
    ImpossibleValue,
}

impl Reason {
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::NoSuchPlace => "no_such_place",
            Self::NoSignal => "no_signal",
            Self::TooOld => "too_old",
            Self::InTheFuture => "in_the_future",
            Self::ImpossibleValue => "impossible_value",
        }
    }
}

#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Refused {
    /// Which one in the report, counted from zero.
    pub index: usize,
    pub reason: Reason,
}

/// Sorts a report into what's useful and what isn't. One bad position doesn't spoil the others.
#[must_use]
pub fn sort_out(positions: Vec<Position>, now: Timestamp) -> (Vec<Position>, Vec<Refused>) {
    let mut good = Vec::with_capacity(positions.len());
    let mut refused = Vec::new();
    for (index, position) in positions.into_iter().enumerate() {
        match position.check(now) {
            Ok(()) => good.push(position),
            Err(reason) => refused.push(Refused { index, reason }),
        }
    }
    (good, refused)
}

impl Position {
    fn check(&self, now: Timestamp) -> Result<(), Reason> {
        // Comparisons with "not a number" are false, so this refuses that too.
        if !((-90.0..=90.0).contains(&self.lat) && (-180.0..=180.0).contains(&self.lon)) {
            return Err(Reason::NoSuchPlace);
        }
        if self.lat == 0.0 && self.lon == 0.0 {
            return Err(Reason::NoSignal);
        }
        if self.battery.is_some_and(|percent| percent > 100)
            || self
                .speed
                .is_some_and(|speed| !(0.0..=1200.0).contains(&speed))
            || self
                .accuracy
                .is_some_and(|meters| !(0.0..=100_000.0).contains(&meters))
        {
            return Err(Reason::ImpossibleValue);
        }
        let age = now.duration_since(self.at);
        if age > OLDEST {
            return Err(Reason::TooOld);
        }
        if age < -NEWEST {
            return Err(Reason::InTheFuture);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn now() -> Timestamp {
        "2027-01-10T12:00:00Z".parse().unwrap()
    }

    fn position() -> Position {
        Position {
            at: now(),
            lat: 22.7196,
            lon: 75.8577,
            accuracy: Some(8.0),
            speed: Some(41.5),
            battery: Some(80),
        }
    }

    fn reason(position: Position) -> Option<Reason> {
        let (_, refused) = sort_out(vec![position], now());
        refused.first().map(|refused| refused.reason)
    }

    #[test]
    fn a_normal_position_is_fine() {
        assert_eq!(reason(position()), None);
        let bare = Position {
            accuracy: None,
            speed: None,
            battery: None,
            ..position()
        };
        assert_eq!(reason(bare), None);
    }

    #[test]
    fn nonsense_is_refused_with_a_reason() {
        let cases = [
            (
                Position {
                    lat: 90.1,
                    ..position()
                },
                Reason::NoSuchPlace,
            ),
            (
                Position {
                    lon: -180.5,
                    ..position()
                },
                Reason::NoSuchPlace,
            ),
            (
                Position {
                    lat: f64::NAN,
                    ..position()
                },
                Reason::NoSuchPlace,
            ),
            (
                Position {
                    lat: 0.0,
                    lon: 0.0,
                    ..position()
                },
                Reason::NoSignal,
            ),
            (
                Position {
                    battery: Some(101),
                    ..position()
                },
                Reason::ImpossibleValue,
            ),
            (
                Position {
                    speed: Some(-1.0),
                    ..position()
                },
                Reason::ImpossibleValue,
            ),
            (
                Position {
                    speed: Some(f32::NAN),
                    ..position()
                },
                Reason::ImpossibleValue,
            ),
        ];
        for (position, expected) in cases {
            assert_eq!(reason(position), Some(expected), "{position:?}");
        }
    }

    #[test]
    fn clocks_may_differ_and_dead_zones_may_last() {
        let at = |offset: SignedDuration| Position {
            at: now() + offset,
            ..position()
        };
        assert_eq!(reason(at(SignedDuration::from_mins(4))), None);
        assert_eq!(
            reason(at(SignedDuration::from_mins(6))),
            Some(Reason::InTheFuture)
        );
        assert_eq!(reason(at(-SignedDuration::from_hours(6 * 24))), None);
        assert_eq!(
            reason(at(-SignedDuration::from_hours(8 * 24))),
            Some(Reason::TooOld)
        );
    }

    #[test]
    fn one_bad_position_does_not_spoil_the_others() {
        let bad = Position {
            lat: 200.0,
            ..position()
        };
        let (good, refused) = sort_out(vec![position(), bad, position()], now());
        assert_eq!(good.len(), 2);
        assert_eq!(
            refused,
            [Refused {
                index: 1,
                reason: Reason::NoSuchPlace
            }]
        );
    }
}
