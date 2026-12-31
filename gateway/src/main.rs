use std::sync::Arc;
use std::time::Duration;

use anyhow::{Context, Result};
use kitroom_gateway::config::Config;
use kitroom_gateway::http::{App, router};
use kitroom_gateway::queue::Queue;
use kitroom_gateway::telemetry;
use kitroom_gateway::trackers::{self, Directory};
use tokio::net::TcpListener;
use tokio::signal::unix::{SignalKind, signal};
use tracing::{error, info};

#[tokio::main]
async fn main() -> Result<()> {
    let config = Config::from_env()?;
    let traces = telemetry::start_logs()?;
    let metrics = telemetry::start_metrics()?;
    let queue = Queue::new(&config)?;
    let directory = Arc::new(Directory::default());

    let following = tokio::spawn({
        let (config, directory) = (config.clone(), Arc::clone(&directory));
        async move { trackers::follow(&config, &directory).await }
    });
    let app = App::new(&config, directory, queue.clone(), metrics);
    let tidying = tokio::spawn({
        let app = app.clone();
        async move {
            loop {
                tokio::time::sleep(Duration::from_secs(60)).await;
                app.tidy();
            }
        }
    });

    let listener = TcpListener::bind(config.listen)
        .await
        .context("the port isn't free")?;
    info!(address = %config.listen, "listening");
    let serving = axum::serve(listener, router(app.clone(), &config))
        .with_graceful_shutdown(asked_to_stop(app, config.drain_for));
    tokio::select! {
        served = serving.into_future() => served.context("the server stopped")?,
        ended = following => {
            // Without the list of trackers it would refuse everyone. Starting again is better.
            error!(?ended, "can't follow the trackers any more");
            anyhow::bail!("can't follow the trackers any more");
        }
    }
    tidying.abort();
    queue.finish(Duration::from_secs(10))?;
    if let Some(traces) = traces {
        // The exporter blocks, so it needs a thread of its own.
        tokio::task::spawn_blocking(move || traces.shutdown())
            .await?
            .ok();
    }
    info!("stopped");
    Ok(())
}

/// Kubernetes sends SIGTERM and takes this one off its list at the same time. For a few seconds,
/// new requests can still come, so it keeps answering before it closes the door.
async fn asked_to_stop(app: App, drain_for: Duration) {
    let mut terminate = signal(SignalKind::terminate()).expect("this system has signals");
    let mut interrupt = signal(SignalKind::interrupt()).expect("this system has signals");
    tokio::select! {
        _ = terminate.recv() => {}
        _ = interrupt.recv() => {}
    }
    info!("stopping");
    app.stop_soon();
    tokio::time::sleep(drain_for).await;
}
