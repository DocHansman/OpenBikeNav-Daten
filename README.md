# OpenBikeNav-Daten

Offline-Karten, Routing-Kacheln, Adressen und Blitzerstandorte für eine
Motorrad-Navi-App: alle deutschen Bundesländer und alle Provinzen der
Niederlande. Die fertigen Dateien liegen unter
[Releases](../../releases), Einstiegspunkt ist jeweils `catalog.json`.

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
