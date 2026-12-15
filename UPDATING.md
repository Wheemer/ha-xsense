# Updating X-Sense

## Minimum Home Assistant Version

This fork requires Home Assistant Core 2026.12.2 or newer. Upgrade Home Assistant
before installing this fork on an older Core version.

## Switching from Jarnsen's Repository

The maintained repository is **[Wheemer/ha-xsense](https://github.com/Wheemer/ha-xsense)**.
Choose the path that matches your setup. Having cameras alone does not require
export/import. It is needed only if you customized X-Sense and want supported
customizations restored after deleting its Home Assistant config entry. If you
have not customized X-Sense, no export/import is needed. Recording files and media caches are stored
separately on disk and are not part of the export; switching the HACS package
does not delete them. If you delete the config entry, the new entry rebuilds its
recording index; the export does not restore that index or guarantee that every
existing cached clip is reattached. A full Home Assistant backup is still prudent.

### If you have not customized X-Sense

1. In HACS/Marketplace, remove the old `Jarnsen/ha-xsense-component_test`
   repository's downloaded X-Sense package. Do **not** delete the X-Sense entry
   under **Settings > Devices & services**.
2. Add `https://github.com/Wheemer/ha-xsense` as a custom repository of type
   **Integration** using the button below, or enter the address manually:

   [![Open X-Sense in your Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Wheemer&repository=ha-xsense&category=integration)

3. Download the current Wheemer/ha-xsense release and restart Home Assistant.
   Keep the existing X-Sense config entry; its account, options and entity
   registry remain attached to that entry. Check that devices and entities load.

### If you customized X-Sense

Examples include changed integration options, custom entity/device names, areas,
labels, disabled/hidden entities, YAML customizations, and automations that refer
to X-Sense devices or entities. Use the full export/import workflow to preserve
the supported parts of those changes.

1. Update Jarnsen's integration to v1.6.9 or newer. Make a full Home Assistant
   backup.
2. In **Settings > System > Repairs**, open **Move X-Sense to its new repository**.
   In **X-Sense Migration**, select each account and choose **Export backup**.
   Confirm `xsense-backup.json` downloaded; keep it private. Repeat per account.
3. Keep your automations and YAML/package configuration files. The export does
   not contain scripts, dashboards, recordings, Recorder history, passwords,
   cloud tokens, or the entire Home Assistant configuration.
4. Only after exporting, delete each old X-Sense entry under **Settings > Devices
   & services**, then remove the old Jarnsen X-Sense package from HACS.
5. Add Wheemer/ha-xsense from the Marketplace using the button above, download
   the current release, and restart Home Assistant. Add **X-Sense Home Security**
   again with the same X-Sense account email and wait for discovery to finish.
6. Open the new entry's **Configure > Backup**, choose the matching JSON, select
   **Check import**, review the preview, and choose **Restore backup**.

Keep the backup file until you have checked device names, areas, entity IDs,
disabled/hidden entities, Local MQTT choices, recording options, and automation
targets. The restore itself does not require a Home Assistant restart.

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
