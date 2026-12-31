"""Environmental chart samples as parsed by APK 7657 p308x4.b.handleSource."""

from datetime import UTC, datetime

from .mapping import safe_float

DERIVED_ENVIRONMENT_MODELS = frozenset({"STH0A", "STH0B", "STH0C"})
ENVIRONMENT_HISTORY_MODELS = DERIVED_ENVIRONMENT_MODELS | {"XC0M-iR", "XR0A-iR"}


XR0A_CHART_SUMMARY_KEYS = frozenset({
    "day1Value",
    "day7Value",
    "day30Value",
    "day90Value",
    "longTermValue",
    "longTermDay",
})


def chart_summary_from_response(station_type: str, result: object) -> dict:
    """Merge rollup fields returned alongside 104026 chart pages."""
    from .mapping import map_values

    if station_type != "XR0A-iR" or not isinstance(result, dict):
        return {}
    subset = {key: result[key] for key in XR0A_CHART_SUMMARY_KEYS if key in result}
    if not subset:
        return {}
    return map_values(station_type, subset)


def sample_time(value: object) -> datetime | None:
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or len(value) != 14 or not value.isascii() or not value.isdigit():
        return None
    try:
        return datetime.strptime(value, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def latest_environment_samples(data: object, *, derived: bool = False) -> dict[str, tuple[datetime, float]]:
    """Select the latest valid sample per channel, independent of row order."""
    result = {}
    if not isinstance(data, dict):
        return result
    for prefix, rows in data.items():
        if not isinstance(prefix, str) or not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, str):
                continue
            fields = row.split(",")
            if len(fields) < 3 or (timestamp := sample_time(prefix + fields[0])) is None:
                continue
            keys = ("temperature", "humidity", "dew_point", "vapor_pressure_deficit") if derived and len(fields) >= 5 else ("temperature", "humidity")
            for key, raw in zip(keys, fields[1:1 + len(keys)], strict=True):
                value = safe_float(raw)
                if (value is None or (key == "humidity" and not 0 <= value <= 100)
                    or (key == "vapor_pressure_deficit" and value < 0)):
                    continue
                if key not in result or timestamp > result[key][0]:
                    result[key] = (timestamp, value)
    return result
