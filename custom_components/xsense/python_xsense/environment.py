"""XC0M-iR chart samples as parsed by APK 7657 p308x4.b.handleSource."""

from datetime import UTC, datetime

from .mapping import safe_float


def sample_time(value: object) -> datetime | None:
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or len(value) != 14 or not value.isascii() or not value.isdigit():
        return None
    try:
        return datetime.strptime(value, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def latest_environment_samples(data: object) -> dict[str, tuple[datetime, float]]:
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
            for key, raw in zip(("temperature", "humidity"), fields[1:3], strict=True):
                value = safe_float(raw)
                if value is None or (key == "humidity" and not 0 <= value <= 100):
                    continue
                if key not in result or timestamp > result[key][0]:
                    result[key] = (timestamp, value)
    return result
