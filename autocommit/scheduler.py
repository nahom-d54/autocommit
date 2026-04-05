"""Schedule generation – produces commit timestamps spread across configured days."""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from autocommit.config import ScheduleConfig


def generate_commit_dates(
    num_commits: int,
    schedule: "ScheduleConfig",
    num_authors: int = 1,
    start_date: datetime | None = None,
) -> list[datetime]:
    """Return ``num_commits`` datetime objects distributed across scheduled days.

    Parameters
    ----------
    num_commits:
        How many timestamps to generate.
    schedule:
        Schedule configuration (days, time window, randomisation).
    start_date:
        The earliest possible date.  Defaults to *now*.

    Returns
    -------
    List of ``datetime`` objects, one per commit slot that fits in the schedule.
    If a bounded date range cannot fit all requested commits, returns as many as fit.
    """
    if num_commits <= 0:
        return []

    start = _resolve_start_datetime(schedule, start_date)
    end = _resolve_end_datetime(schedule)
    if end and end < start:
        raise ValueError("schedule.end_date must be on or after schedule.start_date")

    allowed_days = schedule.weekday_ints()
    if not allowed_days:
        return []

    t_start = _parse_time(schedule.time_start)
    t_end = _parse_time(schedule.time_end)
    if t_end < t_start:
        raise ValueError("schedule.time_end must be on or after schedule.time_start")

    if schedule.commits_per_day < 1:
        raise ValueError("schedule.commits_per_day must be >= 1")

    authors = max(1, num_authors)
    daily_capacity = (
        schedule.commits_per_day
        if schedule.one_author_per_day
        else authors * schedule.commits_per_day
    )

    dates: list[datetime] = []
    current = datetime.combine(start.date(), time.min)

    while len(dates) < num_commits:
        if end and current.date() > end.date():
            break

        if current.weekday() in allowed_days:
            day_window_start = t_start
            day_window_end = t_end

            if current.date() == start.date():
                day_window_start = max(day_window_start, start.time())
            if end and current.date() == end.date():
                day_window_end = min(day_window_end, end.time())

            if day_window_start > day_window_end:
                current += timedelta(days=1)
                continue

            remaining = num_commits - len(dates)
            slots_today = min(daily_capacity, remaining)

            if schedule.randomise_times:
                day_slots = _random_times_in_window(
                    current, day_window_start, day_window_end, slots_today
                )
            else:
                day_slots = [
                    _even_time_in_window(
                        current,
                        day_window_start,
                        day_window_end,
                        idx,
                        slots_today,
                    )
                    for idx in range(slots_today)
                ]

            dates.extend(day_slots)

        current += timedelta(days=1)

    return dates


def _parse_time(s: str) -> time:
    parts = s.strip().split(":")
    return time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)


def _parse_date_iso(value: str) -> date:
    return datetime.fromisoformat(value).date()


def _resolve_start_datetime(
    schedule: "ScheduleConfig", start_date: datetime | None
) -> datetime:
    if start_date is not None:
        return start_date
    if schedule.start_date:
        return datetime.combine(_parse_date_iso(schedule.start_date), time.min)
    return datetime.now()


def _resolve_end_datetime(schedule: "ScheduleConfig") -> datetime | None:
    if not schedule.end_date:
        return None
    return datetime.combine(_parse_date_iso(schedule.end_date), time.max)


def _random_time_in_window(day: datetime, t_start: time, t_end: time) -> datetime:
    start_secs = t_start.hour * 3600 + t_start.minute * 60
    end_secs = t_end.hour * 3600 + t_end.minute * 60
    rand_secs = random.randint(start_secs, end_secs)
    h, m = divmod(rand_secs // 60, 60)
    s = rand_secs % 60
    return day.replace(hour=h, minute=m, second=s, microsecond=0)


def _random_times_in_window(
    day: datetime, t_start: time, t_end: time, count: int
) -> list[datetime]:
    if count <= 0:
        return []

    start_secs = t_start.hour * 3600 + t_start.minute * 60
    end_secs = t_end.hour * 3600 + t_end.minute * 60
    available = end_secs - start_secs + 1

    if available >= count:
        picked = sorted(random.sample(range(start_secs, end_secs + 1), count))
    else:
        picked = sorted(random.randint(start_secs, end_secs) for _ in range(count))

    slots: list[datetime] = []
    for secs in picked:
        h, m = divmod(secs // 60, 60)
        s = secs % 60
        slots.append(day.replace(hour=h, minute=m, second=s, microsecond=0))
    return slots


def _even_time_in_window(
    day: datetime,
    t_start: time,
    t_end: time,
    index: int,
    total: int,
) -> datetime:
    start_secs = t_start.hour * 3600 + t_start.minute * 60
    end_secs = t_end.hour * 3600 + t_end.minute * 60
    step = (end_secs - start_secs) / max(total, 1)
    secs = int(start_secs + step * index)
    h, m = divmod(secs // 60, 60)
    s = secs % 60
    return day.replace(hour=h, minute=m, second=s, microsecond=0)
