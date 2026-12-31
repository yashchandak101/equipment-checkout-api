//! Who may send positions.
//!
//! The API writes every tracker to a Kafka topic that keeps the newest version of each one. This
//! reads the topic from the beginning when it starts, and then follows the changes. So the
//! gateway knows every tracker without asking a database, and a tracker that's switched off in
//! the web app is refused here a moment later.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, PoisonError, RwLock};
use std::time::Duration;

use anyhow::{Context, Result};
use rdkafka::consumer::{Consumer, ConsumerContext, StreamConsumer};
use rdkafka::error::{KafkaError, RDKafkaErrorCode};
use rdkafka::message::{BorrowedMessage, Message};
use rdkafka::metadata::MetadataPartition;
use rdkafka::topic_partition_list::{Offset, TopicPartitionList};
use rdkafka::{ClientConfig, ClientContext};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use subtle::ConstantTimeEq;
use tracing::{info, warn};

use crate::config::Config;

#[derive(Debug, Clone, Deserialize, PartialEq, Eq)]
pub struct Tracker {
    pub id: i64,
    pub company: i64,
    /// Of the whole key. The API doesn't know the key either.
    #[serde(deserialize_with = "hex::deserialize")]
    pub key_hash: [u8; 32],
}

/// Every tracker that may send something.
#[derive(Debug, Default)]
pub struct Directory {
    known: RwLock<HashMap<i64, Arc<Tracker>>>,
    is_complete: AtomicBool,
}

impl Directory {
    /// Finds the tracker that a key belongs to. Keys look like `ktr_12_s3cret`: the number says
    /// where to look, and the hash of all of it says whether it's true.
    #[must_use]
    pub fn find(&self, key: &str) -> Option<Arc<Tracker>> {
        let (id, _) = key.strip_prefix("ktr_")?.split_once('_')?;
        let id: i64 = id.parse().ok()?;
        let known = self.known.read().unwrap_or_else(PoisonError::into_inner);
        let tracker = known.get(&id)?;
        // Taking the same time for every wrong key gives nothing away.
        let is_right: bool = Sha256::digest(key).ct_eq(&tracker.key_hash).into();
        is_right.then(|| Arc::clone(tracker))
    }

    /// `None` means that this tracker is gone, or switched off.
    pub fn update(&self, id: i64, tracker: Option<Tracker>) {
        let mut known = self.known.write().unwrap_or_else(PoisonError::into_inner);
        match tracker {
            Some(tracker) => known.insert(id, Arc::new(tracker)),
            None => known.remove(&id),
        };
        #[expect(clippy::cast_precision_loss, reason = "nobody has that many trackers")]
        metrics::gauge!("gateway_trackers").set(known.len() as f64);
    }

    /// False until everything that was in Kafka at the start has been read. Before that, a
    /// tracker we don't know may just be one we haven't read yet.
    #[must_use]
    pub fn is_complete(&self) -> bool {
        self.is_complete.load(Ordering::Acquire)
    }
}

/// Kafka's library reports the end of a partition as an error. For us it's good news.
struct Calm;

impl ClientContext for Calm {
    fn error(&self, error: KafkaError, reason: &str) {
        if error.rdkafka_error_code() != Some(RDKafkaErrorCode::PartitionEOF) {
            warn!(%error, reason, "Kafka has a problem");
        }
    }
}

impl ConsumerContext for Calm {}

/// Reads the topic for as long as the program runs.
pub async fn follow(config: &Config, directory: &Directory) -> Result<()> {
    let consumer: StreamConsumer<Calm> = ClientConfig::new()
        .set("bootstrap.servers", &config.kafka_servers)
        // Every gateway reads everything, so there's no group that shares the work. Kafka's
        // library wants a name anyway.
        .set("group.id", "gateway-reads-everything")
        .set("enable.auto.commit", "false")
        .set("enable.partition.eof", "true")
        .create_with_context(Calm)
        .context("Kafka's settings are wrong")?;

    let mut unread = assign_everything(&consumer, &config.trackers_topic).await;
    loop {
        match consumer.recv().await {
            Ok(message) => read(&message, directory),
            Err(KafkaError::PartitionEOF(partition)) => {
                unread.retain(|&other| other != partition);
                if unread.is_empty() && !directory.is_complete.swap(true, Ordering::AcqRel) {
                    info!("every tracker is known");
                }
            }
            // The library reconnects by itself. What we know already stays valid meanwhile.
            Err(error) => warn!(%error, "couldn't read about trackers"),
        }
    }
}

/// Starts at the beginning of every partition. Waits for Kafka, and for the topic to exist.
async fn assign_everything(consumer: &StreamConsumer<Calm>, topic: &str) -> Vec<i32> {
    loop {
        // This call blocks the thread, so the other requests have to move to another one.
        let found = tokio::task::block_in_place(|| {
            consumer.fetch_metadata(Some(topic), Duration::from_secs(5))
        });
        let partitions: Vec<i32> = match &found {
            Ok(metadata) => metadata
                .topics()
                .iter()
                .flat_map(|topic| topic.partitions().iter().map(MetadataPartition::id))
                .collect(),
            Err(error) => {
                warn!(%error, "waiting for Kafka");
                Vec::new()
            }
        };
        if !partitions.is_empty() {
            let mut all = TopicPartitionList::new();
            for &partition in &partitions {
                all.add_partition_offset(topic, partition, Offset::Beginning)
                    .expect("the beginning is a valid offset");
            }
            match consumer.assign(&all) {
                Ok(()) => return partitions,
                Err(error) => warn!(%error, "waiting for Kafka"),
            }
        }
        tokio::time::sleep(Duration::from_secs(1)).await;
    }
}

fn read(message: &BorrowedMessage<'_>, directory: &Directory) {
    let id = message
        .key()
        .and_then(|key| std::str::from_utf8(key).ok())
        .and_then(|key| key.parse().ok());
    let Some(id) = id else {
        warn!(offset = message.offset(), "a tracker without a number");
        return;
    };
    match message.payload() {
        None => directory.update(id, None),
        Some(payload) => match serde_json::from_slice(payload) {
            Ok(tracker) => directory.update(id, Some(tracker)),
            // Keeping the old version is safer than forgetting the tracker.
            Err(error) => warn!(id, %error, "a tracker that can't be read"),
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tracker(id: i64, key: &str) -> Tracker {
        Tracker {
            id,
            company: 1,
            key_hash: Sha256::digest(key).into(),
        }
    }

    #[test]
    fn only_the_whole_key_opens_the_door() {
        let directory = Directory::default();
        directory.update(12, Some(tracker(12, "ktr_12_secret")));
        directory.update(13, Some(tracker(13, "ktr_13_other")));

        assert_eq!(directory.find("ktr_12_secret").unwrap().id, 12);
        for wrong in [
            "ktr_12_Secret",
            "ktr_12_",
            "ktr_12",
            "ktr_13_secret",
            "ktr_14_secret",
            "12_secret",
            "ktr_x_secret",
            "ktr_99999999999999999999_secret",
            "",
        ] {
            assert!(directory.find(wrong).is_none(), "{wrong:?}");
        }
    }

    #[test]
    fn a_tracker_that_is_switched_off_or_gets_a_new_key_is_refused() {
        let directory = Directory::default();
        directory.update(12, Some(tracker(12, "ktr_12_old")));
        directory.update(12, Some(tracker(12, "ktr_12_new")));
        assert!(directory.find("ktr_12_old").is_none());
        assert!(directory.find("ktr_12_new").is_some());
        directory.update(12, None);
        assert!(directory.find("ktr_12_new").is_none());
    }
}
