"""SBS10 first-generation SOS shadow routes."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from custom_components.xsense.python_xsense.async_xsense import AsyncXSense
from custom_components.xsense.python_xsense.station import Station


def station(station_type: str = "SBS10") -> Station:
    return Station(SimpleNamespace(house_id="house"), stationId="id", stationSn="sn", category=station_type)


def client() -> AsyncXSense:
    result = object.__new__(AsyncXSense)
    result.build_command_state = Mock(side_effect=lambda st, shadow, values, **kw: (st, {"state": {"desired": values}}))
    result.do_thing = AsyncMock(return_value={})
    return result


@pytest.mark.asyncio
async def test_sbs10_trigger_sos_uses_sosstatus_on_sosdown():
    api = client()
    st = station("SBS10")
    await api.trigger_sos(st)
    api.build_command_state.assert_called_once_with(
        st, "sosDown", {"sosStatus": "1"}, include_device=False)
    api.do_thing.assert_awaited_once_with(st, "sosdown", api.do_thing.await_args.args[2])


@pytest.mark.asyncio
async def test_sbs50_trigger_sos_uses_second_generation_path():
    api = client()
    st = station("SBS50")
    await api.trigger_sos(st)
    api.build_command_state.assert_called_once_with(
        st,
        "sosDown",
        {"userParam": "source=1", "sosType": "1"},
        include_device=False,
    )
    api.do_thing.assert_awaited_once_with(st, "2nd_sosdown", api.do_thing.await_args.args[2])


@pytest.mark.asyncio
async def test_cancel_sos_uses_first_generation_sosdown():
    api = client()
    st = station("SBS50")
    await api.cancel_sos(st)
    api.do_thing.assert_awaited_once_with(st, "sosdown", api.do_thing.await_args.args[2])
