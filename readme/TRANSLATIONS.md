# Translation Review

Translate each string in the context of the entity, action, or guide that uses it.
Matching JSON keys and placeholders does not establish that a translation has
the correct meaning.

## Domain Terms

- **Alarm drill** means a practice alarm or exercise, never a drilling tool.
- **Not yet tested** is the result state before a test has been performed. It is
  not a command telling the user not to run a test or not to run physically.
- **CO** is the chemical identifier for carbon monoxide. Keep the identifier in
  measurement labels; do not translate it as a word or an intermediate token.
- **Reading** in a sensor label means a measured value, not reading a book.
- **Mute** on a button is a command to silence sound. A binary sensor reports
  that sound is silenced; it does not indicate that the device is powered off.
- **Keypad code** means an access code or PIN, not program code or encoding.
- **Peak time** is the timestamp at which the peak measurement occurred, not
  the duration of that measurement.

## Checks

The context-specific examples in `tests/fixtures/translation_semantics.json`
protect the corrected meanings across supported locales. Update an example
with its translation when making a reviewed wording improvement; it is not a
blanket ban on alternative correct translations.

Preserve JSON keys, substitution placeholders, product identifiers, service
names, paths, and enum values. Keep the `nb`/`no`, `zh-Hans`/`zh-CN`, and
`zh-Hant`/`zh-TW` aliases synchronized. Translate explanatory prose without
altering automation examples, screenshots, or links.

Run the semantic, donor-reuse, release-metadata, documentation, and frontend
localization tests. They guard known mistakes and rendering contracts; they do
not replace a fluent speaker's review of natural wording and meaning.

## Runtime UI

Use Home Assistant exception translation keys for user-visible failures, including
Unresolvable errors in the Media Browser. Keep distinct failure reasons distinct.
The setup flow must not reduce known provisioning errors to a generic failure.

Custom panel content follows the active frontend user's language. Native Media
Browser captions and WebRTC's text-only error API use Core's configured language.
Keep technical identifiers, device/account names, and upstream diagnostic details
unchanged; translate the integration's surrounding explanation.

Store panel notices as keys and parameters until rendering, so changing language
also updates an existing notice without restarting playback or repeating requests.
Map our locale aliases to the player library's supported tags before updating its
language provider. The browser checks verify actual player labels as well as our
own controls.
