# X-Sense APK Evidence

X-Sense APK reverse-engineering evidence for this integration belongs in:

`references/xsense_apk/`

Use that folder for recovered APK/XAPK files, jadx output, and short evidence notes. Do not rely on `.tmp`, OS temp folders, or disposable Codex work folders for APK evidence.

The local checkout currently excludes `references/` because that folder can contain large research material. If APK evidence notes need to ship in the repo, add the small note files explicitly or mirror the decision in this tracked file.

Before changing APK-sensitive behavior, recover or refresh the APK evidence and compare the implementation against it. APK-sensitive behavior includes camera events, recording playback, AI notifications, WebRTC signaling, and alarm-topic mappings.

## Product support scope

- Add verified device state that is useful in Home Assistant: measurements, actual alarms and warnings, connectivity, and actionable diagnostics. Reported state is not a configuration flag. Keep distinct alarm channels distinct, and do not treat missing telemetry as a clear.
- Reuse existing entity types and keys for equivalent capabilities. Add controls only where the app's target identity, payload, capability gates, safety restrictions, and confirmation behavior are verified for the model. Cloud, local transport, and physical-device verification are separate claims.
- Leave notification preferences, warning configuration, sharing, commissioning, wireless setup, and firmware updates in the app unless explicitly scoped in. Do not remove existing controls on other models as part of applying this policy to new additions.
- For each model, record the APK build and read/write paths, app-only or unverified capabilities, and regression coverage. Test discovery, state transitions, exact command routing, and rejected or unavailable states on supported Home Assistant versions.

### APK 7358 Wi-Fi detectors

- **XS0AE-iA:** House-shadow smoke state, Wi-Fi test and smoke drill, proximity-gated mute, supported voice languages, and night schedule. Settings dispatch in `smali_classes5/S5/a.smali` routes to the shared Wi-Fi language activity and `Xs0eirNightModeActivity`; their command sources are `V5/a.java` and `p021b6/b.java`. Wi-Fi setup, Matter sharing, install guidance, and notification preferences are app-only.
- **XCG0A-iA:** Distinct gas and CO state, CO concentration, device test, distinct gas and CO drills, proximity-gated mute, and night schedule. The low-CO warning is `warnLong` from the shadow parser (`V.java`), not the `warnIsOpen` preference. The home card (`P1/N.java`, `p245s5/m.java`) shows it only online and outside the APK's active-alarm condition. Leave low-CO preference (`104023`/ `104022`) and notification settings in the app.
- **Not established as parity:** XCG0A-iA whole-home linking is a separate app setup workflow, not a mapped Home Assistant control. Data charts, export, and hazard education are not device controls. Neither Wi-Fi model's support implies remote mute where the APK requires phone proximity.

### SBS hub capability matrix (Home Assistant)

| Hub | State shadows | Security alarm panel | Local MQTT provision | SOS trigger path | Hub settings (6) | Paired `XS0AD-MN` night schedule |
|-----|---------------|----------------------|--------------------|------------------|------------------|----------------------------------|
| **SBS10** | `mainpage` / `info_{sn}` | No | No | `sosdown` + `sosStatus` (station buttons) | Volume/tone via `info_{sn}` | No |
| **SBS50** | `2nd_mainpage` / `2nd_info_{sn}` | Yes, with `SDS0A`/`SMS0A`/`SKP0A` child | Yes | `2nd_sosdown` + `sosType` (alarm panel services) | Volumes/LED/tones + lights/groups | Yes (`406002` / `406001`) |
| **SBS0A** | `2nd_mainpage` / `2nd_info_{sn}` | Yes, with `SDS0A`/`SMS0A`/`SKP0A` children (`T.java` / `Y0.java`) | No | `2nd_sosdown` via main SOS (`T.sosSBS50`); alarm panel when security children exist | Six `W3/c.java` controls via `2nd_cfg_{sn}` | Yes (`406002` / `406001`, `D5/b.java`) |


XR0A radon rollups (`day1Value`, `longTermValue`, …) come from `SmokeMainPageShadowBean` on the house/mainpage path in APK 7358, not from `104026` chart pages (`QuerySTHChartResult.ReDataBean` only exposes `dataList`, `lastTime`, `nextToken`). Home Assistant must not merge rollups from chart polling.

Paired second-generation child commands (`2nd_selftest`, `app2ndSelfTest`, mutes, drills) use the **SBS50 or SBS0A** parent interchangeably for routing; legacy RF children on **SBS10** keep `appselftest_{sn}`.

### APK 7358 paired detectors and hub

- **XS0AD-MN:** Paired smoke state, self-test, smoke drill, and alarm volume and tone when reported. The app reuses `Sbs50Xs0bmrAlarmSoundActivity` for alarm audio. Remote mute is restricted to the serial-based exemption; commissioning and app notification preferences are out of scope.
- **XS0AD-MN paired night schedule:** `D5/b.java` uses `406002` (station plus child IDs) and `406001` (station plus one child ID). `E5/g.java` matches the server request ID in the `nightMode` event on the house MQTT topic. The integration additionally binds confirmation to the station and child and ignores retained events.
- **XC0M-MR:** Paired CO state and concentration, self-test, CO drill, and reported alarm volume and tone. The settings handler `p072f5/r.java` targets the child config shadow with both serials. The alarm screen acknowledges rather than silences high CO under its standard-0 guard.
- **SBS0A:** `S1/a.java` reads the second-generation mainpage shadow. `W3/c.java` defines six writable hub controls; `W3/b.java` requires config acceptance and a matching hub report. Do not infer SBS50 security or local MQTT provisioning from the shared second-generation shadow layout.

XR0A radon rollups (`day1Value`, `longTermValue`, …) come from `SmokeMainPageShadowBean` on the house `mainpage` / `2nd_mainpage` path in APK 7358 (`V.parseSmokeMainPageMessage`, `BaseStationBean` merge, chart UI `onMainPageUpdate`), not from `104026` chart pages (`QuerySTHChartResult.ReDataBean` only exposes `dataList`, `lastTime`, `nextToken`). Home Assistant must not merge rollups from chart polling; HTTP and house MQTT `2nd_mainpage` updates use `_parse_get_house_state`.

Local APK evidence:

- Latest audited X-Sense APK: `v1.42.0_20260814`, app code `1420`, package `com.xsense.security`, stored locally as `references/xsense_apk/original/xsense-1420.apk`.
- Its arm64 XAPK is retained as `references/xsense_apk/original/xsense-1420-arm64.xapk`; SHA-256 is `f9a59fc5e05399d8459bea442206840a871ccb22241e0e79ef50411c20508888`.
- The base APK verifies under APK Signature Schemes v2 and v3. Its signer SHA-1 is `b98fda8c560f56e5a802611a0a528eca60b8dbc8`.
- Decompiled JADX output for app code `1420` is stored locally under `references/xsense_apk/decompiled/1420/`.

- Earlier baseline: X-Sense APK `v1.40.0_20260612`, app code `1400`, package `com.xsense.security`, is stored locally as `references/xsense_apk/original/xsense-1400.apk`.
- Decompiled JADX output for app code `1400` is stored locally under `references/xsense_apk/decompiled/1400/`.
- `resources/AndroidManifest.xml` confirms `android:versionCode="1400"` and `android:versionName="v1.40.0_20260612"`.
- `sources/j2/C3839E.java` confirms signed API payload metadata: `appCode=1400`, `appVersion=v1.40.0_20260612`, `clientType=2`.
- `sources/A3/C1233g.java` confirms the decoded Cognito client secret strips the app-code prefix using `String.valueOf(1400).length()`.
- `sources/Q/v.java` confirms the ADDX/VicoHome camera metadata remains `VicoHome`, `com.ai.vicoo`, version code `200700500`, version name `2.7.5`.
- `sources/V1/f.java` is the primary APK device-type helper. At review time, a mechanical comparison of its model strings against `custom_components/xsense/python_xsense/entity_map.py` reported no missing APK helper models. Re-run that comparison whenever the APK is refreshed.
- `sources/com/claybox/iot/ams/thing/V.java` is the main APK shadow parser. The
  similarly named `T.java` is a query wrapper and must not be used as parser
  evidence.

## APK 1420 model-routing audit (2026-10-14)

- The APK's current `sources/V1/f.java` router is fully represented by `custom_components/xsense/python_xsense/entity_map.py`, except for the virtual light group `group-L`.
- The audit added four regional combination-alarm aliases: `CB0T-3B` and `LP/R-SCA(VL)-0G` follow the `XP0A-MR` action path; `CB0T-4B` and `W/R-SCA(VL)-0G` follow `XP0A-iR`.
- `sources/C3/C0281a.java`, `C3/E.java`, and `C3/F.java` group those aliases with the matching canonical model families. Map-completeness, entity-family, and action-matrix tests lock that parity.

## APK 1400 parity recheck (2026-07-19)

- The integration model map exactly matches every model routed by `V1/f.java`, plus the APK light-group pseudo-model `group-L`. Tests now lock both the exact model set and every model's entity family.
- Action auditing distinguishes APK command code, an actual APK UI route to that
  command, the integration's exposed action, and real-hardware confirmation.
  These are not interchangeable forms of evidence.
- For alarm detectors, `self-test` is the individual detector alarm/test command:
  it must sound that detector and produce the corresponding test result. `Fire
  drill` is the separate broader alarm command. Notification preferences and
  physical self-test reports do not prove that a remote self-test command exists.
- `XS01-WX` has a real active-alarm mute route in `F3/C2270O.java`: `appMute`
  on `appmute` or `2nd_appmute`, using the model-specific Wi-Fi thing name and
  `muteType=0`. The reachable alarm UI calls `smokeMute()` and the handler writes
  that shadow, so this is a command rather than a notification preference; the
  integration exposes Mute. APK settings expose a self-test notification
  preference but no reachable remote self-test command, so Test is not exposed.
  Physical self-test and mute reports remain supported.
- `SC06-WX` and `XS0B-iR` retain their APK alarm-mute route but do not expose a remote self-test route in APK 1400. Stale `test` buttons are removed while their physical self-test report sensors remain model-backed.
- `@claybox/events/keyboard/{requestId}` is a temporary PIN-creation confirmation subscription, not a live keypad-code event stream. Runtime SKP0A code events remain sourced from the APK `2nd_safenotice` path.
- Camera ticket fields, signal URL construction, peer/offer/answer ordering, direct `liveUrl`/`url` handling, recording endpoints, and ADDX metadata were rechecked against APK 1400 with no new camera protocol delta found.
- APK camera history uses `/library/newselectlibrary` with `FilterEntry` fields
  `startTimestamp`, `endTimestamp`, `from`, `to`, `serialNumber`, `tags`, and
  `marked` (`F0/InterfaceC2232a.java`, `C/t0.java`, and `U2/p.java`). The
  timestamps are epoch seconds: `F3/C2264I.java` adds
  `TimeUnit.DAYS.toSeconds(1)` to the selected day start. The integration must
  not convert this request to milliseconds.
- The APK requests camera history for a selected day and filters by the exact
  camera serials selected from its device list. The integration uses a bounded
  24-hour initialization window, then advances from the last successful poll
  with a one-minute overlap. Multi-Home camera aliases are tried independently
  when the preferred camera identity returns an empty library response.
- APK 1400 parses both `peak.coPpmPeak` and `peak.radonPeak`, assigning the same
  nested `peak.time` to the matching peak-time field. The integration now
  preserves `radonPeak` and `radonPeakTime` instead of discarding them when it
  flattens the nested object. The raw radon value is Bq/m³; the app only converts
  it for display when the account preference selects pCi/L.
- APK operation `104115` writes the XR0A-iR display preferences with
  `stationId`, `stationSn`, `tempUnit`, and `radonUnit`. Operation `104118`
  writes the paired `minRadon` and `maxRadon` thresholds. The integration now
  exposes those settings only when the required station identity is available.
- APK 7358 supplies XR0A `day1Value`, `day7Value`, `day30Value`, `day90Value`,
  `longTermValue`, and `longTermDay` on the house mainpage shadow (`SmokeMainPageShadowBean`),
  not from operation `104026` (chart history is `dataList` pagination only). The integration
  exposes them as sensors when mainpage state reaches each station via `get_house_state` or
  house MQTT `2nd_mainpage` fan-out.
- Station and child records returned by account/device APIs must be copied into
  each entity's data store. Preserving only identity fields loses server-backed
  settings such as XR0A-iR units and thresholds before any shadow update.
- `Sma0aSettingActivity` exposes `reportInterval` as an 11-value mailbox picker
  (2, 5, 10, 15, 30, 60, 120, 240, 360, 480, or 720 minutes) and writes it as
  `infoDev` through `2nd_cfg_{deviceSn}`. The mailbox main-page path also reports
  `scheduleStatus`; both entities remain payload-gated.
- `Sma0aSettingActivity` and `SBS50MailboxSettingActivity` both toggle
  `mailNotice` through `MailboxDesiredBean`; Home Assistant exposes this as a
  mailbox-only writable switch and removes the former read-only binary sensor.
- `WifiCoSmokePeakDesiredBean` and `TempHumidityClearLogDesiredBean` remain
  unused transport classes in APK 1400: no current activity or presenter calls
  them, so they are not exposed as invented reset/delete buttons.
- The APK SOS path is model-specific: SBS10 sends `sosStatus` to `sosdown`,
  while SBS50 sends `sosType` through its second-generation path. Home Assistant
  routes `trigger_sos` / `cancel_sos` accordingly: SBS10 station buttons,
  `2nd_sosdown` on second-gen hubs (SBS50/SBS0A) through the alarm panel.
- APK 1400 maps `SWS51` to `s1/F.java`, which reads `alarmStatus`, `muteStatus`,
  and `silenceTime`. The dual `waterAlarmStatus`/`waterMuteStatus` and
  `tempAlarmStatus`/`tempMuteStatus` UI in `s1/D.java` belongs to `SWS0B`, as
  shown by `s1/a0.java`. Home Assistant therefore exposes one alarm and one
  silence state for SWS51, while dual water/temperature states remain
  payload-gated for SWS0B.
- `s1/F.java` labels SWS51 as `Silenced` only when `alarmStatus == 1` and
  `muteStatus == 0`. A nonzero `silenceTime` with `muteStatus == 0` is the
  separate `Remind Me Later Enabled` state. When the alarm is clear, neither
  condition is active, regardless of the retained mute code.
- `s1/D.java` and `s1/E.java` label each SWS0B water/temperature alarm as
  `Silenced` for mute code `1` and `Remind Me Later` for code `2`, but only
  while that specific alarm status is active. The mute codes are not
  standalone boolean states.
- APK 1400's `s1/a0.java` model-to-view registry also confirms that `SMS01`
  displays motion against the system security mode rather than a device
  `alarmStatus`. Models `SDA51`, `STH0A`, `STH0B`, `STH0C`, `STH51`, `SWS0B`,
  and `XR0A-iR` expose mute commands without displaying a persistent generic
  `muteStatus` in their selected device views. Generic alarm and silence
  entities for those paths remain payload-gated instead of being manufactured
  from model capability alone.
- Generic detector `alarmStatus` is a coded alarm cause, not a strict boolean.
  APK 1400 treats every positive value as an active alarm and uses values `2`
  and `3` for CO/combined alarm cases. The adapter therefore maps `0` to clear
  and every positive code to active for Home Assistant's binary alarm entity.
- APK 1400's aggregate detector status checks whether `isLifeEnd` equals `1`,
  then checks malfunction and battery state, and otherwise displays `Normal`.
  A supported detector with no `isLifeEnd` field is therefore not at end of
  life; Home Assistant must expose its End-of-Life binary sensor as clear
  instead of unknown. Explicit malformed values remain unknown.
- Detector `muteStatus` is model-specific. APK 1400 handlers `C0876k`,
  `C0877l`, `O`, and `P` present an active alarm as silenced for values `1`,
  `2`, or `3`, while values `4` and above represent an unsilenced alarm. The
  older detector handlers present an active alarm as silenced at value `0` and
  unsilenced at value `1`. The adapter preserves the numeric code; the HA
  entity applies the matching model handler and requires an active alarm.
- Device `activate` is not limited to `0`/`1`: APK 1400 sends `2` in supported
  activation/install flows and treats nonzero activation values as active in
  its device-status path. The adapter therefore maps every positive activation
  code to active instead of exposing code `2` as unknown.
- The adapter mirrors raw `isAlarm` and `isActivate` transport aliases into the
  canonical `alarmStatus` and `activate` fields. Home Assistant exposes only the
  canonical entities and removes stale duplicate Alarm Active/Activated entity
  registry entries.
- A direct `mute` event field can feed the canonical Device Silenced entity
  when it is actually reported. `muteStatus` remains a model-specific APK code
  and is never treated as a generic boolean. SMA0A/SMA51 use it to decide when
  the mailbox mute command is available, so they do not expose a persistent
  Device Silenced entity. SWS51 uses its alarm-aware generic silence entity;
  SWS0B retains its separate alarm-aware water and temperature silence states.

## September 2026 command and lifecycle recheck

- The `modeconfirm` and `safemode` topics have different meanings. In apktool
  output, `smali_classes3/b2/T.smali` dispatches them separately;
  `smali_classes4/f3/L1.smali` checks an active request and nonempty
  `forceReason` to show the bypass prompt. It does not confirm the reported
  security mode. `smali_classes4/A3/a.smali` handles the actual mode result
  and completes the active request without requiring it to equal the requested
  target. Preserve topic provenance through normalization; changing the order
  of two checks on a merged state object is not equivalent to this behavior.
- Camera online status alone does not authorize immediate offer delivery.
  `smali_classes2/com/a4x/player/internal/z.smali` first sets its internal
  device state offline when signaling is not already connected (around line
  11803), then takes the ticket-only startup branch. The matching peer handling
  in `r.smali` supplies the subsequent offer path. Keep the native HA relay's
  matching `PEER_IN` gate and send-after-offer ICE flow. The earlier untracked
  `apk-1400-action-topic-audit.md` recommendation to send immediately based on
  ADDX online status omitted this prerequisite and is superseded.
- `isLifeEnd` is normalized to a boolean in the adapter. Aggregate status must
  test that normalized value, not compare it to the raw transport string "1".
- A combo detector's aggregate alarm does not identify smoke specifically.
  `smali_classes3/S1/l.smali` shows smoke only for codes "1" or "3"; code "2"
  must not be presented as smoke merely because it is an active alarm.

## APK 1400 entity naming policy

Entity IDs and unique IDs remain stable. Display names follow this order:

1. Use the exact APK English UI string when APK 1400 provides one.
2. Use Home Assistant's standard device-class name for standard measurements
   such as temperature, humidity, battery, and carbon monoxide concentration.
3. For payload-backed diagnostic fields that APK 1400 parses but never labels
   on a screen, use a readable form of the APK transport field and keep the
   entity diagnostic. Do not describe that wording as an APK UI label.

Verified APK resource labels used by the integration include:

| Integration concept | APK resource | APK 1400 text |
| --- | --- | --- |
| End-of-life state | `text_end_life` | `End-of-Life` |
| Normal aggregate state | `text_normal` | `Normal` |
| Silenced state | `item_smoke_silencing` | `Device Silenced` |
| Alarm drill | `text_alarm_drill` | `Alarm Drill` |
| Device test | `item_check_self` / `item_smoke_check_self` | `Device Test` |
| CO reading | `text_co_value` | `CO Reading` |
| CO level | `text_co_level` | `CO Level` |
| Peak CO level | `text_co_peak` | `Peak CO Level` |
| Wi-Fi firmware | `item_wifi_firmware_version` | `Wi-Fi Module Firmware Version` |
| IP address | `item_ip_address` | `IP Address` |
| LED control | `item_led_light` | `LED Indicator` |
| LED level | `item_led_settings` | `LED Brightness` |
| Mounting state | `history_title_mounting_bracket_removed` | `Mounting Bracket Removed` |
| Water alarm | `title_leak_water_alarm` | `Water Leak Alarm` |
| Temperature alarm | `text_temp_alarm` | `Temperature Alarm` |
| Device time zone | `tips_bs_timezone` | `Device Time Zone` |
| Data interval | `text_reporting_frequency` | `Data Reporting Interval` |
| Sensor sensitivity | `item_sensitivity` | `Sensor Sensitivity` |
| Detection sensitivity | `detection_sensitivity` | `Detection Sensitivity` |
| Automatic light duration | `text_light_on_time` | `Automatic Light Duration` |
| Temperature range | `text_temp_range` | `Temperature Range` |
| Relative humidity range | `text_humidity_range` | `Relative Humidity Range` |
| Comfort settings | `text_customized_comfort` | `Customize Comfort Levels` |
| Temperature calibration | `text_settings_temp_calibration` | `Temperature calibration settings...` |
| Humidity calibration | `text_settings_humidity_calibration` | `Relative humidity calibration settings...` |
| Radon lower threshold | `title_radon_threshold_min` | `Green Line Threshold` |
| Radon upper threshold | `title_radon_threshold_max` | `Red Line Threshold` |
| Camera wake action | `camera_wake_up` | `Wake up` |
| Camera sleep setting | `sleep_plan` | `Sleep mode` |
| Camera motion detection | `motion_detection` | `Motion Detection` |
| Camera person detection | `detection_pedestrian` | `Person Detection` |
| Camera recording resolution | `video_resolution` | `Recording Resolution` |
| Camera image rotation | `rotate_image` | `Rotate image` |
| Camera anti-flicker setting | `anti_flicker` | `Anti-Flicker` |
| Camera flicker frequency | `flicker_rate` | `Flicker Frequency` |
| Camera motion tracking | `motion_tracking` | `Motion Tracking` |
| Camera mechanical chime | `mechanical_chime_switch` | `Mechanical Chime` |
| Camera alarm duration | `title_alarm_duration` | `Alarm Duration` |

The remaining transport-only diagnostic labels include camera status codes,
firmware status, thumbnail/dormancy timestamps, `smokeEdition`, `checkType`,
`alarmOccur`, `alarmSource`, `reAlarm`, raw report times, and reported device
type/category fields. APK 1400 parses these values but does not provide a
corresponding user-facing label, so they remain clearly diagnostic rather than
being presented as official APK controls.

## APK 7358: XS01-M Drill Duration and Start/Stop

- `p122j3/C3669h.getTimeList` offers exactly 30, 60, 90, 120, 180 and 300
  seconds. `isAlarmDrillDeviceSmoke` includes XS01-M. The SBS50 firmware threshold is 147, using
  `setting/helper/w0.getStationVersion` to remove version dots and v/V.
- The actual XS01-M route is `S1/f.isSbs50Smoke` ->
  `SBS50SmokeRFSettingActivity` -> `C3669h.checkSupportDrillStation`.
  Verified in `apktool-7358/smali_classes5/.../SBS50SmokeRFSettingActivity.smali`
  at the direct `Lj3/h;->checkSupportDrillStation` invocation and its `b4/m0`
  callback. It does NOT call the separate `checkSupportDrill` wrapper that
  checks `BaseStationBean.isFireDrill`. Therefore that station-list field,
  whether missing or false, is not an XS01-M device-action prerequisite.
- `C3669h.checkSupportDrillStation` queries station info when the cached
  firmware does not establish support. The integration refreshes station info
  before rejecting missing/old cached firmware, and rechecks local-only mode
  before sending a start command.
- `main/content/AlarmDrillActivity.w` sets both `stationSN` and `deviceSN` to
  the station serial. It sends string fields `drillTime`, `drill`, `alarmType`,
  `alarmVol=75` and `alarmTone=1`, with location 17 as the unspecified-location
  fallback. Smoke type is 1. This is not a child-addressed siren command.
- `main/content/C1923c.onRightClick` calls `w("1")` for start and `w("0")`
  for the standalone stop. `AlarmDrillingActivity` also changes the drill bean
  to `drill=0` when finishing a running drill. No mute or SOS command is needed.
- `C3669h.setDrill` writes the station's `2nd_firedrill` shadow with
  `shadow=appFireDrill`, account user-ID code and timestamp. The existing
  integration UTC timestamp and signing path are retained.
- `p135k3/C3710e` waits for reported drill notices before showing physical
  start/stop success. Our actions submit the verified commands without
  synthesizing a sounding state or claiming HTTP acceptance proves it rang.
- Rechecked in build 7657: `ams/thing/h0.isAlarmDrill` identifies
  `2nd_firedrillup/update`; `ams/thing/a0.parseAlarmDrill` decodes
  `state.reported` into `AlarmDrillBean`. `C3710e` matches `stationSN` and
  reads `drill=1/0`. Alarm Drill Active uses that runtime report, never
  `BaseStationBean.isFireDrill` capability metadata. It starts unknown on
  a new station record/reload and keeps the existing entity key. Existing
  station shadow wildcard subscriptions already include this report topic.

### Additional SBS50 MQTT Models (APK 7657)

`S1.f.isRfSmoke` includes XS0F-PMA; `isRfCoDevice` includes XC0C-MR.
The Home Assistant setup is station-scoped: `S2.e` writes `2nd_haparam`,
`S2.c` reads `2nd_haparamup`, and `S2.f.isSupportSbs50Sw` gates SBS50
setup at version 170. These paths do not define per-child MQTT alarm topics
or prove that a particular firmware publishes a child's discovery.

Both models already qualify for the integration's capability-based bridge
when native MQTT discovery supplies the exact station/child/model identity,
the appropriate alarm class (smoke or carbon_monoxide), and connectivity.
Synthetic discovery and state tests through Mosquitto exercise this existing
path, including persistence and broker reload; no model-specific payload or
unadvertised control is inferred from the APK's cloud command support.

### XR0A-iR Environmental History (APK 7657)

`Q5.C1191v.invokeSuspend` requests operation `104026` with `houseId`,
`stationId`, `lastTime`, and optional `nextToken`. `Q5.y` follows the returned
cursor pair. `P5.b.handleSource` parses UTC date-key/time rows with temperature
at column 1, humidity at column 2, and radon at column 3. Temperature/humidity
can therefore use the existing independently timestamped environmental merge;
the radon history column must not overwrite the live radon summary or alarm.
This differs from XC0M-iR's operation `104020` despite the shared CSV layout.

For historical statistics, `P5.c.bqmToPciDouble` divides the chart's raw radon
value by 37 only when rendering pCi/L. The chart also converts raw temperature
from Celsius for Fahrenheit display. Imported history therefore uses Celsius,
percent humidity, and Bq/m³ independent of the device's selected display units.
Recorder imports use separate external `xsense:` statistics with hourly
arithmetic mean/min/max; historical rows never enter the live state pipeline.

### Shared Drill Controls (APK 7657)

`j3.h.isAlarmDrillDeviceSmoke`, `isAlarmDrillDeviceCO`, and
`isAlarmDrillDeviceCompound` classify the models documented in
[Alarm Drills](readme/FIRE_DRILL.md). `S1.f.isDeviceXP0AMR` expands the XP0A-MR
family to CB0T-3B and LP/R-SCA(VL)-0G. This is an explicit model list, not an
inference from a product name or entity class.

- XS0B-MR's `Sbs50Xs0bmrSettingActivity` calls `checkSupportDrillStation` and
  opens `AlarmDrillActivity`, as do the XS01-M, XS0D-MR, SD11-MR, XS0AD-MN,
  XP02S-MR, XS0F-PMA, XH02-M, XC01-M, and XP0A-MR settings routes. The shared
  activity's device picker filters the station's devices using the same classifier.
- `AlarmDrillActivity.w` and its smoke/CO selector use alarmType 1/2. Start and
  standalone stop use drill 1/0, the same six durations, station serial in both
  serial fields, volume 75, tone 1, and location fallback 17.
- `j3.h.b` requires version 147 for SBS50 and 100 for SBS0A, with the same
  fresh-info fallback. The device settings route does not require isFireDrill.
- `WiFiAlarmDrillActivity.w` uses the same durations and smoke/CO modes but adds
  deviceType. Its presenter calls `setDrillWiFi` with `deviceType-stationSN`,
  rather than the station thing. It does not perform the SBS50 firmware gate.
  XS0AE-iA reaches this activity through `S5.a`.
- `Xcg0aiaAlarmDrillActivity.w` uses the same duration list, separate gas/CO
  protocol types 3/2, deviceType, and the Wi-Fi presenter for start and stop.

Parameterized actions now share these verified routes rather than checking only
XS01-M. Existing button IDs and default 30-second actions are preserved. Requests
do not synthesize sounding state or bypass Local MQTT only restrictions. These
source traces and regression tests do not constitute physical-device validation.
