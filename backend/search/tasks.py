import logging

from celery import shared_task

from companies.tenancy import for_all_companies

from . import engine, indexing

logger = logging.getLogger(__name__)


@shared_task
def update_search_index() -> None:
    """Every few seconds. After a deploy with a new definition, this builds a new index first."""
    if not engine.is_configured():
        return
    with for_all_companies():
        try:
            indexing.build_if_needed()
            while indexing.catch_up() == indexing.BATCH:
                pass
        except engine.EngineError as error:
            # The changes stay where they are, and the next run tries again.
            logger.warning("the search index has to wait", extra={"error": str(error)})
