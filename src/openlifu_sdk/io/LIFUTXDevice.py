# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import json
import logging
import re
import struct
import zlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Annotated, Dict, List, Literal, Optional

import numpy as np

from openlifu_sdk.io.component import (
    LIFUComponentMixin,
    OWComponent,
    register_command_packet_types,
)
from openlifu_sdk.io.exceptions import (
    LIFUCommunicationError,
    LIFUDeviceError,
    LIFUError,
    LIFUProtocolError,
)
from openlifu_sdk.io.LIFUConfig import (
    CONTROLLER_COMMANDS,
    DEFAULT_TIMEOUT,
    GLOBAL_COMMANDS,
    LIFU_ERR_BAD_PAYLOAD_FORMAT,
    LIFU_ERR_BAD_PAYLOAD_LENGTH,
    LIFU_ERR_EMPTY_RESPONSE,
    LIFU_ERR_MODULE_COUNT_MISMATCH,
    OW_CMD_ASYNC,
    OW_CMD_GET_AMBIENT,
    OW_CTRL_GET_MODULE_COUNT,
    OW_CTRL_GET_MODULE_MODE,
    OW_CTRL_ENUMERATE,
    NODE_MODE_UNKNOWN,
    OW_CTRL_CLEAR_THERMAL_LIMITS,
    OW_CTRL_GET_PATTERN_PROFILE,
    OW_CTRL_GET_THERMAL_LIMITS,
    OW_CTRL_SET_THERMAL_LIMITS,
    OW_PRESET_COMMIT,
    OW_PRESET_DELETE,
    OW_PRESET_EMPTY,
    OW_PRESET_GET,
    OW_PRESET_LOAD,
    OW_PRESET_INFO,
    OW_PRESET_LOADED,
    OW_PRESET_SLOT_TAIL,
    OW_PRESET_CAPACITY,
    OW_PRESET_WRITE,
    OW_CTRL_SET_PATTERN_PROFILE,
    OW_CTRL_SET_DELAY_PROFILE,
    OW_CTRL_GET_DELAY_PROFILE,
    OW_CTRL_SET_PROFILE_CYCLE,
    OW_CMD_GET_TEMP,
    OW_CONTROLLER,
    OW_CTRL_GET_SWTRIG,
    OW_CTRL_SET_SWTRIG,
    OW_CTRL_START_SWTRIG,
    OW_CTRL_STOP_SWTRIG,
    OW_CTRL_PAUSE_SWTRIG,
    OW_CTRL_RESUME_SWTRIG,
    OW_TRANSMITTER_PID,
    OW_TX7332,
    OW_TX7332_DEMO,
    OW_TX7332_DEVICE_COUNT,
    OW_TX7332_ENUM,
    OW_TX7332_RREG,
    OW_TX7332_RBLOCK,
    OW_TX7332_WBLOCK,
    OW_TX7332_WREG,
    OW_VID,
    TRIGGER_MODE_CONTINUOUS,
    TRIGGER_MODE_SEQUENCE,
    TRIGGER_MODE_SINGLE,
    TX7332_COMMANDS,
    FDA_READ_ONLY_COMMANDS,
    TX_FDA_COMMANDS,
    TX_FDA_PACKETS,
)
from openlifu_sdk.io.LIFUUserConfig import sensitivity_at_frequency
from openlifu_sdk.util.annotations import OpenLIFUFieldData
from openlifu_sdk.util.units import getunitconversion

DEFAULT_NUM_TRANSMITTERS = 2
TRANSMITTERS_PER_MODULE = 2
ADDRESS_GLOBAL_MODE = 0x0
ADDRESS_STANDBY = 0x1
ADDRESS_DYNPWR_2 = 0x6
ADDRESS_LDO_PWR_1 = 0xB
ADDRESS_TRSW_TURNOFF = 0xC
ADDRESS_DYNPWR_1 = 0xF
ADDRESS_LDO_PWR_2 = 0x14
ADDRESS_TRSW_TURNON = 0x15
ADDRESS_DELAY_SEL = 0x16
ADDRESS_PATTERN_MODE = 0x18
ADDRESS_PATTERN_REPEAT = 0x19
ADDRESS_PATTERN_SEL_G2 = 0x1E
ADDRESS_PATTERN_SEL_G1 = 0x1F
ADDRESS_TRSW = 0x1A
ADDRESS_APODIZATION = 0x1B
GLOBAL_CONTROL_LOAD_PROFILE = 0x08  # Self-clearing LOAD_PROF bit in register 0x00.
ADDRESSES_GLOBAL = [ADDRESS_GLOBAL_MODE,
                    ADDRESS_STANDBY,
                    ADDRESS_DYNPWR_2,
                    ADDRESS_LDO_PWR_1,
                    ADDRESS_TRSW_TURNOFF,
                    ADDRESS_DYNPWR_1,
                    ADDRESS_LDO_PWR_2,
                    ADDRESS_TRSW_TURNON,
                    ADDRESS_DELAY_SEL,
                    ADDRESS_PATTERN_MODE,
                    ADDRESS_PATTERN_REPEAT,
                    ADDRESS_PATTERN_SEL_G1,
                    ADDRESS_PATTERN_SEL_G2,
                    ADDRESS_TRSW,
                    ADDRESS_APODIZATION]
ADDRESSES_DELAY_DATA = list(range(0x20, 0x11F+1))
ADDRESSES_PATTERN_DATA = list(range(0x120, 0x19F+1))
ADDRESSES = ADDRESSES_GLOBAL + ADDRESSES_DELAY_DATA + ADDRESSES_PATTERN_DATA
NUM_CHANNELS = 32
MAX_REGISTER = 0x19F
REGISTER_BYTES = 4
REGISTER_WIDTH = REGISTER_BYTES*8
DELAY_ORDER = [[32, 30],
               [28, 26],
               [24, 22],
               [20, 18],
               [31, 29],
               [27, 25],
               [23, 21],
               [19, 17],
               [16, 14],
               [12, 10],
               [8, 6],
               [4, 2],
               [15, 13],
               [11, 9],
               [7, 5],
               [3, 1]]
DELAY_ORDER_REVERSED = [[33 - c for c in row] for row in DELAY_ORDER]
DELAY_CHANNEL_MAP = {}
for row, channels in enumerate(DELAY_ORDER_REVERSED):
    for i, channel in enumerate(channels):
        DELAY_CHANNEL_MAP[channel] = {'row': row, 'lsb': 16*(1-i)}
DELAY_PROFILE_OFFSET = 16
VALID_PULSE_PROFILES = list(range(1, 17))
VALID_DELAY_PROFILES = list(range(1, 17))
DELAY_WIDTH = 13
APODIZATION_CHANNEL_ORDER = [17, 19, 21, 23, 25, 27, 29, 31, 18, 20, 22, 24, 26, 28, 30, 32, 1, 3, 5, 7, 9, 11, 13, 15, 2, 4, 6, 8, 10, 12, 14, 16]
APODIZATION_CHANNEL_ORDER_REVERSED = [33 - c for c in APODIZATION_CHANNEL_ORDER]
DEFAULT_PATTERN_DUTY_CYCLE = 0.66
DEFAULT_PULSE_AMPLITUDE = 1.0
# Minimum inter-pulse dead time (seconds) required for SPI profile switching.
# Must match MIN_PROFILE_SWITCH_US in firmware trigger.h (1000 µs).
# Measured: ~460 µs at SPI prescaler /4 (12 MHz). Using 1 ms for safety margin.
MIN_PROFILE_SWITCH_INTERVAL = 1000e-6
PATTERN_PROFILE_OFFSET = 4
NUM_PATTERN_PROFILES = 32
VALID_PATTERN_PROFILES = list(range(1, NUM_PATTERN_PROFILES+1))
MAX_EXECUTION_ORDER = 255 # max execution order to pass for profile cycling
PATTERN_PROFILE_SELECT_MASK = 0x3F
BF_PROF_SEL_G1_SHIFT = 28  # Bits 28-31 for G1 delay profile selector
BF_PROF_SEL_G2_SHIFT = 12  # Bits 12-15 for G2 delay profile selector
BF_PROF_SEL_FIELD_MASK = 0x0F  # 4-bit profile field (0-15 for profiles 1-16)
MAX_PATTERN_PERIODS = 16
PATTERN_PERIOD_ORDER = [[1, 2, 3, 4],
                 [5, 6, 7, 8],
                 [9, 10, 11, 12],
                 [13, 14, 15, 16]]
PATTERN_LENGTH_WIDTH = 5
MAX_PATTERN_PERIOD_LENGTH = 30
PATTERN_LEVEL_WIDTH = 3
PATTERN_MAP = {}
for row, periods in enumerate(PATTERN_PERIOD_ORDER):
    for i, period in enumerate(periods):
        PATTERN_MAP[period] = {'row': row, 'lsb_lvl': i*(PATTERN_LEVEL_WIDTH+PATTERN_LENGTH_WIDTH), 'lsb_period': i*(PATTERN_LENGTH_WIDTH+PATTERN_LEVEL_WIDTH)+PATTERN_LEVEL_WIDTH}
MAX_REPEAT = 2**5-1
MAX_ELASTIC_REPEAT = 2**16-1
DEFAULT_TAIL_COUNT = 29
DEFAULT_CLK_FREQ = 10e6
ELASTIC_MODE_PULSE_LENGTH_ADJUST = 125e-6
ProfileOpts = Literal['active', 'configured', 'all']
TriggerModeOpts = Literal['sequence', 'continuous','single']
DEFAULT_PULSE_WIDTH_US = 20
# OW_PRESET_GET carries the run-length count as one byte and each count as a
# u32. The firmware's PRESET_TRAIN_SEL_MAX must not be smaller than the former.
PRESET_TRAIN_SELECTIONS_MAX = 0xFF
PRESET_TRAIN_COUNT_MAX = 0xFFFFFFFF
# A preset's start_C / shutoff_C travel as i16 tenths of a degree C, in the
# preset blob and in OW_PRESET_GET.
PRESET_TEMP_SCALE = 10
PRESET_TEMP_RAW_MIN = -0x8000
PRESET_TEMP_RAW_MAX = 0x7FFF
# A preset's treatment_timeout_s travels as a u16 in the preset blob: whole
# seconds from Start, pauses included, after which the firmware ends the run
# as TIMEOUT (SR-024). The firmware refuses 0.
PRESET_TIMEOUT_MIN_S = 1
PRESET_TIMEOUT_MAX_S = 0xFFFF
# The preset blob: one pointer-free record per preset, laid out as PRESET_BLOB
# in the firmware's presets.h. Its id is ASCII, at most PRESET_ID_MAX bytes.
PRESET_BLOB_MAGIC = b"OWPR"
# 2 added treatment_timeout_s; the firmware refuses a version 1 blob.
PRESET_BLOB_VERSION = 2
PRESET_ID_MAX = 64
# Presets live in fixed 4 KB flash slots, pages 96-125 (memory_map.h /
# presets.h in the firmware: PRESET_SLOT_COUNT 15u): each a PRS1 header
# (LIFUPresetPackage, 320 bytes), then one blob. The device reports its own
# figures (get_preset_capacity); these are what today's firmware has, for
# code that runs with no device. They mirror LIFUPresetPackage's
# TX_PRESET_SLOT_SIZE, TX_PRESET_SLOTS and PRESET_BODY_OFFSET
# (unit-test/test_tx_preset_slots.py keeps them equal).
PRESET_SLOT_SIZE = 4096
PRESET_SLOTS = 15
PRESET_HEADER_LEN = 0x140
PRESET_BLOB_MAX = PRESET_SLOT_SIZE - PRESET_HEADER_LEN
# Blob bytes per OW_PRESET_WRITE: well inside every hop's packet buffer.
PRESET_WRITE_CHUNK = 512
# Uploads tried before a missing reply is reported. On the bench about one
# commit in thirty stores the preset but its reply never reaches the host.
PRESET_WRITE_ATTEMPTS = 3
TEMPERATURE_DATA_LENGTH = 4
# OW_CTRL_GET/SET/CLEAR_THERMAL_LIMITS reply: source, preset index (0xFF unless
# the limits came from a preset), start_C and shutoff_C as i16 tenths, then
# treatment_timeout_s as a u16 (0: none). SET sends the last three.
THERMAL_LIMITS_SOURCES = {0: "none", 1: "preset", 2: "host"}
THERMAL_LIMITS_NO_PRESET = 0xFF
THERMAL_LIMITS_DATA_LENGTH = 8

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


def _decode_thermal_limits(r) -> Dict:
    """What every OW_CTRL_*_THERMAL_LIMITS reply carries: the limits armed now.

    The safety gates are read from this, so a reply that breaks the
    firmware's own rules (thermal_limits.c) is refused rather than passed
    on: none armed with any value set; a host's with a preset index; a
    preset's without one, or with no timeout (a preset always has one); or
    armed limits whose start_C is not below shutoff_C.
    """
    # Exactly 8 bytes, as get_loaded_preset_state() takes exactly 16: a layout
    # that grew on one side only must not decode from its first bytes.
    d = bytes(r.data or b"")
    if r.data_len != THERMAL_LIMITS_DATA_LENGTH or len(d) != THERMAL_LIMITS_DATA_LENGTH:
        raise LIFUProtocolError(
            f"TX: thermal limits payload is {r.data_len} bytes ({len(d)} received), "
            f"not {THERMAL_LIMITS_DATA_LENGTH}",
            code=LIFU_ERR_BAD_PAYLOAD_LENGTH)
    source = THERMAL_LIMITS_SOURCES.get(d[0])
    if source is None:
        raise LIFUProtocolError(f"TX: unknown thermal limits source {d[0]}",
                                code=LIFU_ERR_BAD_PAYLOAD_FORMAT)
    raw_start, raw_shutoff, timeout_s = struct.unpack("<hhH", d[2:8])
    armed = source != "none"
    indexed = d[1] != THERMAL_LIMITS_NO_PRESET
    # Only a preset's carry an index, only none are all zeros.
    broken = (indexed != (source == "preset"),
              not armed and any((raw_start, raw_shutoff, timeout_s)),
              source == "preset" and timeout_s == 0,
              armed and raw_start >= raw_shutoff)
    if any(broken):
        raise LIFUProtocolError(
            f"TX: thermal limits reply is inconsistent ({source}, index 0x{d[1]:02x}, "
            f"{raw_start}/{raw_shutoff}, {timeout_s} s)",
            code=LIFU_ERR_BAD_PAYLOAD_FORMAT)
    return {
        "source": source,
        "preset_index": None if d[1] == THERMAL_LIMITS_NO_PRESET else d[1],
        "start_c": raw_start / PRESET_TEMP_SCALE if armed else None,
        "shutoff_c": raw_shutoff / PRESET_TEMP_SCALE if armed else None,
        "treatment_timeout_s": timeout_s,
    }

class TxDevice(OWComponent):
    """FDA transmitter component: preset load, trigger start/stop/status and
    read-only telemetry. :class:`LIFUTxDevice` adds the RUO trigger,
    register, solution-programming and module-service commands.
    """

    SUPPORTED_COMMANDS = TX_FDA_COMMANDS
    ALLOWED_PACKETS = TX_FDA_PACKETS
    READ_ONLY_COMMANDS = FDA_READ_ONLY_COMMANDS
    FIRMWARE_BOARD = "transmitter"

    def __init__(self, vid: int = OW_VID, pid: int = OW_TRANSMITTER_PID,
                 baudrate: int = 921600, timeout: float = DEFAULT_TIMEOUT, test_mode: bool = False):
        """
        Initialize the TxDevice.

        Args:
            vid (int): USB Vendor ID of the device.
            pid (int): USB Product ID of the device.
            baudrate (int): Baud rate for UART communication.
            timeout (float): Timeout for UART operations in seconds.
            test_mode (bool): If True, simulates device responses without actual hardware communication.
        """
        super().__init__(
            vid, pid,
            supported_commands=self.SUPPORTED_COMMANDS,
            baudrate=baudrate, timeout=timeout, desc="TX",
        )

        register_command_packet_types(TX7332_COMMANDS, OW_TX7332)
        register_command_packet_types(CONTROLLER_COMMANDS, OW_CONTROLLER)

        self._test_mode = test_mode
        self.serial_number: Optional[str] = None
        self.hwid: Optional[str] = None
        self.hardware_id: Optional[str] = None
        self.module_user_configs: list[dict] = []

    def get_sensitivity_for_frequency(self, freq_hz: float) -> Optional[float]:
        """Return the device-level sensitivity at *freq_hz* from the cached
        module calibration (see :func:`sensitivity_at_frequency`)."""
        return sensitivity_at_frequency(self.module_user_configs, freq_hz)

    def refresh_metadata(self, module_count: Optional[int] = None) -> None:
        """Hydrate TX identity + sensitivity fields from stored calibration.

        Reads the user config of each of *module_count* modules, or of as
        many as the device reports when None. A caller that has just checked
        the count passes it, so the calibration read matches the check.
        """
        if module_count is None:
            module_count = max(1, int(self.get_module_count()))
        configs: list[dict] = []
        for module_idx in range(module_count):
            configs.append(self.read_config(module=module_idx).module_config())

        self.module_user_configs = configs
        primary = configs[0] if configs else {}
        self.serial_number = primary.get("sn") if isinstance(primary.get("sn"), str) else None
        hwid = primary.get("hwid") if isinstance(primary.get("hwid"), str) else None
        if not hwid:
            try:
                hwid = self.get_hardware_id()
            except LIFUError:
                hwid = None
        self.hwid = hwid
        self.hardware_id = hwid

    def get_temperature(self, module:int=0) -> float:
        """Retrieve the core temperature reading from the TX device.

        Returns:
            The reading in deg C, or NaN when the module has no fresh
            valid reading (transmitter-fw#24: none yet, or none for
            3 s). Callers must treat NaN as no valid reading (SR-012).
            Firmware before that change returns 0.0 before the first
            reading and the last valid value after the sensor stops.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUProtocolError: If the payload length is invalid.
        """
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CMD_GET_TEMP,
                              addr=module, op="get_temperature")
        if r.data_len < TEMPERATURE_DATA_LENGTH:
            raise LIFUProtocolError(
                f"TX: temperature payload too short ({r.data_len} < {TEMPERATURE_DATA_LENGTH})",
                code=LIFU_ERR_BAD_PAYLOAD_LENGTH,
            )
        return round(struct.unpack('<f', r.data[:TEMPERATURE_DATA_LENGTH])[0], 2)

    def get_ambient_temperature(self, module:int=0) -> float:
        """Retrieve the ambient temperature reading from the TX device.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUProtocolError: If the payload length is invalid.
        """
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CMD_GET_AMBIENT,
                              addr=module, op="get_ambient_temperature")
        if r.data_len < TEMPERATURE_DATA_LENGTH:
            raise LIFUProtocolError(
                f"TX: ambient temperature payload too short ({r.data_len} < {TEMPERATURE_DATA_LENGTH})",
                code=LIFU_ERR_BAD_PAYLOAD_LENGTH,
            )
        return round(struct.unpack('<f', r.data[:TEMPERATURE_DATA_LENGTH])[0], 2)

    def get_trigger_json(self) -> dict:
        """Read the current trigger configuration as a raw JSON dict.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUProtocolError: If the response payload is empty or malformed.
        """
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_GET_SWTRIG,
                              addr=0, op="get_trigger_json")
        if r.data_len == 0:
            raise LIFUProtocolError(
                "TX: get_trigger_json returned empty payload",
                code=LIFU_ERR_EMPTY_RESPONSE,
            )
        try:
            return json.loads(r.data[:r.data_len].decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise LIFUProtocolError(
                f"TX: get_trigger_json decode error: {exc}",
                code=LIFU_ERR_BAD_PAYLOAD_FORMAT,
            ) from exc

    def get_trigger(self) -> dict:
        """Retrieve the current trigger configuration as a canonical dict.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUProtocolError.
        """
        trigger_json = self.get_trigger_json()
        if trigger_json["TriggerMode"] == TRIGGER_MODE_SEQUENCE:
            mode = "sequence"
        elif trigger_json["TriggerMode"] == TRIGGER_MODE_CONTINUOUS:
            mode = "continuous"
        elif trigger_json["TriggerMode"] == TRIGGER_MODE_SINGLE:
            mode = "single"
        else:
            mode = "unknown"
        return {
            "pulse_interval": 1 / trigger_json["TriggerFrequencyHz"],
            "pulse_count": trigger_json["TriggerPulseCount"],
            "pulse_width": trigger_json["TriggerPulseWidthUsec"],
            "pulse_train_interval": trigger_json["TriggerPulseTrainInterval"],
            "pulse_train_count": trigger_json["TriggerPulseTrainCount"],
            "mode": mode,
            "profile_index": trigger_json["ProfileIndex"],
            "profile_increment": bool(trigger_json["ProfileIncrement"]),
            "train_count": int(trigger_json.get("TrainCount", 0)),
            "trigger_status": str(trigger_json.get("TriggerStatus", "UNKNOWN")),
        }

    def start_trigger(self) -> bool:
        """Start the software trigger on the TX device.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_START_SWTRIG,
                          addr=0, op="start_trigger")
        return True

    def stop_trigger(self) -> bool:
        """Stop the software trigger on the TX device.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_STOP_SWTRIG,
                              addr=0, op="stop_trigger")
        r.print_packet()
        return True

    def pause_trigger(self) -> bool:
        """Pause the running software trigger at a pulse-train boundary.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_PAUSE_SWTRIG,
                          addr=0, op="pause_trigger")
        return True

    def resume_trigger(self) -> bool:
        """Resume a paused software trigger.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_RESUME_SWTRIG,
                          addr=0, op="resume_trigger")
        return True

    def get_preset(self, index: int) -> Dict:
        """Describe a preset an FDA_MODE or PRESET_MODE image holds (OW_PRESET_GET).

        Returns ``count``, ``index``, ``chip_count``, ``profile_count``, ``id``,
        ``settings_crc`` (CRC-32 of the source .json), ``regs_crc`` (CRC-32
        the firmware just computed over its own register tables),
        ``baked_regs_crc`` (what the generator stored, differs only if flash is
        inconsistent), ``train_counts`` (the run lengths in pulse trains
        the preset offers), ``start_c`` / ``shutoff_c`` (the thermal
        limits the firmware enforces; None from an image that predates them),
        and ``modules`` (how many transmitter modules the preset spans: 1 for
        a 1x, 2 for a 2x; 0 if the preset was stored before blobs recorded
        it, None from firmware that does not report it). ``chip_count`` is
        this module's own chips.

        Raises:
            LIFUDeviceError: Bad index, or the image failed its own CRC check.
        """
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_PRESET_GET,
                              reserved=index, op="get_preset")
        if r.data_len < 17:
            raise LIFUProtocolError(f"TX: get_preset payload too short ({r.data_len} < 17)",
                                    code=LIFU_ERR_BAD_PAYLOAD_LENGTH)
        d = bytes(r.data)
        count, idx, chips, profiles = d[0], d[1], d[2], d[3]
        settings_crc, regs_crc, baked_regs_crc = struct.unpack("<III", d[4:16])
        id_len = d[16]
        pos = 17 + id_len
        counts = []
        start_c = shutoff_c = modules = None
        if r.data_len > pos:
            n = d[pos]
            pos += 1
            if r.data_len >= pos + 4 * n:
                counts = list(struct.unpack("<%dI" % n, d[pos:pos + 4 * n]))
                pos += 4 * n
                if r.data_len >= pos + 4:
                    raw_start, raw_shutoff = struct.unpack("<hh", d[pos:pos + 4])
                    start_c = raw_start / PRESET_TEMP_SCALE
                    shutoff_c = raw_shutoff / PRESET_TEMP_SCALE
                    pos += 4
                    if r.data_len >= pos + 2:
                        modules = d[pos + 1]
        return {"count": count, "index": idx, "chip_count": chips, "profile_count": profiles,
                "settings_crc": settings_crc, "regs_crc": regs_crc, "baked_regs_crc": baked_regs_crc,
                "id": d[17:17 + id_len].decode("ascii", "replace"), "train_counts": counts,
                "start_c": start_c, "shutoff_c": shutoff_c, "modules": modules}

    def get_preset_slot(self, slot: int) -> Dict:
        """Describe one of a PRESET_MODE image's preset slots. A read only
        (OW_PRESET_GET), so the FDA component has it too.

        Returns get_preset()'s dict with ``state`` "preset"; or just ``index``
        and ``state`` "empty", or "tail" for the second half of the preset in
        the slot before.

        Raises:
            LIFUDeviceError: Bad slot, or what the slot holds no longer parses
                (OW_BAD_CRC).
        """
        try:
            got = self.get_preset(slot)
        except LIFUDeviceError as e:
            state = {OW_PRESET_EMPTY: "empty", OW_PRESET_SLOT_TAIL: "tail"}.get(e.device_error_code)
            if state is None:
                raise
            return {"index": slot, "state": state}
        return {**got, "state": "preset"}

    def load_preset(self, index: int, regs_crc: int, duration_index: int = 0, module: int = 0, *,
                    settings_crc: int) -> bool:
        """Program one module's chips from its part of preset *index* (OW_PRESET_LOAD).

        Each module holds its own part of a preset -- its own two chips --
        with its own regs_crc, so a preset that spans modules is loaded on
        each in turn (DeviceInterface.load_preset and
        LIFUTXPresets.load_preset do that).

        The firmware refuses the load unless *regs_crc* equals the CRC-32 it
        computes over its own tables and *settings_crc* is the one its preset
        was made with, so pass the values the host derived for this preset
        (LIFUTXPresets.regs_crc, and compile_preset's ``settings_crc``, the
        CRC-32 of the .json file). A host whose file differs anywhere, not
        only in what reaches the registers, is refused, and a refused load
        leaves nothing loaded. *duration_index* picks the
        run length from the preset's stored pulse-train counts
        (get_preset()["train_counts"]); a raw count cannot be sent.

        The load also arms the preset's start_C, shutoff_C and
        treatment_timeout_s, which outlast it (get_thermal_limits()): the
        trigger starts only while the TX is at or below start_C, stops itself
        at shutoff_C or on a stale reading, and ends as TIMEOUT after the
        timeout. The transmitter firmware enforces these
        (openlifu-transmitter-fw#60, HIL not run yet). In FDA mode it also
        starts only once a preset is loaded. start_trigger() reports a
        refusal as a LIFUDeviceError carrying OW_NO_PRESET, OW_TEMP_TOO_HIGH
        or OW_TEMP_UNKNOWN.

        Raises:
            LIFUDeviceError: Either CRC differs (OW_BAD_CRC), bad index, a
                duration index the preset does not offer, trigger running, or
                firmware from before the load took settings_crc.
        """
        self.send_checked(packet_type=OW_CONTROLLER, command=OW_PRESET_LOAD, addr=module,
                          reserved=index,
                          data=struct.pack("<III", duration_index, regs_crc, settings_crc),
                          op="load_preset")
        return True

    def unload_preset(self, module: int = 0) -> bool:
        """Leave one module with no preset loaded, so the trigger will not start
        (OW_PRESET_LOAD with no payload). What a host does when the other
        half of a load, the console's select_preset, did not go through.
        The thermal limits the load armed stay armed (get_thermal_limits()).

        Raises:
            LIFUDeviceError: Trigger running (OW_PRESET_BUSY), or firmware
                from before a load could be cleared.
        """
        self.send_checked(packet_type=OW_CONTROLLER, command=OW_PRESET_LOAD, addr=module,
                          op="unload_preset")
        return True

    def get_preset_info(self, slot: int, module: int = 0):
        """The PRS1 header of the preset in a slot (OW_PRESET_INFO), as a
        :class:`LIFUPresetPackage.PresetHeader`: the blob's size and hash, the
        diathermy commit and context it came from, and its signature, which
        ``header.signed_by(public_key)`` checks. None if the slot is empty.

        Every module keeps its own slots; *module* picks whose.

        Raises:
            LIFUDeviceError: Bad slot, or no preset slots (OW_PRESET_NO_ROOM:
                a transmitter bootloader before 1.1.0-rc.1), or firmware that
                predates the command.
            LIFUProtocolError: The reply is not a PRS1 header.
        """
        from openlifu_sdk.io import LIFUPresetPackage as pp

        try:
            r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_PRESET_INFO, addr=module,
                                  reserved=slot, op="get_preset_info")
        except LIFUDeviceError as e:
            if e.device_error_code == OW_PRESET_EMPTY:
                return None
            raise
        try:
            return pp.parse_preset_header(bytes(r.data[:r.data_len]))
        except Exception as e:
            raise LIFUProtocolError(f"TX: get_preset_info: not a preset header ({e})",
                                    code=LIFU_ERR_BAD_PAYLOAD_LENGTH) from e

    def get_loaded_preset_state(self, module: Optional[int] = None) -> Dict:
        """What the transmitter has loaded, as the firmware sees it (OW_PRESET_LOADED).

        The master asks every module. ``loaded`` is True only if all of them
        hold the same load -- same index, run length and settings_crc -- and
        then the dict also carries ``index``, ``duration_index``,
        ``train_count`` (the pulse-train count the load programmed),
        ``settings_crc`` and ``regs_crc`` (the master's own part). Otherwise
        those are None.

        ``missing_modules`` lists the modules that do not hold the master's
        load (0 is the master): every module if the master holds nothing,
        else each module holding nothing or another load, for example one
        that was reset after the load. The firmware sends
        it as byte 15, one bit per module, relative to the replying module
        (if_commands.c ``preset_loaded_reply``).

        With *module* 1 or above, that module answers for itself alone, for
        diagnostics: ``missing_modules`` is ``[module]`` if it holds nothing,
        else ``[]``. Module 0 is the master, which asks every module, so
        ``module=0`` is the same as no *module*.

        Raises:
            ValueError: *module* outside 0-7, the modules the reply's mask
                can name.
            LIFUDeviceError: Firmware without OW_PRESET_LOADED, or no such
                module.
            LIFUProtocolError: The reply is not 16 bytes, or breaks the
                reply's own rules: a loaded byte other than 0 or 1; loaded
                with a module missing, or not loaded with none; not loaded
                with non-zero load fields; or a lone module naming another.
        """
        addr = 0 if module is None else module   # module 0, the master, answers for every module
        if addr not in range(8):
            raise ValueError(f"module must be 0-7, got {module}")
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_PRESET_LOADED,
                              addr=addr, op="get_loaded_preset")
        if r.data_len != 16:
            raise LIFUProtocolError(f"TX: get_loaded_preset payload too "
                                    f"{'short' if r.data_len < 16 else 'long'} ({r.data_len}, not 16)",
                                    code=LIFU_ERR_BAD_PAYLOAD_LENGTH)
        d = bytes(r.data)
        train_count, settings_crc, regs_crc = struct.unpack("<III", d[3:15])
        mask = d[15]
        # SR-003 trusts this before Start, so a reply that breaks its own
        # rules (if_commands.c preset_loaded_reply) is refused: byte 0 is 1
        # exactly when no module is missing, a not-loaded reply has zero load
        # fields, and a module answering alone has only its own bit, bit 0.
        # Mask bits above the module count are not checked: the reply does
        # not carry the count.
        alone = addr != 0
        broken = (d[0] not in (0, 1),
                  (d[0] == 1) == bool(mask),
                  d[0] == 0 and any(d[1:15]),
                  alone and mask > 1)
        if any(broken):
            raise LIFUProtocolError(
                f"TX: get_loaded_preset reply is inconsistent (loaded byte {d[0]}, mask 0x{mask:02x})",
                code=LIFU_ERR_BAD_PAYLOAD_FORMAT)
        # A lone module's bit 0 is itself; the master's bit m is module m.
        missing = [addr + m for m in range(8) if mask & (1 << m)]
        if missing:
            return {"loaded": False, "index": None, "duration_index": None, "train_count": None,
                    "settings_crc": None, "regs_crc": None, "missing_modules": missing}
        return {"loaded": True, "index": d[1], "duration_index": d[2], "train_count": train_count,
                "settings_crc": settings_crc, "regs_crc": regs_crc, "missing_modules": missing}

    def get_loaded_preset(self) -> tuple[Optional[int], Optional[int]]:
        """``(preset_index, duration_index)`` loaded on every module, or
        ``(None, None)``. See :meth:`get_loaded_preset_state` for the rest.

        Raises:
            LIFUDeviceError, LIFUProtocolError: As :meth:`get_loaded_preset_state`.
        """
        state = self.get_loaded_preset_state()
        return state["index"], state["duration_index"]

    def get_thermal_limits(self) -> Dict:
        """The start_C / shutoff_C and treatment timeout the transmitter
        enforces now (OW_CTRL_GET_THERMAL_LIMITS).

        Returns ``source`` -- "preset" (armed by the last load), "host"
        (LIFUTxDevice.set_thermal_limits) or "none" -- ``preset_index`` (the
        preset that armed them, else None), ``start_c`` / ``shutoff_c`` in
        degrees C (None when none are armed) and ``treatment_timeout_s``
        (seconds from start, pauses included; 0 when there is none).

        The limits are their own state, apart from the load: a raw write or
        an unload leaves them armed. While armed, start_trigger() is refused
        above start_C (OW_TEMP_TOO_HIGH) or without a fresh reading
        (OW_TEMP_UNKNOWN), a running sequence stops at shutoff_C or as soon
        as the TX reading goes stale, and a running or paused one ends as
        TIMEOUT once the treatment timeout has passed, whether or not a
        preset is still loaded. The transmitter
        firmware enforces those gates (openlifu-transmitter-fw#60, whose HIL
        tests have not run yet); this method only reports what is armed. The
        simulator models the Start and Resume gates, but not the shutoff_C
        stop or the timeout. They are the master's (module 0), which runs
        the trigger; a reset leaves none armed.

        Raises:
            LIFUDeviceError: Firmware that predates the command.
            LIFUProtocolError: Short reply, or one that breaks the
                firmware's rules (see _decode_thermal_limits).
        """
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_GET_THERMAL_LIMITS,
                              op="get_thermal_limits")
        return _decode_thermal_limits(r)

    def get_module_count(self) -> int:
        """Return the number of connected LIFU transmitter modules.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUProtocolError: If the payload length is invalid.
        """
        try:
            r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_GET_MODULE_COUNT,
                                addr=0, op="get_module_count")
        except LIFUError:
            r = self.send_checked(packet_type=OW_TX7332, command=OW_TX7332_DEVICE_COUNT,
                                addr=0, op="get_device_count")

        if not r.data or len(r.data) < 1:
            raise LIFUProtocolError(
                f"TX: get_module_count payload length {r.data_len} < 1",
                code=LIFU_ERR_BAD_PAYLOAD_LENGTH,
            )
        count = r.data[0]
        logger.debug("Detected %d module(s)", count)
        return count


class LIFUTxDevice(LIFUComponentMixin, TxDevice):
    """Research (RUO) transmitter component: :class:`TxDevice` plus host-set
    trigger, async mode, TX7332 register access, solution programming and
    module service / firmware update. Created only by :class:`LIFUInterface`.
    """

    SUPPORTED_COMMANDS = GLOBAL_COMMANDS | TX7332_COMMANDS | CONTROLLER_COMMANDS
    ALLOWED_PACKETS = None
    READ_ONLY_COMMANDS = frozenset()

    def __init__(self, vid: int = OW_VID, pid: int = OW_TRANSMITTER_PID,
                 baudrate: int = 921600, timeout: float = DEFAULT_TIMEOUT, test_mode: bool = False,
                 module_invert: bool | list[bool] = False):
        """
        Initialize the LIFUTxDevice.

        Args:
            vid, pid, baudrate, timeout, test_mode: See :class:`TxDevice`.
            module_invert (bool | list[bool]): If True or list of bools, inverts the module addressing scheme.
        """
        super().__init__(vid=vid, pid=pid, baudrate=baudrate, timeout=timeout, test_mode=test_mode)
        self._tx_instances = []
        self.tx_registers = None
        self.module_invert = module_invert

    def __parse_ti_cfg_file(self, file_path: str) -> list[tuple[str, int, int]]:
        """Parses the given configuration file and extracts all register groups, addresses, and values."""
        parsed_data = []
        pattern = re.compile(r"([\w\d\-]+)\|0x([0-9A-Fa-f]+)\t0x([0-9A-Fa-f]+)")

        with open(file_path) as file:
            for line in file:
                match = pattern.match(line.strip())
                if match:
                    group_name = match.group(1)  # Capture register group name
                    register_address = int(match.group(2), 16)  # Convert hex address to integer
                    register_value = int(match.group(3), 16)  # Convert hex value to integer
                    parsed_data.append((group_name, register_address, register_value))

        return parsed_data

    def set_trigger(self,
                    pulse_interval: float,
                    pulse_count: int = 1,
                    pulse_width: int = DEFAULT_PULSE_WIDTH_US,
                    pulse_train_interval: float = 0.0,
                    pulse_train_count: int = 1,
                    trigger_mode: TriggerModeOpts = "sequence",
                    profile_index: int = 0,
                    profile_increment: bool = True) -> dict:
        """
        Set the trigger configuration on the TX device.

        Args:
            pulse_interval (float): The time interval between pulses in seconds. 
            pulse_count (int): The number of pulses to generate.
            pulse_width (int): The pulse width in microseconds.
            pulse_train_interval (float): The time interval between pulse
                train starts in seconds. ``0`` and
                ``pulse_interval * pulse_count`` both mean back-to-back
                trains and are both sent as 0, which selects the firmware's
                free-running path off the single pulse timer. In
                ``"continuous"`` mode that path also drives multi-profile
                rastering: the firmware restarts the execution order every
                ``pulse_count`` pulses.
            pulse_train_count (int): The number of pulse trains to generate.
            trigger_mode (TriggerModeOpts): The trigger mode to use.
            profile_index (int): The pulse profile to use.
            profile_increment (bool): Whether to increment the pulse profile.

        The timing is resolved by :func:`resolve_trigger_timing`, which preset
        generation also bakes from.

        Raises:
            ValueError: If the inputs are invalid, including a nonzero
                pulse_train_interval shorter than the on-device train
                duration ``pulse_count * (1_000_000 // int(1/pulse_interval))``
                microseconds (the trigger runs on whole Hz, so its train can
                run longer than ``pulse_interval * pulse_count``).
        """

        trigger_mode = trigger_mode.lower()
        if trigger_mode == "sequence":
            trigger_mode_int = TRIGGER_MODE_SEQUENCE
        elif trigger_mode == "continuous":
            trigger_mode_int = TRIGGER_MODE_CONTINUOUS
        elif trigger_mode == "single":
            trigger_mode_int = TRIGGER_MODE_SINGLE
        else:
            raise ValueError("Invalid trigger mode")

        # Every timing decision lives in resolve_trigger_timing() so this path
        # and preset generation cannot drift apart; the integers it returns are
        # sent as they are.
        timing = resolve_trigger_timing(
            pulse_interval,
            pulse_count=pulse_count,
            pulse_train_interval=pulse_train_interval,
            pulse_train_count=pulse_train_count,
            continuous=trigger_mode_int == TRIGGER_MODE_CONTINUOUS,
        )

        logger.info(f"Setting trigger with parameters: "
                        f"pulse_interval={pulse_interval}, "
                        f"frequency_hz={timing['frequency_hz']}, "
                        f"pulse_count={pulse_count}, "
                        f"pulse_width={pulse_width}, "
                        f"pulse_train_interval_us={timing['pulse_train_interval_us']}, "
                        f"pulse_train_count={pulse_train_count}, "
                        f"trigger_mode={trigger_mode}")

        trigger_json = {
            "TriggerFrequencyHz": timing["frequency_hz"],
            "TriggerPulseCount": pulse_count,
            "TriggerPulseWidthUsec": pulse_width,
            "TriggerPulseTrainInterval": timing["pulse_train_interval_us"],
            "TriggerPulseTrainCount": pulse_train_count,
            "TriggerMode": trigger_mode_int,
            "ProfileIndex": 0,
            "ProfileIncrement": 0
        }
        return self.set_trigger_json(data=trigger_json)

    def set_trigger_json(self, data) -> dict:
        """Set the trigger configuration on the TX device from a dict.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUProtocolError: If the response payload is empty or malformed.
        """
        payload = json.dumps(data).encode("utf-8")
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_SET_SWTRIG,
                              addr=0, data=payload, op="set_trigger_json")
        if r.data_len == 0:
            raise LIFUProtocolError(
                "TX: set_trigger_json returned empty payload",
                code=LIFU_ERR_EMPTY_RESPONSE,
            )
        try:
            return json.loads(r.data[:r.data_len].decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise LIFUProtocolError(
                f"TX: set_trigger_json decode error: {exc}",
                code=LIFU_ERR_BAD_PAYLOAD_FORMAT,
            ) from exc

    def set_pattern_profile(self, profile: int, module: int | None = None) -> bool:
        """Set the active TX pattern profile via MCU controller command.

        Routes profile switching through firmware (OW_CTRL_SET_PATTERN_PROFILE)
        so the MCU can keep its profile bookkeeping (including apodization
        handling) consistent, instead of direct host register writes.

        Args:
            profile: Pattern profile to activate (1-16).
            module: Module index, or None to apply to every module. A module
                applies the profile to both of its TX chips.

        Raises:
            ValueError: If profile is out of range.
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError:
                On device-communication failure.
        """
        if profile not in VALID_PULSE_PROFILES:
            raise ValueError(f"Invalid profile {profile}. Expected 1-16.")

        if module is None:
            module_ids = list(range(self.get_module_count()))
        else:
            if module < 0:
                raise ValueError("Module index must be >= 0")
            module_ids = [module]

        payload = struct.pack('<B', profile)
        for module_id in module_ids:
            self.send_checked(
                packet_type=OW_CONTROLLER,
                command=OW_CTRL_SET_PATTERN_PROFILE,
                addr=module_id,
                data=payload,
                op=f"set_pattern_profile[module {module_id}]",
            )
        return True

    def get_pattern_profile(self, module: int | None = None) -> int:
        """Read the active TX pattern profile via MCU controller command.

        Args:
            module: Module index, or None to read every module and require
                that all modules report the same profile.

        Returns:
            Active pattern profile (1-16).

        Raises:
            ValueError: If module is negative.
            LIFUProtocolError: If a payload is malformed or modules disagree.
        """
        if module is None:
            module_ids = list(range(self.get_module_count()))
        else:
            if module < 0:
                raise ValueError("Module index must be >= 0")
            module_ids = [module]

        profile: int | None = None
        for module_id in module_ids:
            r = self.send_checked(
                packet_type=OW_CONTROLLER,
                command=OW_CTRL_GET_PATTERN_PROFILE,
                addr=module_id,
                op=f"get_pattern_profile[module {module_id}]",
            )
            if r.data_len < 1 or not r.data:
                raise LIFUProtocolError(
                    f"TX: get_pattern_profile payload too short ({r.data_len} < 1)",
                    code=LIFU_ERR_BAD_PAYLOAD_LENGTH,
                )
            module_profile = int(r.data[0])
            if profile is None:
                profile = module_profile
            elif profile != module_profile:
                raise LIFUProtocolError(
                    f"TX: pattern profile mismatch across modules ({profile} != {module_profile})",
                    code=LIFU_ERR_BAD_PAYLOAD_FORMAT,
                )
        if profile is None:
            raise ValueError("No modules selected to read pattern profile")
        return profile

    def get_delay_profile(self, module: int = 0) -> int:
        """Read the active TX delay profile via MCU controller command.

        Mirrors ``set_delay_profile`` by reading the same selector fields
        (G1/G2) used for register-based profile switching.

        Args:
            module: Module index to read from. Both chips on a module share
                the selector, so this reports the whole module.

        Returns:
            Active delay profile (1-16).

        Raises:
            ValueError: If module is negative.
            LIFUProtocolError: If the payload is malformed or out of range.
        """
        if module < 0:
            raise ValueError("Module index must be >= 0")

        r = self.send_checked(
            packet_type=OW_CONTROLLER,
            command=OW_CTRL_GET_DELAY_PROFILE,
            addr=module,
            op=f"get_delay_profile[module {module}]",
        )
        if r.data_len < 1 or not r.data:
            raise LIFUProtocolError(
                f"TX: get_delay_profile payload too short ({r.data_len} < 1)",
                code=LIFU_ERR_BAD_PAYLOAD_LENGTH,
            )
        profile = int(r.data[0])
        if profile not in VALID_DELAY_PROFILES:
            raise LIFUProtocolError(
                f"TX: get_delay_profile payload out of range ({profile})",
                code=LIFU_ERR_BAD_PAYLOAD_FORMAT,
            )
        return profile

    def async_mode(self, enable: bool | None = None) -> bool:
        """Enable, disable, or read the TX device's asynchronous mode.

        Args:
            enable: True/False to set the mode; None to query the current state.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        if enable is None:
            payload = None
        else:
            payload = struct.pack('<B', 1 if enable else 0)
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CMD_ASYNC,
                              addr=0, data=payload, op="async_mode")
        return r.reserved == 1

    def get_tx_module_count(self) -> int:
        """Return the number of connected TX modules.

        Thin alias for :meth:`get_module_count`, kept for backwards
        compatibility. ``get_module_count`` includes a fallback to the older
        ``OW_TX7332_DEVICE_COUNT`` command for legacy firmware.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUProtocolError: If the payload length is invalid.
        """
        return self.get_module_count()

    def enum_tx7332_devices(self,
                            num_devices: int | None = None) -> int:
        """Enumerate TX7332 chips connected to the TX device.

        Args:
            num_devices: Expected chip count. If the device reports a
                different number an exception is raised.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUError: If the detected count does not match *num_devices*.
        """
        r = self.send_checked(packet_type=OW_TX7332, command=OW_TX7332_ENUM,
                              addr=0, op="enum_tx7332_devices")
        if r.reserved == 0:
            raise LIFUProtocolError(
                "TX: enum_tx7332_devices returned zero chips",
                code=LIFU_ERR_EMPTY_RESPONSE,
            )
        num_detected_devices = r.reserved

        if num_devices is not None and num_detected_devices != num_devices:
            raise LIFUError(
                f"TX: expected {num_devices} TX7332 chip(s), detected {num_detected_devices}",
                code=LIFU_ERR_MODULE_COUNT_MISMATCH,
            )

        self.tx_registers = TxDeviceRegisters(num_transmitters=num_detected_devices, module_invert=self.module_invert)
        logger.info("Found %d Transmit Modules (%d tx chips)", num_detected_devices // TRANSMITTERS_PER_MODULE, num_detected_devices)
        return num_detected_devices

    def set_module_invert(self, module_invert: bool | List[bool]) -> None:
        """
        Set the module invert configuration for the TX device.

        Args:
            module_invert (bool | List[bool]): The module invert configuration to set.
        """
        self.module_invert = module_invert
        if self.tx_registers is not None:
            self.tx_registers.module_invert = module_invert

    def demo_tx7332(self, identifier:int) -> bool:
        """Program the TX7332 chip with a demo waveform.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        self.send_checked(packet_type=OW_TX7332, command=OW_TX7332_DEMO,
                          addr=identifier, op="demo_tx7332")
        return True

    def write_register(self, identifier:int, address: int, value: int) -> bool:
        """Write a single TX7332 register.

        Raises:
            ValueError: If *identifier* is negative.
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        if identifier < 0:
            raise ValueError("TX chip identifier must be >= 0")
        data = struct.pack("<HI", address, value)
        self.send_checked(packet_type=OW_TX7332, command=OW_TX7332_WREG,
                          addr=identifier, data=data, op="write_register")
        logger.debug("Wrote 0x%08X to chip %d reg 0x%04X", value, identifier, address)
        return True

    def set_thermal_limits(self, start_c: float, shutoff_c: float, treatment_timeout_s: int) -> Dict:
        """Arm the host's own start_C / shutoff_C and treatment timeout
        (OW_CTRL_SET_THERMAL_LIMITS).

        For research use without a preset, or to change a loaded preset's:
        once armed, start_trigger() is refused above *start_c*, a running
        sequence stops at *shutoff_c*, and a running or paused one ends as
        TIMEOUT *treatment_timeout_s* after start, as with a loaded preset's
        limits (get_thermal_limits()). The transmitter firmware enforces
        those gates (openlifu-transmitter-fw#60, whose HIL tests have not run
        yet); the simulator models Start and Resume only. The temperatures
        travel as tenths of a degree, so they must be multiples of 0.1 C, and
        *start_c* must be
        below *shutoff_c*. *treatment_timeout_s* is whole seconds up to
        65535; 0 runs with no timeout. It has no default, so a timeout is
        never dropped by leaving it out.

        Like a raw register or trigger write, this unloads a preset loaded on
        the master (get_loaded_preset_state()): the preset no longer
        describes what is armed. The firmware unloads before it checks the
        payload, so a payload it refuses (OW_INVALID_PACKET) still unloads;
        this method checks the limits first, so it never sends one. Refused
        as OW_PRESET_BUSY or OW_FDA_REFUSED, nothing is unloaded.

        Returns what is armed afterwards, as get_thermal_limits(), from the
        reply, which carries it; a reply that is not exactly what was asked
        raises LIFUProtocolError rather than passing for success.

        Raises:
            ValueError: A limit finer than 0.1 C or out of range, start_c
                not below shutoff_c, or a timeout that is not whole seconds in
                0..65535 (nothing is sent).
            LIFUDeviceError: OW_PRESET_BUSY while a sequence runs or is paused;
                OW_FDA_REFUSED from an FDA_MODE image; or firmware that
                predates the command.
        """
        # lazy: it imports this module
        from openlifu_sdk.io.LIFUTXPresets import host_treatment_timeout, thermal_limits
        raw = thermal_limits({"id": "set_thermal_limits", "start_C": start_c, "shutoff_C": shutoff_c})
        timeout_s = host_treatment_timeout(treatment_timeout_s)
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_SET_THERMAL_LIMITS,
                              data=bytearray(struct.pack("<hhH", *raw, timeout_s)), op="set_thermal_limits")
        armed = _decode_thermal_limits(r)
        wanted = {"source": "host", "preset_index": None, "start_c": raw[0] / PRESET_TEMP_SCALE,
                  "shutoff_c": raw[1] / PRESET_TEMP_SCALE, "treatment_timeout_s": timeout_s}
        if armed != wanted:
            raise LIFUProtocolError(f"TX: set_thermal_limits armed {armed}, not {wanted}",
                                    code=LIFU_ERR_BAD_PAYLOAD_FORMAT)
        return armed

    def clear_thermal_limits(self) -> Dict:
        """Disarm start_C / shutoff_C and the treatment timeout
        (OW_CTRL_CLEAR_THERMAL_LIMITS).

        With none armed, start_trigger() runs the host's configuration
        with only the firmware's fixed overheat trip (TX_OVERHEAT_TRIP_POINT
        75 C, TX_OVERHEAT_HYSTERESIS 5 C, in the transmitter firmware's
        Core/Src/main.c): a running sequence stops once the TX reads 75 C,
        and none starts again until it reads 70 C. While tripped, START
        reports success but runs nothing, so check get_trigger(). What no
        longer acts once cleared:

        - start_C: nothing refuses a start below 75 C;
        - shutoff_C: nothing stops a run below 75 C;
        - the stale-reading stop: the trip compares the last valid reading,
          so a thermistor that fails or goes quiet stops nothing;
        - the treatment timeout: a run goes on until stopped.

        Clearing with none armed is not an error. Like set_thermal_limits(), it unloads a
        preset loaded on the master, except when refused (OW_PRESET_BUSY,
        OW_FDA_REFUSED). Returns what is armed afterwards
        (``source`` "none"), as get_thermal_limits().

        Raises:
            LIFUDeviceError: OW_PRESET_BUSY while a sequence runs or is
                paused; OW_FDA_REFUSED from an FDA_MODE image; or firmware
                that predates the command.
        """
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_CLEAR_THERMAL_LIMITS,
                              op="clear_thermal_limits")
        armed = _decode_thermal_limits(r)
        if armed["source"] != "none":
            raise LIFUProtocolError(f"TX: clear_thermal_limits left {armed} armed",
                                    code=LIFU_ERR_BAD_PAYLOAD_FORMAT)
        return armed

    def get_preset_capacity(self) -> Dict | None:
        """How many presets a PRESET_MODE image can hold (OW_PRESET_CAPACITY).

        Returns ``slots``, ``free`` (slots holding neither a preset nor the
        second half of one), ``slot_size`` and ``blob_max`` (bytes), as the
        firmware has them. None when the image has no slots to describe: an
        FDA_MODE image, or firmware that predates the query. The answer is
        the first module's; every module has the same slots.
        """
        try:
            r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_PRESET_CAPACITY, op="get_preset_capacity")
        except LIFUDeviceError:
            return None
        if r.data_len < 6:
            raise LIFUProtocolError(f"TX: get_preset_capacity payload too short ({r.data_len} < 6)",
                                    code=LIFU_ERR_BAD_PAYLOAD_LENGTH)
        slots, free, slot_size, blob_max = struct.unpack("<BBHH", bytes(r.data[:6]))
        return {"slots": slots, "free": free, "slot_size": slot_size, "blob_max": blob_max}

    def write_preset(self, slot: int, blob: bytes, module: int = 0) -> bool:
        """Store a preset in a slot of a standard (non-FDA) image, replacing
        what is there.

        *blob* is the slot image (LIFUPresetPackage.tx_slot_image: a PRS1
        header, then the blob), or a bare blob (LIFUTXPresets.preset_blob),
        which gets an unsigned header. It is uploaded in parts
        (OW_PRESET_WRITE) and then committed (OW_PRESET_COMMIT) with its
        length and CRC-32. The firmware keeps it only if all of it arrived,
        the header's size is the blob's and the blob is valid; it checks the
        signature never (a signed preset is written through the bootloader:
        LIFUDFUManager.program_transmitter_preset). Until the commit succeeds
        the slot is unchanged. Every module keeps its own presets, so write
        each.

        A reply that goes missing leaves the outcome unknown, so the whole
        upload is repeated: storing the same blob twice is harmless.

        Raises:
            ValueError: Empty, or a blob over PRESET_BLOB_MAX.
            LIFUDeviceError: Refused -- OW_BAD_CRC (damaged, or not a preset),
                OW_PRESET_NO_ROOM (no preset slots: a transmitter bootloader
                before 1.1.0-rc.1), OW_PRESET_BUSY (trigger running), or an
                FDA image (OW_FDA_REFUSED).
            LIFUCommunicationError: No reply on any of PRESET_WRITE_ATTEMPTS
                uploads.
        """
        from openlifu_sdk.io import LIFUPresetPackage as pp

        blob = bytes(blob)
        if blob[:4] != pp.PRESET_MAGIC:
            if not 0 < len(blob) <= PRESET_BLOB_MAX:
                raise ValueError("preset blob must be 1..%d bytes, got %d" % (PRESET_BLOB_MAX, len(blob)))
            blob = pp.tx_slot_image(blob)
        elif not PRESET_HEADER_LEN < len(blob) <= PRESET_SLOT_SIZE:
            raise ValueError("preset slot image must be %d..%d bytes, got %d"
                             % (PRESET_HEADER_LEN + 1, PRESET_SLOT_SIZE, len(blob)))
        for attempt in range(1, PRESET_WRITE_ATTEMPTS + 1):
            try:
                # No per-command retries: a repeated part or commit would be
                # out of sequence. The upload as a whole is what repeats.
                for offset in range(0, len(blob), PRESET_WRITE_CHUNK):
                    self.send_checked(packet_type=OW_CONTROLLER, command=OW_PRESET_WRITE, addr=module,
                                      reserved=slot,
                                      data=struct.pack("<H", offset) + blob[offset:offset + PRESET_WRITE_CHUNK],
                                      op="write_preset", retries=0)
                self.send_checked(packet_type=OW_CONTROLLER, command=OW_PRESET_COMMIT, addr=module, reserved=slot,
                                  data=struct.pack("<II", len(blob), zlib.crc32(blob) & 0xFFFFFFFF),
                                  op="commit_preset", retries=0)
                return True
            except LIFUCommunicationError:
                if attempt == PRESET_WRITE_ATTEMPTS:
                    raise
                logger.warning("write_preset: no reply on upload %d of %d to slot %d; uploading again",
                               attempt, PRESET_WRITE_ATTEMPTS, slot)
        return True

    def delete_preset(self, slot: int, module: int = 0) -> bool:
        """Empty a PRESET_MODE slot (OW_PRESET_DELETE). Already empty is fine.

        Raises:
            LIFUDeviceError: OW_PRESET_SLOT_TAIL (delete the preset in the slot
                before instead), OW_PRESET_BUSY, or not a PRESET_MODE image.
        """
        self.send_checked(packet_type=OW_CONTROLLER, command=OW_PRESET_DELETE, addr=module, reserved=slot,
                          op="delete_preset")
        return True

    def read_register(self, identifier:int, address: int) -> int:
        """Read a single TX7332 register.

        Raises:
            ValueError: If *identifier* is negative.
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUProtocolError: If the payload length is invalid.
        """
        if identifier < 0:
            raise ValueError("TX chip identifier must be >= 0")
        data = struct.pack("<H", address)
        r = self.send_checked(packet_type=OW_TX7332, command=OW_TX7332_RREG,
                              addr=identifier, data=data, op="read_register")
        if r.data_len < 4:
            raise LIFUProtocolError(
                f"TX: read_register payload too short ({r.data_len} < 4)",
                code=LIFU_ERR_BAD_PAYLOAD_LENGTH,
            )
        value = struct.unpack("<I", r.data[:4])[0]
        logger.debug("Read 0x%08X from chip %d reg 0x%04X", value, identifier, address)
        return value

    def write_block(self, identifier: int, start_address: int, reg_values: List[int]) -> bool:
        """Write a contiguous block of TX7332 registers.

        Large blocks are automatically split into chunks of up to 62 registers.

        Raises:
            ValueError: If *identifier* is negative or *reg_values* is empty.
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        if identifier < 0:
            raise ValueError("TX chip identifier must be >= 0")
        if not reg_values:
            raise ValueError("reg_values must be a non-empty list")

        max_regs = 62
        for chunk_start in range(0, len(reg_values), max_regs):
            chunk = reg_values[chunk_start : chunk_start + max_regs]
            fmt = "<HBB" + "I" * len(chunk)
            data = struct.pack(fmt, start_address + chunk_start, len(chunk), 0, *chunk)
            self.send_checked(packet_type=OW_TX7332, command=OW_TX7332_WBLOCK,
                              addr=identifier, data=data,
                              op=f"write_block[{chunk_start}]")
        logger.debug("write_block: %d regs from 0x%04X on chip %d", len(reg_values), start_address, identifier)
        return True

    def _resolve_tx_ids(self, identifier: int | None = None) -> List[int]:
        """Resolve an optional chip identifier to the chip indices to act on: all chips when None, else just that one."""
        if identifier is None:
            if self.tx_registers is None:
                raise ValueError("TX devices not enumerated. Call enum_tx7332_devices() first.")
            return list(range(self.tx_registers.num_transmitters))
        if identifier < 0:
            raise ValueError("TX chip identifier must be >= 0")
        return [identifier]

    def commit_profile_ram(self, identifier: int | None = None) -> bool:
        """Commit profile RAM writes by pulsing the self-clearing LOAD_PROF bit."""
        tx_ids = self._resolve_tx_ids(identifier)
        for tx_id in tx_ids:
            self.write_register(tx_id, ADDRESS_GLOBAL_MODE, GLOBAL_CONTROL_LOAD_PROFILE)
        return True

    def set_delay_profile(self, profile: int, module: int | None = None) -> bool:
        """Set the active TX delay profile via MCU controller command.

        Routes delay profile switching through firmware (OW_CTRL_SET_DELAY_PROFILE),
        allowing MCU-side profile bookkeeping and apodization handling. A module
        applies the profile to both of its TX chips.

        Args:
            profile: Delay profile to activate (1-16).
            module: Module index, or None to apply to every module.

        Raises:
            ValueError: If profile is out of range.
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError:
                On device-communication failure.
        """
        if profile not in VALID_DELAY_PROFILES:
            raise ValueError(f"Invalid delay profile {profile}. Expected 1-16.")

        if module is None:
            module_ids = list(range(self.get_module_count()))
        else:
            if module < 0:
                raise ValueError("Module index must be >= 0")
            module_ids = [module]

        payload = struct.pack('<B', profile)
        for module_id in module_ids:
            self.send_checked(
                packet_type=OW_CONTROLLER,
                command=OW_CTRL_SET_DELAY_PROFILE,
                addr=module_id,
                data=payload,
                op=f"set_delay_profile[module {module_id}]",
            )
        return True

    def set_pattern_profile_select(self,
                                   profile: int,
                                   identifier: int | None = None) -> bool:
        """Select active pattern profile (1-32) via registers 0x1F/0x1E."""
        if profile not in VALID_PATTERN_PROFILES:
            raise ValueError(f"Invalid pattern profile {profile}. Expected 1-32.")

        tx_ids = self._resolve_tx_ids(identifier)
        for tx_id in tx_ids:
            for addr, value in pattern_select_registers(profile).items():
                self.write_register(tx_id, addr, value)
        return True

    def read_block(self, identifier: int, start_address: int, count: int) -> list[int]:
        """Read a contiguous block of TX7332 registers.

        Raises:
            ValueError: If *identifier* is negative or *count* is out of range.
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError,
            LIFUProtocolError: If the payload length is invalid.
        """
        if identifier < 0:
            raise ValueError("TX chip identifier must be >= 0")
        if count <= 0 or count > 62:
            raise ValueError(f"count must be 1-62, got {count}")
        data = struct.pack("<HBB", start_address, count, 0)
        r = self.send_checked(packet_type=OW_TX7332, command=OW_TX7332_RBLOCK,
                              addr=identifier, data=data, op="read_block")
        expected = count * 4
        if r.data_len < expected:
            raise LIFUProtocolError(
                f"TX: read_block payload too short ({r.data_len} < {expected})",
                code=LIFU_ERR_BAD_PAYLOAD_LENGTH,
            )
        values = list(struct.unpack(f"<{count}I", r.data[:expected]))
        logger.debug("read_block: %d regs from 0x%04X on chip %d", count, start_address, identifier)
        return values

    def _validate_delay_profile_number(self, profile_number: int) -> None:
        if not isinstance(profile_number, int):
            raise ValueError(f"profile_number must be an int, got {type(profile_number).__name__}")
        if profile_number not in VALID_DELAY_PROFILES:
            raise ValueError(f"profile_number must be in 1-16, got {profile_number}")

    def _get_delay_profile_start_address(self, profile_number: int) -> int:
        """Return the first register address of the selected delay profile block."""
        self._validate_delay_profile_number(profile_number)
        return ADDRESSES_DELAY_DATA[0] + ((profile_number - 1) * DELAY_PROFILE_OFFSET)

    def _decode_delay_profile_register_values(self,
                                              profile_number: int,
                                              register_values: List[int],
                                              units: str = "s") -> List[float]:
        """Decode one delay profile register block into per-channel delay values."""
        self._validate_delay_profile_number(profile_number)
        if len(register_values) != DELAY_PROFILE_OFFSET:
            raise ValueError(f"Expected {DELAY_PROFILE_OFFSET} delay registers, got {len(register_values)}")

        bf_clk_hz = self.tx_registers.bf_clk if self.tx_registers is not None else DEFAULT_CLK_FREQ
        profile_start = self._get_delay_profile_start_address(profile_number)
        delays = [0.0] * NUM_CHANNELS
        for channel in range(1, NUM_CHANNELS + 1):
            address, lsb = get_delay_location(channel, profile_number)
            packed_register = register_values[address - profile_start]
            delay_ticks = get_register_value(packed_register, lsb=lsb, width=DELAY_WIDTH)
            delays[channel - 1] = (delay_ticks / bf_clk_hz) * getunitconversion("s", units)
        return delays

    def read_delay_profile_value(self,
                                 profile_number: int,
                                 identifier: int = 0,
                                 units: str = "s") -> Dict[str, object]:
        """Read one delay profile block from device RAM and decode channel delay values.

        Args:
            profile_number: Delay profile index to read (1-16).
            identifier: TX chip index to read from.
            units: Output units for delay values (default seconds).

        Returns:
            Dict with profile number, chip id, start address, raw registers, and decoded delays.
        """
        if identifier < 0:
            raise ValueError("TX chip identifier must be >= 0")
        self._validate_delay_profile_number(profile_number)

        start_address = self._get_delay_profile_start_address(profile_number)
        raw_registers = self.read_block(identifier=identifier,
                                        start_address=start_address,
                                        count=DELAY_PROFILE_OFFSET)
        decoded_delays = self._decode_delay_profile_register_values(profile_number=profile_number,
                                                                    register_values=raw_registers,
                                                                    units=units)
        return {
            "profile_number": profile_number,
            "identifier": identifier,
            "start_address": start_address,
            "raw_registers": raw_registers,
            "delays": decoded_delays,
            "units": units,
        }

    def set_solution(self,
                     pulse: Dict | List[Dict],
                     delays: np.ndarray,
                     apodizations: np.ndarray,
                     sequence: Dict,
                     trigger_mode: TriggerModeOpts = "sequence",
                     profile_index: int = 1,
                     profile_increment: bool = True,
                     execution_order: List[int] | None = None,
                     pulse_profile_map: Dict[int, int] | None = None) -> bool:
        """Program the TX device with the supplied beamforming solution.

        For multi-profile solutions, row ``i`` of ``delays`` and ``apodizations``
        is grouped with delay profile ``i+1``. Pulse profiles are decoupled from
        delay profiles: ``pulse`` may be a single dict (one shared pulse profile)
        or a list of dicts (one per unique pulse profile).

        ``pulse_profile_map`` controls which pulse profile each delay profile uses.
        When ``pulse`` is a single dict and no map is provided, all delay profiles
        share pulse profile 1.  When ``pulse`` is a list of N dicts and no map is
        provided, a 1:1 mapping is used (backward compatible).

        Each delay profile i (1-16) is bundled as a group with a pulse profile
        (possibly shared across delay profiles), delay values (register 0x16
        selector + delay RAM), and an apodization configuration (register 0x1B).

        When ``execution_order`` has more than one entry, the firmware
        cycles through it at pulse boundaries: each entry gets
        ``pulse_count / len(execution_order)`` consecutive pulses, and the
        order restarts at the beginning of every pulse train (in continuous
        mode with ``pulse_train_interval`` 0 there is no train boundary, so
        it restarts every ``pulse_count`` pulses).

        Args:
            pulse:              Dict (single shared pulse config) or List[Dict]
                                (one per unique pulse profile).
            delays:             np.ndarray of shape (N, 64) for N delay profiles.
            apodizations:       np.ndarray of shape (N, 64) for N delay profiles.
            sequence:           Dict with trigger timing (pulse_interval, pulse_count, etc.).
            trigger_mode:       "sequence", "continuous", or "single".
            profile_index:      Initial active delay profile (1-16).
            profile_increment:  Whether firmware auto-increments profile on sequence end.
            execution_order:    List[int] of delay profile indices to cycle.
                               If None, defaults to [1, 2, ..., N].
            pulse_profile_map:  Optional dict mapping delay profile index (1-based) to
                               pulse profile index (1-based).  When None, derived from
                               the ``pulse`` argument type.

        Raises:
            ValueError: If the inputs are malformed or execution_order is invalid.
            LIFUError: On any device-communication failure.
        """
        # Every solution -> register decision lives in
        # build_solution_registers() so this path and preset header generation
        # cannot drift apart. Everything below is device I/O.
        solution = build_solution_registers(
            pulse,
            delays,
            apodizations,
            sequence,
            profile_index=profile_index,
            execution_order=execution_order,
            pulse_profile_map=pulse_profile_map,
            module_invert=self.module_invert,
        )
        n = solution["num_delay_profiles"]
        profile_index = solution["profile_index"]
        execution_order = solution["execution_order"]
        rastering = len(execution_order) > 1

        # enum_tx7332_devices raises LIFUError on mismatch
        self.enum_tx7332_devices(num_devices=solution["num_transmitters"])
        self.tx_registers = solution["tx_registers"]

        self.set_trigger(
            pulse_interval=sequence["pulse_interval"],
            pulse_count=sequence["pulse_count"],
            pulse_train_interval=sequence["pulse_train_interval"],
            pulse_train_count=sequence["pulse_train_count"],
            trigger_mode=trigger_mode,
            profile_index=profile_index,
            profile_increment=profile_increment,
        )
        self.apply_all_registers()

        if n > 1:
            # Make the selected profile active for the first trigger: delay
            # selector, apodization, and pattern selector as a unit.
            for txi, regs in enumerate(solution["profile_registers"][profile_index - 1]):
                for addr, value in regs.items():
                    self.write_register(txi, addr, value)

        if rastering:
            # Send execution_order plus the per-chip apodization registers the
            # solution already computed, so firmware can auto-cycle profiles at
            # pulse boundaries: apod_reg_values[profile - 1][chip] = uint32.
            self._send_grouped_profile_cycle(execution_order, solution["apodization_registers"])

        return True

    def _send_grouped_profile_cycle(self, execution_order: List[int], apod_reg_values: List[List[int]]) -> bool:
        """Send grouped profile cycle command with pre-computed apodization registers.

        The SDK pre-computes the TX7332 apodization register values (including the
        TX7332 channel-to-bit mapping) and sends the uint32 register values directly.
        The firmware stores and writes them as-is during profile cycling — no mapping
        logic needed on the MCU.

        One command is sent per module, addressed by module index and carrying
        only that module's chips. Every module keeps its own copy of the
        execution order because each one advances it independently off the
        shared trigger line during rastering.

        Protocol:
          Packet format: [n_profiles] [n_chips] [exec_order_len] [execution_order...]
                         [profile_0_chip_0_reg:4B LE] [profile_0_chip_1_reg:4B LE] ...
          - n_profiles: Number of configured profiles (1-16)
          - n_chips: TX chips on the addressed module (TRANSMITTERS_PER_MODULE)
          - exec_order_len: Length of execution order array
          - execution_order: Array of 1-based profile indices to cycle through
          - apod registers: Pre-computed uint32 apodization register per chip per profile (LE)

        Args:
            execution_order: List of 1-based profile indices to cycle through.
            apod_reg_values: List of lists — apod_reg_values[profile][chip] = uint32
                register value, indexed by global TX chip index.
        """
        if not hasattr(self, 'uart') or self.uart is None:
            raise ValueError("UART not initialized for grouped profile cycle setup")

        n_profiles = len(apod_reg_values)
        n_chips_total = len(apod_reg_values[0]) if n_profiles > 0 else 0
        n_modules = max(1, -(-n_chips_total // TRANSMITTERS_PER_MODULE))

        for module_id in range(n_modules):
            first_chip = module_id * TRANSMITTERS_PER_MODULE
            module_chips = list(range(
                first_chip, min(first_chip + TRANSMITTERS_PER_MODULE, n_chips_total)
            ))

            payload = bytearray()

            # Header
            payload.append(n_profiles)
            payload.append(len(module_chips))
            payload.append(len(execution_order))

            # Execution order indices (1-based profile numbers)
            for profile_idx in execution_order:
                payload.append(profile_idx & 0xFF)

            # Pre-computed apodization registers: uint32 little-endian per chip per profile
            for profile_idx in range(n_profiles):
                for chip_idx in module_chips:
                    reg_val = apod_reg_values[profile_idx][chip_idx] & 0xFFFFFFFF
                    payload.extend(reg_val.to_bytes(REGISTER_BYTES, byteorder='little'))

            logger.info(
                f"Sending grouped profile cycle to module {module_id}: {n_profiles} profiles, "
                f"{len(module_chips)} chips, execution_order={execution_order}, "
                f"payload_size={len(payload)} bytes"
            )

            self.send_checked(
                packet_type=OW_CONTROLLER,
                command=OW_CTRL_SET_PROFILE_CYCLE,
                addr=module_id,
                data=bytes(payload),
                op=f"set_grouped_profile_cycle[module {module_id}]"
            )

        logger.debug("Grouped profile cycle command sent successfully")
        return True

    def apply_all_registers(self) -> bool:
        """Flush all configured TX7332 registers to the device.

        Raises:
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        registers = self.tx_registers.get_registers(pack=True, pack_single=True)
        for txi, txregs in enumerate(registers):
            for addr, reg_values in txregs.items():
                self.write_block(identifier=txi, start_address=addr, reg_values=reg_values)
        self.commit_profile_ram()
        return True

    def write_ti_config_to_tx_device(self, file_path: str, txchip_id: int) -> bool:
        """Parse a TI configuration file and program its registers.

        Raises:
            FileNotFoundError: If *file_path* does not exist.
            ValueError: If the config file yields no registers.
            LIFUNotConnectedError, LIFUCommunicationError, LIFUDeviceError.
        """
        parsed_registers = self.__parse_ti_cfg_file(file_path)
        if not parsed_registers:
            raise ValueError(f"No registers parsed from TI configuration file: {file_path}")

        for group, addr, value in parsed_registers:
            logger.debug("Writing to %s | Address: 0x%02X | Value: 0x%08X", group, addr, value)
            self.write_register(identifier=txchip_id, address=addr, value=value)

        logger.debug("Successfully wrote all registers to the TX device.")
        return True

    # ------------------------------------------------------------------
    # Firmware update (delegates to LIFUDFU.LIFUDFUManager)
    # ------------------------------------------------------------------

    def enumerate_modules(self) -> int:
        """Re-run the master's robust enumeration (Phase 2).

        The master broadcasts OW_CMD_CLEAR_CONFIG down the one-wire chain (so every
        node — application or bootloader — drops any stale I2C address), waits for
        the chain to re-ready, then re-runs the discovery walk assigning fresh
        addresses 0x20, 0x21, .... Each node reports whether it is running the
        application or is stuck in the bootloader.

        Use this after forcing one or more slaves into DFU so they pick up unique
        addresses instead of all colliding at 0x72.

        Returns:
            int: the new module count (including the master).
        """
        # The master runs the discovery walk synchronously before replying; each hop
        # can incur one-wire timeouts (up to ~0.5 s). Allow generous headroom so a
        # slow-but-successful walk is not reported as a transport timeout.
        #
        # retries=0 is important: a retry would send a SECOND enumerate while the
        # master is still processing the first (the walk is long), overlapping two
        # re-enumerations and corrupting the master's state. One shot only.
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_ENUMERATE,
                              addr=0, op="enumerate_modules", timeout=30.0, retries=0)
        if not r.data or len(r.data) < 1:
            raise LIFUProtocolError(
                f"TX: enumerate_modules payload length {r.data_len} < 1",
                code=LIFU_ERR_BAD_PAYLOAD_LENGTH,
            )
        count = r.data[0]
        logger.debug("Re-enumeration detected %d module(s)", count)
        return count

    def get_module_mode(self, module: int) -> int:
        """Return a module's operating mode: NODE_MODE_APP or NODE_MODE_BOOTLOADER.

        The mode is recorded by the master during discovery (Phase 2). Module 0
        (the master) is always NODE_MODE_APP. A bootloader-mode module listens for
        I2C DFU at its assigned address (see :meth:`get_module_i2c_addr`).

        Args:
            module: module index (0 = master, 1.. = slaves).

        Returns:
            int: one of NODE_MODE_APP / NODE_MODE_BOOTLOADER / NODE_MODE_UNKNOWN.
        """
        r = self.send_checked(packet_type=OW_CONTROLLER, command=OW_CTRL_GET_MODULE_MODE,
                              addr=module, op="get_module_mode")
        if not r.data or len(r.data) < 1:
            raise LIFUProtocolError(
                f"TX: get_module_mode payload length {r.data_len} < 1",
                code=LIFU_ERR_BAD_PAYLOAD_LENGTH,
            )
        return r.data[0]

    def get_module_i2c_addr(self, module: int) -> int:
        """Return the assigned 7-bit I2C address for a slave module index.

        Slaves are enumerated sequentially from 0x20 (module 1 -> 0x20, module 2 ->
        0x21, ...). This mirrors BASE_I2C_ADDRESS in the firmware. Module 0 (the
        master) has no slave-bus address; 0 is returned.
        """
        if module <= 0:
            return 0
        return 0x20 + (module - 1)

    def scan_module_modes(self) -> list[dict]:
        """Return a per-module summary of index, mode and I2C address.

        Convenience wrapper around get_module_count + get_module_mode, e.g.::

            [{"module": 0, "mode": NODE_MODE_APP,        "i2c_addr": 0x00},
             {"module": 1, "mode": NODE_MODE_BOOTLOADER, "i2c_addr": 0x20}, ...]
        """
        out = []
        for m in range(self.get_module_count()):
            try:
                mode = self.get_module_mode(m)
            except LIFUError:
                mode = NODE_MODE_UNKNOWN
            out.append({"module": m, "mode": mode, "i2c_addr": self.get_module_i2c_addr(m)})
        return out

    def update_firmware(self, module: int, package_file: str,
                        vid: int = 0x0483, pid: int = 0xDF11,
                        libusb_dll: str | None = None,
                        i2c_addr: int = 0x72,
                        dfu_wait_s: float = 5.0,
                        device_type: str = "transmitter",
                        progress_callback=None,
                        enter_dfu_fn=None) -> bool:
        """Update firmware on a single module.

        Module 0 (USB master): host → USB DFU.
        Module 1+ (I2C slaves): host → UART OW → master → I2C 0x72 (DFU bootloader).

        Args:
            module:            Module index (0 = USB master).
            package_file:      Path to the signed firmware package file.
            vid:               USB VID for module 0 DFU (default 0x0483).
            pid:               USB PID for module 0 DFU (default 0xDF11).
            libusb_dll:        Optional path to libusb-1.0.dll (Windows).
            i2c_addr:          I2C address of the slave DFU bootloader (default 0x72).
            dfu_wait_s:        Seconds to wait after DFU-enter for bootloader to boot.
            progress_callback: Optional ``(written, total, label)`` callable.

        Returns:
            bool: True on success.

        Raises:
            ValueError:    If the UART is not connected.
            RuntimeError:  If DFU entry cannot be verified or programming fails.
        """
        from openlifu_sdk.io.LIFUDFU import LIFUDFUManager  # lazy import

        self._require_connected()

        mgr = LIFUDFUManager(uart=self.uart)
        mgr.update_module(
            module=module,
            package_file=package_file,
            enter_dfu_fn=self.enter_dfu if enter_dfu_fn is None else enter_dfu_fn,
            vid=vid,
            pid=pid,
            libusb_dll=libusb_dll,
            i2c_addr=i2c_addr,
            dfu_wait_s=dfu_wait_s,
            device_type=device_type,
            progress_callback=progress_callback,
        )
        return True

    @property
    def print(self) -> None:
        """
        Print TX device information.

        Raises:
            None
        """
        print("TX Device Information") # noqa: T201 -- reason: print() is the console dump this method exists for
        print("  UART Port:") # noqa: T201 -- reason: as above

def get_delay_location(channel:int, profile:int=1):
    """
    Gets the address and least significant bit of a delay

    :param channel: Channel number
    :param profile: Delay profile number
    :returns: Register address and least significant bit of the delay location
    """
    if channel not in DELAY_CHANNEL_MAP:
        raise ValueError(f"Invalid channel {channel}.")
    channel_map = DELAY_CHANNEL_MAP[channel]
    if profile not in VALID_DELAY_PROFILES:
        raise ValueError(f"Invalid Profile {profile}")
    address = ADDRESSES_DELAY_DATA[0] + (profile-1) * DELAY_PROFILE_OFFSET + channel_map['row']
    lsb = channel_map['lsb']
    return address, lsb

def set_register_value(reg_value:int, value:int, lsb:int=0, width: int | None=None):
    """
    Sets the value of a parameter in a register integer

    :param reg_value: Register value
    :param value: New value of the parameter
    :param lsb: Least significant bit of the parameter
    :param width: Width of the parameter (bits)
    :returns: New register value
    """
    if width is None:
        width = REGISTER_WIDTH - lsb
    mask = (1 << width) - 1
    if value < 0 or value > mask:
        raise ValueError(f"Value {value} does not fit in {width} bits")
    return (reg_value & ~(mask << lsb)) | ((int(value) & mask) << lsb)

def get_register_value(reg_value:int, lsb:int=0, width: int | None=None):
    """
    Extracts the value of a parameter from a register integer

    :param reg_value: Register value
    :param lsb: Least significant bit of the parameter
    :param width: Width of the parameter (bits)
    :returns: Value of the parameter
    """
    if width is None:
        width = REGISTER_WIDTH - lsb
    mask = (1 << width) - 1
    return (reg_value >> lsb) & mask

def calc_pulse_pattern(frequency:float, duty_cycle:float=DEFAULT_PATTERN_DUTY_CYCLE, bf_clk:float=DEFAULT_CLK_FREQ):
    """
    Calculates the pattern for a given frequency and duty cycle

    The pattern is calculated to represent a single cycle of a pulse with the specified frequency and duty cycle.
    If the pattern requires more than 16 periods, the clock divider is increased to reduce the period length.

    :param frequency: Frequency of the pattern in Hz
    :param duty_cycle: Duty cycle of the pattern
    :param bf_clk: Clock frequency of the BF system in Hz
    :returns: Tuple of lists of levels and lengths, and the clock divider setting
    """
    clk_div_n = 0
    while clk_div_n < 6:
        clk_n = bf_clk / (2**clk_div_n)
        period_samples = int(clk_n / frequency)
        first_half_period_samples = int(period_samples / 2)
        second_half_period_samples = period_samples - first_half_period_samples
        first_on_samples = int(first_half_period_samples * duty_cycle)
        if first_on_samples < 2:
            logging.warning("Duty cycle too short. Setting to minimum of 2 samples")
            first_on_samples = 2
        first_off_samples = first_half_period_samples - first_on_samples
        second_on_samples = max(2, int(second_half_period_samples * duty_cycle))
        if second_on_samples < 2:
            logging.warning("Duty cycle too short. Setting to minimum of 2 samples")
            second_on_samples = 2
        second_off_samples = second_half_period_samples - second_on_samples
        if first_off_samples > 0 and first_off_samples < 2:
            logging.warn
            first_off_samples = 0
            first_on_samples = first_half_period_samples
        if second_off_samples > 0 and first_off_samples < 2:
            second_off_samples = 0
            second_on_samples = second_half_period_samples
        levels = [1, 0, -1, 0]
        per_lengths = []
        per_levels = []
        for i, samples in enumerate([first_on_samples, first_off_samples, second_on_samples, second_off_samples]):
            while samples > 0:
                if samples > MAX_PATTERN_PERIOD_LENGTH+2:
                    if samples == MAX_PATTERN_PERIOD_LENGTH+3:
                        per_lengths.append(MAX_PATTERN_PERIOD_LENGTH-1)
                        samples -= (MAX_PATTERN_PERIOD_LENGTH+1)
                    else:
                        per_lengths.append(MAX_PATTERN_PERIOD_LENGTH)
                        samples -= (MAX_PATTERN_PERIOD_LENGTH+2)
                    per_levels.append(levels[i])
                else:
                    per_lengths.append(samples-2)
                    per_levels.append(levels[i])
                    samples = 0
        if len(per_levels) <= MAX_PATTERN_PERIODS:
            t = (np.arange(np.sum(np.array(per_lengths)+2))*(1/clk_n)).tolist()
            y = np.concatenate([[yi]*(ni+2) for yi,ni in zip(per_levels, per_lengths)]).tolist()
            pattern = {'levels': per_levels,
                        'lengths': per_lengths,
                        'clk_div_n': clk_div_n,
                        't': t,
                        'y': y}
            return pattern
        else:
            clk_div_n += 1
    raise ValueError(f"Pattern requires too many periods ({len(per_levels)} > {MAX_PATTERN_PERIODS})")

def get_pattern_location(period:int, profile:int=1):
    """
    Gets the address and least significant bit of a pattern period

    :param period: Pattern period number
    :param profile: Pattern profile number
    :returns: Register address and least significant bit of the pattern period location
    """
    if period not in PATTERN_MAP:
        raise ValueError(f"Invalid period {period}.")
    if profile not in VALID_PATTERN_PROFILES:
        raise ValueError(f"Invalid profile {profile}.")
    address = ADDRESSES_PATTERN_DATA[0] + (profile-1) * PATTERN_PROFILE_OFFSET + PATTERN_MAP[period]['row']
    lsb_lvl = PATTERN_MAP[period]['lsb_lvl']
    lsb_period = PATTERN_MAP[period]['lsb_period']
    return address, lsb_lvl, lsb_period

def pattern_select_registers(profile: int) -> Dict[int, int]:
    """Registers 0x1F/0x1E selecting pattern profile *profile* (1-based) for both groups.

    The one place the selector value is worked out: the register model, a
    profile switch and set_pattern_profile_select all take it from here.
    """
    select = (profile - 1) & PATTERN_PROFILE_SELECT_MASK
    return {ADDRESS_PATTERN_SEL_G1: select, ADDRESS_PATTERN_SEL_G2: select}

def print_regs(d):
    for addr, val in sorted(d.items()):
        if isinstance(val, list):
            for i, v in enumerate(val):
                print(f'0x{addr:X}[+{i:d}]:x{v:08X}') # noqa: T201 -- reason: register dump to the console, by design
        else:
            print(f'0x{addr:X}:x{val:08X}') # noqa: T201 -- reason: register dump to the console, by design

def pack_registers(regs, pack_single:bool=False):
    """
    Packs registers into contiguous blocks

    :param regs: Dictionary of registers
    :param pack_single: Pack single registers into arrays. Default True.
    :returns: Dictionary of packed registers.
    """
    addresses = sorted(regs.keys())
    if len(addresses) == 0:
        return {}
    last_addr = -255
    burst_addr = -255
    packed = {}
    for addr in addresses:
        if addr == last_addr+1 and burst_addr in packed:
            packed[burst_addr].append(regs[addr])
        else:
            packed[addr] = [regs[addr]]
            burst_addr = addr
        last_addr = addr
    if not pack_single:
        for addr, val in packed.items():
            if len(val) == 1:
                packed[addr] = val[0]
    return packed

def swap_byte_order(regs):
    """
    Swaps the byte order of the registers

    :param regs: Dictionary of registers
    :returns: Dictionary of registers with swapped byte order
    """
    swapped = {}
    for addr, val in regs.items():
        if isinstance(val, list):
            swapped[addr] = [int.from_bytes(v.to_bytes(REGISTER_BYTES, 'big'), 'little') for v in val]
        else:
            swapped[addr] = int.from_bytes(val.to_bytes(REGISTER_BYTES, 'big'), 'little')
    return swapped

@dataclass
class Tx7332DelayProfile:
    profile: Annotated[int, OpenLIFUFieldData("Profile Index (1-16)", "Index of the delay profile (1-16)")]
    """Index of the delay profile (1-16). The Tx7332 support 16 unique delay profiles."""

    delays: Annotated[List[float], OpenLIFUFieldData("Delay values", "Delay values for transducer elements")]
    """Delay values for transducer elements"""

    apodizations: Annotated[List[int] | None, OpenLIFUFieldData("Apodizations", "Apodization values for transducer elements")] = None
    """Apodization values for transducer elements"""

    units: Annotated[str, OpenLIFUFieldData("Units", "Time units used for delay values")] = 's'
    """Time units used for delay values"""

    def __post_init__(self):
        self.num_elements = len(self.delays)
        if self.apodizations is None:
            self.apodizations = [1]*self.num_elements
        if len(self.apodizations) != self.num_elements:
            raise ValueError(f"Apodizations list must have {self.num_elements} elements")
        if self.profile not in VALID_DELAY_PROFILES:
            raise ValueError(f"Invalid Profile {self.profile}")

@dataclass
class Tx7332PulseProfile:
    profile: Annotated[int, OpenLIFUFieldData("Profile index (1-32)", "Index of the pulse profile (1-32)")]
    """Index of the pulse profile (1-32). The Tx7332 supports 32 unique pulse profiles."""

    frequency: Annotated[float, OpenLIFUFieldData("Frequency (Hz)", "Center frequency of the pulse (Hz)")]
    """Center frequency of the pulse (Hz)"""

    cycles: Annotated[int, OpenLIFUFieldData("Number of cycles", "Number of cycles in the pulse")]
    """Number of cycles in the pulse"""

    duty_cycle: Annotated[float, OpenLIFUFieldData("Duty cycle (0-1)", "Pulse duty cycle for the generated square wave (0-1)")] = DEFAULT_PATTERN_DUTY_CYCLE
    """Pulse duty cycle for the generated square wave (0-1). By default 0.66 is used to approximate a sinusoidal wave."""

    tail_count: Annotated[int, OpenLIFUFieldData("Tail count (cycles)", "Clock cycles to actively drive the pulser to ground after the pulse ends")] = DEFAULT_TAIL_COUNT
    """Clock cycles to actively drive the pulser to ground after the pulse ends. Default 29"""

    invert: Annotated[bool, OpenLIFUFieldData("Invert polarity?", "Flag indicating whether to invert the pulse amplitude")] = False
    """Invert the pulse amplitude. Default False"""

    def __post_init__(self):
        if self.profile not in VALID_PATTERN_PROFILES:
            raise ValueError(f"Invalid profile {self.profile}.")

@dataclass
class Tx7332Registers:
    bf_clk: Annotated[float, OpenLIFUFieldData("Clock Frequency (Hz)", "The beamformer clock frequency in Hz.")] = DEFAULT_CLK_FREQ
    """The beamformer clock frequency in Hz. This much match the hardware clock frequency in order for calculated register values to produce the correct pulse and delay timting. Default is 64 MHz."""

    _delay_profiles_list: Annotated[List[Tx7332DelayProfile], OpenLIFUFieldData("Delay profiles list", "Internal list of available delay profiles")] = field(default_factory=list)
    """Internal list of available delay profiles"""

    _pulse_profiles_list: Annotated[List[Tx7332PulseProfile], OpenLIFUFieldData("Pulse profiles list", "Internal list of available pulse profiles")] = field(default_factory=list)
    """Internal list of available pulse profiles"""

    active_delay_profile: Annotated[int | None, OpenLIFUFieldData("Active delay profile", "Index of the currently active delay profile")] = None
    """Index of the currently active delay profile"""

    active_pulse_profile: Annotated[int | None, OpenLIFUFieldData("Active pulse profile", "Index of the currently active pulse profile")] = None
    """Index of the currently active pulse profile"""

    def __post_init__(self):
        delay_profile_indices = self.configured_delay_profiles()
        if len(delay_profile_indices) != len(set(delay_profile_indices)):
            raise ValueError("Duplicate delay profiles found")
        if self.active_delay_profile is not None and self.active_delay_profile not in delay_profile_indices:
            raise ValueError(f"Delay profile {self.active_delay_profile} not found")
        pulse_profile_indices = self.configured_pulse_profiles()
        if len(pulse_profile_indices) != len(set(pulse_profile_indices)):
            raise ValueError("Duplicate pulse profiles found")
        if self.active_pulse_profile is not None and self.active_pulse_profile not in pulse_profile_indices:
            raise ValueError(f"Pulse profile {self.active_pulse_profile} not found")

    def add_delay_profile(self, p: Tx7332DelayProfile, activate: bool | None=None):
        if p.num_elements != NUM_CHANNELS:
            raise ValueError(f"Delay profile must have {NUM_CHANNELS} elements")
        profile_indices = self.configured_delay_profiles()
        if p.profile in profile_indices:
            i = profile_indices.index(p.profile)
            self._delay_profiles_list[i] = p
        else:
            self._delay_profiles_list.append(p)
        if activate is None:
            activate = self.active_delay_profile is None
        if activate:
            self.active_delay_profile = p.profile

    def add_pulse_profile(self, p: Tx7332PulseProfile, activate: bool | None=None):
        profile_indices = self.configured_pulse_profiles()
        if p.profile in profile_indices:
            i = profile_indices.index(p.profile)
            self._pulse_profiles_list[i] = p
        else:
            self._pulse_profiles_list.append(p)
        if activate is None:
            activate = self.active_pulse_profile is None
        if activate:
            self.active_pulse_profile = p.profile

    def remove_delay_profile(self, profile:int):
        profile_indices = self.configured_delay_profiles()
        if profile not in profile_indices:
            raise ValueError(f"Delay profile {profile} not found")
        index = profile_indices.index(profile)
        del self._delay_profiles_list[index]
        if self.active_delay_profile == index:
            self.active_delay_profile = None

    def remove_pulse_profile(self, profile:int):
        profiles = self.configured_pulse_profiles()
        if profile not in profiles:
            raise ValueError(f"Pulse profile {profile} not found")
        index = profiles.index(profile)
        del self._pulse_profiles_list[index]
        if self.active_pulse_profile == index:
            self.active_pulse_profile = None

    def get_delay_profile(self, profile: int | None=None) -> Tx7332DelayProfile:
        if profile is None:
            profile = self.active_delay_profile
        profiles = self.configured_delay_profiles()
        if profile not in profiles:
            raise ValueError(f"Delay profile {profile} not found")
        index = profiles.index(profile)
        return self._delay_profiles_list[index]

    def configured_delay_profiles(self) -> List[int]:
        return [p.profile for p in self._delay_profiles_list]

    def get_pulse_profile(self, profile: int | None=None) -> Tx7332PulseProfile:
        if profile is None:
            profile = self.active_pulse_profile
        profiles = self.configured_pulse_profiles()
        if profile not in profiles:
            raise ValueError(f"Pulse profile {profile} not found")
        index = profiles.index(profile)
        return self._pulse_profiles_list[index]

    def configured_pulse_profiles(self) -> List[int]:
        return [p.profile for p in self._pulse_profiles_list]

    def activate_delay_profile(self, profile:int):
        if profile not in self.configured_delay_profiles():
            raise ValueError(f"Delay profile {profile} not configured")
        self.active_delay_profile = profile

    def activate_pulse_profile(self, profile:int):
        if profile not in self.configured_pulse_profiles():
            raise ValueError(f"Pulse profile {profile} not configured")
        self.active_pulse_profile = profile

    def get_delay_control_registers(self, profile: int | None=None) -> Dict[int,int]:
        if profile is None:
            profile = self.active_delay_profile
        delay_profile = self.get_delay_profile(profile)
        apod_register = 0
        for i, apod in enumerate(delay_profile.apodizations):
            apod_register = set_register_value(apod_register, 1-apod, lsb=APODIZATION_CHANNEL_ORDER_REVERSED.index(i+1), width=1)
        delay_sel_register = 0
        delay_sel_register = set_register_value(delay_sel_register, delay_profile.profile-1, lsb=12, width=4)
        delay_sel_register = set_register_value(delay_sel_register, delay_profile.profile-1, lsb=28, width=4)
        return {ADDRESS_DELAY_SEL: delay_sel_register,
                ADDRESS_APODIZATION: apod_register}

    def get_pulse_control_registers(self, profile: int | None=None, pulse_invert: bool = False) -> Dict[int,int]:
        if profile is None:
            profile = self.active_pulse_profile
        pulse_profile = self.get_pulse_profile(profile)
        if pulse_profile.profile not in VALID_PATTERN_PROFILES:
            raise ValueError(f"Invalid profile {pulse_profile.profile}.")
        pattern = calc_pulse_pattern(pulse_profile.frequency, pulse_profile.duty_cycle, bf_clk=self.bf_clk)
        clk_div_n = pattern['clk_div_n']
        clk_div = 2**clk_div_n
        clk_n = self.bf_clk / clk_div
        cycles = int(pulse_profile.cycles)
        if cycles > (MAX_REPEAT+1):
            # Use elastic repeat
            pulse_duration_samples = self.bf_clk * ((cycles  / pulse_profile.frequency) + ELASTIC_MODE_PULSE_LENGTH_ADJUST)
            repeat = 0
            elastic_repeat = int(pulse_duration_samples / 16)
            period_samples = int(clk_n / pulse_profile.frequency)
            cycles = 16*elastic_repeat / period_samples
            y = pattern['y']*int(cycles+1)
            y = y[:(16*elastic_repeat)]
            y = y + ([0]*pulse_profile.tail_count)
            elastic_mode = 1
            if elastic_repeat > MAX_ELASTIC_REPEAT:
                raise ValueError("Pattern duration too long for elastic repeat")
        else:
            repeat = cycles-1
            elastic_repeat = 0
            elastic_mode = 0
            y = pattern['y']*(repeat+1)
            y = np.array(y + [0]*pulse_profile.tail_count)
        reg_mode =  0x02000003
        reg_mode = set_register_value(reg_mode, clk_div_n, lsb=3, width=3)
        reg_mode = set_register_value(reg_mode, int(pulse_profile.invert^pulse_invert), lsb=6, width=1)
        reg_repeat = 0
        reg_repeat = set_register_value(reg_repeat, repeat, lsb=1, width=5)
        reg_repeat = set_register_value(reg_repeat, pulse_profile.tail_count, lsb=6, width=5)
        reg_repeat = set_register_value(reg_repeat, elastic_mode, lsb=11, width=1)
        reg_repeat = set_register_value(reg_repeat, elastic_repeat, lsb=12, width=16)
        registers = {ADDRESS_PATTERN_MODE: reg_mode,
                     ADDRESS_PATTERN_REPEAT: reg_repeat,
                     **pattern_select_registers(pulse_profile.profile)}
        return registers

    def get_delay_data_registers(self, profile: int | None=None, pack: bool=False, pack_single: bool=False) -> Dict[int,int]:
        if profile is None:
            profile = self.active_delay_profile
        delay_profile = self.get_delay_profile(profile)
        data_registers = {}
        for channel in range(1, NUM_CHANNELS+1):
            address, lsb = get_delay_location(channel, delay_profile.profile)
            if address not in data_registers:
                data_registers[address] = 0
            delay_value = int(delay_profile.delays[channel-1] * getunitconversion(delay_profile.units, 's') * self.bf_clk)
            data_registers[address] = set_register_value(data_registers[address], delay_value, lsb=lsb, width=DELAY_WIDTH)
        if pack:
            data_registers = pack_registers(data_registers, pack_single=pack_single)
        return data_registers

    def get_pulse_data_registers(self, profile: int | None=None, pack: bool=False, pack_single: bool=False) -> Dict[int,int]:
        if profile is None:
            profile = self.active_pulse_profile
        profile_index = self.get_pulse_profile(profile)
        data_registers = {}
        pattern = calc_pulse_pattern(profile_index.frequency, profile_index.duty_cycle, bf_clk=self.bf_clk)
        levels = pattern['levels']
        lengths = pattern['lengths']
        nperiods = len(levels)
        level_lut = {-1: 0b01, 0: 0b11, 1: 0b10}  # Map levels to register values 0b11 drive to ground 0b00 high impedance
        for i, (level, length) in enumerate(zip(levels, lengths)):
            address, lsb_lvl, lsb_length = get_pattern_location(i+1, profile_index.profile)
            if address not in data_registers:
                data_registers[address] = 0
            data_registers[address] = set_register_value(data_registers[address], level_lut[level], lsb=lsb_lvl, width=PATTERN_LEVEL_WIDTH)
            data_registers[address] = set_register_value(data_registers[address], length, lsb=lsb_length, width=PATTERN_LENGTH_WIDTH)
        if nperiods< MAX_PATTERN_PERIODS:
            address, lsb_lvl, lsb_length = get_pattern_location(nperiods+1, profile_index.profile)
            if address not in data_registers:
                data_registers[address] = 0
            data_registers[address] = set_register_value(data_registers[address], 0b111, lsb=lsb_lvl, width=PATTERN_LEVEL_WIDTH)
            data_registers[address] = set_register_value(data_registers[address], 0, lsb=lsb_length, width=PATTERN_LENGTH_WIDTH)
        if pack:
            data_registers = pack_registers(data_registers, pack_single=pack_single)
        return data_registers

    def get_registers(self, profiles: ProfileOpts = "configured", pack: bool=False, pack_single: bool=False, pulse_invert: bool=False) -> Dict[int,int]:
        if len(self._delay_profiles_list) == 0:
            raise ValueError("No delay profiles have been configured")
        if len(self._pulse_profiles_list) == 0:
            raise ValueError("No pulse profiles have been configured")
        if self.active_delay_profile is None:
            raise ValueError("No delay profile activated")
        if self.active_pulse_profile is None:
            raise ValueError("No pulse profile activated")
        registers = {addr:0x0 for addr in ADDRESSES_GLOBAL}
        registers.update(self.get_delay_control_registers())
        registers.update(self.get_pulse_control_registers(pulse_invert=pulse_invert))
        if profiles == "active":
            delay_data = self.get_delay_data_registers()
            pulse_data = self.get_pulse_data_registers()
        else:
            if profiles == "all":
                delay_data = {addr:0x0 for addr in ADDRESSES_DELAY_DATA}
                pulse_data = {addr:0x0 for addr in ADDRESSES_PATTERN_DATA}
            else:
                delay_data = {}
                pulse_data = {}
            for delay_profile in self._delay_profiles_list:
                delay_data.update(self.get_delay_data_registers(profile=delay_profile.profile))
            for profile_index in self._pulse_profiles_list:
                pulse_data.update(self.get_pulse_data_registers(profile=profile_index.profile))
        registers.update(delay_data)
        registers.update(pulse_data)
        if pack:
            registers = pack_registers(registers, pack_single=pack_single)
        return registers

@dataclass
class TxDeviceRegisters:
    bf_clk: Annotated[int, OpenLIFUFieldData("Clock Frequency (Hz)", "The beamformer clock frequency in Hz.")] = DEFAULT_CLK_FREQ
    """The beamformer clock frequency in Hz. This much match the hardware clock frequency in order for calculated register values to produce the correct pulse and delay timting. Default is 64 MHz."""

    _delay_profiles_list: Annotated[List[Tx7332DelayProfile], OpenLIFUFieldData("Delay profiles list", "Internal list of available delay profiles")] = field(default_factory=list)
    """Internal list of available delay profiles"""

    _profiles_list: Annotated[List[Tx7332PulseProfile], OpenLIFUFieldData("Pulse profiles list", "Internal list of available pulse profiles")] = field(default_factory=list)
    """Internal list of available pulse profiles"""

    active_delay_profile: Annotated[int | None, OpenLIFUFieldData("Active delay profile", "Index of the currently active delay profile")] = None
    """Index of the currently active delay profile"""

    active_profile: Annotated[int | None, OpenLIFUFieldData("Active pulse profile", "Index of the currently active pulse profile")] = None
    """Index of the currently active pulse profile"""

    num_transmitters: Annotated[int, OpenLIFUFieldData("Number of transmitters", "The number of transmitters available on the device")] = DEFAULT_NUM_TRANSMITTERS
    """The number of transmitters available on the device"""

    module_invert: Annotated[List[bool] | bool, OpenLIFUFieldData("Module Invert", "List of flags indicating whether to invert the pulse amplitude for each module or a single flag for all modules")] = False
    """List of flags indicating whether to invert the pulse amplitude for each module or a single flag for all modules"""

    def __post_init__(self):
        self.transmitters = tuple([Tx7332Registers(bf_clk=self.bf_clk) for _ in range(self.num_transmitters)])

    def add_pulse_profile(self, pulse_profile: Tx7332PulseProfile, activate: bool | None=None):
        """
        Add a pulse profile

        :param p: Pulse profile
        :param activate: Activate the pulse profile
        """
        profiles = self.configured_pulse_profiles()
        if pulse_profile.profile in profiles:
            i = profiles.index(pulse_profile.profile)
            self._profiles_list[i] = pulse_profile
        else:
            self._profiles_list.append(pulse_profile)
        if activate is None:
            activate = self.active_profile is None
        if activate:
            self.active_profile = pulse_profile.profile
        for tx in self.transmitters:
            tx.add_pulse_profile(pulse_profile, activate = activate)

    def add_delay_profile(self, delay_profile: Tx7332DelayProfile, activate: bool | None=None):
        """
        Add a delay profile

        :param p: Delay profile
        :param activate: Activate the delay profile
        """
        if delay_profile.num_elements != NUM_CHANNELS*self.num_transmitters:
            raise ValueError(f"Delay profile must have {NUM_CHANNELS*self.num_transmitters} elements")
        profiles = self.configured_delay_profiles()
        if delay_profile.profile in profiles:
            i = profiles.index(delay_profile.profile)
            self._delay_profiles_list[i] = delay_profile
        else:
            self._delay_profiles_list.append(delay_profile)
        if activate is None:
            activate = self.active_delay_profile is None
        if activate:
            self.active_delay_profile = delay_profile.profile
        for i, tx in enumerate(self.transmitters):
            module = i // 2
            chip = (i+1) % 2
            start_channel = module*NUM_CHANNELS*2 + chip*NUM_CHANNELS
            profiles = np.arange(start_channel, start_channel+NUM_CHANNELS, dtype=int)
            tx_delays = np.array(delay_profile.delays)[profiles].tolist()
            tx_apodizations = np.array(delay_profile.apodizations)[profiles].tolist()
            txp = Tx7332DelayProfile(delay_profile.profile, tx_delays, tx_apodizations, delay_profile.units)
            tx.add_delay_profile(txp, activate = activate)

    def remove_delay_profile(self, profile:int):
        """
        Remove a delay profile

        :param profile: Delay profile number
        """
        profiles = self.configured_delay_profiles()
        if profile not in profiles:
            raise ValueError(f"Delay profile {profile} not found")
        i = profiles.index(profile)
        del self._delay_profiles_list[i]
        if self.active_delay_profile == profile:
            self.active_delay_profile = None
        for tx in self.transmitters:
            tx.remove_delay_profile(profile)

    def remove_pulse_profile(self, profile:int):
        """
        Remove a pulse profile

        :param profile: Pulse profile number
        """
        profiles = self.configured_pulse_profiles()
        if profile not in profiles:
            raise ValueError(f"Pulse profile {profile} not found")
        i = profiles.index(profile)
        del self._profiles_list[i]
        if self.active_profile == profile:
            self.active_profile = None
        for tx in self.transmitters:
            tx.remove_pulse_profile(profile)

    def get_delay_profile(self, profile:int | None=None) -> Tx7332DelayProfile:
        """
        Retrieve a delay profile

        :param profile: Delay profile number
        :return: Delay profile
        """
        if profile is None:
            profile = self.active_delay_profile
        profiles = self.configured_delay_profiles()
        if profile not in profiles:
            raise ValueError(f"Delay profile {profile} not found")
        i = profiles.index(profile)
        return self._delay_profiles_list[i]

    def configured_delay_profiles(self) -> List[int]:
        """
        Get the configured delay profiles

        :return: List of delay profiles
        """
        return [p.profile for p in self._delay_profiles_list]

    def get_pulse_profile(self, profile:int | None=None) -> Tx7332PulseProfile:
        """
        Retrieve a pulse profile

        :param profile: Pulse profile number
        :return: Pulse profile
        """
        if profile is None:
            profile = self.active_profile
        profiles = self.configured_pulse_profiles()
        if profile not in profiles:
            raise ValueError(f"Pulse profile {profile} not found")
        i = profiles.index(profile)
        return self._profiles_list[i]

    def configured_pulse_profiles(self) -> List[int]:
        """
        Get the configured pulse profiles

        :return: List of pulse profiles
        """
        return [p.profile for p in self._profiles_list]

    def activate_delay_profile(self, profile:int=1):
        """
        Activates a delay profile

        :param profile: Delay profile number
        """
        for tx in self.transmitters:
            tx.activate_delay_profile(profile)
        self.active_delay_profile = profile

    def activate_pulse_profile(self, profile:int=1):
        """
        Activates a pulse profile

        :param profile: Pulse profile number
        """
        for tx in self.transmitters:
            tx.activate_pulse_profile(profile)
        self.active_profile = profile

    def recompute_delay_profiles(self):
        """
        Recompute the delay profiles
        """
        for tx in self.transmitters:
            profiles = tx.configured_delay_profiles()
            for profile in profiles:
                tx.remove_delay_profile(profile)
        for dp in self._delay_profiles_list:
            self.add_delay_profile(dp, activate = dp.profile == self.active_delay_profile)

    def recompute_pulse_profiles(self):
        """
        Recompute the pulse profiles
        """
        for tx in self.transmitters:
            profiles = tx.configured_pulse_profiles()
            for profile in profiles:
                tx.remove_pulse_profile(profile)
            for pp in self._profiles_list:
                tx.add_pulse_profile(pp, activate = pp.profile == self.active_profile)

    def get_registers(self, profiles: ProfileOpts = "configured", recompute: bool = False, pack: bool=False, pack_single:bool=False) -> List[Dict[int,int]]:
        """
        Get the registers for all transmitters

        :param profiles: Profile options
        :param recompute: Recompute the registers
        :return: List of registers for each transmitter
        """
        if recompute:
            self.recompute_delay_profiles()
            self.recompute_pulse_profiles()
        if isinstance(self.module_invert, bool):
            tx_invert = [self.module_invert] * self.num_transmitters
        else:
            tx_invert = list(np.array(self.module_invert*TRANSMITTERS_PER_MODULE, dtype=bool).reshape(TRANSMITTERS_PER_MODULE, -1).T.reshape(-1))
        return [tx.get_registers(profiles, pack=pack, pack_single=pack_single, pulse_invert=inv) for tx, inv in zip(self.transmitters, tx_invert)]

    def get_delay_control_registers(self, profile:int | None=None) -> List[Dict[int,int]]:
        """
        Get the delay control registers for all transmitters

        :param profile: Delay profile number
        :return: List of delay control registers for each transmitter
        """
        if profile is None:
            profile = self.active_delay_profile
        return [tx.get_delay_control_registers(profile) for tx in self.transmitters]

    def get_pulse_control_registers(self, profile:int | None=None) -> List[Dict[int,int]]:
        """
        Get the pulse control registers for all transmitters

        :param profile: Pulse profile number
        :return: List of pulse control registers for each transmitter
        """
        if profile is None:
            profile = self.active_profile
        if isinstance(self.module_invert, bool):
            tx_invert = [self.module_invert] * self.num_transmitters
        else:
            tx_invert = list(np.array(self.module_invert*TRANSMITTERS_PER_MODULE, dtype=bool).T.reshape(-1))
        return [tx.get_pulse_control_registers(profile, pulse_invert=inv) for tx, inv in zip(self.transmitters, tx_invert)]

    def get_delay_data_registers(self, profile:int | None=None, pack: bool=False, pack_single: bool=False) -> List[Dict[int,int]]:
        """
        Get the delay data registers for all transmitters

        :param profile: Delay profile number
        :return: List of delay data registers for each transmitter
        """
        if profile is None:
            profile = self.active_delay_profile
        return [tx.get_delay_data_registers(profile, pack=pack, pack_single=pack_single) for tx in self.transmitters]

    def get_pulse_data_registers(self, profile:int | None=None, pack: bool=False, pack_single: bool=False) -> List[Dict[int,int]]:
        """
        Get the pulse data registers for all transmitters

        :param profile: Pulse profile number
        :return: List of pulse data registers for each transmitter
        """
        if profile is None:
            profile = self.active_profile
        return [tx.get_pulse_data_registers(profile, pack=pack, pack_single=pack_single) for tx in self.transmitters]

    def get_active_delay_profile(self, chip_id: int = 0) -> int:
        """
        Get the currently active delay profile from the register model.
        Ensures both Group 1 and Group 2 are using the same profile.

        :param chip_id: ID of the chip to query
        :return: Active delay profile number (1-based, 1 to 16)
        """
        if chip_id < 0 or chip_id >= len(self.transmitters):
            raise ValueError(f"Invalid chip_id {chip_id}. Must be 0-{len(self.transmitters) - 1}.")

        delay_reg = self.transmitters[chip_id].get_delay_control_registers()[ADDRESS_DELAY_SEL]
        active_profile_g1 = (delay_reg >> BF_PROF_SEL_G1_SHIFT) & BF_PROF_SEL_FIELD_MASK
        active_profile_g2 = (delay_reg >> BF_PROF_SEL_G2_SHIFT) & BF_PROF_SEL_FIELD_MASK

        # Sanity check: ensure the whole chip is on the same delay profile.
        if active_profile_g1 != active_profile_g2:
            raise ValueError(
                f"Desynchronized profiles on chip {chip_id}! "
                f"G1 is using Profile {active_profile_g1 + 1}, but G2 is using Profile {active_profile_g2 + 1}."
            )

        return active_profile_g1 + 1


def resolve_trigger_timing(pulse_interval: float,
                           pulse_count: int = 1,
                           pulse_train_interval: float = 0.0,
                           pulse_train_count: int = 1,
                           continuous: bool = False) -> Dict:
    """Resolve sequence timing into the integers the trigger runs on. No device needed.

    This is the single source of the sequence -> trigger mapping: the whole-Hz
    pulse rate, and whether a train interval is a real gap, back-to-back, or
    too short to run. :meth:`TxDevice.set_trigger` calls this and sends the
    result; preset generation calls it and bakes the result. Neither keeps a
    second copy, so a change here reaches both.

    Args:
        pulse_interval:       Seconds between pulses.
        pulse_count:          Pulses per train.
        pulse_train_interval: Seconds between train starts. ``0`` and the train
                              duration both mean back-to-back and resolve to 0.
        pulse_train_count:    Trains in the run. With a single train the
                              spacing has no effect.
        continuous:           True for the continuous trigger mode, where
                              trains repeat whatever pulse_train_count says.

    Returns:
        Dict with ``frequency_hz`` and ``pulse_train_interval_us``.

    Raises:
        ValueError: If the inputs are invalid, including a nonzero
            pulse_train_interval shorter than the on-device train duration.
    """
    if pulse_interval <= 0:
        raise ValueError("pulse_interval must be positive")
    if pulse_count < 1:
        raise ValueError("pulse_count must be at least 1")

    # The trigger runs on whole Hz and integer-divides the period, so the
    # train on the transmitter can be longer than what the host math says.
    fw_freq_int = int(1.0 / pulse_interval)
    if fw_freq_int <= 0:
        raise ValueError(
            f"pulse_interval {pulse_interval} s implies a trigger "
            f"frequency below 1 Hz; the firmware parses the trigger "
            f"frequency as an integer number of Hz and cannot represent "
            f"this."
        )
    fw_period_us = 1_000_000 // fw_freq_int
    fw_train_us = fw_period_us * pulse_count

    # With only one train the spacing has no effect
    single_train = pulse_train_count <= 1 and not continuous

    host_train_us = int(round(pulse_interval * pulse_count * 1e6))
    interval_us = int(round(pulse_train_interval * 1e6))

    if pulse_train_interval == 0 or (single_train
                                     and interval_us < fw_train_us):
        pulse_train_interval = 0.0
    elif interval_us == host_train_us or interval_us == fw_train_us:
        # If zero gap use the firmware's single-timer back-to-back path.
        logger.info(
            "pulse_train_interval %s s equals the train duration "
            "(%s us on-device) -- zero inter-train gap; sending 0 to "
            "use the firmware's native back-to-back path.",
            pulse_train_interval, fw_train_us,
        )
        pulse_train_interval = 0.0
    elif interval_us < fw_train_us:
        raise ValueError(
            f"pulse_train_interval {pulse_train_interval} s "
            f"({interval_us} us) is shorter than the on-device train "
            f"duration ({fw_train_us} us = {pulse_count} x {fw_period_us} "
            f"us integer-truncated firmware periods). Use at least "
            f"{fw_train_us / 1e6} s, or 0 for back-to-back trains."
        )

    # Firmware <= 2.0.3 compatibility shim.
    #
    # FW <= 2.0.3 rejects start_trigger with TRIGGER_STATUS_ERROR
    # (surfaced as a LIFUDeviceError OW_ERROR NAK with no sub-code)
    # whenever:
    #     TriggerPulseTrainInterval > 0 AND
    #     TriggerPulseTrainInterval <= triggerPeriodUsec
    # where ``triggerPeriodUsec = 1_000_000 / TriggerFrequencyHz`` (the
    # per-pulse period) and ``TriggerFrequencyHz`` is parsed as uint32
    # (strtol, base 10) so fractional Hz get truncated. FW 2.0.7+ uses
    # strict ``<`` and a pulse_count factor, so it always passes.
    #
    # When the train interval lands at or within rounding of the
    # firmware per-pulse period we lengthen it to
    # ``1 / (int(1/pulse_train_interval) - 1)`` -- effectively rounding
    # the implied train frequency down by 1 Hz, which lengthens the
    # interval just enough to clear the firmware integer period without
    # changing pulse_interval (the user-meaningful sonication frequency).
    train_us = int(round(pulse_train_interval * 1_000_000))
    if train_us > 0 and train_us <= fw_period_us:
        train_freq_int = int(1.0 / pulse_train_interval)
        if train_freq_int > 1:
            new_train_s = 1.0 / (train_freq_int - 1)
        else:
            new_train_s = pulse_train_interval + 1e-6
        logger.debug(
            "FW <=2.0.3 compat: bumping pulse_train_interval from "
            "%s s (%s us) to %s s (%s us) so it exceeds the firmware "
            "per-pulse period (%s us).",
            pulse_train_interval, train_us,
            new_train_s, int(round(new_train_s * 1_000_000)),
            fw_period_us,
        )
        pulse_train_interval = new_train_s

    return {
        "frequency_hz": fw_freq_int,
        "pulse_train_interval_us": int(round(pulse_train_interval * 1_000_000)),
    }


def build_solution_registers(pulse: Dict | List[Dict],
                             delays: np.ndarray,
                             apodizations: np.ndarray,
                             sequence: Dict,
                             profile_index: int = 1,
                             execution_order: List[int] | None = None,
                             pulse_profile_map: Dict[int, int] | None = None,
                             module_invert: bool | List[bool] = False) -> Dict:
    """Resolve a beamforming solution into TX7332 registers. No device needed.

    This is the single source of the solution -> register mapping: input
    validation, the duty cycle, how many pulse profiles exist and which delay
    profile uses which, and the per-profile apodization the firmware needs in
    order to raster. :meth:`LIFUTxDevice.set_solution` calls this and then programs
    the result; preset header generation calls it and bakes the result. Neither
    keeps a second copy, so a change here reaches both.

    The chip count is derived from the element count rather than from a
    connected device; set_solution still enumerates to check the attached
    hardware matches.

    Args:
        pulse:              Dict (single shared pulse config) or List[Dict]
                            (one per unique pulse profile): ``frequency``,
                            ``duration`` and optionally ``amplitude``
                            (DEFAULT_PULSE_AMPLITUDE when absent).
        delays:             np.ndarray of shape (N, elements) for N delay profiles.
        apodizations:       np.ndarray of shape (N, elements), same shape as delays.
        sequence:           Dict with trigger timing. Only read here to check
                            that rastering fits the sequence.
        profile_index:      Initial active delay profile (1-16).
        execution_order:    List[int] of delay profile indices to cycle.
                            If None, defaults to [1, 2, ..., N].
        pulse_profile_map:  Optional delay profile index -> pulse profile index,
                            both 1-based. When None, derived from ``pulse``.
        module_invert:      Module inversion flags, as on TxDeviceRegisters.

    Returns:
        Dict with ``tx_registers`` (the populated model, starting profile
        already activated), ``num_transmitters``, ``num_delay_profiles``,
        ``profile_index`` and ``execution_order`` (both normalized),
        ``pulse_profile_map``, ``profile_registers`` laid out as
        ``[profile - 1][chip]`` -- the address -> value writes that make a
        profile active -- and ``apodization_registers``, register 0x1B out of
        those, in the same layout.

    Raises:
        ValueError: If the inputs are malformed or execution_order is invalid.
    """
    # Validate and normalize inputs.
    delays = np.array(delays)
    if delays.ndim == 1:
        delays = delays.reshape(1, -1)
    apodizations = np.array(apodizations)
    if apodizations.ndim == 1:
        apodizations = apodizations.reshape(1, -1)
    n = delays.shape[0]

    if n == 0:
        raise ValueError("At least one profile row is required")
    if n != apodizations.shape[0]:
        raise ValueError("Delays and apodizations must have the same number of rows")
    if delays.shape[1] != apodizations.shape[1]:
        raise ValueError("Delays and apodizations must have the same number of elements per row")

    # Delay RAM supports 16 profile slots on TX7332.
    if n > len(VALID_DELAY_PROFILES):
        raise ValueError(f"Too many profile rows ({n}). Max supported is {len(VALID_DELAY_PROFILES)}")

    # pulse_configs: list of unique pulse config dicts, indexed 0-based.
    if isinstance(pulse, list):
        pulse_configs = pulse
    else:
        pulse_configs = [pulse]
    num_pulse_profiles = len(pulse_configs)

    # Build pulse_profile_map: delay profile index (1-based) -> pulse profile index (1-based)
    if pulse_profile_map is None:
        if num_pulse_profiles == 1:
            # Single pulse config: all delay profiles share pulse profile 1.
            pulse_profile_map = {i + 1: 1 for i in range(n)}
        else:
            if num_pulse_profiles != n:
                raise ValueError(
                    f"When pulse is a list without pulse_profile_map, "
                    f"it must have one entry per delay profile row ({n}), got {num_pulse_profiles}"
                )
            pulse_profile_map = {i + 1: i + 1 for i in range(n)}
    else:
        for dp_idx, pp_idx in pulse_profile_map.items():
            if dp_idx < 1 or dp_idx > n:
                raise ValueError(f"pulse_profile_map key {dp_idx} out of range 1-{n}")
            if pp_idx < 1 or pp_idx > num_pulse_profiles:
                raise ValueError(f"pulse_profile_map value {pp_idx} out of range 1-{num_pulse_profiles}")
        for i in range(1, n + 1):
            if i not in pulse_profile_map:
                raise ValueError(f"pulse_profile_map missing mapping for delay profile {i}")

    # Default to sequential execution order: [1, 2, ..., n].
    if execution_order is None:
        execution_order = list(range(1, n + 1))

    if not isinstance(execution_order, list):
        raise ValueError("execution_order must be a list of profile indices")
    if len(execution_order) == 0:
        raise ValueError("execution_order cannot be empty")
    if len(execution_order) > MAX_EXECUTION_ORDER:
        raise ValueError(
            f"execution_order length ({len(execution_order)}) exceeds the "
            f"maximum of {MAX_EXECUTION_ORDER}"
        )
    for idx in execution_order:
        if not isinstance(idx, int) or idx < 1 or idx > n:
            raise ValueError(f"execution_order contains invalid profile index {idx}. Must be in 1-{n}")

    rastering = len(execution_order) > 1
    if not rastering and execution_order[0] != profile_index:
        logger.info(
            "Single-entry execution_order [%d]: activating that profile "
            "instead of profile_index=%d.",
            execution_order[0], profile_index,
        )
        profile_index = execution_order[0]

    if rastering:
        pulse_count = sequence["pulse_count"]
        n_exec = len(execution_order)
        if pulse_count % n_exec != 0:
            raise ValueError(
                f"pulse_count ({pulse_count}) must be divisible by the number of "
                f"profiles in execution_order ({n_exec}). "
                f"Each profile gets pulse_count/n_profiles = {pulse_count}/{n_exec} consecutive pulses."
            )
        pulse_interval = sequence["pulse_interval"]
        max_burst_s = max(cfg["duration"] for cfg in pulse_configs)
        dead_time = pulse_interval - max_burst_s
        if dead_time < MIN_PROFILE_SWITCH_INTERVAL:
            raise ValueError(
                f"pulse_interval ({pulse_interval * 1e3:.1f} ms) must exceed the pulse "
                f"duration ({max_burst_s * 1e3:.1f} ms) by at least "
                f"{MIN_PROFILE_SWITCH_INTERVAL * 1e6:.0f} µs so the firmware can switch "
                f"profiles after the burst ends. Increase pulse_interval or shorten "
                f"the pulse duration."
            )

    logger.info(f"Grouped profile package system: {n} profiles, execution_order={execution_order}")

    n_elements = delays.shape[1]
    num_transmitters = int(n_elements / NUM_CHANNELS)
    regs = TxDeviceRegisters(num_transmitters=num_transmitters,
                             module_invert=module_invert)

    # Pre-compute duty cycle per mapped pulse config: use max apodization
    # across all delay profiles sharing the same pulse config.
    duty_cycle_by_pulse = {}
    for pidx in set(pulse_profile_map.values()):
        pulse_cfg = pulse_configs[pidx - 1]
        mapped_dps = [k for k, v in pulse_profile_map.items() if v == pidx]
        max_apod = max(max(apodizations[dp - 1, :]) for dp in mapped_dps)
        duty_cycle_by_pulse[pidx] = (DEFAULT_PATTERN_DUTY_CYCLE * max_apod
                                     * pulse_cfg.get("amplitude", DEFAULT_PULSE_AMPLITUDE))

    # Create one pulse profile per delay profile slot.
    # The TX7332 firmware cycles PATTERN_SEL in lockstep with DELAY_SEL,
    # so every delay profile slot must have valid pattern RAM data.
    # When multiple delay profiles share the same pulse config, the
    # pattern data is replicated across their slots.
    for dp in range(n):
        pidx = pulse_profile_map[dp + 1]
        pulse_cfg = pulse_configs[pidx - 1]
        pulse_profile = Tx7332PulseProfile(
            profile=dp + 1,
            frequency=pulse_cfg["frequency"],
            cycles=int(pulse_cfg["duration"] * pulse_cfg["frequency"]),
            duty_cycle=duty_cycle_by_pulse[pidx],
        )
        regs.add_pulse_profile(pulse_profile)

    # Create all delay profiles (one per row).
    for dp in range(n):
        delay_profile = Tx7332DelayProfile(
            profile=dp + 1,
            delays=delays[dp, :],
            apodizations=apodizations[dp, :],
        )
        regs.add_delay_profile(delay_profile)

    if profile_index not in regs.configured_delay_profiles():
        raise ValueError(
            f"profile_index={profile_index} is not configured. "
            f"Configured delay profiles: {regs.configured_delay_profiles()}"
        )
    if profile_index not in regs.configured_pulse_profiles():
        raise ValueError(
            f"pulse profile {profile_index} is not configured. "
            f"Configured pulse profiles: {regs.configured_pulse_profiles()}"
        )

    regs.activate_delay_profile(profile_index)
    regs.activate_pulse_profile(profile_index)

    # profile_registers[profile - 1][chip] = {address: value}: what a switch to
    # that profile rewrites. The pattern selector follows the delay profile,
    # since every delay slot has its own pattern RAM.
    profile_registers = []
    for profile in sorted(regs.configured_delay_profiles()):
        select = pattern_select_registers(profile)
        profile_registers.append([
            {**{addr: int(value) for addr, value in chip.items()}, **select}
            for chip in regs.get_delay_control_registers(profile)
        ])

    # apodization_registers[profile - 1][chip] = uint32. The firmware swaps
    # these as it cycles profiles, so every caller needs them.
    apodization_registers = [[chip[ADDRESS_APODIZATION] for chip in chips]
                             for chips in profile_registers]

    return {
        "tx_registers": regs,
        "num_transmitters": num_transmitters,
        "num_delay_profiles": n,
        "profile_index": profile_index,
        "execution_order": execution_order,
        "pulse_profile_map": pulse_profile_map,
        "profile_registers": profile_registers,
        "apodization_registers": apodization_registers,
    }
