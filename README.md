<center>
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Wheemer/ha-xsense/main/assets/home-assistant-wordmark-color-on-dark.png">
    <img src="assets/home-assistant-wordmark-color-on-light.png" width="448" alt="Home Assistant">
  </picture>
</p>
</center>

<center>
<p align="center">
  <img src="custom_components/xsense/brand/logo@2x.png" width="533" alt="X-Sense">
</p>
</center>

<center>
<p align="center">
  <a href="https://github.com/Wheemer/ha-xsense/releases/latest"><img src="https://img.shields.io/github/v/release/Wheemer/ha-xsense?style=flat-square&amp;logo=github&amp;label=Release" alt="Latest release"></a>
  <a href="https://github.com/Wheemer/ha-xsense/issues"><img src="https://img.shields.io/github/issues/Wheemer/ha-xsense?style=flat-square&amp;logo=github&amp;label=Open%20issues" alt="Open GitHub issues"></a>
  <a href="https://github.com/Wheemer/ha-xsense"><img src="https://img.shields.io/github/stars/Wheemer/ha-xsense?style=flat-square&amp;logo=github&amp;label=Stars" alt="GitHub stars"></a>
  <a href="readme/README_en.md#installation-via-hacs"><img src="https://img.shields.io/badge/Marketplace-Custom-orange?style=flat-square" alt="Marketplace custom repository installation"></a>
  <a href="UPDATING.md"><img src="https://img.shields.io/badge/Home%20Assistant-2026.12.2%2B-18BCF2?style=flat-square&amp;logo=homeassistant&amp;logoColor=white" alt="Requires Home Assistant 2026.12.2 or newer"></a>
  <a href="https://github.com/Wheemer/ha-xsense/releases"><img src="https://img.shields.io/github/downloads/Wheemer/ha-xsense/total?style=flat-square&amp;logo=github&amp;label=Downloads" alt="Release asset downloads"></a>
</p>
</center>

> [!IMPORTANT]
> **No customizations to preserve? No export/import is needed.** Uninstall the old setup, install this repository and sign in again. If you do need settings, device/entity customizations or automation references preserved, export before choosing **Delete and uninstall**, then restore the export after adding X-Sense again. Marketplace removes the old setup, devices and entities during uninstall. See the [step-by-step transfer guide](UPDATING.md#switching-from-jarnsens-repository).

> [!IMPORTANT]
> **Keine individuellen Anpassungen zu übernehmen? Dann ist kein Export/Import nötig.** Deinstalliert die alte Einrichtung, installiert dieses Repository und meldet euch erneut an. Wenn Einstellungen, Geräte-/Entitätsanpassungen oder Automationsverweise erhalten bleiben sollen, erstellt vor **Delete and uninstall** einen Export und stellt ihn nach dem erneuten Hinzufügen von X-Sense wieder her. Marketplace entfernt bei der Deinstallation die alte Einrichtung, Geräte und Entitäten. Die einzelnen Schritte stehen in der [Umstiegsanleitung](UPDATING.md#switching-from-jarnsens-repository) (Englisch).

## Overview (English) / Überblick (Deutsch)

This repository contains the Home Assistant integration for X-Sense devices. It supports X-Sense security, environmental, keypad, and camera devices through Home Assistant and is available in multiple languages for users worldwide.

Dieses Repository enthält die Home Assistant-Integration für X-Sense-Geräte. Es unterstützt X-Sense-Sicherheits-, Umwelt-, Tastenfeld- und Kamerageräte in Home Assistant und ist in mehreren Sprachen verfügbar.

### Documentation / Dokumentation

| Link | Description |
|---|---|
| [English documentation](readme/README_en.md) | Full setup, installation, and usage guide. |
| [Updating and repository transfer](UPDATING.md) | Marketplace uninstall/reinstall steps, customized-setup export/import, and update information. |
| [X-Sense Backup](BACKUP.md) | Optional backup/export-import coverage, limitations, and the customized-setup transfer workflow. |
| [SBS50 Local MQTT](readme/LOCAL_MQTT.md) | Broker setup, supported detectors, local-only operation, and availability. |
| [Recordings](readme/RECORDINGS.md) | Timeline, seeking, next-clip playback, and storage. |
| [SBS50 intrusion events](readme/SBS50_INTRUSION_EVENTS.md) | Alarm panel behavior and intrusion automations. |
| [Entity changes](ENTITY_CHANGES.md) | Entity changes that may affect dashboards or automations. |
| [Alarm drills](readme/FIRE_DRILL.md) | Supported models, drill durations, alarm types, and start/stop actions. |
| [XR0A-iR history / Verlauf](readme/HISTORY.md) | Historical temperature, humidity, and radon statistics, separate from live readings. |
| [Changelog](CHANGELOG.md) | Release notes for published versions. |

### Recent Improvements / Aktuelle Verbesserungen

- Better X-Sense MQTT shadow handling keeps device state current while reducing unnecessary cloud requests.
- Supported cameras provide Home Assistant live view, motion/AI event entities, private on-demand HLS recording playback, and the X-Sense Recordings sidebar when X-Sense reports the required camera metadata.
- The camera-event blueprint can wait until proxied or retained recording playback is ready before sending mobile notifications, and older imported blueprint copies raise a repair so you can confirm replacing them with the bundled copy.
- The keypad-code blueprints can run Home Assistant actions when an SKP0A keypad submits a valid X-Sense code, including routing several codes from one automation.
- Home Assistant UI text is localized for the integration setup, options, entities, and X-Sense Recordings panel across the documented language set.
- More reported X-Sense fields are exposed for smoke, CO, water, temperature, humidity, light, keypad, mailbox, motion, door, reminder, warning, and diagnostics.
- Supported device actions and controls include test, mute, fire drill, camera wake, LED light, reminders, alarm/PIR toggles, and volume settings when the X-Sense app reports support.
- SKP0A keypad code submissions are exposed as Home Assistant events for automations.
- X-Sense timestamp fields are shown as readable Home Assistant date/time sensors.
- X-Sense lights (SPL51, SSL51, SWL51, light groups) are exposed as a Light Power switch with Trigger/Standby Brightness numbers and a Light Scene select, not as native `light` entities: the protocol reports no current-output brightness (only motion-trigger and standby configuration levels), so a Home Assistant `light` brightness mapping would misreport state. See `ENTITY_CHANGES.md`.

### Available Languages / Verfügbare Sprachen:

| | | |
|---|---|---|
| <img src="https://flagcdn.com/16x12/gb.png" width="16" height="12" alt=""> [English](readme/README_en.md) | <img src="https://flagcdn.com/16x12/de.png" width="16" height="12" alt=""> [Deutsch](readme/README_de.md) | <img src="https://flagcdn.com/16x12/fr.png" width="16" height="12" alt=""> [Français](readme/README_fr.md) |
| <img src="https://flagcdn.com/16x12/es.png" width="16" height="12" alt=""> [Español](readme/README_es.md) | <img src="https://flagcdn.com/16x12/it.png" width="16" height="12" alt=""> [Italiano](readme/README_it.md) | <img src="https://flagcdn.com/16x12/pl.png" width="16" height="12" alt=""> [Polski](readme/README_pl.md) |
| <img src="https://flagcdn.com/16x12/nl.png" width="16" height="12" alt=""> [Nederlands](readme/README_nl.md) | <img src="https://flagcdn.com/16x12/pt.png" width="16" height="12" alt=""> [Português](readme/README_pt.md) | <img src="https://flagcdn.com/16x12/br.png" width="16" height="12" alt=""> [Português (Brasil)](readme/README_pt-BR.md) |
| <img src="https://flagcdn.com/16x12/cz.png" width="16" height="12" alt=""> [Čeština](readme/README_cs.md) | <img src="https://flagcdn.com/16x12/sk.png" width="16" height="12" alt=""> [Slovenčina](readme/README_sk.md) | <img src="https://flagcdn.com/16x12/hu.png" width="16" height="12" alt=""> [Magyar](readme/README_hu.md) |
| <img src="https://flagcdn.com/16x12/ro.png" width="16" height="12" alt=""> [Română](readme/README_ro.md) | <img src="https://flagcdn.com/16x12/si.png" width="16" height="12" alt=""> [Slovenščina](readme/README_sl.md) | <img src="https://flagcdn.com/16x12/hr.png" width="16" height="12" alt=""> [Hrvatski](readme/README_hr.md) |
| <img src="https://flagcdn.com/16x12/dk.png" width="16" height="12" alt=""> [Dansk](readme/README_da.md) | <img src="https://flagcdn.com/16x12/se.png" width="16" height="12" alt=""> [Svenska](readme/README_sv.md) | <img src="https://flagcdn.com/16x12/no.png" width="16" height="12" alt=""> [Norsk](readme/README_no.md) |
| <img src="https://flagcdn.com/16x12/fi.png" width="16" height="12" alt=""> [Suomi](readme/README_fi.md) | <img src="https://flagcdn.com/16x12/ee.png" width="16" height="12" alt=""> [Eesti](readme/README_et.md) | <img src="https://flagcdn.com/16x12/lv.png" width="16" height="12" alt=""> [Latviešu](readme/README_lv.md) |
| <img src="https://flagcdn.com/16x12/lt.png" width="16" height="12" alt=""> [Lietuvių](readme/README_lt.md) | <img src="https://flagcdn.com/16x12/tr.png" width="16" height="12" alt=""> [Türkçe](readme/README_tr.md) | <img src="https://flagcdn.com/16x12/gr.png" width="16" height="12" alt=""> [Ελληνικά](readme/README_el.md) |
| <img src="https://flagcdn.com/16x12/ru.png" width="16" height="12" alt=""> [Русский](readme/README_ru.md) | <img src="https://flagcdn.com/16x12/ua.png" width="16" height="12" alt=""> [Українська](readme/README_uk.md) | <img src="https://flagcdn.com/16x12/il.png" width="16" height="12" alt=""> [עברית](readme/README_he.md) |
| <img src="https://flagcdn.com/16x12/sa.png" width="16" height="12" alt=""> [العربية](readme/README_ar.md) | <img src="https://flagcdn.com/16x12/in.png" width="16" height="12" alt=""> [हिन्दी](readme/README_hi.md) | <img src="https://flagcdn.com/16x12/cn.png" width="16" height="12" alt=""> [简体中文](readme/README_zh-CN.md) |
| <img src="https://flagcdn.com/16x12/tw.png" width="16" height="12" alt=""> [繁體中文](readme/README_zh-TW.md) | <img src="https://flagcdn.com/16x12/jp.png" width="16" height="12" alt=""> [日本語](readme/README_ja.md) | <img src="https://flagcdn.com/16x12/kr.png" width="16" height="12" alt=""> [한국어](readme/README_ko.md) |
| <img src="https://flagcdn.com/16x12/th.png" width="16" height="12" alt=""> [ไทย](readme/README_th.md) | <img src="https://flagcdn.com/16x12/vn.png" width="16" height="12" alt=""> [Tiếng Việt](readme/README_vi.md) | <img src="https://flagcdn.com/16x12/id.png" width="16" height="12" alt=""> [Bahasa Indonesia](readme/README_id.md) |
| <img src="https://flagcdn.com/16x12/ir.png" width="16" height="12" alt=""> [فارسی](readme/README_fa.md) | <img src="https://flagcdn.com/16x12/in.png" width="16" height="12" alt=""> [অসমীয়া](readme/README_as.md) | |

If a language is missing, please let us know, and we will do our best to add it.

Falls eine Sprache fehlt, lassen Sie es uns wissen, und wir bemühen uns, diese hinzuzufügen.

## Support

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor-Wheemer-EA4AAA?style=flat-square&logo=githubsponsors&logoColor=white)](https://github.com/sponsors/Wheemer)
[![PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?style=flat-square&logo=paypal&logoColor=white)](https://www.paypal.me/wheemer)

## Credits

- [Theo Snel](https://github.com/theosnel) for the original Home Assistant integration and [python-xsense](https://github.com/theosnel/python-xsense) library that this project builds on.
- [Jarnsen](https://github.com/Jarnsen/ha-xsense-component_test) for the original community integration.
