//! Settings, read from the environment once at the start.

use std::net::SocketAddr;
use std::num::NonZeroU32;
use std::str::FromStr;
use std::time::Duration;

use anyhow::{Context, Result};
use rdkafka::ClientConfig;

#[derive(Debug, Clone)]
pub struct Config {
    pub listen: SocketAddr,
    pub kafka_servers: String,
    pub kafka_tls: bool,
    /// Whose certificates we believe. "probe" looks where Linux keeps the usual ones.
    pub kafka_ca: String,
    pub positions_topic: String,
    pub trackers_topic: String,
    /// More requests than this at the same time get "try again later". Without a limit, a slow
    /// Kafka would fill the memory with waiting requests, and then nobody gets an answer.
    pub requests_at_once: usize,
    pub requests_per_minute: NonZeroU32,
    /// How long to keep answering after being asked to stop. Load balancers need a moment to
    /// notice, and send new requests until then.
    pub drain_for: Duration,
}

impl Config {
    pub fn from_env() -> Result<Self> {
        Ok(Self {
            listen: read("LISTEN", "0.0.0.0:8080")?,
            kafka_servers: std::env::var("KAFKA_SERVERS").context("Set KAFKA_SERVERS.")?,
            kafka_tls: read::<u8>("KAFKA_TLS", "0")? == 1,
            kafka_ca: read("KAFKA_CA", "probe")?,
            positions_topic: read("POSITIONS_TOPIC", "positions.v1")?,
            trackers_topic: read("TRACKERS_TOPIC", "trackers.v1")?,
            requests_at_once: read("REQUESTS_AT_ONCE", "512")?,
            requests_per_minute: read("REQUESTS_PER_MINUTE", "60")?,
            drain_for: Duration::from_secs(read("DRAIN_SECONDS", "5")?),
        })
    }

    /// Where Kafka is, and how to reach it.
    #[must_use]
    pub fn kafka(&self) -> ClientConfig {
        let mut client = ClientConfig::new();
        client.set("bootstrap.servers", &self.kafka_servers);
        if self.kafka_tls {
            client.set("security.protocol", "ssl");
            client.set("ssl.ca.location", &self.kafka_ca);
        }
        client
    }
}

fn read<T>(name: &str, otherwise: &str) -> Result<T>
where
    T: FromStr<Err: std::error::Error + Send + Sync + 'static>,
{
    let text = std::env::var(name).unwrap_or_else(|_| otherwise.to_owned());
    text.parse()
        .with_context(|| format!("{name} can't be {text:?}"))
}
