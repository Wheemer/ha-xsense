# X-Sense Entity Changes

This file tracks user-visible entity changes that may affect dashboards, automations, or existing entity lists.

## Current Behavior

- Entities are created from fields reported by X-Sense for the account and device. If X-Sense stops reporting a writable field such as `alarmVol`, the matching Home Assistant control is not created.
- Writable controls are exposed only when the integration has both a reported field and a known write path for that field. Missing fields do not automatically delete an existing LED switch's saved registry record or customizations.
- `CO Level` is a raw X-Sense diagnostic level code. CO concentration values use the ppm sensors such as `CO` and `CO Peak`.

## Recent Changes

### 1.8.0

Stable release including the 1.7.19 pre-release line below. **No existing
entity IDs are renamed or removed by this release**; the changes below add
entities, attributes, and repair flows, or change availability/access.

- **Multi-home import:** accounts with more than one X-Sense home choose which
  homes to import during setup, and can change the selection later under
  **Configure → Homes**. Deselected homes stop updating. If devices from a
  deselected home are still in the Home Assistant registry, a fixable repair
  lists them so you can choose to remove them; nothing is deleted until you
  confirm in the repair flow.
- **SBS50/SBS0A hubs** expose the alarm panel, intrusion state, and night
  schedules aligned with the app, with SBS0A second-generation behavior kept
  distinct from SBS50. **SBS10** SOS uses the app's `sosdown` path.
- **Local Home Assistant MQTT** follows the official
  `supportsHaOrFirmware` / `DeviceCapability.ha` capability gates and covers
  all paired hub children on SBS50 and SBS0A (cameras and hubs excluded), so
  local entities may appear for paired children that previously had none.
- **XR0A** house `mainpage` MQTT rollup sensors are added alongside the
  existing environmental history, long-term statistics, and radon entities.
- **Button entities** expose an `xsense_control_unavailable_reason` attribute
  while unavailable, explaining why the control cannot be used right now.
- **Stale camera notification blueprints** are no longer updated
  automatically from GitHub. When an imported copy is out of date, a fixable
  repair asks for confirmation before replacing it with the blueprint bundled
  in the installed integration version; locally modified blueprints are not
  overwritten without that confirmation.
- **Recording playback and thumbnails** require a Home Assistant admin user,
  or a user with read access to the corresponding camera entity. The
  recordings panel itself remains admin-only.

- **Camera and event entities** now follow device connectivity: an offline
  camera or event source becomes unavailable instead of staying available
  with a stale state, and cached camera thumbnails are bounded by age —
  the thumbnail entity exposes `thumbnail_cached_at` / `thumbnail_age_seconds`
  attributes so stale images are visible rather than silent.
- **Alarm panel identity:** the SBS50/SBS0A alarm panel now uses the same
  stable device identity and normalized unique ID format as other entities.
  Existing registry entries are migrated automatically on upgrade (config
  entry migration version 3); no manual re-adding is needed and the legacy
  `{serial}_alarm` unique ID is renamed for you.
- **Force-arm safety:** force-arming from the panel now asks for an explicit
  confirmation, and a pending force-arm prompt expires after 60 seconds
  instead of staying actionable indefinitely.
- **SBS0A local availability** now subscribes to the correct SBS0A local
  MQTT availability topic (previously the SBS50 topic shape was reused), so
  SBS0A paired devices reflect local broker availability correctly.
- **Sign-in errors:** passwords are no longer silently stripped or
  truncated, and accounts that require an additional sign-in challenge
  (MFA or a forced password change) fail with a specific
  "additional sign-in challenge" error instead of a generic auth failure.
- **Lights (SPL51, SSL51, SWL51, and light groups):** X-Sense lights are
  exposed as a **Light Power** switch plus brightness/mode configuration
  (Trigger Brightness, Standby Brightness, and the Light Scene select), not
  as native Home Assistant `light` entities. The X-Sense protocol reports
  no current-output brightness for these devices: the only brightness
  values are the motion-trigger and standby levels (10-100%), which are
  configuration, not the lamp's present brightness. Mapping them onto
  Home Assistant's `light` brightness (0-255, settable while on) would
  misreport state, so a native `light` platform is deliberately not
  provided until the protocol exposes a real brightness state.

### 1.7.19 (pre-release line)

- Multi-home setup and **Configure → Homes** selection (1.7.19-1, fixed for
  existing entries in 1.7.19-2). Legacy entries without stored home IDs
  continue to import every home on the account.
- Local HA MQTT capability gates aligned with the app, all paired SBS50/SBS0A
  hub children supported, and SBS0A broker/discovery nodes added (1.7.19-3).
- SBS10 SOS, SBS50/SBS0A intrusion/alarm panel/night schedules (1.7.19-3).

### 1.7.18

- Cloud temperature, humidity, dew point, VPD, CO and radon measurements become
  unavailable when the device or parent station disconnects and recover their
  cached readings on reconnect. Existing entity IDs are unchanged.
- Test Active, Camera Sleeping, Charging, USB Charge and Mailbox Schedule Active
  also follow cloud connectivity. Diagnostic-only fields do not become entities.
- Battery, Wi-Fi RSSI, SSID, IP address and report time remain readable offline.
  Local MQTT entities retain their native broker/discovery availability.
- Includes the alarm, security and device-health availability changes described
  below for 1.7.18-1, with cached alarm values preserved during disconnects.

### 1.7.18-1

Thanks to [@GilbyDettori](https://github.com/GilbyDettori) for the original
offline-sensor availability fix in
[Jarnsen/ha-xsense-component_test#511](https://github.com/Jarnsen/ha-xsense-component_test/pull/511).

- Cloud alarm, security and device-health states become unavailable after an
  authoritative detector or parent-station disconnect, and recover on reconnect.
  Existing alarm values are retained rather than changed to a false clear state.
- Local MQTT only entities continue to use their broker/discovery availability.
  Cached diagnostic measurements such as battery, Wi-Fi and report time remain
  readable while an individual detector is offline.

### 1.7.17

- STH0A/STH0B/STH0C gain dew point and vapor pressure deficit when reported by
  the app's chart endpoint. STH0C also retrieves chart temperature/humidity.
  Older history cannot replace a newer measurement; missing columns remain unknown.
- Devices reporting `faultStatus` can expose the existing fault binary sensor.
  Existing entity IDs and alarm channels are unchanged.
- XC0C-MR/XC0M-MR/XC0M-iR expose the app's reported low-CO warning state,
  separately from the full CO alarm. Notification preferences remain in the app.
- See [the product sensor audit](PRODUCT_SENSOR_AUDIT.md) for model coverage and
  source evidence. These additions do not imply new Local MQTT capabilities.

### 1.7.4

- XC0M-iR temperature and humidity use the app's chart-data endpoint and the existing sensor entities. Sample timestamps prevent older history from replacing newer readings. Both readings are included in diagnostic exports.
- SBS50 location entities remain discoverable before the first location report, allowing saved entity IDs and customizations to be restored after reinstalling.
- Legacy SBS50 alarm-panel registry restoration respects saved physical identities after cloud route changes. This preserves references and customizations without creating unsupported live security controls.

### 1.4.25.1

- XR0A-iR Wi-Fi radon stations expose the app home-card radon reading (`longTermValue`, Bq/m³), 1/7/30/90-day averages, long-term day count, and peak radon. Battery, Wi-Fi, alarm, and end-of-life entities are created for that station.

### 1.4.18

- Combo smoke/CO detectors such as XP0A-MR are treated as CO-capable devices so CO and CO Level entities are created before late CO payload values arrive.
- Older `co_event_id` registry entries are cleaned up because they are no longer provided as Home Assistant entities.
- SBS50 alarm volume is exposed when X-Sense reports `alarmVol`; it uses the same settings shadow path as alarm tone.
- LED light switches are created only when the device reports `ledLight`. Earlier versions also removed saved LED switch records when that field was absent; automatic removal is no longer performed.
- `CO Level` is marked as diagnostic because it is a raw X-Sense level code, not a ppm concentration sensor.

### 1.4.x

- Device settings that were previously read-only sensors moved to writable Home Assistant controls when X-Sense reports support.
- Alarm tone is exposed separately from alarm volume when X-Sense reports `alarmTone`.
- Alarm volume is exposed only when X-Sense reports `alarmVol`.
