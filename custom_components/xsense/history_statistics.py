"""Import XR0A-iR chart samples through Recorder's external statistics API."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import logging
from math import isclose

from sqlalchemy.exc import SQLAlchemyError

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_add_external_statistics, statistics_during_period
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations

from .python_xsense.environment import sample_time
from .python_xsense.mapping import safe_float

_LOGGER = logging.getLogger(__name__)
_CHANNELS = (("temperature", "°C", "temperature"), ("humidity", "%", "unitless"),
             ("radon", "Bq/m³", "radiation_concentration"))


def statistic_ids(serial: str) -> dict[str, str]:
    """Use physical identity, independent of cloud IDs and entity renames."""
    identity = sha256(serial.strip().casefold().encode()).hexdigest()[:24]
    return {key: f"xsense:xr0air_{identity}_{key}" for key, _, _ in _CHANNELS}


def merge_samples(stored: dict, rows: object, now: datetime) -> tuple[dict, set[str]]:
    """Merge duplicate/corrected samples by UTC timestamp, across page boundaries."""
    hours = dict(stored)
    changed = set()
    if not isinstance(rows, dict):
        return hours, changed
    for date, values in rows.items():
        if not isinstance(date, str) or not isinstance(values, list):
            continue
        for row in values:
            if not isinstance(row, str):
                continue
            fields = row.split(",")
            if len(fields) < 3 or (stamp := sample_time(date + fields[0])) is None or stamp > now:
                continue
            hour = stamp.strftime("%Y%m%d%H0000")
            second = stamp.strftime("%M%S")
            previous = hours.get(hour, {}).get(second, [None, None, None])
            sample = list(previous)
            for index, raw in enumerate(fields[1:4]):
                value = safe_float(raw)
                if value is None or (index == 1 and not 0 <= value <= 100) or (index == 2 and value < 0):
                    continue
                sample[index] = value
            if sample == previous:
                continue
            if hour not in changed:
                hours[hour] = dict(hours.get(hour, {}))
                changed.add(hour)
            hours[hour][second] = sample
    return hours, changed


def summarize(hours: dict, selected: set[str], now: datetime) -> dict[str, list[dict]]:
    """Return completed UTC hours; never interpolate across gaps."""
    current = now.replace(minute=0, second=0, microsecond=0)
    result = {key: [] for key, _, _ in _CHANNELS}
    for hour in sorted(selected):
        start = sample_time(hour)
        if start is None or start >= current:
            continue
        for index, (key, _, _) in enumerate(_CHANNELS):
            values = [sample[index] for sample in hours.get(hour, {}).values() if sample[index] is not None]
            if values:
                result[key].append({"start": start, "mean": sum(values) / len(values),
                                    "min": min(values), "max": max(values), "mean_weight": len(values)})
    return result


def missing_hours(expected: dict, existing: dict, ids: dict) -> set[str]:
    """A sample cache alone is not proof that Recorder still has its rows."""
    missing = set()
    for key, rows in expected.items():
        recorded = {row["start"]: row for row in existing.get(ids[key], [])}
        for row in rows:
            actual = recorded.get(row["start"].timestamp(), {})
            if any(actual.get(field) is None or not isclose(actual[field], row[field], rel_tol=1e-9, abs_tol=1e-9)
                   for field in ("mean", "min", "max")):
                missing.add(row["start"].strftime("%Y%m%d%H0000"))
    return missing


class XSenseHistoryStatistics:
    """Keep source samples so overlapping pages can update, not erase, an hour."""

    def __init__(self, hass):
        self.hass = hass
        self._stores = {}
        self._locks = {}
        self._data = {}
        self._checked_recorder = set()

    async def async_import_page(self, station, rows) -> bool:
        if station.type != "XR0A-iR" or not isinstance(station.sn, str) or not station.sn.strip():
            return True
        ids = statistic_ids(station.sn)
        identity = ids["radon"].removesuffix("_radon").replace(":", ".")
        async with self._locks.setdefault(identity, asyncio.Lock()):
            try:
                store = self._stores.setdefault(identity, Store(self.hass, 1, f"{identity}.history"))
                if identity not in self._data:
                    loaded = await store.async_load()
                    if loaded is not None and (
                        not isinstance(loaded, dict) or not isinstance(loaded.get("hours"), dict)
                        or not isinstance(loaded.get("pending"), list)
                    ):
                        raise ValueError("Invalid X-Sense statistics cache")
                    self._data[identity] = loaded or {"hours": {}, "pending": []}
                data = self._data[identity]
                now = datetime.now(UTC)
                hours, changed = await self.hass.async_add_executor_job(merge_samples, data["hours"], rows, now)
                pending = set(data["pending"]) | changed
                if identity not in self._checked_recorder:
                    expected = await self.hass.async_add_executor_job(
                        summarize, hours, set(hours) - pending, now)
                    starts = [row["start"] for rows in expected.values() for row in rows]
                    if starts:
                        existing = await get_instance(self.hass).async_add_executor_job(
                            statistics_during_period, self.hass, min(starts),
                            max(starts) + timedelta(hours=1), set(ids.values()),
                            "hour", None, {"mean", "min", "max"})
                        pending |= missing_hours(expected, existing, ids)
                if changed or pending != set(data["pending"]):
                    data = {"hours": hours, "pending": sorted(pending)}
                    # Save before enqueueing: interrupted imports remain retryable.
                    await store.async_save(data)
                    self._data[identity] = data
                self._checked_recorder.add(identity)
                summaries = await self.hass.async_add_executor_job(summarize, hours, pending, now)
                if not any(summaries.values()):
                    return True
                translations = await async_get_translations(self.hass, self.hass.config.language, "entity", {"xsense"})
                for key, unit, unit_class in _CHANNELS:
                    if not summaries[key]:
                        continue
                    label = translations.get(f"component.xsense.entity.sensor.{key}.name", key)
                    async_add_external_statistics(self.hass, {
                        "statistic_id": ids[key], "source": "xsense",
                        "name": f"{station.name or station.type} {label}",
                        "unit_of_measurement": unit, "unit_class": unit_class,
                        "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False,
                    }, summaries[key])
                await get_instance(self.hass).async_block_till_done()
                completed = {row["start"].strftime("%Y%m%d%H0000") for rows in summaries.values() for row in rows}
                data = {"hours": hours, "pending": sorted(pending - completed)}
                await store.async_save(data)
                self._data[identity] = data
                return True
            except (HomeAssistantError, OSError, ValueError, TypeError, KeyError, IndexError, SQLAlchemyError):
                # History must never prevent live readings or alarm refreshes.
                _LOGGER.warning("XR0A-iR statistics import deferred", exc_info=True)
                return False
