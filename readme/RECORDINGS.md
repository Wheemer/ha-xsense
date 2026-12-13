# X-Sense Recordings

## Open Recordings

The **X-Sense Recordings** sidebar and the X-Sense entry in Home Assistant's
Media Browser are available for accounts with supported cameras. Sensor-only
installations do not need them. Recording history depends on the camera and
the playback metadata X-Sense supplies; seeing live video does not guarantee
that SD-card recording history is available.

Select a camera and date, then a recording. Playback uses your Home Assistant
session; do not share signed source URLs or credentials in support reports.

## Timeline and Seeking

- The timeline distinguishes recorded intervals from gaps without recordings.
  Use its **Recorded video** legend rather than relying on color alone.
- Select a recorded time to seek. A time in another available clip opens that
  clip; an empty interval is not continuous video.
- Use the zoom-in and zoom-out controls for precision. Reset zoom returns to
  the full displayed range. The playhead indicates the current playback time.
- Use the player controls for play/pause, sound and fullscreen. A browser may
  require you to press Play before allowing playback.

## Next Clip and Recovery

At the end of a clip, playback continues to the next available clip for the
same camera and selected date. It does not switch cameras or silently move to
another date. Recording gaps remain gaps; the next clip does not fill them.

If playback fails, use the displayed retry control. If a clip is still being
prepared, allow preparation to finish. If it remains unavailable, check the
same recording in the X-Sense app and include the camera model, integration
version and a redacted error excerpt in a report. Do not delete the integration
to repair a single unavailable clip.

## Storage

In the X-Sense integration's recording options:

- **Playback only** is the default. Media is proxied as requested; complete
  recordings are not retained locally.
- **Keep local recordings** retains complete clips under the configured Home
  Assistant media folder. Set age and size limits to fit the available storage.
- Background synchronization is optional and runs in retained mode. It can
  use storage, network traffic and camera battery.
- Local cleanup removes local copies only, not X-Sense SD-card or cloud
  recordings. Ownership is tracked per integration entry so one entry's cleanup
  preserves recordings owned by another entry.

See [Updating](../UPDATING.md), [local MQTT](LOCAL_MQTT.md), and the
[English setup guide](README_en.md). Local MQTT detector transport does not
change camera playback or make cameras local-only.
