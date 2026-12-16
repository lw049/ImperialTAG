# Data licences and attribution

What ImperialTAG (MIT, `LICENSE`) redistributes in git, and under what terms.
Cached datasets live in `data/cache/` (hashes in `data/cache/manifest.json`) and
`data/tiles/` (hashes in `data/tiles/manifest.json`). ImperialTAG's own code is MIT;
the datasets below keep their upstream licences.

## Cached datasets

| Dataset (manifest key) | Files | Original publisher | Licence | Required attribution | May ImperialTAG redistribute in git? | Obligations |
|---|---|---|---|---|---|---|
| ONS LAD boundaries (`boroughs`) | `data/cache/boroughs.geojson` | ONS, via the `housequest-data` GitHub mirror | OGL v3.0 (ONS source) | "Source: Office for National Statistics licensed under the Open Government Licence v.3.0"; "Contains OS data © Crown copyright and database right" | Yes (OGL permits redistribution) | Attribution; no endorsement claim |
| ONS MSOA 2021 (`msoa`) | `data/cache/msoa_london.geojson` | ONS Open Geography | OGL v3.0 | As above, plus OS statement | Yes | Attribution |
| ONS LSOA 2021 (`lsoa`) | `data/cache/lsoa_london.geojson` | ONS Open Geography | OGL v3.0 | As above, plus OS statement | Yes | Attribution |
| ONS LAD UK boundaries (`lad_uk`) | `data/cache/lad_uk.geojson` | ONS Open Geography (ArcGIS) | OGL v3.0 | As above, plus OS statement | Yes | Attribution |
| English IMD 2019 (`imd`) | `data/cache/imd_2019.csv` | MHCLG, published via ONS | OGL v3.0 | "Contains public sector information licensed under the Open Government Licence v3.0" | Yes | Attribution |
| NaPTAN London (`naptan`) | `data/cache/naptan_london.csv` | DfT | OGL v3.0, © Crown copyright | "© Crown copyright and database right"; OGL statement | Yes | Attribution |
| NaPTAN UK (`naptan_uk`) | `data/cache/naptan_uk.csv` | DfT | OGL v3.0, © Crown copyright | As above | Yes | Attribution |
| Census 2021 (`census`) | `data/cache/census_2021.csv` | ONS, via Nomis (TS001/TS045/TS066) | OGL v3.0 (Nomis uses OGL) | "Source: Office for National Statistics licensed under the Open Government Licence v.3.0" | Yes | Attribution |
| Census 2021 England & Wales (`census_uk`) | `data/cache/census_uk.csv` | ONS, via Nomis (TYPE154 local authorities) | OGL v3.0 (Nomis uses OGL) | "Source: Office for National Statistics licensed under the Open Government Licence v.3.0" | Yes | Attribution |
| UK IMD (`imd_uk`) | `data/cache/imd_uk.csv` | MHCLG, Scottish Government, Welsh Government and NISRA via ONS ArcGIS lookups | OGL v3.0 | "Contains public sector information licensed under the Open Government Licence v3.0" | Yes | Attribution |
| OSM graphs (`osm_walk`, `osm_drive`, `osm_rail`) | `data/cache/osm_*.graphml` | ImperialTAG synthetic fallback (manifest status `fallback`, not OSM data) | MIT | "ImperialTAG" | Yes | None beyond MIT notice. If refreshed online (`--online`) they become OSM-derived: ODbL 1.0, "© OpenStreetMap contributors", share-alike applies to derived databases |
| Basemap tiles | `data/tiles/**/*.png` (2,110, all in the tile manifest) | 724 tiles from OpenStreetMap standard layer; 61 rendered by ImperialTAG; 1,325 with unrecorded provenance | ODbL 1.0 for OSM data; OSMF tile terms; fallback tiles MIT | "© OpenStreetMap contributors" (link to openstreetmap.org/copyright) on any displayed map | Yes, with attribution. Do not bulk-download from tile.openstreetmap.org | Attribution; share-alike applies to OSM-derived databases, not to the rest of ImperialTAG's code |
| London Plan Opportunity Areas (`opportunity_areas`) | `data/cache/opportunity_areas.geojson` | London Datastore (GLA) | **Unverified** - London Datastore says individual dataset terms vary and GLA terms are still being clarified | **Unverified** - check the dataset page | Unverified; treat cautiously | Check before reuse |

Notes:
- CARTO Positron tiles are OSM-derived and require "© OpenStreetMap contributors, © CARTO"
  (CARTO Basemaps Terms; free use has a volume cap). The committed tiles are all from
  the OSM provider per the manifest, but the downloader tries CARTO first.
- `boroughs.geojson` comes through a third-party GitHub mirror; the underlying ONS
  data is OGL, but the mirror's own terms are **unverified**.
- Fallback files are generated deterministically from calibration constants in
  `src/imperialtag/data_pipeline.py`, not copied from the named source.

## Guidance used by the code (parameter values only)

`src/imperialtag/params.py` registers values taken from DfT TAG (the TAG Data Book
v2.03), HM Treasury Green Book discounting, and DESNZ carbon values (as published in
TAG A3.4.1). These publications are OGL/PSI-licensed. ImperialTAG copies numeric
parameter values and short source labels; it does **not** copy the guidance text.
Attribution: "Contains public sector information licensed under the Open Government
Licence v3.0." The values are not a substitute for the official guidance.

## Brand assets

`src/imperialtag/static/assets/IMPERIAL_logo_RGB_Blue_2024.svg` (Imperial College
London wordmark) and the `ImperialSans*` fonts in `src/imperialtag/static/fonts/` are
proprietary Imperial College London brand assets, not open-licensed. The MIT licence
does not cover them; downstream users must not reuse them. Exact brand terms are
**unverified** here and should be requested from the College.
Vendored Leaflet (`src/imperialtag/static/vendor/`) is BSD-2-Clause.

## What a downstream user must do

1. Keep the ImperialTAG MIT notice for the code.
2. Keep the OGL statement (and the ONS/OS attribution for boundaries) for cached ONS,
   NaPTAN, IMD and Census data.
3. Show "© OpenStreetMap contributors" wherever the basemap tiles are displayed, and
   share-alike any OSM-derived database you publish.
4. Do not reuse the Imperial wordmark or fonts without permission.
5. Check the London Plan Opportunity Areas terms before reusing that file.
6. Remember appraisal values are attributed to TAG/Green Book/DESNZ, not reproduced
   from them in full.

## Licence sources

- OGL v3.0: nationalarchives.gov.uk/doc/open-government-licence/version/3/
- ONS geography licences: ons.gov.uk/methodology/geography/licences
- NaPTAN: beta-naptan.dft.gov.uk (OGL v3.0)
- OSM copyright: openstreetmap.org/copyright; ODbL: opendatacommons.org/licenses/odbl/
- OSMF tile policy: operations.osmfoundation.org/policies/tiles/
- CARTO attribution: carto.com/attribution
- Nomis copyright: nomisweb.co.uk/home/copyright.asp
- IMD 2019: gov.uk/government/statistics/english-indices-of-deprivation-2019 (OGL v3.0)
- London Datastore: data.london.gov.uk (per-dataset terms; FAQ)
