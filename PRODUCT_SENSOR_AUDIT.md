# Product Sensor Audit

Scope: sensor and binary-sensor coverage for all 81 model names currently in
`python_xsense/entity_map.py`, compared with X-Sense Android 1.44.1 (7657).
This is a source and protocol-replay audit, not a hardware certification or a
claim that every firmware/account reports every optional field. Commands and
notification preferences are not additional measurements.

## Coverage

The APK's `P1/c0.java` widget factory identifies the shared implementations.
Model aliases are included explicitly in `tests/test_product_sensor_inventory.py`.
Fields remain conditional on actual reports; missing measurements are unknown,
not fabricated zeroes. Raw metadata intentionally kept in diagnostics is listed
in `const.py` rather than duplicated on device pages.

| Family | Models | Readings/state checked |
|---|---|---|
| Listener | SAL51, SAL100 | Activation, alarm, silence, reported battery/signal |
| Hub | SBS10, SBS50, SBS0A | Connectivity, reported alarm/drill state, Wi-Fi diagnostics |
| Gas/CO | XCG0A-iA | Separate gas/CO alarms, CO ppm/peak, low-CO warning, power status |
| Camera | SSC0A, SSC0B | IPC battery, charging, signal, motion, sleep and SD storage health |
| Combo | SC01-MN, SC01-MR, SC06-WX, SC07-MR, SC07-WX, SC07-iA, CB0Z-3S, LP/N-SCA-0A, XP0A-MR, CB0T-3B, LP/R-SCA(VL)-0G, XP0A-iR, CB0T-4B, W/R-SCA(VL)-0G, XP0H-MR, XP0H-iR, XP0J-iA, XP0S-iA, XP0T-iA, XP0V-iA, XP0W-iA, XP0P-MR | Smoke/CO state, CO ppm/peak, silence, life/fault/battery diagnostics |
| Smoke | SD11-MR, SD19-MN, XS0AD-MN, SK0Z-3S, LP/N-SA-0B, XS0X-MN, XP02S-MR, XS01-M, XS01-WX, XS0B-MR, XS03-iWX, XS03-WX, XS0D-MR, XS0B-iR, XS0E-iR, XS0F-PMA, XS0R-iA, XS0AA-iA, XS0AB-iA, XS0AE-iA | Smoke/silence, life/fault/battery diagnostics; reported mains loss and removal on XS0F-PMA |
| CO | XC0C-iA, XC0C-iR, XC0M-iR, XC01-M, XC04-WX, XC0C-MR, XC0M-MR | CO ppm/peak, alarm/silence, life/fault/battery; XC0M-iR chart temperature/humidity |
| Heat | XH02-M | Heat alarm/silence, reported diagnostics; no unverified numeric thermometer |
| Climate | STH0A, STH0B, STH0C, STH51 | Temperature/humidity, range alarms; verified dew point/VPD only on STH0A/B/C |
| Radon | XR0A-iR | Radon, period averages, peak/day count, chart temperature/humidity and statistics |
| Water | SWS0A, SWS0B, SWS51 | Water alarm/silence; SWS0B independent low-temperature alarm/silence, not numeric temperature |
| Door | SDS0A, SES01 | Open/closed, reported alarm/diagnostics |
| Motion | SMS0A, SMS01 | Movement, reported armed state/diagnostics |
| Mailbox | SMA51, SMA0A | Activation/mail notification, alarm/silence, SMA0A schedule state |
| Siren | SDA51 | Activation/alarm/silence and reported diagnostics |
| Light | SPL51, group-L, SSL51, SWL51 | Reported activation/power/USB charge; on/off remains a control |
| Keypad | SKP01, SKP0A | Reported alarm/diagnostics and hub security state, not invented measurements |
| Remote | SKF01 | Reported diagnostics; no invented environmental readings |
| Smart drop | SSD01 | Open/closed and reported diagnostics |

## Corrections

- STH0A/STH0B: request `104013` with house, parent station and child device IDs.
  The app's five-column chart rows include dew point (Celsius) and VPD (kPa),
  in addition to temperature and humidity. Previously no history request supplied
  those extra readings to Home Assistant.
- STH0C: request `104020` with house and station IDs for the same chart format.
  This also recovers temperature/humidity when absent from its shadow.
- Only parse dew point/VPD when their columns are actually reported. STH51's
  older chart and XC0M-iR do not gain unverified derived sensors. XR0A-iR's
  fourth column is radon, never dew point.
- Merge chart values by each channel's sample timestamp. Retain newer reports,
  paginate with the server cursor, retry failed pages, and leave alarms and
  connectivity untouched. Local-MQTT-only children are not cloud-polled.
- Refresh current station state before paired charts. All paired-chart work
  shares one time budget, with a rotating starting child after an exhausted
  budget. A slow chart therefore cannot multiply the timeout across siblings.
  A request already in flight is discarded if its device switches to Local
  MQTT only; local readings do not inherit cloud-history sample metadata.
- Expose an actually reported `faultStatus` through the existing fault binary
  sensor key. The shared APK exception check treats a nonempty nonzero code as
  a fault. Previously that field survived parsing but could not create a cloud
  fault entity. Absence does not imply a fault or a new entity.
- XC0C-MR/XC0M-MR/XC0M-iR use `warnShort OR warnLong` for the app's low-CO
  warning icon (`P1.K/L/M.n`). It is suppressed when the full alarm indicator
  has `alarmStatus=1` and `muteStatus=1`. Expose that state through the existing
  low-CO warning key without copying XCG0A-iA's different rules or changing the
  main alarm. The raw warning codes remain diagnostic metadata.

## Evidence and Validation

- Main observations: `P1/c0` and its per-model widgets, inherited `P1/b0`;
  shared parsing in `com.claybox.iot.ams.thing.V`; exception semantics in
  `com.claybox.iot.module.setting.helper.C2048p.isDeviceException`.
- Climate chart navigation: `S1.f`, `p281v2.h`, `p294w2.j`; activities
  `Sth0aChartActivity` and `Sth0cChartActivity`; requests `p321y4.C4498p`
  and `p321y4.C`; CSV parser `p308x4.b`, units/formatting `p308x4.n`.
- Other chart paths checked: `SBS50STH51ChartActivity`, `Xc0mirChartActivity`,
  `Xr0airChartActivity`, `ChartCoPPMActivity`, `ChartCoPpmWiFiActivity` and
  `Xcg0aiaDataChartDetailActivity`. Historical graph points and alarm thresholds
  are not automatically separate live sensors.
- Cameras use the IPC/ADDX data source (`DemoLiveVideoView` battery/charging and
  signal accessors), not the alarm family's three-level `batInfo` conversion.
- Regression coverage: explicit model inventory, late reports, paired routing,
  independent channel timestamps, missing/invalid columns, zero values, failure
  recovery, Local MQTT-only isolation, camera normalization and all supported
  translation catalogs. Existing alarm, discovery, migration and camera suites
  remain part of the full regression run.

No extra numeric smoke concentration, gas concentration, heat temperature or
water-sensor temperature was added without a verified numeric source. This
does not assert that a future firmware could never provide one.
