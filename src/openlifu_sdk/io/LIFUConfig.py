# SPDX-License-Identifier: Apache-2.0

# Packet Types
from __future__ import annotations

# Packet structure constants
OW_START_BYTE = 0xAA
OW_END_BYTE = 0xDD
ID_COUNTER = 0  # Initializing the ID counter


OW_ACK = 0xE0
OW_NAK = 0xE1
OW_CMD = 0xE2
OW_RESP = 0xE3
OW_DATA = 0xE4
OW_ONE_WIRE = 0xE5
OW_TX7332 = 0xE6
OW_AFE_READ = 0xE7
OW_AFE_SEND = 0xE8
OW_I2C_PASSTHRU = 0xE9
OW_CONTROLLER = 0xEA
OW_POWER = 0xEB
OW_ONEWIRE_RESP = 0xEC
OW_ERROR = 0xEF

OW_SUCCESS = 0x00
# FDA mode refusals, carried in the OW_ERROR reply's reserved byte.
OW_HV_FAULT = 0xF0         # console: HV on refused while an HV rail fault is latched (SR-025)
OW_HV_RANGE = 0xF1         # console: select's rescaled voltage is outside the FDA window
OW_PRESET_BUSY = 0xF2      # TX: trigger running, presets cannot be stored or deleted
OW_PRESET_NO_ROOM = 0xF3   # TX: no preset slots (under a bootloader before 1.1.0-rc.1)
OW_PRESET_SLOT_TAIL = 0xF4 # TX: retired (a preset fits one slot); older images only
OW_PRESET_EMPTY = 0xF5     # TX: nothing stored in the slot
OW_HV_PRESET_CRC = 0xF6    # console: select's settings_crc is not that preset's
OW_HV_NO_PRESET = 0xF7     # console: HV on before any preset was selected
# OW_HV_FDA_REFUSED and OW_FDA_REFUSED share 0xF8: one is the console's, the other the TX's.
OW_HV_FDA_REFUSED = 0xF8   # console: host-set voltage / raw DACs, or select while HV on
OW_FDA_REFUSED = 0xF8      # TX: a user config write in FDA mode, where it is read-only
OW_TEMP_UNKNOWN = 0xF9     # TX: no fresh thermistor reading
OW_TEMP_TOO_HIGH = 0xFA    # TX: above the armed start_C (OW_CTRL_GET_THERMAL_LIMITS)
OW_NO_PRESET = 0xFB        # TX: no preset loaded
OW_UNKNOWN_COMMAND = 0xFC
OW_BAD_CRC = 0xFD
OW_INVALID_PACKET = 0xFE
OW_HV_DATA_ERROR = 0xFE     # console: malformed select (e.g. a sensitivity that is not positive); TX calls 0xFE OW_INVALID_PACKET
# Console firmware names (hv_presets.c / common.h on feature/fda-hv-presets): OW_HV_RANGE = OW_CODE_HV_RANGE,
# OW_HV_PRESET_CRC = OW_CODE_PRESET_CRC, OW_HV_NO_PRESET = OW_CODE_NO_PRESET,
# OW_HV_FDA_REFUSED = OW_CODE_FDA_REFUSED, OW_HV_DATA_ERROR = OW_CODE_DATA_ERROR,
# OW_HV_FAULT = OW_CODE_HV_FAULT (console-fw#43).
OW_UNKNOWN_ERROR = 0xFF

# Global Commands
OW_CMD_PING = 0x00
OW_CMD_PONG = 0x01
OW_CMD_VERSION = 0x02
OW_CMD_ECHO = 0x03
OW_CMD_TOGGLE_LED = 0x04
OW_CMD_HWID = 0x05
OW_CMD_GET_TEMP = 0x06
OW_CMD_GET_AMBIENT = 0x07
OW_CMD_SIGCHK = 0x08  # signature check: the signed header, or bare metal
OW_CMD_ASYNC = 0x09
OW_CMD_USR_CFG = 0x0A
OW_CMD_CLEAR_CONFIG = 0x0B  # Phase 2: chain broadcast to drop stale I2C addresses
OW_CMD_DISCOVERY = 0x0C
OW_CMD_DFU = 0x0D
OW_CMD_NOP = 0x0E
OW_CMD_RESET = 0x0F
# The bootloader's version, as the application reads it (ASCII, e.g. "1.1.0-rc.3",
# at most BL_VERSION_MAX_LEN bytes, no NUL; empty: none found / bare metal).
# addr is the module (transmitter: 0 = master, n = slave over I2C). Firmware
# from before it (console up to 1.3.0-rc.4, transmitter up to 2.1.0-rc.7, the
# field 1.2.6 / 2.0.8) answers OW_ERROR. Not in the FDA command sets.
OW_CMD_BL_VERSION = 0x70
BL_VERSION_MAX_LEN = 32

# Node operating mode reported by OW_CTRL_GET_MODULE_MODE / discovery (Phase 2)
NODE_MODE_UNKNOWN = 0x00
NODE_MODE_APP = 0x01          # module is running application firmware
NODE_MODE_BOOTLOADER = 0x02   # module is in the secure bootloader (I2C DFU)

# Controller Commands
OW_CTRL_SET_SWTRIG = 0x13
OW_CTRL_GET_SWTRIG = 0x14
OW_CTRL_START_SWTRIG = 0x15
OW_CTRL_STOP_SWTRIG = 0x16
OW_CTRL_STATUS_SWTRIG = 0x17
OW_CTRL_GET_MODULE_COUNT = 0x1A
OW_CTRL_GET_MODULE_MODE = 0x1B  # Phase 2: per-module NodeMode (app vs bootloader)
OW_CTRL_ENUMERATE = 0x1C        # Phase 2: re-run clear-config + discovery walk
OW_CTRL_SET_DELAY_PROFILE = 0x1D
OW_CTRL_GET_DELAY_PROFILE = 0x1E
OW_CTRL_SET_PROFILE_CYCLE = 0x1F
# 0x28/0x29: command values must be unique across all packet types (they share
# one command->packet-type map), so these skip the 0x20-0x27 TX7332 block.
OW_CTRL_SET_PATTERN_PROFILE = 0x28
OW_CTRL_GET_PATTERN_PROFILE = 0x29
# 0x2B/0x2E (SR-023): free values beside the TX7332 opcodes 0x2C, 0x2D and
# 0x2F (same uniqueness rule), matching openlifu-transmitter-fw.
OW_CTRL_PAUSE_SWTRIG = 0x2B
OW_CTRL_RESUME_SWTRIG = 0x2E

# FDA and preset modes
OW_PRESET_GET = 0x50
OW_PRESET_LOAD = 0x51
# Preset mode only: storing and deleting presets
OW_PRESET_WRITE = 0x52
OW_PRESET_COMMIT = 0x53
OW_PRESET_DELETE = 0x54
OW_PRESET_CAPACITY = 0x55
# What every module has loaded (16 bytes; TxDevice.get_loaded_preset_state).
OW_PRESET_LOADED = 0x57
# A slot's PRS1 header (320 bytes; TxDevice.get_preset_info).
OW_PRESET_INFO = 0x58

# Thermal limits, start_C / shutoff_C, and the treatment timeout, the third
# limit (transmitter-fw thermal_limits.h): armed by a preset load and kept
# apart from it, so a raw write or an unload leaves them armed. A standard
# image's host may also set or clear them while no sequence runs or is paused;
# like a raw write, that unloads a preset loaded on the master. An FDA_MODE
# image refuses SET and CLEAR (OW_FDA_REFUSED).
OW_CTRL_GET_THERMAL_LIMITS = 0x60
OW_CTRL_SET_THERMAL_LIMITS = 0x61
OW_CTRL_CLEAR_THERMAL_LIMITS = 0x62

# TX7332 Commands
OW_TX7332_STATUS = 0x20
OW_TX7332_ENUM = 0x21
OW_TX7332_WREG = 0x22
OW_TX7332_RREG = 0x23
OW_TX7332_WBLOCK = 0x24
OW_TX7332_VWREG = 0x25
OW_TX7332_VWBLOCK = 0x26
OW_TX7332_RBLOCK = 0x27
OW_TX7332_DEVICE_COUNT = 0x2C
OW_TX7332_DEMO = 0x2D
OW_TX7332_RESET = 0x2F

# Power Commands
OW_POWER_STATUS = 0x30
OW_POWER_SET_HV = 0x31
OW_POWER_GET_HV = 0x32
OW_POWER_HV_ON = 0x33
OW_POWER_HV_OFF = 0x34
OW_POWER_12V_ON = 0x35
OW_POWER_12V_OFF = 0x36
OW_POWER_GET_TEMP1 = 0x37
OW_POWER_GET_TEMP2 = 0x38
OW_POWER_SET_FAN = 0x39
OW_POWER_GET_FAN = 0x3A
OW_POWER_SET_RGB = 0x3B
OW_POWER_GET_RGB = 0x3C
OW_POWER_GET_HVON = 0x3D
OW_POWER_GET_12VON = 0x3E
OW_POWER_SET_DACS = 0x3F
OW_POWER_VMON = 0x40
OW_POWER_RAW_DAC = 0x41
OW_POWER_HV_ENABLE = 0x42
OW_POWER_SET_RGB_FX = 0x43
# The console's presets, indexed like the TX's, read from its preset page
# (page 61, a signed PRS1 package: LIFUPresetPackage). Every build reads them;
# research and bare-metal builds can also write the page (WRITE/COMMIT); the
# FDA (clinical) build refuses that with OW_HV_FDA_REFUSED.
OW_POWER_PRESET_GET = 0x44     # reserved=index
OW_POWER_PRESET_SELECT = 0x45  # reserved=index, data=settings_crc u32 + transmitter sensitivity f32 (LE)
OW_POWER_PRESET_INFO = 0x46    # -> reserved=PRESET_INFO_*, data=the package header (320 B)
OW_POWER_PRESET_WRITE = 0x47   # data=offset u16 + bytes; the first chunk erases the page
OW_POWER_PRESET_COMMIT = 0x48  # data=package length u32 + CRC-32 u32 (LE)
# OW_POWER_PRESET_INFO reply reserved byte
PRESET_INFO_OK = 0x00          # a package whose records all parse
PRESET_INFO_EMPTY = 0x01       # no valid package in the page
PRESET_INFO_NO_PAGE = 0x02     # no preset page: console bootloader before 1.1.0-rc.2

# HV rail monitor (SR-025, console-fw#43 "Host contract"). The latched fault
# cause rides in OW_POWER_GET_HV's reply reserved byte and in byte 1 of the
# OW_POWER_STATUS v1 payload. A select or deselect (FDA) or set_voltage (RUO)
# clears it; HV off does not.
HV_FAULT_NONE = 0       # no fault latched
HV_FAULT_HVP_HIGH = 1   # positive rail above the window
HV_FAULT_HVP_LOW = 2    # positive rail below the window
HV_FAULT_HVM_HIGH = 3   # negative rail magnitude above the window
HV_FAULT_HVM_LOW = 4    # negative rail magnitude below the window
HV_FAULT_ADC_FAIL = 5   # rail read failed
HV_FAULT_NAMES = {
    HV_FAULT_NONE: "NONE",
    HV_FAULT_HVP_HIGH: "HVP_HIGH",
    HV_FAULT_HVP_LOW: "HVP_LOW",
    HV_FAULT_HVM_HIGH: "HVM_HIGH",
    HV_FAULT_HVM_LOW: "HVM_LOW",
    HV_FAULT_ADC_FAIL: "ADC_FAIL",
}
HV_MONITOR_STATUS_VERSION = 1
HV_MONITOR_STATUS_LEN = 36

# OW_POWER_SET_RGB_FX effect ids (payload byte 0 - see firmware common.h)
OW_RGB_FX_STOP = 0
OW_RGB_FX_SOLID = 1
OW_RGB_FX_FADE = 2
OW_RGB_FX_BREATHE = 3
OW_RGB_FX_RAINBOW = 4
OW_RGB_FX_FLASH = 5
OW_RGB_FX_CYCLE = 6
OW_RGB_CYCLE_MAX_COLORS = 8

# ---------------------------------------------------------------------------
# Command sets – used by LIFU to validate commands per component
# ---------------------------------------------------------------------------

GLOBAL_COMMANDS = {
    OW_CMD_PING, OW_CMD_PONG, OW_CMD_VERSION, OW_CMD_ECHO,
    OW_CMD_TOGGLE_LED, OW_CMD_HWID, OW_CMD_GET_TEMP, OW_CMD_GET_AMBIENT,
    OW_CMD_ASYNC, OW_CMD_USR_CFG, OW_CMD_DISCOVERY, OW_CMD_DFU,
    OW_CMD_NOP, OW_CMD_RESET, OW_CMD_SIGCHK, OW_CMD_BL_VERSION,
}

# OW_CMD_SIGCHK reply payload (both firmwares, Core/Inc/common.h): a status
# byte, then for a slot build the signed SBSFU header from the slot start.
SIGCHK_SLOT_IMAGE = 0x00   # data[1:321] is the signed header
SIGCHK_BARE_METAL = 0x01   # no bootloader, so no signed header

TX7332_COMMANDS = {
    OW_TX7332_STATUS, OW_TX7332_ENUM, OW_TX7332_WREG, OW_TX7332_RREG,
    OW_TX7332_WBLOCK, OW_TX7332_VWREG, OW_TX7332_VWBLOCK, OW_TX7332_RBLOCK,
    OW_TX7332_DEVICE_COUNT, OW_TX7332_DEMO, OW_TX7332_RESET,
}

CONTROLLER_COMMANDS = {
    OW_CTRL_SET_SWTRIG, OW_CTRL_GET_SWTRIG, OW_CTRL_START_SWTRIG,
    OW_CTRL_STOP_SWTRIG, OW_CTRL_STATUS_SWTRIG, OW_CTRL_GET_MODULE_COUNT,
    OW_CTRL_PAUSE_SWTRIG, OW_CTRL_RESUME_SWTRIG,
    OW_CTRL_GET_MODULE_MODE, OW_CTRL_ENUMERATE,
    OW_CTRL_SET_PATTERN_PROFILE, OW_CTRL_GET_PATTERN_PROFILE,
    OW_CTRL_SET_DELAY_PROFILE, OW_CTRL_GET_DELAY_PROFILE,
    OW_CTRL_SET_PROFILE_CYCLE,
    OW_PRESET_GET, OW_PRESET_LOAD,
    OW_PRESET_WRITE, OW_PRESET_COMMIT, OW_PRESET_DELETE, OW_PRESET_CAPACITY,
    OW_PRESET_LOADED, OW_PRESET_INFO,
    OW_CTRL_GET_THERMAL_LIMITS, OW_CTRL_SET_THERMAL_LIMITS, OW_CTRL_CLEAR_THERMAL_LIMITS,
}

POWER_COMMANDS = {
    OW_POWER_STATUS, OW_POWER_SET_HV, OW_POWER_GET_HV, OW_POWER_HV_ON,
    OW_POWER_HV_OFF, OW_POWER_12V_ON, OW_POWER_12V_OFF, OW_POWER_GET_TEMP1,
    OW_POWER_GET_TEMP2, OW_POWER_SET_FAN, OW_POWER_GET_FAN, OW_POWER_SET_RGB,
    OW_POWER_GET_RGB, OW_POWER_GET_HVON, OW_POWER_GET_12VON, OW_POWER_SET_DACS,
    OW_POWER_VMON, OW_POWER_RAW_DAC, OW_POWER_HV_ENABLE, OW_POWER_SET_RGB_FX,
    OW_POWER_PRESET_GET, OW_POWER_PRESET_SELECT, OW_POWER_PRESET_INFO,
    OW_POWER_PRESET_WRITE, OW_POWER_PRESET_COMMIT,
}

# FDA subsets: the only commands the FDA components (TxDevice / HVController)
# will put on the wire. LIFUTxDevice / LIFUHVController use the full sets
# above. OW_CMD_USR_CFG carries both read (reserved=0) and write (reserved=1);
# the FDA classes only expose the read. OW_CMD_SIGCHK is a read: the clinical
# app checks the firmware's signing key with it.
GLOBAL_FDA_COMMANDS = {
    OW_CMD_PING, OW_CMD_VERSION, OW_CMD_HWID, OW_CMD_USR_CFG, OW_CMD_SIGCHK,
}

# What the FDA components may send, as packet type -> opcodes. The firmware
# dispatches on the packet type first, so an allowed opcode sent under
# another packet type reaches a different handler than the one whitelisted.
# The (packet type, opcode) pair is therefore what is checked, not the
# opcode alone. These are exactly the sends TxDevice / HVController make.
TX_FDA_PACKETS = {
    OW_CMD: frozenset(GLOBAL_FDA_COMMANDS),
    OW_CONTROLLER: frozenset({
        OW_CMD_GET_TEMP, OW_CMD_GET_AMBIENT,
        OW_CTRL_GET_SWTRIG, OW_CTRL_START_SWTRIG, OW_CTRL_STOP_SWTRIG,
        OW_CTRL_PAUSE_SWTRIG, OW_CTRL_RESUME_SWTRIG,
        OW_CTRL_GET_MODULE_COUNT,
        OW_PRESET_GET, OW_PRESET_LOAD, OW_PRESET_LOADED, OW_PRESET_INFO,
        OW_CTRL_GET_THERMAL_LIMITS,
    }),
    OW_TX7332: frozenset({OW_TX7332_DEVICE_COUNT}),  # get_module_count fallback on older images
}

HV_FDA_PACKETS = {
    OW_CMD: frozenset(GLOBAL_FDA_COMMANDS),
    OW_POWER: frozenset({
        OW_POWER_GET_HV, OW_POWER_HV_ON, OW_POWER_HV_OFF, OW_POWER_GET_HVON,
        OW_POWER_GET_12VON, OW_POWER_GET_TEMP1, OW_POWER_GET_TEMP2,
        OW_POWER_GET_FAN, OW_POWER_VMON, OW_POWER_STATUS,
        OW_POWER_PRESET_GET, OW_POWER_PRESET_SELECT, OW_POWER_PRESET_INFO,
    }),
}

TX_FDA_COMMANDS = set().union(*TX_FDA_PACKETS.values())
HV_FDA_COMMANDS = set().union(*HV_FDA_PACKETS.values())

# Commands the FDA components may only read with (reserved == 0): the user
# config carries the sensitivity calibration that scales the HV, and its
# write is reserved == 1. FDA_MODE firmware refuses that write too
# (OW_FDA_REFUSED); this keeps an FDA host from sending it at all.
# OW_POWER_STATUS (SR-025) is a read with no defined reserved value, so the
# FDA console component sends it with reserved == 0 only.
FDA_READ_ONLY_COMMANDS = frozenset({OW_CMD_USR_CFG, OW_POWER_STATUS})

TRIGGER_MODE_SEQUENCE = 0
TRIGGER_MODE_CONTINUOUS = 1
TRIGGER_MODE_SINGLE = 2

TRIGGER_STATUS_READY = 0
TRIGGER_STATUS_RUNNING = 1
TRIGGER_STATUS_ERROR = 2
TRIGGER_STATUS_NOT_CONFIGURED = 3

OW_VID = 0x0483
OW_CONSOLE_PID = 0x57A0
OW_TRANSMITTER_PID = 0x57AF

# Per-command UART round-trip timeout. Real round trips are sub-millisecond
# for most commands; the generous default is here to absorb Python GIL /
# thread-scheduler jitter when the SDK is driven from a heavily threaded
# host (Qt UI + qasync + telemetry poll thread + sender/reader/monitor
# threads). 1.0 s was historically tight enough that scheduling slop on
# Windows under GUI load occasionally manifested as spurious
# LIFUCommunicationError timeouts; 2.0 s comfortably absorbs that without
# noticeably delaying legitimate failures.
DEFAULT_TIMEOUT = 2.0
USB_POLL_INTERVAL = 0.5     # seconds – USB presence polling in async mode
MAX_DATA_LEN = 4096         # maximum payload bytes (sanity guard)
HW_ID_DATA_LENGTH = 12      # hardware ID is 12 bytes

# Ceiling, in seconds, on waiting for the HV rail to settle once
# turn_hv_on has returned. The timer starts after turn_hv_on, so the
# console's ramp before it answers HV_ON (~4.8 s,
# openlifu-operator-interface#225) does not count against it.
# wait_for_settle returns as soon as the rail settles, so this only bounds
# a rail that does not. Past it, LIFUHVSettleError is raised and:
#   start_sonication - Start is refused, HV turned off (SR-007);
#   load_preset      - the preset is unloaded, HV turned off;
#   set_solution     - (RUO) status is STATUS_ERROR, HV turned off.
# 10 s is a design decision (#121).
SETTLE_TIME_HV_ON = 10
SETTLE_TIME_HV_OFF = 15

TEMPERATURE_DATA_LENGTH = 4  # temperature responses are 4 bytes (float32)

# ---------------------------------------------------------------------------
# LIFU SDK error codes
#
# These stable numeric codes are attached to every :class:`LIFUError`
# raised by the I/O layer so that calling applications can programmatically
# distinguish failure modes (e.g. a timeout vs. a device NAK) without
# string-matching exception messages.
#
# Codes are grouped by tens:
#   10xx – transport / connection errors
#   20xx – device-reported errors (firmware returned OW_ERROR)
#   30xx – protocol / response-parsing errors
#   40xx – higher-level operation failures
# ---------------------------------------------------------------------------

# Transport / connection
LIFU_ERR_NOT_CONNECTED        = 1001  # serial port not open
LIFU_ERR_SEND_FAILED          = 1002  # OS/serial error while transmitting
LIFU_ERR_RESPONSE_TIMEOUT     = 1003  # no response received in time
LIFU_ERR_HARDWARE_IN_USE      = 1004  # another live process owns the hardware interface

# Device-reported
LIFU_ERR_DEVICE_NAK           = 2001  # firmware returned OW_ERROR packet

# Protocol / response parsing
LIFU_ERR_BAD_PAYLOAD_LENGTH   = 3001  # payload length not what we expected
LIFU_ERR_BAD_PAYLOAD_FORMAT   = 3002  # malformed JSON / struct / encoding
LIFU_ERR_EMPTY_RESPONSE       = 3003  # response had no payload when one was required

# Higher-level operations
LIFU_ERR_HV_NOT_SETTLED       = 4001  # HV rail failed to settle in time
LIFU_ERR_MODULE_COUNT_MISMATCH = 4002 # detected modules != requested modules
LIFU_ERR_SOLUTION_INVALID     = 4003  # solution failed safety check
LIFU_ERR_SONICATION_FAILED    = 4004  # start/stop sonication did not complete cleanly
LIFU_ERR_NO_TRIGGER_STATUS = 4005  # sonication trigger status could not be determined after sonication
LIFU_ERR_HV_FAULT             = 4006  # host found an HV rail fault (SR-025): latched, or HV off under a set

LIFU_ERROR_MESSAGES: dict[int, str] = {
    LIFU_ERR_NOT_CONNECTED:        "Device is not connected",
    LIFU_ERR_SEND_FAILED:          "Failed to transmit packet to device",
    LIFU_ERR_RESPONSE_TIMEOUT:     "Timed out waiting for device response",
    LIFU_ERR_HARDWARE_IN_USE:      "Hardware interface is already in use by another process",
    LIFU_ERR_DEVICE_NAK:           "Device returned an error response",
    LIFU_ERR_BAD_PAYLOAD_LENGTH:   "Device response payload has unexpected length",
    LIFU_ERR_BAD_PAYLOAD_FORMAT:   "Device response payload is malformed",
    LIFU_ERR_EMPTY_RESPONSE:       "Device returned an empty response",
    LIFU_ERR_HV_NOT_SETTLED:       "High-voltage rail failed to settle",
    LIFU_ERR_MODULE_COUNT_MISMATCH:"Detected module count does not match requested",
    LIFU_ERR_SOLUTION_INVALID:     "Solution failed safety validation",
    LIFU_ERR_SONICATION_FAILED:    "Sonication start/stop did not complete successfully",
    LIFU_ERR_HV_FAULT:             "The console's HV rail monitor tripped",
}
