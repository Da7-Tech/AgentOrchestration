"""Task Scheduler — Priority-based task queuing and dispatch."""

import heapq
import logging
import time
from typing import Any, Callable, Dict, Optional
from uuid import uuid4

logger = logging.getLogger(__name__)


class QueueCapacityError(RuntimeError):
    """Raised when a queue cannot accept another task."""


class PriorityQueue:
    def __init__(self):
        self._queue = []
        self._counter = 0

    def push(self, item: Any, priority: int = 0) -> None:
        heapq.heappush(self._queue, (-priority, self._counter, item))
        self._counter += 1

    def pop(self) -> Optional[Any]:
        if self._queue:
            return heapq.heappop(self._queue)[2]
        return None

    def peek(self) -> Optional[Any]:
        if self._queue:
            return self._queue[0][2]
        return None

    def __len__(self) -> int:
        return len(self._queue)


class TaskScheduler:
    def __init__(
        self,
        max_queue_size: Optional[int] = None,
        time_provider: Callable[[], float] = time.time,
    ):
        self._queues: Dict[str, PriorityQueue] = {}
        self._scheduled: Dict[str, float] = {}
        self._in_flight: Dict[str, Dict] = {}
        self._max_retries = 3
        self.max_queue_size = max_queue_size
        self._time_provider = time_provider
        self._capacity_reservations: Dict[str, int] = {}
        self.queue_capacity_decisions = []

    def enqueue(
        self,
        task: Dict,
        queue: str = "default",
        priority: int = 0,
    ) -> str:
        task_id = str(uuid4())
        enqueued_task = dict(task)
        enqueued_task["id"] = task_id
        enqueued_task["enqueued_at"] = self._time_provider()
        enqueued_task.setdefault("retries", 0)
        enqueued_task["priority"] = priority

        if queue not in self._queues:
            self._queues[queue] = PriorityQueue()

        reserved = False
        try:
            reserved = self._reserve_capacity(queue)
            self._queues[queue].push(enqueued_task, priority)
        except Exception as exc:
            if reserved:
                self._record_capacity_decision(
                    "rolled_back",
                    "enqueue_transaction_failed",
                    queue,
                    task_id=task_id,
                    error=exc,
                )
            raise
        finally:
            if reserved:
                self._release_capacity(queue)

        task.update(enqueued_task)
        return task_id

    def schedule(
        self,
        task: Dict,
        delay: float,
        queue: str = "default",
        priority: int = 0,
    ) -> str:
        task_id = str(uuid4())
        task["id"] = task_id
        self._scheduled[task_id] = self._time_provider() + delay
        return task_id

    async def dequeue(
        self,
        queue: str = "default",
        timeout: float = 1.0,
    ) -> Optional[Dict]:
        now = self._time_provider()
        expired = [tid for tid, t in self._scheduled.items() if t <= now]
        for tid in expired:
            task = self._scheduled.pop(tid)
            if task:
                self.enqueue(task, queue)

        if queue in self._queues and len(self._queues[queue]) > 0:
            task = self._queues[queue].pop()
            if task:
                self._in_flight[task["id"]] = task
                return task
        return None

    def complete(self, task_id: str) -> bool:
        return self._in_flight.pop(task_id, None) is not None

    def fail(self, task_id: str, queue: str = "default") -> bool:
        task = self._in_flight.get(task_id)
        if task:
            next_task = dict(task)
            next_task["retries"] = task["retries"] + 1
            if next_task["retries"] < self._max_retries:
                try:
                    self.enqueue(
                        next_task,
                        queue,
                        priority=task.get("priority", 0),
                    )
                except Exception as exc:
                    self._record_capacity_decision(
                        "preserved",
                        "retry_enqueue_failed",
                        queue,
                        task_id=task_id,
                        error=exc,
                    )
                    raise
                self._in_flight.pop(task_id, None)
                return True
            self._in_flight.pop(task_id, None)
        return False

    def _reserve_capacity(self, queue: str) -> bool:
        if self.max_queue_size is None:
            return False

        queued = len(self._queues.get(queue, []))
        reserved = self._capacity_reservations.get(queue, 0)
        if queued + reserved >= self.max_queue_size:
            self._record_capacity_decision(
                "rejected",
                "queue_capacity_exceeded",
                queue,
            )
            raise QueueCapacityError(
                f"queue {queue} is at capacity {self.max_queue_size}"
            )

        self._capacity_reservations[queue] = reserved + 1
        return True

    def _release_capacity(self, queue: str) -> None:
        reserved = self._capacity_reservations.get(queue, 0)
        if reserved <= 1:
            self._capacity_reservations.pop(queue, None)
            return
        self._capacity_reservations[queue] = reserved - 1

    def _record_capacity_decision(
        self,
        action: str,
        reason: str,
        queue: str,
        task_id: Optional[str] = None,
        error: Optional[BaseException] = None,
    ) -> None:
        record = {
            "action": action,
            "reason": reason,
            "queue": queue,
        }
        if task_id is not None:
            record["task_id"] = task_id
        if error is not None:
            record["error_type"] = type(error).__name__
        self.queue_capacity_decisions.append(record)
        logger.warning(
            "queue capacity decision action=%s reason=%s queue=%s",
            action,
            reason,
            queue,
        )

# 2019-04-25T08:37:12 update

# 2019-06-04T16:40:00 update

# 2019-07-11T12:01:28 update

# 2019-08-02T12:20:21 update

# 2019-08-23T10:38:50 update

# 2019-10-31T13:55:52 update

# 2019-11-04T20:12:32 update

# 2019-12-13T12:22:36 update

# 2020-02-01T10:32:37 update

# 2020-02-26T09:44:38 update

# 2020-03-09T19:00:55 update

# 2020-05-01T18:40:34 update

# 2020-05-12T15:10:31 update

# 2020-06-30T13:24:19 update

# 2020-09-22T16:00:45 update

# 2020-10-20T10:52:48 update

# 2020-10-21T12:18:08 update

# 2020-11-06T12:35:01 update

# 2020-12-09T08:09:33 update

# 2021-01-07T08:20:36 update

# 2021-10-02T15:23:16 update

# 2021-10-06T16:14:57 update

# 2021-10-06T09:27:41 update

# 2021-11-19T08:37:40 update

# 2022-03-01T16:39:54 update

# 2022-05-26T13:43:07 update

# 2022-06-02T10:50:58 update

# 2022-06-14T10:46:48 update

# 2022-07-31T16:44:34 update

# 2022-08-30T18:20:12 update

# 2022-11-04T14:47:03 update

# 2022-12-06T10:36:49 update

# 2022-12-22T13:21:12 update

# 2022-12-26T12:24:50 update

# 2023-03-09T08:09:55 update

# 2023-05-01T10:07:37 update

# 2023-06-08T14:32:15 update

# 2023-07-14T17:24:18 update

# 2023-12-14T08:38:31 update

# 2024-02-20T13:43:58 update

# 2024-03-24T08:52:42 update

# 2024-03-28T15:27:17 update

# 2024-03-29T18:10:33 update

# 2024-04-15T20:18:31 update

# 2024-05-27T13:11:52 update

# 2024-05-27T16:42:56 update

# 2024-06-20T13:03:45 update

# 2024-06-28T12:32:58 update

# 2024-07-10T14:10:16 update

# 2024-07-26T14:18:59 update

# 2024-08-12T08:21:05 update

# 2024-08-21T16:58:40 update

# 2024-09-27T19:54:30 update

# 2024-10-21T13:47:42 update

# 2024-11-11T09:19:27 update

# 2024-12-24T08:23:41 update

# 2025-02-14T10:35:15 update

# 2025-03-31T18:09:40 update

# 2025-06-21T17:32:49 update

# 2025-07-21T16:52:28 update

# 2025-08-20T19:45:16 update

# 2025-11-04T18:54:24 update

# 2025-12-09T20:17:36 update

# 2026-01-12T15:42:32 update

# 2026-01-23T14:41:20 update

# 2026-03-18T14:43:07 update

# 2026-04-13T11:43:19 update
