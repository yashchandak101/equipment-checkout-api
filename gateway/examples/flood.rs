//! How much can one gateway take? Pretends to be thousands of trackers that all talk at once.
//!
//! ```sh
//! python manage.py seed_load_data --checkouts 20000 --trackers 20000
//! cargo run --release --example flood -- --trackers 1-20000 --at-once 256 --seconds 30
//! ```
//!
//! Every report has one position, which is the worst case. Real trackers save up a few when they
//! have no signal.

use std::collections::BTreeMap;
use std::ops::RangeInclusive;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

use anyhow::{Context, Result, bail};
use jiff::Timestamp;
use reqwest::Client;
use reqwest::header::{AUTHORIZATION, CONTENT_TYPE};

struct Options {
    gateway: String,
    trackers: RangeInclusive<u64>,
    at_once: usize,
    seconds: u64,
}

impl Options {
    fn read() -> Result<Self> {
        let mut options = Self {
            gateway: "http://localhost:8080".to_owned(),
            trackers: 1..=1000,
            at_once: 256,
            seconds: 30,
        };
        let mut words = std::env::args().skip(1);
        while let Some(name) = words.next() {
            let value = words
                .next()
                .with_context(|| format!("{name} needs a value"))?;
            match name.as_str() {
                "--gateway" => options.gateway = value,
                "--trackers" => {
                    let (first, last) = value.split_once('-').context("Write it like 1-20000")?;
                    options.trackers = first.parse()?..=last.parse()?;
                }
                "--at-once" => options.at_once = value.parse()?,
                "--seconds" => options.seconds = value.parse()?,
                _ => bail!("I don't know {name}"),
            }
        }
        Ok(options)
    }
}

/// What one of the simulated connections saw.
#[derive(Default)]
struct Seen {
    answers: BTreeMap<String, u64>,
    microseconds: Vec<u64>,
}

async fn report(client: &Client, gateway: &str, tracker: u64) -> Result<u16, reqwest::Error> {
    // Somewhere in Indore. Every tracker has its own corner.
    let (lat, lon) = (
        22.7 + f64::from(u32::try_from(tracker % 1000).unwrap_or(0)) / 10_000.0,
        75.8,
    );
    let body = format!(
        r#"{{"positions":[{{"at":"{}","lat":{lat},"lon":{lon},"speed":12.5}}]}}"#,
        Timestamp::now()
    );
    let answer = client
        .post(format!("{gateway}/v1/positions"))
        .header(AUTHORIZATION, format!("Bearer ktr_{tracker}_load"))
        .header(CONTENT_TYPE, "application/json")
        .body(body)
        .send()
        .await?;
    Ok(answer.status().as_u16())
}

#[tokio::main]
async fn main() -> Result<()> {
    let options = Arc::new(Options::read()?);
    let client = Client::builder().timeout(Duration::from_secs(10)).build()?;

    // Trackers are announced in batches, so the last one is known at the end.
    let last = *options.trackers.end();
    let started = Instant::now();
    while report(&client, &options.gateway, last).await? != 202 {
        if started.elapsed() > Duration::from_mins(10) {
            bail!("the gateway never heard of tracker {last}");
        }
        tokio::time::sleep(Duration::from_secs(1)).await;
    }

    let next = Arc::new(AtomicU64::new(0));
    let started = Instant::now();
    let end = started + Duration::from_secs(options.seconds);
    let mut connections = Vec::new();
    for _ in 0..options.at_once {
        let (client, options, next) = (client.clone(), Arc::clone(&options), Arc::clone(&next));
        connections.push(tokio::spawn(async move {
            let mut seen = Seen::default();
            let count = options.trackers.end() - options.trackers.start() + 1;
            while Instant::now() < end {
                let turn = next.fetch_add(1, Ordering::Relaxed);
                let tracker = options.trackers.start() + turn % count;
                let asked = Instant::now();
                let answer = match report(&client, &options.gateway, tracker).await {
                    Ok(status) => status.to_string(),
                    Err(error) => error.to_string(),
                };
                *seen.answers.entry(answer).or_default() += 1;
                seen.microseconds
                    .push(u64::try_from(asked.elapsed().as_micros()).unwrap_or(u64::MAX));
            }
            seen
        }));
    }
    let mut all = Seen::default();
    for connection in connections {
        let seen = connection.await?;
        all.microseconds.extend(seen.microseconds);
        for (answer, count) in seen.answers {
            *all.answers.entry(answer).or_default() += count;
        }
    }
    let took = started.elapsed();
    print(&all, took, options.at_once);
    Ok(())
}

fn print(all: &Seen, took: Duration, at_once: usize) {
    let mut sorted = all.microseconds.clone();
    sorted.sort_unstable();
    let milliseconds = |per_mille: usize| {
        let index = (sorted.len() * per_mille / 1000).min(sorted.len().saturating_sub(1));
        Duration::from_micros(sorted.get(index).copied().unwrap_or(0)).as_secs_f64() * 1000.0
    };
    let per_second = u64::try_from(sorted.len()).unwrap_or(0) / took.as_secs().max(1);
    println!("{at_once} at once: {per_second} reports a second");
    println!(
        "half within {:.1} ms, 95% within {:.1} ms, 99% within {:.1} ms, the slowest {:.0} ms",
        milliseconds(500),
        milliseconds(950),
        milliseconds(990),
        milliseconds(1000),
    );
    println!("answers: {:?}", all.answers);
}
