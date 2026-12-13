# Updating X-Sense

## Minimum Home Assistant Version

This fork requires Home Assistant Core 2026.12.2 or newer. Upgrade Home Assistant
before installing this fork on an older Core version.

## Switching from Jarnsen's Repository

The maintained repository is **[Wheemer/ha-xsense](https://github.com/Wheemer/ha-xsense)**.
The integration domain remains `xsense`. Changing the download source does not
require deleting the integration or creating another entry.

1. Make a Home Assistant backup before changing the installation.
2. In Marketplace (HACS), remove the old
   `Jarnsen/ha-xsense-component_test` repository installation. This removes the
   downloaded integration files, not the configured Home Assistant entry.
   **Do not delete X-Sense under Settings > Devices & services.**
3. Add `https://github.com/Wheemer/ha-xsense` as a custom repository of type
   **Integration** using the button below, or enter the address manually:

   [![Open X-Sense in your Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Wheemer&repository=ha-xsense&category=integration)

   The button opens the repository in your own Home Assistant so you can confirm
   adding it. Then download the current release. Install the new files
   before restarting Home Assistant; do not keep two repositories managing
   `custom_components/xsense`.
4. Restart Home Assistant once the new download completes. Check that the
   existing integration entry loads, and check your devices and automations.
   The version in its diagnostics should match the downloaded release.
5. If installation fails, restore the backup or reinstall the old release.
   Do not delete the integration entry as a troubleshooting step.

Home Assistant keeps the configured entry and entity registry separately from
the downloaded files. Existing entities with the same unique IDs keep their
entity IDs and history; this does not restore entities removed or renamed by
the user. Review [Entity changes](ENTITY_CHANGES.md) for release-specific changes.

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
