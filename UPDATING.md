# Updating X-Sense

## Minimum Home Assistant Version

This fork requires Home Assistant Core 2026.12.2 or newer. Upgrade Home Assistant
before installing this fork on an older Core version.

## Switching from Jarnsen's Repository

The maintained repository is **[Wheemer/ha-xsense](https://github.com/Wheemer/ha-xsense)**.
Export/import is not needed if there are no customizations to preserve.
Use it only if you want supported settings, device/entity customizations or
automation references restored after deleting the old Home Assistant setup.
Choose the matching path below. Make a full Home Assistant backup before either
path; that precaution is separate from the optional X-Sense export/import.

Marketplace cannot uninstall X-Sense while its Home Assistant setup is still
configured. **Delete and uninstall** removes the setup, devices and entities as
well as the installed package. Switching repositories through this workflow
requires adding X-Sense again; it does not preserve the old entry in place.

### Check dependent helpers before uninstalling

Home Assistant can delete a Statistics helper when its source entity is removed.
This also applies when **Delete and uninstall** removes the helper's X-Sense
source. X-Sense Backup does not export or restore Statistics helper config
entries. Restoring the original X-Sense entity ID does not recreate a deleted
helper.

Before uninstalling, make a full Home Assistant backup and separately record
each affected helper's settings and entity ID so it can be recreated. Check
automations and dashboards that use those helpers after migration. This warning
applies to both paths below, even if the X-Sense entities have no customizations.

### If you have not customized X-Sense

No export/import is needed for this path. Uninstall the old setup, install this
repository and sign in again as described below.

1. Make a full Home Assistant backup. If you need existing settings, entity IDs,
   device customizations or automation references preserved, use the customized
   setup path below instead.
2. In Marketplace, open the old `Jarnsen/ha-xsense-component_test` repository's
   page and choose **Uninstall** from its three-dot menu. Review the listed
   X-Sense setups and choose **Delete and uninstall**. This deletes their
   Home Assistant devices and entities; it does not remove devices from your
   X-Sense cloud account.
3. Add `https://github.com/Wheemer/ha-xsense` using the button below, or use
   **Settings > Marketplace > Add from link**. Select **Integration** if asked:

   [![Open X-Sense in your Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Wheemer&repository=ha-xsense&category=integration)

4. Install the current Wheemer/ha-xsense release and restart Home Assistant.
5. In **Settings > Devices & services > Add integration**, add **X-Sense Home
   Security** with the same X-Sense account. Wait for discovery and check the
   devices and entities. This creates a new Home Assistant setup; the old
   registry IDs and customizations are not preserved automatically.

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
4. Only after exporting every account, open the old Jarnsen repository's page
   in Marketplace and choose **Uninstall**, then **Delete and uninstall**.
   This removes the old X-Sense setups, devices and entities. Alternatively,
   delete each old X-Sense entry under **Settings > Devices & services** first,
   then uninstall its package in Marketplace.
5. Add Wheemer/ha-xsense from the Marketplace using the button above, install
   the current release, and restart Home Assistant. Add **X-Sense Home Security**
   again with the same X-Sense account email and wait for discovery to finish.
6. Fully reload the Home Assistant browser page. Open the new account entry's
   **Configure > Backup** and enable **Show backup panel**, then save. Open
   **X-Sense Backup** from the sidebar, or use the direct link in that form.
   The Configure form controls panel visibility; it is not the import page.
7. In **X-Sense Backup**, choose the matching JSON, select **Check import**,
   review the preview, and choose **Restore backup**.

Keep the backup file until you have checked device names, areas, entity IDs,
disabled/hidden entities, Local MQTT choices, recording options, and automation
targets. The restore itself does not require a Home Assistant restart.

After the installation restart, fully reload the Home Assistant page in your
browser before opening Configure. A browser left open during the repository
change can retain old options labels and show no Backup label even though
Backup is installed. See [missing Backup menu](BACKUP.md#if-backup-is-missing-from-configure).

If installation or restoration fails, stop and use the full Home Assistant
backup to recover rather than repeatedly deleting or re-adding entries. See
[X-Sense Backup](BACKUP.md) for exactly what is and is not exported, import
limitations, and manual-review items.

The migration importer matches devices and entities by stable X-Sense registry
identity and restores supported customizations and automation references. It
does not edit Marketplace ownership records or rewrite arbitrary YAML, scripts,
dashboards, or templates. Review [Entity changes](ENTITY_CHANGES.md) for
release-specific changes.

See [Marketplace's uninstall documentation](https://www.home-assistant.io/integrations/marketplace/#uninstalling-a-repository)
for the setup-deletion requirement. Older HACS package-removal instructions do
not describe the current Marketplace workflow.

## Historical aiortc Builds

If you are still using an old `v1.2.6.x` build, update to `v1.3.14` or newer before upgrading Home Assistant Core to 2026.7 or newer.

The old `v1.2.6.x` builds required `aiortc`, which is not compatible with Home Assistant's Python 3.14 runtime. Current releases no longer require `aiortc`.

## Marketplace Updates

Marketplace checks installed repositories for updates automatically. Open
**Settings > Updates**, select the X-Sense update, install it and restart Home
Assistant. The repository page is under **Settings > Marketplace**.

To choose an available version explicitly, open the repository page and select
**Install another version** from its three-dot menu. Select the version and
install it, then restart Home Assistant. To roll back an update, restore your
Home Assistant backup instead of installing older code over a newer setup.

## Installing a Pre-release

Pre-release builds are published as GitHub pre-releases. Marketplace offers
stable releases by default.

1. Open **Settings > Devices & services > Marketplace** and the X-Sense
   repository's device page.
2. Find its **Pre-release** switch entity. If disabled, enable the entity first,
   then turn the switch **on**.
3. Open the X-Sense repository under **Settings > Marketplace** and choose
   **Install another version** from its three-dot menu.
4. Select the desired pre-release, install it and restart Home Assistant.

## Entity Changes

Entity changes that can affect dashboards or automations are tracked in [X-Sense Entity Changes](ENTITY_CHANGES.md).

## Feature Guides

- [SBS50 local MQTT and station-wide transport selection](readme/LOCAL_MQTT.md)
- [Camera recordings and playback](readme/RECORDINGS.md)
- [SBS50 intrusion events](readme/SBS50_INTRUSION_EVENTS.md)
