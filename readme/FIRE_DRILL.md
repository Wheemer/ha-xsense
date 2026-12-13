# XS01-M Fire Drill

For an XS01-M connected to an SBS50, the existing **Fire drill** button still
starts the default 30-second drill. Two additional Home Assistant actions let
automations request a longer drill or stop one:

```yaml
action: xsense.start_fire_drill
target:
  entity_id: button.replace_with_your_xs01_m_fire_drill
data:
  duration: 120
```

```yaml
action: xsense.stop_fire_drill
target:
  entity_id: button.replace_with_your_xs01_m_fire_drill
```

Replace the example entity ID with your existing XS01-M fire-drill button.
The supported durations are **30, 60, 90, 120, 180 and 300 seconds**, matching
the X-Sense app. The duration is passed with the start command; there is no
persistent detector duration setting and no repeated-alarm loop.

The command is addressed to the **SBS50 station**, just as in the app, and can
sound other compatible linked alarms. Selecting a detector does not isolate
that detector. Warn anyone present before testing.

Start requires SBS50 firmware 1.4.7 or
newer. Cloud access is required; these actions are unavailable for a detector
using **Local MQTT only**. Other models keep their existing button behavior.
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
