# SPDX-License-Identifier: Apache-2.0
"""LIFUInterface.set_solution HV settle failure handling (#123, SR-007)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from openlifu_sdk.io.LIFUConfig import SETTLE_TIME_HV_ON
from openlifu_sdk.io.LIFUInterface import LIFUInterface, LIFUInterfaceStatus
from openlifu_sdk.io.exceptions import LIFUCommunicationError, LIFUHVSettleError

_SOLUTION = {
    "voltage": 30.0,
    "pulse": {},
    "delays": [],
    "apodizations": [],
    "sequence": {},
}


def _mocked_interface() -> LIFUInterface:
    iface = object.__new__(LIFUInterface)
    iface.txdevice = MagicMock()
    iface.hvcontroller = MagicMock()
    iface.hvcontroller.supply_voltage = 30.0
    iface.hvcontroller.get_hv_status.return_value = True
    iface.status = LIFUInterfaceStatus.STATUS_SYS_OFF
    return iface


def test_set_solution_settle_failure_turns_hv_off_and_sets_error():
    iface = _mocked_interface()
    iface.hvcontroller.wait_for_settle.side_effect = LIFUHVSettleError("did not settle")

    with pytest.raises(LIFUHVSettleError):
        iface.set_solution(
            _SOLUTION,
            turn_hv_on=True,
            wait_for_settle=True,
            _allow_unsafe_solution=True,
        )

    iface.hvcontroller.turn_hv_on.assert_called_once_with()
    iface.hvcontroller.wait_for_settle.assert_called_once_with(timeout=SETTLE_TIME_HV_ON)
    iface.hvcontroller.turn_hv_off.assert_called_once_with()
    assert iface.status == LIFUInterfaceStatus.STATUS_ERROR


def test_set_solution_settle_failure_preserves_error_if_hv_off_fails():
    iface = _mocked_interface()
    iface.hvcontroller.wait_for_settle.side_effect = LIFUHVSettleError("did not settle")
    iface.hvcontroller.turn_hv_off.side_effect = LIFUCommunicationError("console gone")

    with pytest.raises(LIFUHVSettleError):
        iface.set_solution(
            _SOLUTION,
            turn_hv_on=True,
            wait_for_settle=True,
            _allow_unsafe_solution=True,
        )

    iface.hvcontroller.turn_hv_off.assert_called_once_with()
    assert iface.status == LIFUInterfaceStatus.STATUS_ERROR


def test_set_solution_settle_failure_with_hv_already_on_turns_hv_off():
    iface = _mocked_interface()
    iface.hvcontroller.wait_for_settle.side_effect = LIFUHVSettleError("did not settle")

    with pytest.raises(LIFUHVSettleError):
        iface.set_solution(
            _SOLUTION,
            turn_hv_on=False,
            wait_for_settle=True,
            _allow_unsafe_solution=True,
        )

    iface.hvcontroller.turn_hv_on.assert_not_called()
    iface.hvcontroller.wait_for_settle.assert_called_once_with(timeout=SETTLE_TIME_HV_ON)
    iface.hvcontroller.turn_hv_off.assert_called_once_with()
    assert iface.status == LIFUInterfaceStatus.STATUS_ERROR


def test_set_solution_settle_comm_error_turns_hv_off_and_sets_error():
    iface = _mocked_interface()
    iface.hvcontroller.wait_for_settle.side_effect = LIFUCommunicationError("voltage read failed")

    with pytest.raises(LIFUCommunicationError):
        iface.set_solution(
            _SOLUTION,
            turn_hv_on=True,
            wait_for_settle=True,
            _allow_unsafe_solution=True,
        )

    iface.hvcontroller.turn_hv_off.assert_called_once_with()
    assert iface.status == LIFUInterfaceStatus.STATUS_ERROR


def test_set_solution_settle_success_leaves_hv_on_and_ready():
    iface = _mocked_interface()
    iface.hvcontroller.wait_for_settle.return_value = True

    result = iface.set_solution(
        _SOLUTION,
        turn_hv_on=True,
        wait_for_settle=True,
        _allow_unsafe_solution=True,
    )

    assert result is True
    iface.hvcontroller.turn_hv_on.assert_called_once_with()
    iface.hvcontroller.wait_for_settle.assert_called_once_with(timeout=SETTLE_TIME_HV_ON)
    iface.hvcontroller.turn_hv_off.assert_not_called()
    assert iface.status == LIFUInterfaceStatus.STATUS_READY
