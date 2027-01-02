# X-Sense Backup

X-Sense Backup is optional for ordinary upgrades and repository-source changes.
Use export/import when you customized X-Sense and need to carry supported
settings, registry customizations, or automation references across deletion of
the Home Assistant config entry. Recording files and media caches
remain on disk and are not included in the export. Starting with v1.7.2, the
integration rediscovers complete cached MP4 and HLS recordings in the configured
recording storage directory by matching camera serials and clip timestamps. This
works after recreating the config entry and across restarts and index refreshes,
including for clips older than the seven-day cloud history window. Keep the
recording files and the same storage directory available; restore any customized
storage-path setting before checking recordings. Normal cache-retention and
size limits still apply.

Open **Settings > Devices & services > X-Sense > Configure > Backup**.
Use **Show backup panel** to show or hide **X-Sense Backup** in the sidebar.
The direct link in the configuration form works even when the sidebar entry is hidden.
This setting does not reload X-Sense or change the Recordings panel, camera playback,
recording storage, or device transport.

The backup page follows your Home Assistant user's selected frontend language.
Changing that language updates labels, confirmations and integration error messages
without clearing the selected file or account. Entity IDs, filenames and account
labels are not translated. Unrecognized upstream error details remain intact for
troubleshooting rather than being replaced with a generic error.

### If Backup is missing from Configure

Backup is included in v1.7.2 and newer. Open Configure for the X-Sense **account**,
not a detector's settings or the Marketplace repository page.

If that menu shows Recordings and Local MQTT but no Backup label, fully reload
the Home Assistant page in your browser. An open frontend can retain the old
X-Sense options translations even after Core restarts. Reopening Configure alone
does not refresh that cache. Then open **Configure > Backup** again. Do not
delete or reinstall X-Sense to refresh this menu. An administrator can also open
`/xsense-backup` on the same Home Assistant address directly.

## Export

**Dependent helpers are not included.** Home Assistant can automatically delete
Statistics helpers when their source X-Sense entities are removed during
uninstall. Restoring X-Sense entity IDs does not recreate those helper config
entries. Before uninstalling, keep a full Home Assistant backup and separately
record affected helper settings and entity IDs. Check references to helpers
after recreating them.

Select the account and choose **Export backup**. Keep the downloaded JSON file private.
It contains device identifiers and relevant automation configurations, which may
contain personal information. It excludes the X-Sense login password and cloud tokens.
Automation configurations are exported in full, so an export may also contain
secrets used by those automations, such as webhook IDs, tokens, or credentials:
treat the file like a password and do not share it publicly. The `account`
field is an unsalted SHA-256 hash of the account email address. It is kept so
an export can be matched to the same account after the integration is
reinstalled, but it can be reversed by guessing candidate email addresses,
which is another reason to keep export files private.

The export includes:

- Entity IDs and registry identities; custom names, icons, device-class overrides,
  areas, labels, aliases, categories, user enable/hide choices, and entity options.
- Custom device names, areas, labels, and user enable/disable choices.
- Integration title, preferences, recording options, and Local MQTT selections.
- Effective YAML entity customizations and relevant automation configurations,
  with YAML/package-managed automations kept separate from editor-managed ones.

Physical detector settings remain in X-Sense. This tool does not replay alarm,
mute, test, or device-setting commands. It does not back up recordings, Recorder
history, credentials, dashboards, scripts, or the entire Home Assistant configuration.
Keep a full Home Assistant backup as well.

## Import

On the **same Home Assistant installation**, sign in to X-Sense with the same
account and wait for device/entity discovery to finish. Open **X-Sense Backup**
from the sidebar or the direct link in **Configure > Backup**. The Configure
form only controls sidebar visibility; the file picker is inside the panel.
Choose the exported file,
select **Check import**, review the result, and choose **Restore backup**.
Close other configuration editors while importing.

The importer matches devices and entities by their stable registry identities;
login-email fingerprints do not block restoration onto matching devices.
It restores entity IDs and settings,
and rewrites exact internal device/entity registry references in saved automations.
It does not blindly replace text inside templates. Ambiguous identities, occupied
entity IDs, missing physical devices, changed automations, embedded IDs, or incompatible
system-managed visibility stop the import for review rather than overwriting them.
Acknowledged registry and automation changes are rolled back if a later step fails.
If a request loses its reply, its outcome is uncertain; check the affected setting
before retrying. Restoration is not an atomic Home Assistant transaction.
An interrupted import can be retried; already-remapped automations are recognized.

Known legacy SBS50 alarm-panel registry entries can be restored even when a
smoke-only station no longer provides a live security panel. Restoration preserves
their IDs and customizations; it does not add unsupported alarm controls. Saved
physical identities are also respected when a station's cloud route has changed.
Unmatched physical devices or conflicting identities still stop the import;
entities are not skipped.

If an exported entity is no longer provided but its physical device matches,
**Check import** lists it separately. **Restore backup** asks for explicit
confirmation to preserve its registry record, customizations and automation
references. These records remain not provided; this does not recreate sensor
readings or unsupported controls. Cancelling makes no changes. You do not need
to delete the entity or edit the backup to restore the rest of your configuration.
Missing or ambiguous device identities still block restoration, and a changed
list of unprovided entities requires another **Check import** before continuing.

After preserving unavailable registry records, X-Sense raises a notice under
**Settings > System > Repairs** listing them for review. Check the automations,
scripts and dashboards that refer to each entity. If an entry is no longer
needed, remove it yourself under **Settings > Devices & services > Entities**.
The integration does not delete these entries or alter references automatically.
Removing an entity does not update its automation references. The notice follows
manual renames, survives restarts, and removes each entry when its real entity
is provided again or its registry record is manually removed. Cached restored
states alone do not count as recovery. Recovery does not delete the saved
registry record or change its customizations and automation references.

Disabled automations registered in Home Assistant are included. Related package
and other YAML-managed automations do not block export, including automations
without an ID. Keep those source files intact: import does not rewrite them.
If the automation editor file itself contains external includes, the entire
file is treated as YAML-managed so its includes cannot be flattened by a save.
Ordinary entity-ID references continue to work when their original entity IDs
are restored.

Before any restore, import reads the current YAML configuration and checks for
internal device/entity-registry IDs that would change. If it finds one, it stops
without applying the restore and identifies the affected automation. Such
references cannot safely be preserved by restoring ordinary entity IDs alone.
Unchanged internal IDs are accepted. Automation editor configurations retain
their existing supported remapping behavior.

These exports use backup format version 2 so older importers cannot silently
ignore the YAML-reference checks. The updated importer still accepts version 1
backups.

YAML customizations remain in Home Assistant when an integration is removed.
The export captures their effective values, and import checks those values against
the original entity IDs. It will stop if they changed; it does not rewrite YAML or
Marketplace storage. Scripts, dashboards and templates containing internal device
IDs need manual review. Entity-ID references work again after those IDs are restored.

## Moving from Jarnsen's repository

Follow the conditional [repository transfer guide](UPDATING.md#switching-from-jarnsens-repository).
Only customized setups that need supported settings or registry/automation
references restored should use export/import. Export from **X-Sense Migration**
before deleting the old Home Assistant entry.

Export/import is not needed if there are no customizations to preserve. You can
uninstall the old setup, install this repository and sign in again without using
X-Sense Backup. A full Home Assistant backup is still recommended.

Marketplace's **Delete and uninstall** removes the old X-Sense setups, devices
and entities. It is not a package-only source switch. Install this repository
and add X-Sense again before importing the export.

Afterward, verify device names, areas, entity IDs, disabled/hidden entities, Local
MQTT choices, recording options, dashboards, and automation targets. Reload X-Sense
only if Home Assistant prompts you to. The restore itself does not require a
Home Assistant restart. This process does not edit Marketplace ownership records.
