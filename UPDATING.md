# Updating X-Sense

## Minimum Home Assistant Version

This fork requires Home Assistant Core 2026.12.2 or newer. Upgrade Home Assistant
before installing this fork on an older Core version.

## Switching from Jarnsen's Repository

The maintained repository is **[Wheemer/ha-xsense](https://github.com/Wheemer/ha-xsense)**.
To move an existing installation and restore its X-Sense settings, entity IDs,
and supported automation references, use the export/import procedure below. Do
not start by removing the old integration: its exporter must run first.

### 1. Export from Jarnsen's integration

1. Update the old integration to a version that includes the **X-Sense Migration**
   exporter (v1.6.9 or newer).
2. Make a full Home Assistant backup.
3. In Home Assistant, open **Settings > System > Repairs** and open the X-Sense
   repository-migration repair. It opens **X-Sense Migration**. If you have more
   than one X-Sense account, select one account at a time.
4. Choose **Export backup**. Confirm that `xsense-backup.json` downloaded, and
   keep it private. Repeat the export for every X-Sense account you use.
5. Keep your automations and YAML/package configuration files. The exporter
   does not include scripts, dashboards, recordings, Recorder history, passwords,
   cloud tokens, or the entire Home Assistant configuration.

### 2. Replace the integration

1. In **Settings > Devices & services**, open each X-Sense integration entry,
   open its menu, and choose **Delete**. Do this only after confirming that the
   export file(s) and full Home Assistant backup are available.
2. In Marketplace (HACS), remove the old
   `Jarnsen/ha-xsense-component_test` integration installation. This removes
   its downloaded files; it is separate from deleting the Home Assistant entry
   in step 1.
3. Add `https://github.com/Wheemer/ha-xsense` as a custom repository of type
   **Integration** using the button below, or enter the address manually:

   [![Open X-Sense in your Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Wheemer&repository=ha-xsense&category=integration)

   The button opens the repository in your own Home Assistant so you can confirm
   adding it. Download the current stable release, then restart Home Assistant.
   Do not leave both repositories managing `custom_components/xsense`.
4. Add **X-Sense Home Security** under **Settings > Devices & services > Add
   integration**. Sign in with the same X-Sense account (the same email address)
   used for the export. Repeat for each exported account and wait for device and
   entity discovery to finish.

### 3. Import into Wheemer/ha-xsense

1. Open the new X-Sense entry's **Configure > Backup** page. Turn on **Show
   backup panel** if you want the X-Sense Backup sidebar item; the configuration
   page link works even when that sidebar item is hidden.
2. In **X-Sense Backup**, choose the matching `xsense-backup.json`, select
   **Check import**, and review the preview. Continue with **Restore backup** only
   when the preview is as expected.
3. Keep the backup file until you have checked device names, areas, entity IDs,
   disabled/hidden entities, Local MQTT choices, recording options, and
   automation targets. The restore screen confirms completion; no Home Assistant
   restart is required for the restore itself.

If installation or restoration fails, stop and use the full Home Assistant
backup to recover rather than repeatedly deleting or re-adding entries. See
[X-Sense Backup](BACKUP.md) for exactly what is and is not exported, import
limitations, and manual-review items.

The migration importer matches devices and entities by stable X-Sense registry
identity and restores supported customizations and automation references. It
does not edit Marketplace ownership records or rewrite arbitrary YAML, scripts,
dashboards, or templates. Review [Entity changes](ENTITY_CHANGES.md) for
release-specific changes.

See the [repository-management documentation](https://hacs.dev/docs/use/repositories/dashboard/)
for the download manager's removal and custom repository controls. Menu wording
may differ between HACS and Marketplace versions.

## Historical aiortc Builds

If you are still using an old `v1.2.6.x` build, update to `v1.3.14` or newer before upgrading Home Assistant Core to 2026.7 or newer.

The old `v1.2.6.x` builds required `aiortc`, which is not compatible with Home Assistant's Python 3.14 runtime. Current releases no longer require `aiortc`.

## HACS Update Information

This integration is installed as a HACS custom repository.

If Home Assistant does not show an update immediately:

1. Open HACS.
2. Select the X-Sense repository.
3. Use the three-dot menu to run **Update information**.
4. Update or redownload the integration.
5. Restart Home Assistant.

## Installing a Pre-release

Pre-release (beta) builds are published as GitHub pre-releases. HACS 2.0 removed
the old "Show beta versions" toggle from the download dialog. To receive a
pre-release you must enable the repository's pre-release **switch entity**:

1. In Home Assistant, go to **Settings → Devices & Services → Entities**.
2. Search for the X-Sense HACS **pre-release** switch. It is disabled by
   default, so enable the entity first, then wait ~30 seconds for it to appear.
3. Turn the switch **on** so HACS includes pre-releases in update checks.
4. Open HACS, select the X-Sense repository, and use the three-dot menu to run
   **Update information**.
5. **Redownload** (or Update) and select the pre-release version, then restart
   Home Assistant.

## Entity Changes

Entity changes that can affect dashboards or automations are tracked in [X-Sense Entity Changes](ENTITY_CHANGES.md).

## Feature Guides

- [SBS50 local MQTT and per-detector transport](readme/LOCAL_MQTT.md)
- [Camera recordings and playback](readme/RECORDINGS.md)
- [SBS50 intrusion events](readme/SBS50_INTRUSION_EVENTS.md)
