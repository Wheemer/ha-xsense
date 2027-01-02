from types import SimpleNamespace

import pytest

from custom_components.xsense import python_xsense
from custom_components.xsense.python_xsense import AsyncXSense
from custom_components.xsense.python_xsense.entity_map import SATestAction


def test_vendored_python_xsense_keeps_shared_library_compatibility_surface():
    assert {
        "get_history",
        "get_history_month",
        "get_security_history",
        "get_sth_history",
        "get_co_ppm_history",
        "get_co_ppm_history_details",
        "get_station_history_month",
        "query_mailbox_schedules",
        "create_mailbox_schedule",
        "update_mailbox_schedule",
        "rename_mailbox_schedule",
        "delete_mailbox_schedule",
    } <= set(dir(AsyncXSense))

    action = SATestAction()
    assert action["action"] == "test"
    assert action["shadow"] == "appSelfTest"
    assert action["topic"](SimpleNamespace(sn="device-id")) == "appselftest_device-id"


def test_sync_client_is_not_shipped_or_exported():
    assert "XSense" not in python_xsense.__all__
    assert not hasattr(python_xsense, "XSense")
    for module in ("xsense", "utils"):
        with pytest.raises(ModuleNotFoundError):
            __import__(
                f"custom_components.xsense.python_xsense.{module}",
                fromlist=["*"],
            )
