//! What the gateway answers.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use axum::error_handling::HandleErrorLayer;
use axum::extract::rejection::JsonRejection;
use axum::extract::{DefaultBodyLimit, FromRequestParts, MatchedPath, Request, State};
use axum::http::header::{AUTHORIZATION, CONTENT_TYPE, RETRY_AFTER};
use axum::http::request::Parts;
use axum::http::{HeaderName, StatusCode};
use axum::middleware::{Next, from_fn};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{BoxError, Json, Router};
use governor::clock::{Clock, DefaultClock};
use governor::{DefaultKeyedRateLimiter, Quota, RateLimiter};
use jiff::Timestamp;
use metrics_exporter_prometheus::PrometheusHandle;
use serde::Serialize;
use tower::ServiceBuilder;
use tower_http::catch_panic::CatchPanicLayer;
use tower_http::decompression::RequestDecompressionLayer;
use tower_http::request_id::{MakeRequestUuid, PropagateRequestIdLayer, SetRequestIdLayer};
use tower_http::timeout::TimeoutLayer;
use tower_http::trace::TraceLayer;
use tracing::{error, warn};

use crate::config::Config;
use crate::positions::{MOST_AT_ONCE, Refused, Report, sort_out};
use crate::queue::Queue;
use crate::telemetry;
use crate::trackers::{Directory, Tracker};

/// Enough for 500 positions. Measured after unpacking, so a small file can't become a huge one.
const LARGEST_BODY: usize = 128 * 1024;
/// Longer than Kafka gets, so normally the answer says what's wrong.
const LONGEST_REQUEST: Duration = Duration::from_secs(8);
const REQUEST_ID: HeaderName = HeaderName::from_static("x-request-id");

#[derive(Clone, Debug)]
pub struct App {
    directory: Arc<Directory>,
    queue: Queue,
    limits: Arc<DefaultKeyedRateLimiter<i64>>,
    metrics: PrometheusHandle,
    is_stopping: Arc<AtomicBool>,
}

impl App {
    #[must_use]
    pub fn new(
        config: &Config,
        directory: Arc<Directory>,
        queue: Queue,
        metrics: PrometheusHandle,
    ) -> Self {
        let quota = Quota::per_minute(config.requests_per_minute);
        Self {
            directory,
            queue,
            limits: Arc::new(RateLimiter::keyed(quota)),
            metrics,
            is_stopping: Arc::default(),
        }
    }

    /// From now on, load balancers hear that this one isn't ready. It still answers.
    pub fn stop_soon(&self) {
        self.is_stopping.store(true, Ordering::Release);
    }

    /// Forgets trackers that haven't sent anything for a while, so the list can't grow forever.
    pub fn tidy(&self) {
        self.limits.retain_recent();
    }
}

pub fn router(app: App, config: &Config) -> Router {
    // From the outside to the inside. Whatever is too much is refused before it costs anything.
    let guard = ServiceBuilder::new()
        .layer(HandleErrorLayer::new(|_: BoxError| async { Refusal::Busy }))
        .load_shed()
        .concurrency_limit(config.requests_at_once)
        .layer(TimeoutLayer::with_status_code(
            StatusCode::SERVICE_UNAVAILABLE,
            LONGEST_REQUEST,
        ))
        .layer(RequestDecompressionLayer::new())
        .layer(DefaultBodyLimit::max(LARGEST_BODY));
    let watch = ServiceBuilder::new()
        .layer(SetRequestIdLayer::new(REQUEST_ID, MakeRequestUuid))
        .layer(
            TraceLayer::new_for_http()
                .make_span_with(telemetry::span_for)
                .on_request(())
                .on_failure(()),
        )
        .layer(PropagateRequestIdLayer::new(REQUEST_ID))
        .layer(from_fn(measure))
        .layer(CatchPanicLayer::new());
    Router::new()
        .route("/v1/positions", post(take_positions).layer(guard))
        .layer(watch)
        .route("/health/live", get(|| async { "ok" }))
        .route("/health/ready", get(ready))
        .route(
            "/metrics",
            get(|State(app): State<App>| async move { app.metrics.render() }),
        )
        .with_state(app)
}

#[derive(Debug, Serialize)]
struct Accepted {
    accepted: usize,
    /// Only what doesn't make sense. Sending these again won't help.
    refused: Vec<Refused>,
}

/// Answers "202 Accepted" once the positions are safe. After anything else, the tracker keeps
/// them and tries again. Sending them twice does no harm, because the consumers save each
/// position under its tracker and time.
async fn take_positions(
    State(app): State<App>,
    Sender(tracker): Sender,
    report: Result<Json<Report>, JsonRejection>,
) -> Result<(StatusCode, Json<Accepted>), Refusal> {
    if let Err(until) = app.limits.check_key(&tracker.id) {
        return Err(Refusal::TooFast(
            until.wait_time_from(DefaultClock::default().now()),
        ));
    }
    let Json(report) = report.map_err(Refusal::from)?;
    if report.positions.len() > MOST_AT_ONCE {
        return Err(Refusal::TooLarge);
    }
    let now = Timestamp::now();
    let (good, refused) = sort_out(report.positions, now);
    if !good.is_empty() {
        app.queue.put(&tracker, &good, now).await.map_err(|error| {
            warn!(tracker = tracker.id, %error, "positions weren't saved");
            Refusal::NotSaved
        })?;
    }
    metrics::counter!("gateway_positions_total", "result" => "accepted")
        .increment(good.len() as u64);
    for one in &refused {
        metrics::counter!("gateway_positions_total", "result" => one.reason.name()).increment(1);
    }
    Ok((
        StatusCode::ACCEPTED,
        Json(Accepted {
            accepted: good.len(),
            refused,
        }),
    ))
}

/// The tracker that sent the request, once its key is checked.
#[derive(Debug)]
struct Sender(Arc<Tracker>);

impl FromRequestParts<App> for Sender {
    type Rejection = Refusal;

    #[expect(
        clippy::unused_async_trait_impl,
        reason = "everything it needs is in memory"
    )]
    async fn from_request_parts(parts: &mut Parts, app: &App) -> Result<Self, Refusal> {
        let key = parts
            .headers
            .get(AUTHORIZATION)
            .and_then(|value| value.to_str().ok())
            .and_then(|value| value.strip_prefix("Bearer "));
        match key.and_then(|key| app.directory.find(key)) {
            Some(tracker) => Ok(Self(tracker)),
            // Maybe it's one we haven't read yet. "Wrong key" would make it give up.
            None if !app.directory.is_complete() => Err(Refusal::NotReady),
            None => Err(Refusal::WrongKey),
        }
    }
}

async fn ready(State(app): State<App>) -> Result<&'static str, Refusal> {
    if app.is_stopping.load(Ordering::Acquire) || !app.directory.is_complete() {
        return Err(Refusal::NotReady);
    }
    Ok("ok")
}

async fn measure(request: Request, next: Next) -> Response {
    let started = Instant::now();
    let route = request
        .extensions()
        .get::<MatchedPath>()
        .map_or_else(|| "none".to_owned(), |path| path.as_str().to_owned());
    let response = next.run(request).await;
    let status = response.status().as_u16().to_string();
    metrics::histogram!("gateway_request_seconds", "route" => route, "status" => status)
        .record(started.elapsed());
    response
}

/// Why a request didn't work. Every answer has the same shape as the API's own errors.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Refusal {
    WrongKey,
    TooFast(Duration),
    TooLarge,
    Unreadable(StatusCode, String),
    NotReady,
    NotSaved,
    Busy,
}

impl From<JsonRejection> for Refusal {
    fn from(rejection: JsonRejection) -> Self {
        match rejection.status() {
            StatusCode::PAYLOAD_TOO_LARGE => Self::TooLarge,
            status => Self::Unreadable(status, rejection.body_text()),
        }
    }
}

impl IntoResponse for Refusal {
    fn into_response(self) -> Response {
        let retry_after = match &self {
            Self::TooFast(wait) => Some(wait.as_secs() + 1),
            Self::NotReady | Self::NotSaved | Self::Busy => Some(5),
            Self::WrongKey | Self::TooLarge | Self::Unreadable(..) => None,
        };
        let (status, code, detail) = match self {
            Self::WrongKey => (
                StatusCode::UNAUTHORIZED,
                "wrong_key",
                "This tracker's key isn't valid.".into(),
            ),
            Self::TooFast(_) => (
                StatusCode::TOO_MANY_REQUESTS,
                "too_fast",
                "Send several positions in one request, and fewer requests.".into(),
            ),
            Self::TooLarge => (
                StatusCode::PAYLOAD_TOO_LARGE,
                "too_large",
                format!("Send {MOST_AT_ONCE} positions at once, or fewer."),
            ),
            Self::Unreadable(status, detail) => (status, "unreadable", detail),
            Self::NotReady => (
                StatusCode::SERVICE_UNAVAILABLE,
                "not_ready",
                "Try again in a moment.".into(),
            ),
            Self::NotSaved => (
                StatusCode::SERVICE_UNAVAILABLE,
                "not_saved",
                "Your positions aren't saved. Keep them, and send them again.".into(),
            ),
            Self::Busy => (
                StatusCode::SERVICE_UNAVAILABLE,
                "busy",
                "Too much is going on right now. Send it again in a moment.".into(),
            ),
        };
        if status == StatusCode::INTERNAL_SERVER_ERROR {
            error!(code, detail, "a request failed");
        }
        let problem = Problem {
            title: status.canonical_reason().unwrap_or("Refused"),
            status: status.as_u16(),
            code,
            detail,
        };
        let mut response = (status, Json(problem)).into_response();
        let headers = response.headers_mut();
        headers.insert(
            CONTENT_TYPE,
            "application/problem+json".parse().expect("plain text"),
        );
        if let Some(seconds) = retry_after {
            headers.insert(RETRY_AFTER, seconds.into());
        }
        response
    }
}

#[derive(Debug, Serialize)]
struct Problem {
    title: &'static str,
    status: u16,
    code: &'static str,
    detail: String,
}
