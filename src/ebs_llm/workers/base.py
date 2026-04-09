"""Abstract base worker for multi-stage pipeline processing (ADR-002).

Each concrete worker subclasses ``BaseWorker`` and implements ``process()``.
The base class handles dequeue, enqueue, error handling, and stale-item rescue.
"""

import logging
from abc import ABC, abstractmethod

from ..config import config
from ..queue import dequeue, enqueue, mark_done, mark_error, rescue_stale

logger = logging.getLogger(__name__)


class BaseWorker(ABC):
    """Abstract worker that reads from ``input_stage`` and writes to ``output_stage``.

    Attributes:
        input_stage: Queue stage to consume from.
        output_stage: Queue stage to produce into, or ``None`` for the terminal worker.
    """

    input_stage: str
    output_stage: str | None

    def __init__(self, db_path: str | None = None) -> None:
        """Initialize the worker.

        Args:
            db_path: Path to the SQLite database. Defaults to ``config.db_path``.
        """
        self.db_path = db_path

    @abstractmethod
    def process(self, payload: dict) -> dict | None:
        """Process a single payload and return the next-stage payload.

        Args:
            payload: The deserialized queue payload.

        Returns:
            A dict to enqueue to ``output_stage``, or ``None`` to drop the item
            (e.g. below relevance threshold). Returning ``None`` still marks the
            queue item as done.
        """

    def run_one(self) -> bool:
        """Dequeue one item, process it, and enqueue the result.

        On exception, marks the queue item as error and logs the failure.
        Does NOT re-raise.

        Returns:
            True if an item was processed, False if the queue was empty.
        """
        item = dequeue(
            self.input_stage,
            db_path=self.db_path,
            lock_minutes=config.queue_lock_window_minutes,
        )
        if item is None:
            return False

        queue_id, payload = item
        try:
            result = self.process(payload)
            if result is not None and self.output_stage is not None:
                enqueue(self.output_stage, result, db_path=self.db_path)
            mark_done(queue_id, db_path=self.db_path)
        except Exception as exc:
            mark_error(queue_id, message=str(exc), db_path=self.db_path)
            logger.error(
                "%s error on queue_id=%d: %s",
                self.__class__.__name__,
                queue_id,
                exc,
            )

        return True

    def run_all(self) -> int:
        """Drain the input queue: process all pending items.

        Calls ``rescue_stale()`` first, then loops ``run_one()`` until the
        queue is empty.

        Returns:
            Number of items processed (including errors).
        """
        rescue_stale(
            self.input_stage,
            timeout_minutes=config.queue_rescue_timeout_minutes,
            db_path=self.db_path,
        )
        count = 0
        while self.run_one():
            count += 1
        return count
