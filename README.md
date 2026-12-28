# OpenBikeNav-Daten

Offline-Karten, Routing-Kacheln, Adressen und Blitzerstandorte für eine
Motorrad-Navi-App: alle deutschen Bundesländer, alle Provinzen der
Niederlande und die Länder, die über das Formular unten dazugekommen sind. Die fertigen Dateien liegen unter
[Releases](../../releases), Einstiegspunkt ist jeweils `catalog.json`.

## Ein Land hinzufügen

1. **[Actions → Land hinzufuegen](../../actions/workflows/land.yml) → Run workflow**
2. Land wählen und als Aktion **hinzufuegen**. Mit **nur anzeigen** siehst du
   vorher, in welche Regionen das Land zerlegt wird und wie groß sie sind.
3. Warten. Der Bau dauert mehrere Stunden, weil alle Regionen neu entstehen:
   An den Grenzen teilen sich die Länder dieselben Routing-Dateien.
4. In der App erscheint das Land danach in der Regionsliste.

Das neue Land wird getrennt vom Monatslauf gebaut und geprüft. Erst wenn das
Paket veröffentlicht ist, gehört es dazu und wird jeden Monat mitgebaut. Klappt
der Bau auch nach vier Versuchen nicht, entsteht ein Issue und alles bleibt, wie
es war.

**Entfernen** geht im selben Formular und gilt ab dem nächsten Bau.

Grenzen:

- Immer nur ein Land gleichzeitig.
- Große Länder kommen in Teilen, zum Beispiel Frankreich in 22 und Italien in 5
  Regionen. In der App lädst du nur, was du brauchst.
- Eine Region darf höchstens 1150 MB Rohdaten haben. Alle zusätzlichen Länder
  zusammen dürfen höchstens 10 GB haben, das reicht zum Beispiel für Frankreich,
  Italien, Österreich, die Schweiz und Belgien. Die zweite Grenze ist geschätzt.
- Benzinpreise und Sperrungen kommen nicht aus diesen Daten. Die App zeigt sie
  nur für Deutschland.
- Blitzer stammen aus OpenStreetMap und sind je nach Land lückenhaft. In manchen
  Ländern sind Blitzerwarnungen verboten.

## Daten neu bauen

Am 2. jedes Monats baut GitHub alles neu und veröffentlicht ein neues Paket
(Liste in [PAKETE.md](PAKETE.md)). Scheitern einzelne Regionen, startet
`nachstarten.yml` nur diese noch bis zu dreimal. Klappt es dann nicht, entsteht
ein Issue, und das bisherige Paket bleibt das neueste.

Von Hand unter **Actions → OpenCurv Daten-Pipeline → Run workflow**:

| Zweck | `region` | `dry_run` |
|---|---|---|
| Alles bauen und veröffentlichen | `all` | aus |
| Kurzer Test, veröffentlicht nichts | `nl-gr,nl-dr` | egal |

Die Regionen stehen in `tools/pipeline/config/regions.json`. Aufbau und
Messwerte beschreibt `1.Doku/Cloud_Pipeline.md`.

`app/src/main/assets/profiles/lookups.dat` muss mit der Datei gleichen Namens
in der App übereinstimmen.

## Herkunft und Lizenzen

- Kartendaten: © [OpenStreetMap](https://www.openstreetmap.org/copyright)-Mitwirkende,
  Lizenz ODbL 1.0, bezogen über [Geofabrik](https://download.geofabrik.de).
- Höhen: Copernicus DEM GLO-30. © DLR e.V. 2010–2014 und © Airbus Defence and
  Space GmbH 2014–2018, bereitgestellt im Rahmen von COPERNICUS durch die
  Europäische Union und die ESA.
- Kartenschema: © [OpenMapTiles](https://openmaptiles.org), erzeugt mit Planetiler.
- Code: GPL-3.0, abgeleitet von [OpenCurv](https://github.com/Bwei15/OpenCurv).
