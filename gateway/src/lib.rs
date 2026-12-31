//! The gateway between trackers and Kitroom.
//!
//! A tracker sits on a van or a drone and reports where it is. This program checks who's
//! talking, throws away nonsense, and puts the rest into Kafka. It answers "202 Accepted" only
//! once Kafka has it, so a tracker may delete what it sent after that, and only then.
//!
//! It has no database. Which trackers exist comes from Kafka too, see [`trackers`].

pub mod config;
pub mod http;
pub mod positions;
pub mod queue;
pub mod telemetry;
pub mod trackers;
