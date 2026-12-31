//! Puts positions into Kafka, and waits until they're safe there.

use std::time::Duration;

use anyhow::{Context, Result};
use jiff::Timestamp;
use opentelemetry::propagation::Injector;
use rdkafka::ClientConfig;
use rdkafka::error::KafkaError;
use rdkafka::message::{Header, OwnedHeaders};
use rdkafka::producer::{FutureProducer, FutureRecord, Producer};
use rdkafka::util::Timeout;
use serde::Serialize;
use tracing_opentelemetry::OpenTelemetrySpanExt;

use crate::config::Config;
use crate::positions::Position;
use crate::trackers::Tracker;

/// Kafka didn't confirm it in time. The tracker still has it, and should send it again.
#[derive(Debug, thiserror::Error)]
#[error("Kafka didn't take it: {0}")]
pub struct NotSaved(KafkaError);

/// One report, as the consumers get it. They're written in another language and deployed at
/// other times, so fields may be added here, but never renamed or removed.
#[derive(Debug, Serialize)]
struct Envelope<'a> {
    version: u8,
    tracker: i64,
    company: i64,
    received_at: Timestamp,
    positions: &'a [Position],
}

#[derive(Clone)]
pub struct Queue {
    producer: FutureProducer,
    topic: String,
}

impl std::fmt::Debug for Queue {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("Queue")
            .field("topic", &self.topic)
            .finish_non_exhaustive()
    }
}

impl Queue {
    pub fn new(config: &Config) -> Result<Self> {
        let producer = ClientConfig::new()
            .set("bootstrap.servers", &config.kafka_servers)
            // Safe means that every copy of the data has it, and that retries write it once.
            .set("acks", "all")
            .set("enable.idempotence", "true")
            // Waiting a few milliseconds puts many reports into one request.
            .set("linger.ms", "5")
            .set("compression.type", "lz4")
            .set("message.timeout.ms", "4000")
            // When this is full, the answer is "try again later", see `put`.
            .set("queue.buffering.max.messages", "20000")
            .create()
            .context("Kafka's settings are wrong")?;
        Ok(Self {
            producer,
            topic: config.positions_topic.clone(),
        })
    }

    /// Returns once Kafka has it. All reports of one tracker go to the same partition, so they
    /// stay in order.
    pub async fn put(
        &self,
        tracker: &Tracker,
        positions: &[Position],
        now: Timestamp,
    ) -> Result<(), NotSaved> {
        let envelope = Envelope {
            version: 1,
            tracker: tracker.id,
            company: tracker.company,
            received_at: now,
            positions,
        };
        let payload = serde_json::to_vec(&envelope).expect("numbers and times are always valid");
        let key = tracker.id.to_string();
        let record = FutureRecord::to(&self.topic)
            .key(&key)
            .payload(&payload)
            .headers(headers_with_trace());
        // Never wait for room. If there's none, the caller has to hear it now.
        let no_wait = Timeout::After(Duration::ZERO);
        match self.producer.send(record, no_wait).await {
            Ok(_) => Ok(()),
            Err((error, _)) => Err(NotSaved(error)),
        }
    }

    /// Before stopping: gives everything that's on its way a chance to arrive.
    pub fn finish(&self, within: Duration) -> Result<()> {
        self.producer
            .flush(within)
            .context("some positions didn't arrive")
    }
}

/// Lets a trace continue in the consumer, which can run minutes later in another program.
fn headers_with_trace() -> OwnedHeaders {
    struct Collect(OwnedHeaders);
    impl Injector for Collect {
        fn set(&mut self, key: &str, value: String) {
            let headers = std::mem::replace(&mut self.0, OwnedHeaders::new());
            self.0 = headers.insert(Header {
                key,
                value: Some(&value),
            });
        }
    }
    let mut headers = Collect(OwnedHeaders::new());
    let context = tracing::Span::current().context();
    opentelemetry::global::get_text_map_propagator(|propagator| {
        propagator.inject_context(&context, &mut headers);
    });
    headers.0
}
