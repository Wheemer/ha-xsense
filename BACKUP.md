# X-Sense Backup

Open **Settings > Devices & services > X-Sense > Configure > Backup**.
Use **Show backup panel** to show or hide **X-Sense Backup** in the sidebar.
The direct link in the configuration form works even when the sidebar entry is hidden.
This setting does not reload X-Sense or change the Recordings panel, camera playback,
recording storage, or device transport.

## Export

Select the account and choose **Export**. Keep the downloaded JSON file private.
It contains device identifiers and relevant automation configurations, which may
contain personal information. It excludes the X-Sense login password and cloud tokens.

The export includes:

- Entity IDs and registry identities; custom names, icons, device-class overrides,
  areas, labels, aliases, categories, user enable/hide choices, and entity options.
- Custom device names, areas, labels, and user enable/disable choices.
- Integration title, preferences, recording options, and Local MQTT selections.
- Effective YAML entity customizations and relevant editable automation configurations.

Physical detector settings remain in X-Sense. This tool does not replay alarm,
mute, test, or device-setting commands. It does not back up recordings, Recorder
history, credentials, dashboards, scripts, or the entire Home Assistant configuration.
Keep a full Home Assistant backup as well.

## Import

On the **same Home Assistant installation**, sign in to X-Sense with the same
account and wait for device/entity discovery to finish. Choose the exported file,
select **Check import**, review the result, and choose **Restore**.
Close other configuration editors while importing.

The importer matches stable registry identities, restores entity IDs and settings,
and rewrites exact internal device/entity registry references in saved automations.
It does not blindly replace text inside templates. Ambiguous identities, occupied
entity IDs, missing entities, changed automations, embedded IDs, or incompatible
system-managed visibility stop the import for review rather than overwriting them.
Acknowledged registry and automation changes are rolled back if a later step fails.
If a request loses its reply, its outcome is uncertain; check the affected setting
before retrying. Restoration is not an atomic Home Assistant transaction.
An interrupted import can be retried; already-remapped automations are recognized.

Disabled automations registered in Home Assistant are included. Related automations
in packages or other non-editable YAML require manual review before export; unrelated
package automations are not included. Keep those source files intact.

YAML customizations remain in Home Assistant when an integration is removed.
The export captures their effective values, and import checks those values against
the original entity IDs. It will stop if they changed; it does not rewrite YAML or
Marketplace storage. Scripts, dashboards and templates containing internal device
IDs need manual review. Entity-ID references work again after those IDs are restored.

## Moving from Jarnsen's repository

Use the upstream version's migration Repair to open its exporter first. Confirm
the export downloaded, and make a full Home Assistant backup **before** removing
the old integration and its Marketplace installation. Keep your automations and
configuration files. Install Wheemer/ha-xsense, sign in with the same account, wait
for discovery, and import the export through X-Sense Backup.

Afterward, verify device names, areas, entity IDs, disabled/hidden entities, Local
MQTT choices, recording options, dashboards, and automation targets. Reload X-Sense
if prompted. This process does not edit Marketplace ownership records.
