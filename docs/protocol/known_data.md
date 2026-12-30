# Known MQTT Telemetry and Protocol Specifications

This document defines all known MQTT topics, payloads, decoding formulas, and bitwise structures for the Eurotronic Comet Wi-Fi Thermostat.

---

## 1. Topic Architecture and Credentials

The thermostat communicates over plain-text MQTT (Port `1883`).

- **Credentials** (all values in these documents are made-up placeholders):
  - **Username / Account ID:** 8 hex characters, e.g. `ABCD1234`
  - **Password:** 16 hex characters, e.g. `DEADBEEFCAFEBABE`
  - Both are sent unencrypted in the MQTT `CONNECT` packet. The username is also part of every topic, so treat captured topics as sensitive.
- **Topic Format:**
  - **Telemetry/State (Device to Broker):** `02/[Device_ID]/[MAC_Address]/V/[Topic]`
  - **Commands (Broker to Device):** `02/[Device_ID]/[MAC_Address]/S/[Topic]`

---

## 2. Topic Dictionary & Data Formats

All payloads are hexadecimal or numeric strings prefixed with `#`.

### 2.1 Target Temperature / Off (`A0`)

- **Direction:** Read/Write
- **Format:** 1-Byte Hex
- **Math:** `Decimal / 2 = Temperature (°C)`
- **Special Values:**
  - `#0F` = 15 decimal = 7.5°C (maps to **OFF** in the UI)
  - `#39` = 57 decimal = 28.5°C (maps to **ON** or **HI** in the UI)
- **Limits:** 7.5°C to 28.5°C
- **Examples:**
  - `#2A` = 42 decimal = 21.0°C
  - `#15` = 21 decimal = 10.5°C
- **Note on Schedule Disabling:** Disabling the schedule (e.g. sending `#2000000000` to `S/A3`) causes the device to automatically publish its active target temperature on `V/A0` (e.g., `#24` = 18.0°C).

### 2.2 Current Room Temperature (`A1`)

- **Direction:** Read Only
- **Format:** 1-Byte Hex
- **Math:** `Decimal / 2 = Temperature (°C)`
- **Example:** `#2D` = 45 decimal = 22.5°C

### 2.3 Temperature Calibration Offset (`A2`)

- **Direction:** Read/Write
- **Format:** 1-Byte Hex (Signed 8-bit Two's Complement)
- **Math:** `Two's Complement / 2 = Offset (°C)`
- **Limits:** -5.0°C to +5.0°C (steps of 0.5°C)
- **Examples:**
  - `#00` = 0.0°C
  - `#FE` = -1.0°C (since `FE` is -2, divided by 2 = -1.0)
  - `#02` = +1.0°C (since `02` is 2, divided by 2 = +1.0)

### 2.4 Device Settings Mask (`A3`)

- **Direction:** Read/Write
- **State Format (`V/A3`):** 2-Byte Hex (representing a 16-bit big-endian word `val`)
  - **Bit 8 (`0x0100`):** Auto Summer/Winter Timechange
  - **Bit 9 (`0x0200`):** Rotate Display (180°)
  - **Bit 10 (`0x0400`):** Child Lock (Keylock)
  - **Bit 11 (`0x0800`):** Keylock Plus
  - **Bit 13 (`0x2000`):** Schedule Inactive (Bypass ON / Manual Mode) - `1` = Schedules OFF, `0` = Schedules ON
  - _Note: Bits `0x0080` and `0x0002` in the 16-bit state word are always set to `1` by the device in all observations. They have no corresponding command flags and likely represent read-only hardware status — Wi‑Fi connectivity and/or heating relay state._
- **Command Format (`S/A3`):** 5-Byte Hex string: `[ON_mask][OFF_mask][DELETE_mask]0000`
  - **Byte 1:** Mask of flags to turn ON (e.g. `02` for Rotate ON, `01` for Auto Timechange ON, `20` for Schedule Active OFF / Bypass ON)
  - **Byte 2:** Mask of flags to turn OFF (e.g. `02` for Rotate OFF, `01` for Auto Timechange OFF, `20` for Schedule Active ON / Bypass OFF)
  - **Byte 3:** Mask of data to delete (`20` clears the weekly schedule, `10` triggers a factory reset, see the warning below)
  - **Bytes 4-5:** Padding (always `0000`)
  - **Note on Auto Timechange mapping:** Although Auto Summer/Winter Timechange is represented as Bit 8 (`0x0100`) in state telemetry, its command mask maps to Bit 0 (`0x01`) in the 1-byte command mask fields.
  - **Examples:**
    - Keylock ON: `#0408000000` (ON `04`, OFF `08`)
    - Keylock OFF: `#0004000000` (OFF `04`)
    - Display Rotate ON: `#0200000000`
    - Display Rotate OFF: `#0002000000`
    - Auto Timechange ON: `#0100000000`
    - Auto Timechange OFF: `#0001000000`
    - Heating Schedule ON (Bypass OFF): `#0020000000` (OFF `20`)
    - Heating Schedule OFF (Bypass ON): `#2000000000` (ON `20`)
    - Delete/Clear Schedule: `#0000200000` (DELETE `20`)
    - Keylock Plus ON: `#0804000000` (ON `08`, OFF `04`)
    - Keylock Plus OFF: `#0008000000` (OFF `08`)
    - Factory reset: `#0000100000` (DELETE `10`), followed by `#08000000` on `S/AF`

> **Warning:** The factory reset erases the Wi-Fi and MQTT credentials. The thermostat leaves the network, reboots into access point mode and has to be provisioned again (see [provisioning.md](provisioning.md)).

### 2.5 Device Internal Local Clock (`A4`)

- **Direction:** Read Only
- **Format:** 5-Byte Hex: `#[Minute][Hour][Day][Month][YearShort]`
- **Decoding:** Each byte is a plain hexadecimal integer (not BCD). `YearShort = year - 2000`.
- **Example:** `#0F061E061A` = Minute=`0F` (15), Hour=`06` (6), Day=`1E` (30), Month=`06` (6), Year=`1A` (26) → `2026-06-30 06:15`

### 2.6 Window Open / Ventilation Configuration (`A5`)

- **Direction:** Read/Write
- **Format:** 2-Byte Hex compound string: `#[SensitivityByte][DurationByte]`
- **Sensitivity Options:**
  - `04` = Very Sensitive (High)
  - `08` = Middle (Medium)
  - `0C` = Insensitive (Low)
  - `80` = Off
- **Duration Options:** Hex minutes (`0A` = 10 min to `3C` = 60 min)
- **Examples:**
  - `#0832` = Middle sensitivity, 50 minutes duration
  - `#801E` = Detection OFF, 30 minutes duration

### 2.7 Operating Mode (`BD`)

- **Direction:** Read/Write
- **Format:** 2-Byte Hex
- **Values:**
  - `#0000` = Normal Mode
  - `#0010` = Window Open active
  - `#0006` = Calibration Pending (displays `Ad` on the physical LCD screen indicating valve calibration is required/pending)
  - `#0007` = Valve Calibration Phase (appears briefly on startup before transitioning to `#0006`)
  - `#0040` = Keylock Active (observed when Child Lock/Keylock is enabled)

### 2.8 Battery Level (`A6`)

- **Direction:** Read Only
- **Format:** 1-Byte Hex
- **Math:** Raw hex value = Battery Level (%), capped at 100%.
- **Examples:**
  - `#1E` = 30%
  - `#19` = 25%

### 2.9 WiFi RSSI Signal (`B3`)

- **Direction:** Read Only
- **Format:** Signed decimal ASCII string prefixed with `#`
- **Examples:**
  - `#-63` = -63 dBm
  - `#-52` = -52 dBm

### 2.10 Sync, Refresh & Ack Commands (`AF`)

- **Direction:** Write Only
- **Format:** 4-Byte Hex (Big-Endian representation)
- **Register-to-Bit Mapping:**
  The 32-bit sync payload acts as a bitmask of category flags. Setting a bit to `1` queries and triggers the device to publish the corresponding telemetry topic:

| Register | Description                                                   | Bitmask (32-bit Hex) |
| -------- | ------------------------------------------------------------- | -------------------- |
| **`A0`** | Target Temperature                                            | `#01000000`          |
| **`A1`** | Current Room Temperature                                      | `#02000000`          |
| **`A2`** | Temperature Calibration Offset                                | `#04000000`          |
| **`A3`** | Device Settings Mask                                          | `#08000000`          |
| **`A4`** | Device Internal Local Clock                                   | `#10000000`          |
| **`A5`** | Window open/ventilation configuration                         | `#20000000`          |
| **`A6`** | Battery Level                                                 | `#40000000`          |
| **`A7`** | Holiday Configuration                                         | `#80000000`          |
| **`A8`** | Monday heating schedule                                       | `#00010000`          |
| **`A9`** | Tuesday heating schedule                                      | `#00020000`          |
| **`AA`** | Wednesday heating schedule                                    | `#00040000`          |
| **`AB`** | Thursday heating schedule                                     | `#00080000`          |
| **`AC`** | Friday heating schedule                                       | `#00100000`          |
| **`AD`** | Saturday heating schedule                                     | `#00200000`          |
| **`AE`** | Sunday heating schedule                                       | `#00400000`          |
| **`AF`** | Sync/Ack Heartbeat Status                                     | `#00800000`          |
| **`B0`** | UUID/Cloud account ID                                         | `#00000100`          |
| **`B1`** | Firmware Name string                                          | `#00000200`          |
| **`B2`** | Firmware Version number                                       | `#00000400`          |
| **`B3`** | WiFi RSSI Signal strength                                     | `#00000800`          |
| **`B4`** | Unknown — only `#00000000` observed                           | `#00001000`          |
| **`B5`** | Unknown — always `#FF` observed                               | `#00002000`          |
| **`B6`** | Local IP Config Address                                       | `#00004000`          |
| **`B7`** | WiFi status flag                                              | `#00008000`          |
| **`BA`** | Wi-Fi MAC Address                                             | `#00000004`          |
| **`BB`** | Unknown — always `#00` observed                               | `#00000008`          |
| **`BC`** | Unknown — always `#FF` observed                               | `#00000010`          |
| **`BD`** | Operating Mode                                                | `#00000020`          |
| **`BE`** | Unknown — observed `#FF6400`, `#FF6100`, `#FF6200`, `#FF6300` | `#00000040`          |
| **`BF`** | Wi-Fi AP Security capabilities                                | `#00000080`          |

- **Bitmask Combinations:**
  Multiple category masks can be combined via bitwise OR to query multiple values simultaneously:
  - **Query Target Temp & Operating Mode** (`A0` | `BD`): `0x01000000 | 0x00000020` = `#01000020`
  - **Query Settings Mask & Battery** (`A3` | `A6`): `0x08000000 | 0x40000000` = `#48000000` (this is the legacy force refresh command)
  - **Query All Weekly Schedules Mon–Sun** (`A8` through `AE`): `0x00010000 | 0x00020000 | ... | 0x00400000` = `#007F0000`
  - **Query All Basic Registers** (`A0`–`A7`): `0x01 | 0x02 | 0x04 | 0x08 | 0x10 | 0x20 | 0x40 | 0x80` (first byte) = `#FF000000`
  - **Query Absolutely Everything**:
    - `#FFFFFFFC`: Precise active mask representing all supported hardware registers (excluding nonexistent `B8` and `B9`).
    - `#FFFFFFFF`: Full 32-bit bitmask querying the entire address space. Both commands behave identically in practice.

### 2.11 Holiday Configuration (`A7`)

- **Direction:** Read/Write
- **Format:** 9-Byte Hex compound string: `#[StartHour][StartDay][StartMonth][StartYear][EndHour][EndDay][EndMonth][EndYear][TempByte]`
- **Examples:**
  - Set Holiday from 1 January 2026 12:00 to 15 January 2026 00:00 at 10.5°C: `#0C01011A000F011A15`
  - Delete/Clear Holiday: `#FFFFFFFFFFFFFFFFFF` (9 bytes of `FF`)
- **Note:** This integration always encodes `00` (midnight) for both start and end hours.

### 2.12 Account ID (`B0`)

- **Direction:** Read Only
- **Format:** ASCII string: `U` followed by 12 digits
- **Example:** `#U000000000000` (the only value observed so far)

### 2.13 Firmware Name (`B1`) and Version (`B2`)

- **Direction:** Read Only
- **Format:** Hex-encoded ASCII string
- **Examples:**
  - `B1`: `#436F6D65742057696669205665722E20362E31` → `Comet Wifi Ver. 6.1`
  - `B2`: `#322E372E312E30` → `2.7.1.0`

### 2.14 Local IP Address (`B6`)

- **Direction:** Read Only
- **Format:** 10-Byte Hex. Bytes 2–5 are the IPv4 address, one byte per octet.
- **Example:** `#10C000020F0142190101` → `C0.00.02.0F` = `192.0.2.15`
- **Note:** The first byte (`10`) and the last five bytes (`0142190101`) are not decoded yet.

### 2.15 Wi-Fi MAC Address (`BA`)

- **Direction:** Read Only
- **Format:** ASCII string with colons, lower case
- **Example:** `#00:11:22:33:44:55`
- **Note:** The observed value differs from the MAC address in the topic path. It may be the BSSID of the access point the thermostat is connected to, but this is unconfirmed. Do not publish it: a BSSID can reveal a location.

### 2.16 Wi-Fi AP Security (`BF`)

- **Direction:** Read Only
- **Format:** Hex-encoded ASCII string with the capability flags of the access point
- **Example:** `#5B575041322D50534B2D43434D505D5B4553535D` → `[WPA2-PSK-CCMP][ESS]`

---

## 3. Weekly Heating Schedule (`A8` - `AE`)

The week is split into 7 daily topics.

- **Monday (`A8`)** | **Tuesday (`A9`)** | **Wednesday (`AA`)** | **Thursday (`AB`)** | **Friday (`AC`)** | **Saturday (`AD`)** | **Sunday (`AE`)**

### 3.1 Payload Structure

Payloads consist of concatenated 2-byte setpoint pairs: `[Time Byte][Temp Byte]`.

- **All Days (Mon - Sun):** 9 setpoints maximum (18 bytes / 36 hex characters)
- **Empty Day:** a bare `#` without setpoints

### 3.2 Time Byte Formula

The time tracker uses an absolute 40-minute weekly grid starting from Monday 00:00:
$$\text{Time Byte} = (\text{Day Index} \times 36) + \lfloor\frac{\text{Minutes from Midnight}}{40}\rfloor$$
_Where Monday = 0, Tuesday = 1, Wednesday = 2, Thursday = 3, Friday = 4, Saturday = 5, Sunday = 6._

- **Examples:**
  - **Monday 05:00** (Day 0, 300 min): `(0 * 36) + (300 // 40) = 7` -> `#07` (decodes back to the start of Slot 7, i.e., `04:40`)
  - **Saturday 04:00** (Day 5, 240 min): `(5 * 36) + (240 // 40) = 186` -> `#BA` (decodes back to `04:00`)
  - **Sunday 23:20** (Day 6, 1400 min): `(6 * 36) + (1400 // 40) = 251` -> `#FB` (decodes back to `23:20`)

### 3.3 Temperature Byte & Sub-Slot Encoding

- **Base Temperature:** Target Temp * 2 (lower 6 bits / mask `0x3F`).
- **Sub-Slot Offset (Bits 7–6):** Bits 7–6 (`0b1100_0000` / mask `0xC0`) encode a 2-bit sub-slot value (0–3) representing a 0/10/20/30-minute offset within the 40-minute base slot. This provides 10-minute scheduling resolution.
  - Formula: `sub_slot = (time_minutes % SLOT_DURATION) // 10`
  - Temp byte encoding: `(sub_slot << 6) | int(celsius * 2)`
- **Examples:**
  - `18°C` at 20-min sub-slot: `(2 << 6) | 36 = 128 + 36 = 164` -> `#A4`
  - `20.5°C` at 10-min sub-slot: `(1 << 6) | 41 = 64 + 41 = 105` -> `#69`
  - `28.5°C` at 20-min sub-slot: `(2 << 6) | 57 = 128 + 57 = 185` -> `#B9`
  - `18°C` at 0-min sub-slot (start of slot): `(0 << 6) | 36 = 36` -> `#24`

---

## 4. Time Synchronization Broadcast

Because the redirected device cannot reach Eurotronic's cloud server, the broker must periodically broadcast the current time.

- **Topic:** `02/FFFFFFFF/000000000004/T/B7`
- **Format:** `#YY.MM.DD-HH:MM`
- **Timezone / Offset:** The official server broadcasts time in the **UTC-12** timezone.
- **Example:** At 14:03 German local time (CEST, UTC+2 / 12:03 UTC), the official server publishes `#26.07.15-00:03` (14 hours behind German time / 12 hours behind UTC).

  Four broadcast sub-IDs exist, each carrying the same time in a different UTC offset:
  - `000000000001` — UTC+2 (e.g. `#26.07.15-22:37`)
  - `000000000002` — UTC+1 (e.g. `#26.07.15-21:37`)
  - `000000000003` — UTC-11 (e.g. `#26.07.15-09:37`)
  - `000000000004` — UTC-12 (e.g. `#26.07.15-08:37`)
