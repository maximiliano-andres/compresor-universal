"""Módulo de cola de procesamiento masivo y workers aislados."""

from app.queue.manager import ProcessingQueue
from app.queue.worker import WorkerResult, WorkerTask, execute_worker_task

__all__ = ["ProcessingQueue", "WorkerResult", "WorkerTask", "execute_worker_task"]
