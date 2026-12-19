import logging

from huey.contrib import djhuey
from huey.signals import SIGNAL_CANCELED, SIGNAL_ERROR, SIGNAL_LOCKED, SIGNAL_REVOKED

logger = logging.getLogger(__name__)


@djhuey.signal(SIGNAL_ERROR, SIGNAL_LOCKED, SIGNAL_CANCELED, SIGNAL_REVOKED)
def task_not_executed_handler(signal, task_instance, exc=None):
    logger.error(
        f"Task {getattr(task_instance, 'name', task_instance.id)} not executed: {signal}",
        exc_info=exc,
    )
