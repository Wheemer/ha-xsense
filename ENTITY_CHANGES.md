# X-Sense Entity Changes

This file tracks user-visible entity changes that may affect dashboards, automations, or existing entity lists.

## Current Behavior

- Entities are created from fields reported by X-Sense for the account and device. If X-Sense stops reporting a writable field such as `alarmVol`, the matching Home Assistant control is not created.
- Writable controls are exposed only when the integration has both a reported field and a known write path for that field. Missing fields do not automatically delete an existing LED switch's saved registry record or customizations.
- `CO Level` is a raw X-Sense diagnostic level code. CO concentration values use the ppm sensors such as `CO` and `CO Peak`.

## Recent Changes

### Unreleased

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
