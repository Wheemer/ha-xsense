# Alarm Drills

The existing **Alarm drill** button starts the default 30-second drill. The
**Start fire drill** and **Stop fire drill** actions also support the verified
models below. Their action IDs remain unchanged for existing automations.

| Route | Models | Alarm types |
| --- | --- | --- |
| SBS50 / SBS0A smoke and heat | XS01-M, XS0B-MR, XS0D-MR, SD11-MR, SD19-MN, XS0AD-MN, XS0X-MN, SK0Z-3S, LP/N-SA-0B, XP02S-MR, XS0F-PMA, XH02-M | Smoke drill |
| SBS50 / SBS0A CO | XC01-M, XC0C-MR, XC0M-MR | CO drill |
| SBS50 / SBS0A combination | XP0A-MR, CB0T-3B, LP/R-SCA(VL)-0G, XP0H-MR, SC01-MN, CB0Z-3S, LP/N-SCA-0A, SC01-MR, XP0P-MR, SC07-MR | Smoke or CO drill |
| Wi-Fi smoke | XS0R-iA, XS0AA-iA, XS0AB-iA, XS0AE-iA | Smoke drill |
| Wi-Fi combination | SC07-iA, XP0J-iA, XP0S-iA, XP0T-iA, XP0V-iA, XP0W-iA | Smoke or CO drill |
| Wi-Fi gas/CO | XCG0A-iA | Gas or CO drill, using its existing Gas alarm drill or Carbon monoxide alarm drill button |

Station-connected models must be paired with a compatible station. This does not
add support for pairing a model with hardware the X-Sense app does not support.
For example, start a two-minute smoke drill:

```yaml
action: xsense.start_fire_drill
target:
  entity_id: button.replace_with_your_alarm_drill
data:
  duration: 120
```

```yaml
action: xsense.stop_fire_drill
target:
  entity_id: button.replace_with_your_alarm_drill
```

Replace the example entity ID with your detector's existing drill button.
The supported durations are **30, 60, 90, 120, 180 and 300 seconds**, matching
the X-Sense app. The duration is passed with the start command; there is no
persistent detector duration setting and no repeated-alarm loop.

For combination detectors, select **Alarm type** in the action editor or add
`alarm_type: co` to request a CO drill; `alarm_type: smoke` selects smoke.
For XCG0A-iA, use `gas` or `co`, or omit the option to use the selected button's
type. Without this option, smoke-only and combination buttons keep their existing
smoke default, CO detectors use CO, and gas/CO buttons use their own channel.
Unsupported types are rejected before sending a command. The optional alarm type
is also accepted by **Stop fire drill**, so a combination detector's CO drill can
be stopped with the same selection.

For station-connected detectors, the command is addressed to the **base station**,
just as in the app, and can sound other compatible linked alarms. Selecting a
detector does not isolate that detector. Wi-Fi models use their own device thing
and include their model in the command; they do not broadcast through an SBS50.
Warn anyone present before testing.

Station drills require SBS50 firmware **1.4.7** or newer, or SBS0A firmware
**1.0.0** or newer. That station firmware requirement does not apply to Wi-Fi
drills. Cloud access is required; these actions are unavailable for a detector
using **Local MQTT only**.
If cached firmware information is missing or older than that threshold, start
checks fresh station information before deciding whether the drill is supported.

These actions submit commands. They do not synthesize an active alarm or claim
that the physical alarms sounded merely because a cloud request succeeded.
**Alarm Drill Active** follows the station's reported start/stop state. It is
unknown after a reload until a valid report arrives; advertising drill support
does not turn it on. A successful start or stop request alone does not change it.
Stop can be requested without first starting a drill in Home Assistant, as the
app also provides a standalone stop command. It is not a replacement for muting
an actual smoke alarm or a reason to disregard a safety alarm.
