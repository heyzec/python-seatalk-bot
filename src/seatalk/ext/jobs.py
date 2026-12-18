from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, time
from typing import Callable
from collections.abc import Coroutine
from queue import PriorityQueue

from .context import CallbackContext
from ..core import Bot

logger = logging.getLogger(__name__)

type JobCallback = Callable[[CallbackContext], Coroutine[None, None, None]]


@dataclass
class SingleTrigger:
    fire_time: datetime

    def get_next_fire_time(self, prev: datetime | None, now: datetime):
        if prev is not None:
            return None
        return max(self.fire_time, now)


@dataclass
class IntervalTrigger:
    interval: timedelta

    def get_next_fire_time(self, prev: datetime | None, now: datetime):
        if prev is None:
            prev = now
        return max(prev + self.interval, now)


@dataclass
class DailyTrigger:
    time: time
    days: tuple[int, ...]

    def get_next_fire_time(self, _: datetime | None, now: datetime):
        if len(self.days) == 0:
            return None
        dt = now.combine(now.date(), self.time)
        for i in range(7):
            if dt > now and (dt.weekday() + 1) % 7 in self.days:
                return dt
        return None  # unexpected


type Trigger = SingleTrigger | IntervalTrigger | DailyTrigger


@dataclass
class Job:
    trigger: Trigger
    prev_fire_time: datetime | None
    callback: JobCallback


class JobQueue:
    def __init__(self, bot: Bot):
        self.bot: Bot = bot

        self.jobs: PriorityQueue[tuple[datetime, Job]] = PriorityQueue()

        self.task: asyncio.Task[None]

        self.condition: asyncio.Condition = asyncio.Condition()
        self.loop: asyncio.AbstractEventLoop | None = None

    def run_repeating(self, callback: JobCallback, interval: int | timedelta):
        if isinstance(interval, int):
            interval = timedelta(seconds=interval)

        trigger = IntervalTrigger(interval)
        job = Job(trigger, None, callback)
        self.schedule_job(job)

    def run_once(self, callback: JobCallback, when: int | float | timedelta | datetime):
        if isinstance(when, int) or isinstance(when, float):
            when = timedelta(seconds=when)
        if isinstance(when, timedelta):
            when = datetime.now() + when

        trigger = SingleTrigger(fire_time=when)
        job = Job(trigger, None, callback)
        self.schedule_job(job)

    def run_daily(self, callback: JobCallback, time: time, days: tuple[int, ...]):
        trigger = DailyTrigger(time, days)
        job = Job(trigger, None, callback)
        self.schedule_job(job)

    def peek(self):
        return self.jobs.queue[0]

    def notify(self):
        if not self.loop:
            return

        async def task():
            async with self.condition:
                self.condition.notify()

        self.loop.create_task(task())

    def schedule_job(self, job: Job):
        next_fire_time = job.trigger.get_next_fire_time(
            job.prev_fire_time, datetime.now()
        )
        if next_fire_time is None:
            return

        need_interrupt = not self.jobs.empty() and next_fire_time < self.peek()[0]

        self.jobs.put((next_fire_time, job))
        self.notify()

        if need_interrupt:
            self.task.cancel()

    async def start(self):
        self.loop = asyncio.get_event_loop()
        while True:
            if self.jobs.empty():
                async with self.condition:
                    await self.condition.wait()

            next_fire_time, _ = self.peek()
            seconds_to_sleep = (next_fire_time - datetime.now()).total_seconds()
            self.task = asyncio.create_task(asyncio.sleep(seconds_to_sleep))
            try:
                await self.task
            except asyncio.CancelledError:
                # rescheduling
                continue

            context = CallbackContext(self.bot)
            while not self.jobs.empty():
                logger.debug("Running jobs in queue")
                next_fire_time, _ = self.peek()
                if next_fire_time > datetime.now():
                    break
                _, job = self.jobs.get()
                asyncio.create_task(job.callback(context))  # schedule it
                job.prev_fire_time = datetime.now()
                self.schedule_job(job)
                await asyncio.sleep(1)

            await asyncio.sleep(1)
