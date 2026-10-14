"""Constants for the Eurotronic Comet Wi-Fi integration."""

from datetime import timedelta

DOMAIN = "comet_wifi"

# Shared state keys in hass.data[DOMAIN]
WINDOW_CONFIG_KEY = "window_config"
HOLIDAY_CONFIG_KEY = "holiday_config"

DEFAULT_HOLIDAY_TEMP = 15.0
DEFAULT_HOLIDAY_DAYS = 7

# Topic topology namespaces
NAMESPACE_SET = "S"
NAMESPACE_VALUE = "V"
NAMESPACE_TIME = "T"

# Topic suffix constants
TOPIC_TARGET_TEMP = "A0"
TOPIC_CURRENT_TEMP = "A1"
TOPIC_TEMP_OFFSET = "A2"
TOPIC_SETTINGS_MASK = "A3"
TOPIC_DEVICE_CLOCK = "A4"
TOPIC_WINDOW_CONFIG = "A5"
TOPIC_HARDWARE_CONFIG = "A6"
TOPIC_HOLIDAY_CONFIG = "A7"
TOPIC_SCHEDULE_START = "A8"
TOPIC_SCHEDULE_END = "AE"
TOPIC_SYNC = "AF"
TOPIC_FIRMWARE_NAME = "B1"
TOPIC_FIRMWARE_VERSION = "B2"
TOPIC_RSSI = "B3"
TOPIC_CONNECTION_STATUS = "B4"
TOPIC_LOCAL_IP = "B6"
TOPIC_OPERATING_MODE = "BD"
TOPIC_WIFI_MAC = "BA"
TOPIC_COMM_TEST = "XX"
TOPIC_AP_SECURITY = "BF"

# MQTT discovery and broadcast parameters
DISCOVERY_TOPIC_WILDCARD = f"02/+/+/{NAMESPACE_VALUE}/#"
BROADCAST_MQTT_USERNAME = "FFFFFFFF"
BROADCAST_MAC = "000000000004"
# The device subscribes to 4 broadcast time topics with MACs 1-4.
# The broker must publish the current time to ALL four every 60 seconds.
BROADCAST_TIME_MACS = ["000000000001", "000000000002", "000000000003", "000000000004"]
BROADCAST_TIME_TOPIC_TEMPLATE = f"02/FFFFFFFF/{{mac}}/{NAMESPACE_TIME}/B7"

# Presets matching topic BD
PRESET_NORMAL = "Normal"
PRESET_WINDOW_OPEN = "Window Open"
PRESET_CALIBRATION = "Calibration"

PAYLOAD_PRESET_NORMAL = "#0000"
PAYLOAD_PRESET_WINDOW_OPEN = "#0010"
PAYLOAD_PRESET_CALIBRATION = "#0006"

# Individual Register Sync Bitmasks (AF)
SYNC_MASK_A0 = 0x01000000  # Target Temperature
SYNC_MASK_A1 = 0x02000000  # Current Room Temperature
SYNC_MASK_A2 = 0x04000000  # Temperature Calibration Offset
SYNC_MASK_A3 = 0x08000000  # Device Settings Mask
SYNC_MASK_A4 = 0x10000000  # Device Internal Local Clock
SYNC_MASK_A5 = 0x20000000  # Window Config
SYNC_MASK_A6 = 0x40000000  # Battery Voltage
SYNC_MASK_A7 = 0x80000000  # Holiday Configuration
SYNC_MASK_A8 = 0x00010000  # Monday heating schedule
SYNC_MASK_A9 = 0x00020000  # Tuesday heating schedule
SYNC_MASK_AA = 0x00040000  # Wednesday heating schedule
SYNC_MASK_AB = 0x00080000  # Thursday heating schedule
SYNC_MASK_AC = 0x00100000  # Friday heating schedule
SYNC_MASK_AD = 0x00200000  # Saturday heating schedule
SYNC_MASK_AE = 0x00400000  # Sunday heating schedule
SYNC_MASK_AF = 0x00800000  # Sync/Ack Heartbeat Status
SYNC_MASK_B0 = 0x00000100  # Unknown / Unmapped register
SYNC_MASK_B1 = 0x00000200  # Firmware Name string
SYNC_MASK_B2 = 0x00000400  # Firmware Version number
SYNC_MASK_B3 = 0x00000800  # WiFi RSSI Signal strength
SYNC_MASK_B4 = 0x00001000  # Unknown — only #00000000 observed
SYNC_MASK_B5 = 0x00002000  # Unknown — always #FF in all observations
SYNC_MASK_B6 = 0x00004000  # Local IP Config Address
SYNC_MASK_B7 = (
    0x00008000  # Time sync downlink topic (T/B7) — not a readable sensor register
)
SYNC_MASK_BA = 0x00000004  # Wi-Fi MAC Address
SYNC_MASK_BB = 0x00000008  # Unknown — always #00 in all observations
SYNC_MASK_BC = 0x00000010  # Unknown — always #FF in all observations
SYNC_MASK_BD = 0x00000020  # Operating Mode
SYNC_MASK_BE = 0x00000040  # Unknown — observed #FF6400, #FF6100, #FF6200, #FF6300
SYNC_MASK_BF = 0x00000080  # Wi-Fi AP Security capabilities

# Calculated/combined bitmasks as integers
SYNC_TEMP_MODE = SYNC_MASK_A0 | SYNC_MASK_BD
SYNC_SETTINGS = SYNC_MASK_A3
SYNC_WINDOW_CONFIG = SYNC_MASK_A5
SYNC_OFFSET = SYNC_MASK_A2
SYNC_ALL = (
    SYNC_MASK_A0
    | SYNC_MASK_A1
    | SYNC_MASK_A2
    | SYNC_MASK_A3
    | SYNC_MASK_A4
    | SYNC_MASK_A5
    | SYNC_MASK_A6
    | SYNC_MASK_A7
    | SYNC_MASK_A8
    | SYNC_MASK_A9
    | SYNC_MASK_AA
    | SYNC_MASK_AB
    | SYNC_MASK_AC
    | SYNC_MASK_AD
    | SYNC_MASK_AE
    | SYNC_MASK_AF
    | SYNC_MASK_B0
    | SYNC_MASK_B1
    | SYNC_MASK_B2
    | SYNC_MASK_B3
    | SYNC_MASK_B4
    | SYNC_MASK_B5
    | SYNC_MASK_B6
    | SYNC_MASK_BA
    | SYNC_MASK_BB
    | SYNC_MASK_BC
    | SYNC_MASK_BD
    | SYNC_MASK_BE
    | SYNC_MASK_BF
)

# Time Sync Broadcast — Per-MAC UTC Offsets
# Each Sub-ID topic gets an independent UTC offset (supports fractional hours
# for any timezone, e.g. 5.5 for India, 5.75 for Nepal, 12.75 for Chatham).
DEFAULT_MAC_OFFSETS: dict[str, float] = {
    "000000000001": 2.0,  # CEST (UTC+2) — German local time
    "000000000002": 1.0,  # BST (UTC+1)
    "000000000003": -11.0,  # UTC-11
    "000000000004": -12.0,  # IDLW (UTC-12) — device subscribes here
}

# Weekly Heating Schedule calculations
#
# Protocol encoding (per register A8..AE, one register per weekday Mon-Sun):
#   Each setpoint occupies 2 bytes: [slot_byte][temp_byte]
#   Only setpoints with a temperature assigned are included; empty days send bare '#'.
#
#   slot_byte  = day_of_week * SLOTS_PER_DAY + time_minutes // SLOT_DURATION_MINUTES
#                where Monday=0 … Sunday=6
#
#   temp_byte  = (sub_slot_bits << 6) | int(celsius * 2)
#                sub_slot_bits = (time_minutes % SLOT_DURATION_MINUTES) // SUB_SLOT_MINUTES
#                encodes the remaining 0/10/20/30-minute offset as 2 bits (0b00..0b11)
#
# Example: Tuesday 10:20 20.5 °C
#   slot_byte = 1*36 + (620//40) = 36+15 = 51 = 0x33
#   sub_slot  = (620%40)//10 = 2  → bits = 0b10 → 0x80
#   temp_byte = 0x80 | (41) = 0x80 | 0x29 = 0xA9
DAYS_OF_WEEK = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]
SCHEDULE_TOPICS = ["A8", "A9", "AA", "AB", "AC", "AD", "AE"]
MAX_SCHEDULE_SETPOINTS_PER_DAY = 9
SLOTS_PER_DAY = 36  # time slots per day (24*60 / 40 = 36)
SLOT_DURATION_MINUTES = 40  # duration of each base slot in minutes
SUB_SLOT_MINUTES = 10  # resolution of the sub-slot offset in minutes
SUB_SLOT_SHIFT = 6  # bit position of the 2-bit sub-slot field in temp_byte
TEMP_BYTE_SUB_SLOT_MASK = 0b1100_0000  # bits 7:6 carry the sub-slot offset
TEMP_BYTE_VALUE_MASK = 0b0011_1111  # bits 5:0 carry the raw temperature value

# Settings bits mappings for A3 (16-bit big-endian telemetry)
BIT_TIMECHANGE = 0b0000_0001_0000_0000  # Bit 8 in state (0x0100)
BIT_ROTATE = 0b0000_0010_0000_0000  # Bit 9 in state (0x0200)
BIT_LOCK = 0b0000_0100_0000_0000  # Bit 10 in state (0x0400)
BIT_LOCK_PLUS = 0b0000_1000_0000_0000  # Bit 11 in state (0x0800)
BIT_SCHEDULE = 0b0010_0000_0000_0000  # Bit 13 in state (0x2000)

# Settings commands mask byte positions (command format payload)
CMD_BIT_TIMECHANGE = 0b0000_0001  # Bit 0 (0x01)
CMD_BIT_ROTATE = 0b0000_0010  # Bit 1 (0x02)
CMD_BIT_LOCK = 0b0000_0100  # Bit 2 (0x04)
CMD_BIT_LOCK_PLUS = 0b0000_1000  # Bit 3 (0x08)
CMD_BIT_SCHEDULE = 0b0010_0000  # Bit 5 (0x20)

# Settings Command Payloads
PAYLOAD_LOCK_ON = "#0408000000"
PAYLOAD_LOCK_OFF = "#0004000000"
PAYLOAD_LOCK_PLUS_ON = "#0804000000"
PAYLOAD_LOCK_PLUS_OFF = "#0008000000"
PAYLOAD_ROTATE_ON = "#0200000000"
PAYLOAD_ROTATE_OFF = "#0002000000"
PAYLOAD_TIMECHANGE_ON = "#0100000000"
PAYLOAD_TIMECHANGE_OFF = "#0001000000"
PAYLOAD_SCHEDULE_ON = "#0020000000"
PAYLOAD_SCHEDULE_OFF = "#2000000000"
PAYLOAD_CLEAR_HOLIDAY = "#FFFFFFFFFFFFFFFFFF"

# Factory Reset / Deprovisioning Payload (A3 command mask)
# Byte 2 (0x10) triggers a full base configuration purge on the device.
# Must be followed by a SYNC_MASK_A3 publish to AF to trigger the
# unpairing sequence and factory reset.
PAYLOAD_DEPROVISION = "#0000100000"

# Operating Mode / Status Flags (BD) Bitmask Values
VAL_MODE_NORMAL = 0x0000
VAL_MODE_WINDOW_OPEN = 0x0010
VAL_MODE_CALIBRATION_BITS = 0x0007  # Mask for all calibration-related bits (0, 1, 2)
VAL_MODE_KEYLOCK_ACTIVE = 0x0040

# Window Detection Sensitivity Config Options
SENSITIVITY_VERY_SENSITIVE = "04"
SENSITIVITY_MIDDLE = "08"
SENSITIVITY_INSENSITIVE = "0C"
SENSITIVITY_OFF = "80"

SENSITIVITY_OPTIONS = ["very_sensitive", "middle", "insensitive", "off"]
SENSITIVITY_MAP = {
    SENSITIVITY_VERY_SENSITIVE: "very_sensitive",
    SENSITIVITY_MIDDLE: "middle",
    SENSITIVITY_INSENSITIVE: "insensitive",
    SENSITIVITY_OFF: "off",
}
REVERSE_SENSITIVITY_MAP = {v: k for k, v in SENSITIVITY_MAP.items()}
DEFAULT_SENSITIVITY = "middle"
DEFAULT_WINDOW_DURATION = 30

# Physical Device Limits & Range Constants
MIN_TEMP = 7.5
MAX_TEMP = 28.5
DEFAULT_TARGET_TEMP = 20.0
TARGET_TEMP_STEP = 0.5

MIN_TEMP_OFFSET = -5.0
MAX_TEMP_OFFSET = 5.0
STEP_TEMP_OFFSET = 0.5

MIN_WINDOW_DURATION = 10.0
MAX_WINDOW_DURATION = 60.0
STEP_WINDOW_DURATION = 1.0

# Connectivity & Device Tracker Configuration
OFFLINE_TIMEOUT = timedelta(hours=12)
OFFLINE_CHECK_INTERVAL = timedelta(minutes=15)

# Shared protocol hardening (additive only)
SUFFIX_REGEX: str = r"^[A-F0-9]{2}$"
MAX_SCHEDULE_HEX_LEN: int = 36
MIN_HOLIDAY_TEMP: float = 7.5
MAX_HOLIDAY_TEMP: float = 28.5
SYNC_MASK_HOLIDAY: int = SYNC_MASK_A7
TOPIC_SUFFIX_ALLOWLIST: frozenset[str] = frozenset(
    [
        "A0",
        "A1",
        "A2",
        "A3",
        "A4",
        "A5",
        "A6",
        "A7",
        "A8",
        "A9",
        "AA",
        "AB",
        "AC",
        "AD",
        "AE",
        "AF",
        "B1",
        "B2",
        "B3",
        "B4",
        "B6",
        "BA",
        "BD",
        "BF",
        "XX",
    ]
)
