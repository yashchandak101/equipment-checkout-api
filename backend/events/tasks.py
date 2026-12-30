from celery import shared_task

from companies.tenancy import for_all_companies

from . import deliveries


@shared_task
def dispatch_webhooks() -> None:
    """Runs after every event, and on a schedule to catch anything left behind."""
    with for_all_companies():
        while claimed := deliveries.claim_due():
            for delivery_id, claim in claimed:
                send_webhook.delay(delivery_id, claim)


@shared_task(soft_time_limit=30, time_limit=40)
def send_webhook(delivery_id: int, claim: int) -> None:
    with for_all_companies():
        deliveries.deliver(delivery_id, claim)
