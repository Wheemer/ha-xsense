# XR0A-iR History / Verlauf

## English

With Home Assistant Recorder enabled, the integration imports the available
XR0A-iR cloud chart history as three external statistics: temperature, humidity,
and radon. This happens automatically during normal polling. Initial history
retrieval is paginated and bounded per refresh, so backfill may take several
refreshes. It does not make the detector upload more frequently.

Use a **Statistics graph** card and select the X-Sense statistics named for your
detector. The IDs begin with `xsense:xr0air_` and end with `_temperature`,
`_humidity`, or `_radon`. Their stable identifiers depend on the detector serial,
not the cloud ID, entity name, or display unit.

Home Assistant's supported external statistics API stores hourly summaries.
Each completed UTC hour gets the arithmetic mean, minimum, and maximum of the
available samples. Missing hours are not interpolated. Duplicate timestamps do
not count twice; overlapping pages and corrected samples update the same hour.
The current hour remains pending until it finishes.

History is stored in Celsius, percent relative humidity, and Bq/m³. The radon
history is the chart's radon measurement, not the live long-term-average entity.
The statistics are separate from normal sensor history: the integration does
not replay old values as live states or modify alarm state, connectivity, or
existing radon entities. No backdated state rows are inserted.

Source samples and pending imports are saved under Home Assistant's `.storage`
directory so split-hour imports and retries remain consistent after a restart.
On startup, cached completed hours are checked against Recorder; missing or
mismatched summaries are restored if its database was recreated or restored.
The cache contains private measurements and should not be posted publicly.
Recorder failures leave the history page retryable without replacing live
readings. Without Recorder, normal device readings continue without statistics
backfill. Only data returned by the cloud endpoint can be imported.

## Deutsch

Wenn Home Assistant Recorder aktiviert ist, importiert die Integration den
verfügbaren Cloud-Diagrammverlauf des XR0A-iR automatisch als drei externe
Statistiken: Temperatur, Luftfeuchtigkeit und Radon. Der erste Abruf erfolgt
seitenweise und ist pro Aktualisierung begrenzt. Der Import kann daher mehrere
Aktualisierungen benötigen. Der Melder lädt dadurch nicht häufiger Daten hoch.

In einer **Statistikdiagramm**-Karte lassen sich die nach dem Melder benannten
X-Sense-Statistiken auswählen. Ihre IDs beginnen mit `xsense:xr0air_` und enden
mit `_temperature`, `_humidity` oder `_radon`. Die Kennung hängt von der
Seriennummer ab, nicht von Cloud-IDs, Entitätsnamen oder Anzeigeeinheiten.

Für jede abgeschlossene UTC-Stunde werden arithmetischer Mittelwert, Minimum
und Maximum der vorhandenen Messwerte gespeichert. Datenlücken werden nicht
interpoliert. Doppelte Zeitstempel werden nicht mehrfach gezählt; überlappende
Seiten und korrigierte Werte aktualisieren dieselbe Stunde. Die laufende Stunde
wird erst nach ihrem Abschluss importiert.

Die Einheiten sind Celsius, Prozent relative Luftfeuchtigkeit und Bq/m³.
Der Radonverlauf enthält die Diagrammmesswerte, nicht den Langzeitmittelwert
der bestehenden Entität. Die Statistiken sind vom normalen Sensorverlauf
getrennt. Alte Messwerte werden nicht als Live-Zustände wiedergegeben;
Alarme, Verbindungsstatus und bestehende Radonentitäten bleiben unverändert.

Die Quellmesswerte und ausstehenden Importe werden unter `.storage` gespeichert,
damit der Import nach einem Neustart konsistent fortgesetzt werden kann.
Beim Start werden abgeschlossene Stunden mit Recorder abgeglichen. Fehlende
oder abweichende Zusammenfassungen werden wiederhergestellt, auch wenn die
Recorder-Datenbank neu erstellt oder aus einer Sicherung zurückgespielt wurde.
Dieser Cache enthält private Messdaten und sollte nicht veröffentlicht werden.
Bei Recorder-Fehlern bleibt die betreffende Seite erneut abrufbar. Ohne
Recorder funktionieren die normalen Messwerte weiterhin; der Statistikimport
entfällt. Importiert werden nur die vom Cloud-Endpunkt gelieferten Daten.
