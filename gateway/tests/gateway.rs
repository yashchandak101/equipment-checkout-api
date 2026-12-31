//! The whole gateway, with a small Kafka that runs inside the test and can be switched off.

use std::num::NonZeroU32;
use std::sync::{Arc, OnceLock};
use std::time::{Duration, Instant};

use axum::Router;
use axum::body::Body;
use axum::http::header::{AUTHORIZATION, CONTENT_ENCODING, CONTENT_TYPE, RETRY_AFTER};
use axum::http::{Request, Response, StatusCode};
use http_body_util::BodyExt;
use jiff::{SignedDuration, Timestamp};
use kitroom_gateway::config::Config;
use kitroom_gateway::http::{App, router};
use kitroom_gateway::queue::Queue;
use kitroom_gateway::telemetry;
use kitroom_gateway::trackers::{Directory, follow};
use metrics_exporter_prometheus::PrometheusHandle;
use rdkafka::ClientConfig;
use rdkafka::consumer::{Consumer, StreamConsumer};
use rdkafka::message::{Headers, Message};
use rdkafka::mocking::MockCluster;
use rdkafka::producer::{DefaultProducerContext, FutureProducer, FutureRecord};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use tower::ServiceExt;

const KEY: &str = "ktr_12_s3cret";

struct Kafka {
    cluster: MockCluster<'static, DefaultProducerContext>,
    producer: FutureProducer,
}

impl Kafka {
    fn start() -> Self {
        let cluster = MockCluster::new(1).unwrap();
        cluster.create_topic("trackers.v1", 3, 1).unwrap();
        cluster.create_topic("positions.v1", 3, 1).unwrap();
        let producer = ClientConfig::new()
            .set("bootstrap.servers", cluster.bootstrap_servers())
            .create()
            .unwrap();
        Self { cluster, producer }
    }

    /// What the API does when someone adds a tracker, or switches it off.
    async fn announce(&self, id: i64, key: Option<&str>) {
        let payload = key.map(|key| {
            let hash = hex::encode(Sha256::digest(key));
            json!({"id": id, "company": 3, "key_hash": hash}).to_string()
        });
        let id = id.to_string();
        let mut record = FutureRecord::to("trackers.v1").key(&id);
        record.payload = payload.as_ref();
        self.producer
            .send(record, Duration::from_secs(5))
            .await
            .unwrap();
    }

    async fn next_report(&self) -> (String, Value, bool) {
        let consumer: StreamConsumer = ClientConfig::new()
            .set("bootstrap.servers", self.cluster.bootstrap_servers())
            .set("group.id", "test")
            .set("auto.offset.reset", "earliest")
            .create()
            .unwrap();
        consumer.subscribe(&["positions.v1"]).unwrap();
        let message = consumer.recv().await.unwrap();
        let key = String::from_utf8(message.key().unwrap().to_vec()).unwrap();
        let has_trace = message
            .headers()
            .is_some_and(|headers| headers.iter().any(|header| header.key == "traceparent"));
        (
            key,
            serde_json::from_slice(message.payload().unwrap()).unwrap(),
            has_trace,
        )
    }
}

struct Gateway {
    app: App,
    router: Router,
}

impl Gateway {
    async fn start(kafka: &Kafka, change: impl FnOnce(&mut Config)) -> Self {
        let gateway = Self::start_blind(kafka, change);
        let deadline = Instant::now() + Duration::from_secs(20);
        while gateway.get("/health/ready").await.status() != StatusCode::OK {
            assert!(Instant::now() < deadline, "it never got ready");
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        gateway
    }

    fn start_blind(kafka: &Kafka, change: impl FnOnce(&mut Config)) -> Self {
        let mut config = Config {
            listen: "127.0.0.1:0".parse().unwrap(),
            kafka_servers: kafka.cluster.bootstrap_servers(),
            kafka_tls: false,
            kafka_ca: "probe".to_owned(),
            positions_topic: "positions.v1".into(),
            trackers_topic: "trackers.v1".into(),
            requests_at_once: 100,
            requests_per_minute: NonZeroU32::new(1000).unwrap(),
            drain_for: Duration::ZERO,
        };
        change(&mut config);
        let directory = Arc::new(Directory::default());
        tokio::spawn({
            let (config, directory) = (config.clone(), Arc::clone(&directory));
            async move { follow(&config, &directory).await }
        });
        let queue = Queue::new(&config).unwrap();
        let app = App::new(&config, directory, queue, metrics());
        Self {
            router: router(app.clone(), &config),
            app,
        }
    }

    async fn get(&self, path: &str) -> Response<Body> {
        let request = Request::get(path).body(Body::empty()).unwrap();
        self.router.clone().oneshot(request).await.unwrap()
    }

    async fn send(&self, key: &str, body: impl Into<Body>) -> Response<Body> {
        let request = Request::post("/v1/positions")
            .header(AUTHORIZATION, format!("Bearer {key}"))
            .header(CONTENT_TYPE, "application/json")
            .body(body.into())
            .unwrap();
        self.router.clone().oneshot(request).await.unwrap()
    }
}

/// Metrics belong to the whole program, and all tests run in one.
fn metrics() -> PrometheusHandle {
    static METRICS: OnceLock<PrometheusHandle> = OnceLock::new();
    METRICS
        .get_or_init(|| telemetry::start_metrics().unwrap())
        .clone()
}

fn report(count: usize) -> String {
    let now = Timestamp::now();
    let positions: Vec<Value> = (0..count)
        .map(|n| {
            let at = now - SignedDuration::from_secs(i64::try_from(n).unwrap());
            json!({"at": at, "lat": 22.7196, "lon": 75.8577, "speed": 40.0, "battery": 80})
        })
        .collect();
    json!({ "positions": positions }).to_string()
}

async fn body(response: Response<Body>) -> Value {
    let bytes = response.into_body().collect().await.unwrap().to_bytes();
    serde_json::from_slice(&bytes).unwrap()
}

async fn code(response: Response<Body>) -> (StatusCode, String) {
    let status = response.status();
    (
        status,
        body(response).await["code"].as_str().unwrap().to_owned(),
    )
}

#[tokio::test(flavor = "multi_thread")]
async fn a_report_is_safe_in_kafka_before_the_tracker_hears_so() {
    let kafka = Kafka::start();
    kafka.announce(12, Some(KEY)).await;
    let gateway = Gateway::start(&kafka, |_| ()).await;

    let mut wrong: Value = serde_json::from_str(&report(3)).unwrap();
    wrong["positions"][1]["lat"] = json!(500);
    let response = gateway.send(KEY, wrong.to_string()).await;
    assert_eq!(response.status(), StatusCode::ACCEPTED);
    assert!(response.headers().contains_key("x-request-id"));
    let answer = body(response).await;
    let refused = json!([{"index": 1, "reason": "no_such_place"}]);
    assert_eq!(answer, json!({"accepted": 2, "refused": refused}));

    let (key, saved, _) = kafka.next_report().await;
    assert_eq!(key, "12");
    assert_eq!(
        (&saved["tracker"], &saved["company"]),
        (&json!(12), &json!(3))
    );
    assert_eq!(saved["positions"].as_array().unwrap().len(), 2);
    assert_eq!(saved["version"], 1);
}

#[tokio::test(flavor = "multi_thread")]
async fn only_trackers_that_the_api_knows_may_send() {
    let kafka = Kafka::start();
    kafka.announce(12, Some(KEY)).await;
    let gateway = Gateway::start(&kafka, |_| ()).await;
    for wrong in ["ktr_12_guess", "ktr_99_s3cret", "", "Basic abc"] {
        let expected = (StatusCode::UNAUTHORIZED, "wrong_key".to_owned());
        assert_eq!(code(gateway.send(wrong, report(1)).await).await, expected);
    }

    // Someone switches it off in the web app.
    assert_eq!(
        gateway.send(KEY, report(1)).await.status(),
        StatusCode::ACCEPTED
    );
    kafka.announce(12, None).await;
    let deadline = Instant::now() + Duration::from_secs(10);
    while gateway.send(KEY, report(1)).await.status() != StatusCode::UNAUTHORIZED {
        assert!(Instant::now() < deadline, "it can still send");
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn before_it_knows_every_tracker_nobody_hears_that_a_key_is_wrong() {
    let kafka = Kafka::start();
    kafka.cluster.broker_down(1).unwrap();
    let gateway = Gateway::start_blind(&kafka, |_| ());
    let response = gateway.send(KEY, report(1)).await;
    assert_eq!(response.headers()[RETRY_AFTER], "5");
    assert_eq!(
        code(response).await,
        (StatusCode::SERVICE_UNAVAILABLE, "not_ready".into())
    );
    assert_eq!(
        gateway.get("/health/ready").await.status(),
        StatusCode::SERVICE_UNAVAILABLE
    );
    assert_eq!(gateway.get("/health/live").await.status(), StatusCode::OK);
}

#[tokio::test(flavor = "multi_thread")]
async fn while_kafka_is_down_trackers_keep_their_positions() {
    let kafka = Kafka::start();
    kafka.announce(12, Some(KEY)).await;
    let gateway = Gateway::start(&kafka, |_| ()).await;
    kafka.cluster.broker_down(1).unwrap();

    let started = Instant::now();
    let answer = code(gateway.send(KEY, report(1)).await).await;
    assert_eq!(
        answer,
        (StatusCode::SERVICE_UNAVAILABLE, "not_saved".into())
    );
    assert!(
        started.elapsed() < Duration::from_secs(8),
        "it took {:?}",
        started.elapsed()
    );

    kafka.cluster.broker_up(1).unwrap();
    let deadline = Instant::now() + Duration::from_secs(20);
    while gateway.send(KEY, report(1)).await.status() != StatusCode::ACCEPTED {
        assert!(Instant::now() < deadline, "it never recovered");
    }
}

#[tokio::test(flavor = "multi_thread")]
async fn a_tracker_that_never_stops_talking_is_slowed_down() {
    let kafka = Kafka::start();
    kafka.announce(12, Some(KEY)).await;
    kafka.announce(13, Some("ktr_13_other")).await;
    let few = |config: &mut Config| config.requests_per_minute = NonZeroU32::new(3).unwrap();
    let gateway = Gateway::start(&kafka, few).await;
    for _ in 0..3 {
        assert_eq!(
            gateway.send(KEY, report(1)).await.status(),
            StatusCode::ACCEPTED
        );
    }
    let response = gateway.send(KEY, report(1)).await;
    assert_eq!(response.headers()[RETRY_AFTER], "20");
    assert_eq!(
        code(response).await,
        (StatusCode::TOO_MANY_REQUESTS, "too_fast".into())
    );
    // The others don't notice.
    assert_eq!(
        gateway.send("ktr_13_other", report(1)).await.status(),
        StatusCode::ACCEPTED
    );
}

#[tokio::test(flavor = "multi_thread")]
async fn too_much_and_nonsense_are_refused() {
    let kafka = Kafka::start();
    kafka.announce(12, Some(KEY)).await;
    let gateway = Gateway::start(&kafka, |_| ()).await;
    let too_large = (StatusCode::PAYLOAD_TOO_LARGE, "too_large".to_owned());
    assert_eq!(code(gateway.send(KEY, report(501)).await).await, too_large);
    assert_eq!(
        code(gateway.send(KEY, " ".repeat(200_000)).await).await,
        too_large
    );
    for (nonsense, status) in [
        ("{", StatusCode::BAD_REQUEST),
        (
            r#"{"positions": [{"lat": 1, "lon": 2}]}"#,
            StatusCode::UNPROCESSABLE_ENTITY,
        ),
        (
            r#"{"positions": [], "more": 1}"#,
            StatusCode::UNPROCESSABLE_ENTITY,
        ),
    ] {
        assert_eq!(
            code(gateway.send(KEY, nonsense).await).await,
            (status, "unreadable".into())
        );
    }
    assert_eq!(
        gateway.send(KEY, report(500)).await.status(),
        StatusCode::ACCEPTED
    );
}

#[tokio::test(flavor = "multi_thread")]
async fn a_tiny_file_that_unpacks_to_a_huge_one_is_refused() {
    let kafka = Kafka::start();
    kafka.announce(12, Some(KEY)).await;
    let gateway = Gateway::start(&kafka, |_| ()).await;
    // Ten million spaces, packed with gzip.
    let packed = include_bytes!("spaces.json.gz");
    assert!(packed.len() < 11_000);
    let request = Request::post("/v1/positions")
        .header(AUTHORIZATION, format!("Bearer {KEY}"))
        .header(CONTENT_TYPE, "application/json")
        .header(CONTENT_ENCODING, "gzip")
        .body(Body::from(packed.as_slice()))
        .unwrap();
    let response = gateway.router.clone().oneshot(request).await.unwrap();
    assert_eq!(
        code(response).await,
        (StatusCode::PAYLOAD_TOO_LARGE, "too_large".into())
    );
}

#[tokio::test(flavor = "multi_thread")]
async fn when_too_many_wait_the_next_one_hears_it_at_once() {
    let kafka = Kafka::start();
    kafka.announce(12, Some(KEY)).await;
    let gateway = Gateway::start(&kafka, |config| config.requests_at_once = 2).await;
    kafka
        .cluster
        .broker_round_trip_time(1, Duration::from_millis(1500))
        .unwrap();
    let started = Instant::now();
    let mut waiting = tokio::task::JoinSet::new();
    for _ in 0..6 {
        let gateway = Gateway {
            app: gateway.app.clone(),
            router: gateway.router.clone(),
        };
        waiting.spawn(async move { gateway.send(KEY, report(1)).await.status() });
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    let mut busy = 0;
    while let Some(status) = waiting.join_next().await {
        if status.unwrap() == StatusCode::SERVICE_UNAVAILABLE {
            busy += 1;
            assert!(
                started.elapsed() < Duration::from_millis(1200),
                "it had to wait"
            );
        }
    }
    assert_eq!(busy, 4);
}

#[tokio::test(flavor = "multi_thread")]
async fn before_it_stops_it_sends_new_requests_elsewhere_but_still_answers() {
    let kafka = Kafka::start();
    kafka.announce(12, Some(KEY)).await;
    let gateway = Gateway::start(&kafka, |_| ()).await;
    gateway.app.stop_soon();
    assert_eq!(
        gateway.get("/health/ready").await.status(),
        StatusCode::SERVICE_UNAVAILABLE
    );
    assert_eq!(
        gateway.send(KEY, report(1)).await.status(),
        StatusCode::ACCEPTED
    );
}

#[tokio::test(flavor = "multi_thread")]
async fn metrics_say_what_happened() {
    let kafka = Kafka::start();
    kafka.announce(12, Some(KEY)).await;
    let gateway = Gateway::start(&kafka, |_| ()).await;
    gateway.send(KEY, report(2)).await;
    let page = gateway
        .get("/metrics")
        .await
        .into_body()
        .collect()
        .await
        .unwrap()
        .to_bytes();
    let page = String::from_utf8(page.to_vec()).unwrap();
    for name in [
        r#"gateway_positions_total{result="accepted"}"#,
        r#"gateway_request_seconds_bucket{route="/v1/positions",status="202""#,
        "gateway_trackers",
    ] {
        assert!(page.contains(name), "{name} is missing in {page}");
    }
}
