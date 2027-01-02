# SBS50 Local MQTT

The integration can provision the SBS50 native MQTT feature from its options
menu. This follows the X-Sense Android app's Home Assistant configuration path.

## Setup

1. Configure a reachable MQTT broker and Home Assistant's MQTT integration with
   discovery enabled. Create a dedicated broker account for the SBS50.
2. Open the X-Sense integration options and choose **Set up SBS50 broker**.
3. Select the base station. The integration uses Home Assistant's existing
   MQTT connection to receive reports and checks the station's saved MQTT
   setting through X-Sense. The broker form is skipped only when MQTT is
   enabled on the station and its saved address and port match Home Assistant's
   broker. When the addresses cannot be compared, confirm whether the SBS50
   already uses the same broker. Use **Change saved broker settings** to
   explicitly reconfigure a station. For provisioning, an
   identifiable LAN IPv4 address and port from Home Assistant's MQTT setup
   are suggested when available. Confirm or enter the endpoint the SBS50
   can reach, and supply the broker login created for the SBS50.
4. After provisioning, wait for the station to confirm it saved the settings. Then check the
   connection status separately in the X-Sense app. Supported detectors should
   appear under Home Assistant's **MQTT** integration after the SBS50 publishes
   discovery messages. Saving the settings does not confirm that the base
   station connected or published data.
5. **Use Local MQTT only for this SBS50** switches supported detectors on
   that station together after the SBS50 reports a broker connection. Until
   then they remain on cloud; retry the station option once it connects.
   Other stations, unsupported
   products, and cameras keep their existing cloud paths. Clear the same
   station setting to return its detectors to cloud.

The APK gates the feature at SBS50 firmware 1.7.0 and SBS0A firmware 1.0.0 (`S2/f.isSupportSbs50Sw`). The firmware implements the
actual publishing, so availability may vary by firmware and device model.
The APK lists SBS50-linked Link+ Pro smoke, CO, combination smoke/CO, and heat
alarms. This is not a local transport for cameras or every X-Sense product.

With the official Mosquitto app, enter the Home Assistant host's LAN IPv4
address and the external port shown for `1883/tcp` in the app's Network
settings (normally `1883`). Do not use the internal `core-mosquitto` hostname
or Home Assistant's generated MQTT login. The SBS50 uses its own broker login.

## Broker account restrictions

Local MQTT messages are not authenticated per device: any broker account
that can publish to the base station's topics can spoof detector state.
Restrict the dedicated base-station account so it can only publish its own
discovery and state topics, and never reuse a Home Assistant administrator
or MQTT administrator login for the base station. With Mosquitto-style
ACLs, grant the hub account write access only to its own node prefix (the
node is `SBS50<station serial>` or `SBS0A<station serial>`, followed by the
detector identifier), for example:

```text
user xsense-sbs50
topic write homeassistant/binary_sensor/SBS50<station serial>/#
topic write homeassistant/binary_sensor/SBS0A<station serial>/#
```

Home Assistant's own broker account only needs to read those topics.
Prefer a TLS listener (normally port `8883`) when the broker and the base
station firmware support it; plaintext port `1883` should only be used on a
trusted LAN or isolated VLAN.

## Cloud and Device Identity

Initial provisioning requires a working X-Sense cloud session. Broker credentials
are sent through that existing authenticated channel to the base station. They
are not saved in this integration's config entry, logged, or prefilled later.

After provisioning, native MQTT messages travel from the base station to the
local broker. A detector set to **Use Local MQTT only** uses the verified local
state below on its existing X-Sense entities. It does not use cloud state or
cloud commands. Cloud-only controls and readings are unavailable for that
detector. Shared station reports may still contain its data; the integration
does not apply that data to the selected detector. Other devices, including
cameras, keep their existing cloud paths.

Local-only detectors load from saved identity information even if the X-Sense
cloud is down at Home Assistant startup. They accept retained state and go
unavailable if Home Assistant loses its broker connection. XS0B-MR, XS01-M,
and XH02-M use their verified detector Online/Offline topic for availability;
XC01-M, XP0A-MR, and SC07-MR use matching connectivity discovery as described below.
Neither a connected broker nor a retained state proves the station is still
publishing. This does not establish what works when the station has no internet.

Native MQTT discovery is owned by Home Assistant's MQTT integration. The existing
cloud entities remain intact, so enabling both can create separate devices and
entities. Existing entity IDs, history, and automations are not migrated.

## Supported Local Models

This table describes this integration's existing X-Sense entities, not every
entity that Home Assistant's MQTT integration may create from native discovery.
All rows require an SBS50 or SBS0A hub and an exact station/child identity match. Completing
the station setup switches supported detectors; enabling the broker outside
this integration does not.

| Model | Local state on existing entities | Local-only availability and replay |
|---|---|---|
| XS0B-MR | Smoke alarm and end of life | Verified Online/Offline topic plus broker connection; retained state is accepted. |
| XS01-M | Smoke alarm and end of life | Verified Online/Offline topic plus broker connection; retained state is accepted. |
| XH02-M | Heat alarm | Verified Online/Offline topic plus broker connection; retained state is accepted. |
| XC01-M | CO alarm using matching SBS50 discovery | Requires matching connectivity discovery and a live online report. Retained active alarms are accepted; retained clears do not clear an alarm. |
| XP0A-MR | Separate smoke and CO channels using matching SBS50 discovery, plus the existing combined alarm | Requires matching connectivity discovery and a live online report. Either active channel raises the combined alarm; both channels must report a live clear while online before it clears. Retained clears are ignored. |
| SC07-MR | Separate smoke and CO channels using matching SBS50 discovery, plus the existing combined alarm | Requires matching SC07-MR smoke, CO, and connectivity discovery. Either active channel raises the combined alarm; both channels must report a live clear while online before it clears. Retained clears are ignored. |

Any paired child on an eligible hub can opt into local-only mode when the APK
would expose Home Assistant MQTT for that device: Link+ and similar models without a
`2nd_capability` shadow use the hub firmware gate; models with capability shadows
(including XCG0A-iA) require `DeviceCapability.ha` plus discovery-backed or fixed-map
transport. The integration mirrors `supportsHaOrFirmware` during coordinator refresh.
Fixed-map, discovery-parser, and registry-backed paths still apply at runtime.

XS0F-PMA (smoke) and XC0C-MR (CO) use this discovery-backed path. They do not
need a hard-coded alarm topic: Home Assistant interprets the station's advertised
topic and payloads. Each requires a matching alarm binary sensor of the correct
device class and a matching connectivity binary sensor. Their discovery bridge
has been tested through Mosquitto with synthetic discovery and state messages;
this is not confirmation that a particular station firmware publishes them.

X-Sense explicitly lists [XC0C-MR as Home Assistant compatible](https://www.x-sense.com/products/xc0c-mr-interconnected-smart-carbon-monoxide-alarm).
For XS0F-PMA, the [Benelux product page](https://xsensepro.nl/product/x-sense-xs0f-pma-rookmelder-230v/)
confirms SBS50 connectivity with the optional RFM2300ZW-B module, but does not
explicitly document Home Assistant compatibility. These manufacturer statements
are separate from the synthetic discovery tests above.

The APK enables the SBS50 Home Assistant setup at firmware 1.7.0 or newer.
That is the setup gate, not a guarantee of publishing for every child model.
Before the first switch, either model stays cloud-backed until its required
discovery entities exist. Once switched, missing local sources make it
unavailable; they do not enable a cloud fallback. Check the station setup,
broker connection, discovery settings and firmware before attributing missing
discovery to a model limitation.

### Discovery-backed Readings and Controls

In local-only mode, existing X-Sense entities can mirror matching native MQTT
temperature, humidity, battery percentage, CO concentration, signal strength,
timestamp, connectivity, low-battery, fault, end-of-life and mute states. A binary
low-battery report is not converted into an invented battery percentage.

Test and mute buttons, alarm volume, alarm tone and alarm-enabled controls are
available only if matching native MQTT controls are advertised. Commands use
Home Assistant's MQTT entities and their advertised command configuration;
number limits, select options and availability come from those entities.
Missing, disabled or ambiguous matches remain unavailable. There is no cloud
command fallback for a local-only device. Unsupported fields, other stations
and cameras keep their existing behavior. Native MQTT discovery must remain
enabled, and the matching MQTT entities must not be disabled.

The separate smoke/CO alarm channels retain the replay protections described
above; the native control bridge does not bypass those protections. Added
readings and controls use Home Assistant's native MQTT retained-state and
availability behavior.

After a broker disconnect or discovery route change, the discovery-backed
models must establish availability again; an old retained online message cannot
make them available. The station can replay retained active state before its
discovery message without losing that active indication. A missing channel is
unknown, not a clear.

With Home Assistant's MQTT integration loaded, the existing XS0B-MR and
XS01-M smoke and end-of-life entities also listen for live SBS50 reports on
the standard discovery prefix. Matching requires the exact station and child
serials. The packet formats are documented in the
[XS0B-MR capture](https://forum.iobroker.net/topic/81775/test-adapter-xsense-x-sense/190)
and the [XS01-M broker report](https://github.com/cschnidr/openhab-xsense-mqtt).
The existing XH02-M heat alarm entity also accepts live reports on the
[documented heat alarm topic](https://github.com/arteck/ioBroker.xsense/blob/b65e18dc830f3a4a5d461d5a9c7aaa6c31b1a224/test/haTopics.test.js).

For XC01-M and XP0A-MR, the integration reads the alarm topics and on/off
payloads from the SBS50's MQTT discovery messages. It checks the exact station
and detector identifier, model, and alarm class. XC01-M uses its existing CO
entity. XP0A-MR keeps its existing combined cloud alarm and adds separate
smoke and CO entities that are unavailable until a live local state is received.
In **Use Local MQTT only** mode, XC01-M and XP0A-MR require a matching,
discovered connectivity binary sensor and a live online report. A broker
connection or retained online report does not make them available. Once
online, a retained active alarm can be displayed, but a retained clear cannot
turn an alarm off. XP0A-MR's combined alarm is on if either channel is on and
off only after both channels report a live clear while online. Otherwise it
is unavailable.
The discovery support has been tested through Mosquitto with synthetic
messages. Confirm your station exposes these channels in native MQTT before
switching; these models' physical MQTT publishing has not been verified.

For detectors not set to local-only, an active cloud indication takes
precedence over a local clear, and a broker disconnect drops the local
reading. Cloud-backed entities still ignore retained local state.

For alarm state (not end of life), a cloud clear can replace a missed local
clear only when the clear report carries a device timestamp newer than the
local alarm receipt. Untimestamped reports and unrelated telemetry do not
clear the local alarm.

Enable debug logging on the X-Sense integration to see local state changes
and cloud clear recovery decisions. For an unmapped model, a redacted device
diagnostics export from Home Assistant's MQTT integration can provide the
discovery and state payloads that X-Sense does not yet subscribe to. Keep the
same replacement identifiers across topics and payloads so they can be matched.
To return a station's supported detectors to cloud behavior, clear
**Use Local MQTT only for this SBS50** in the station options.
That does not disable the shared broker. Disable station publishing in the
X-Sense app if no devices use it. Home Assistant manages its native MQTT
discovery entities separately.

## Protocol Reference

APK 1420: `XsHomeAssistantActivity`, `XsHaBean`, and `Q2/a,b,c,d`.
The desired command uses `appHaParam` on `2nd_haparam`. Saved configuration and
link state are separate reported shadows: `2nd_haparamup` and `2nd_halinkup`.
The command uses station identity, the account user-ID code, string-valued broker
fields, `source=1`, and a UTC `yyyyMMddHHmmss` timestamp.

Automated tests verify this request contract and configuration UI. Physical
SBS50 publishing and broker reconnection have not been validated by these tests.
