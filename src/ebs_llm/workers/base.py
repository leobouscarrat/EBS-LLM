"""Abstract base class shared by all pipeline stage workers (ADR-002)."""

import logging
from abc import ABC, abstractmethod
from typing import ClassVar

from ..queue import dequeue, enqueue, mark_done, mark_error, rescue_stale

logger = logging.getLogger(__name__)


class BaseWorker(ABC):
    """One queue stage: dequeue → ``process()`` → enqueue result or mark terminal.

    Subclasses set :attr:`input_stage` / :attr:`output_stage` and implement
    :meth:`process`. A worker never calls another worker — the queue is the
    only coordination boundary.

    Attributes:
        input_stage: Queue stage this worker consumes.
        output_stage: Queue stage it produces, or ``None`` for a terminal stage.
    """

    input_stage: ClassVar[str]
    output_stage: ClassVar[str | None] = None
    # Set by ScorerWorker: flush batch-buffered side effects once run_all() finishes.
    _needs_finalize: ClassVar[bool] = False

    def __init__(self, db_path: str | None = None) -> None:
        """Bind the worker to a database.

        Args:
            db_path: Path to the SQLite file. Defaults to ``config.db_path``.
        """
        self.db_path = db_path

    @abstractmethod
    def process(self, payload: dict) -> dict | None:
        """Transform an input payload.

        Args:
            payload: Decoded payload dict from :attr:`input_stage`.

        Returns:
            The payload to enqueue onto :attr:`output_stage`, or ``None`` to
            drop the item (marked done, nothing enqueued).

        Raises:
            Exception: Any failure is caught by :meth:`run_one`, which stores
                ``str(exc)`` in ``queue.error_message`` and moves on.
        """

    def run_one(self) -> bool:
        """Dequeue one item, process it, and route the result.

        Returns:
            ``True`` if an item was processed (successfully or into ``error``),
            ``False`` if the queue had nothing available.
        """
        item = dequeue(self.input_stage, db_path=self.db_path)
        if item is None:
            return False

        queue_id, payload = item
        try:
            result = self.process(payload)
        except Exception as exc:
            logger.error("%s failed on queue id %d: %s", type(self).__name__, queue_id, exc)
            mark_error(queue_id, str(exc), db_path=self.db_path)
            return True

        if result is not None and self.output_stage is not None:
            enqueue(self.output_stage, result, db_path=self.db_path)
        mark_done(queue_id, db_path=self.db_path)
        return True

    def run_all(self) -> int:
        """Rescue stale items, then drain this stage.

        Returns:
            Number of items processed.
        """
        self.rescue_stale()
        processed = 0
        while self.run_one():
            processed += 1
        if processed and self._needs_finalize:
            self.finalize()
        logger.info("%s: %d item(s) processed.", type(self).__name__, processed)
        return processed

    def rescue_stale(self, timeout_minutes: int | None = None) -> int:
        """Requeue items stuck in ``processing`` past the lock window.

        Args:
            timeout_minutes: Lock timeout. Defaults to
                ``config.queue_lock_window_minutes``.

        Returns:
            Number of items rescued.
        """
        return rescue_stale(self.input_stage, timeout_minutes, db_path=self.db_path)

    def finalize(self) -> None:
        """Flush batch-buffered side effects after :meth:`run_all`. No-op by default."""
