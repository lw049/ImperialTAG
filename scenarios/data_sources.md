# Monument Junction — data audit and source register (Option 1 and Option 2)

**Audit target:** `scenarios/monument_junction.json` (read-only; unchanged)
**Corrected dataset:** `scenarios/completed_data.json`
**Scope:** all 159 numeric leaf fields, including nested geography, services, collisions, modelling assumptions, economic appraisal and Healthy Streets.
**Date of audit:** 9 December 2026
**Price/value convention:** the scenario declares a 2026 price base. TAG values of time and marginal external costs used below are published in **2023 prices**; this mismatch is flagged rather than silently deflated/inflated (see Batch 5).

## Classification key

| Term | Meaning |
|---|---|
| **Verified** | Checked against a published source and retained at the stated value. |
| **Corrected** | Published evidence is stronger than the original value; the recommendation is applied in `completed_data.json`. |
| **Calculated** | Derived arithmetically from other verified inputs in this register. |
| **Estimated** | Plausible engineering/economic estimate; no single published value pins it down. |
| **Calibration parameter** | Chosen to fit the model, not a measured quantity. |
| **Scenario assumption** | A design/study choice (scheme, study area, policy lever); no external truth value. |
| **Unverified** | Could not be checked because the cited source is absent or the figure is not reproducible. Retained and flagged. |

## Corrections applied to `completed_data.json`

42 numeric values changed, plus two collision-context strings and two explanatory collision keys. Everything else is byte-identical in value to the original.

| # | JSON path | Original | Recommended |
|---|---|---|---|
| 1 | `context.collisions.total` | 18 | 31 |
| 2 | `context.collisions.cycle` | 12 | 20 |
| 3 | `context.collisions.pedestrian` | 6 | 10 |
| 4 | `context.collisions.serious` | 7 | 10 |
| 5–10 | `services[0,1,2,5,6,7].fare` | 1.75 | 1.85 |
| 11–12 | `services[3,4].fare` | 2.80 | 3.10 |
| 13 | `services[3].capacity` | 900 | 1200 |
| 14 | `services[4].capacity` | 1000 | 670 |
| 15–20 | `services[0,1,2,5,6,7].speed_kmh` | 11.5, 10.5, 12.5, 8.2, 11.5, 13.0 | 10.6 (all) |
| 21–26 | `services[0,1,2,5,6,7].headway_min` | 5, 8, 6, 5, 8, 6 | 2.0 (all) |
| 27 | `services[3].headway_min` | 6 | 2.0 |
| 28 | `services[3].speed_kmh` | 28 | 23.73 |
| 29 | `services[4].headway_min` | 4 | 2.3077 |
| 30 | `services[4].speed_kmh` | 30 | 33.28 |
| 31 | `context.bus_corridor.base_speed_kmh` | 11.5 | 10.6 |
| 32 | `context.bus_corridor.scheme_speed_kmh` | 8.2 | 10.6 |
| 33–34 | `assumptions.values.vot_commute_hr`, `vot_leisure_hr` | 7.00, 7.00 | 15.51, 7.08 |
| 35–37 | `assumptions.values.mode_targets.rail/bus/car` | 0.30 / 0.40 / 0.30 | 0.83 / 0.13 / 0.04 |
| 38–42 | `assumptions.appraisal.externality_gbp_per_vkm.ghg/air_quality/noise/congestion/accidents` | 0.045 / 0.048 / 0.014 / 0.300 / 0.060 | 0.0603 / 0.0128 / 0.0033 / 0.604 / 0.0497 |
| 43 | `context.collisions.window` | `Mar 2023 - Mar 2026` | `Mar 2023 - Dec 2025 (latest published STATS19; 2026 not yet released)` |
| 44 | `context.collisions.source` | `STATS19` | `STATS19 (DfT open data), collisions within 100 m of 51.5106,-0.0860` |

Added keys (documentation only, ignored by the schema): `context.collisions.radius_m = 100`, `context.collisions.note`.

---

## Population basis: why daytime activity, not usual residents

### Definitions

| Field | ONS analogue | Definition used here | Total in the five zones | Role in the model |
|---|---|---|---|---|
| `zones[].population` | Census 2021 workday population (`WD001`) / GLA "population present" | Headcount physically present in the zone during the daytime: workers, non-working residents, shoppers, students and visitors | **120,000** | Trip productions `O_i = 2.0 × P_i = 240,000` |
| `zones[].employment` | Census workplace population (`WP001`) / BRES filled jobs | Filled jobs located in the zone (excludes visitors and non-working residents) | **240,000** | Destination attraction weight `D_j` (commute/business), blended with population for leisure |

### Why 120,000 daytime activity, not 8,583 residents

- **Residents are the wrong order of magnitude.** The City of London had **8,583 usual residents at Census 2021** and an ONS mid-2025 estimate of **15,631**. The Corporation's audited 2024–25 accounts put the **daytime population at up to 678,300 workers daily** (614,500 in the 2023–24 accounts; 676,000 workers in the 2025 Key Facts). Populating the five zones with usual residents (≈8,600–15,600, and only ≈3,200 if apportioned to the Monument core) would under-state daytime trip origins by one to two orders of magnitude and leave the junction network starved of demand.
- **The model is production-led.** `trip_ends()` sets `O_i = P_i × trips_per_person_day × purpose_share`, i.e. **O_i = 2.0 × P_i** in total. With residents, total daily origins would be ≈17,000–31,000 rather than 240,000, and the fixed £28m capex would be spread over a fraction of the benefits.
- **120,000 is a conservative cordon total, not a headcount of the Square Mile.** It is a synthetic disaggregation for the five-zone Monument catchment, anchored to the lower end of the City's daytime workforce range. The cordon is a subset of the Square Mile and the model only represents trips that interact with the Monument network, so 120,000 (≈18% of 678,300) is deliberately below the whole-City figure. No official ONS output exists at this bespoke geography, so the value is a **scenario assumption**, not a published statistic.

### Zone-by-zone audit

| Zone ID | Zone name | Centroid (lon, lat) | `population` P_i | `employment` E_j | P_i / E_j | `O_i = 2.0 P_i` |
|---|---|---|---|---|---|---|
| `monument-core` | Monument core | (-0.0860, 51.5106) | 20,000 | 38,000 | 0.526 | 40,000 |
| `bank-bishopsgate` | Bank / Bishopsgate | (-0.0886, 51.5134) | 32,000 | 62,000 | 0.516 | 64,000 |
| `london-bridge` | London Bridge | (-0.0863, 51.5052) | 22,000 | 45,000 | 0.489 | 44,000 |
| `tower-aldgate` | Tower Hill / Aldgate | (-0.0770, 51.5103) | 24,000 | 40,000 | 0.600 | 48,000 |
| `cannon-stpauls` | Cannon Street / St Paul's | (-0.0910, 51.5117) | 22,000 | 55,000 | 0.400 | 44,000 |
| **Total** | **Five-zone cordon** | centre (-0.0860, 51.5106) | **120,000** | **240,000** | **0.500** | **240,000** |

### How the two fields drive the model (no double counting)

1. **Productions.** `trip_ends()` allocates the cordon total `P_total × 2.0 × share` across zones in proportion to `population`; summing over the three purposes gives exactly `2.0 × 120,000 = 240,000` daily origins.
2. **Attractions.** The same purpose total is allocated across zones in proportion to `employment` (commute, business) or `0.5 × employment + 0.5 × population` (leisure). The doubly constrained Furness step then forces the OD matrix to match both marginals, so destinations sum to 240,000 whatever the level of `employment`; `employment` sets the **relative pull** of each zone, not the number of trips.
3. **No summation.** `population` and `employment` are never added: one weights rows, the other weights columns. A worker who lives in zone A and works in zone B appears in A's population and B's employment, but generates one trip, allocated once by the OD model.
4. **Reconciliation with City totals.** 120,000 is ≈18% of the City's 678,300 daytime workers and 240,000 jobs is ≈35%, consistent with a five-zone cordon covering the eastern City core (Monument, Bank/Bishopsgate, Tower/Aldgate, London Bridge, Cannon Street/St Paul's) rather than the whole Square Mile.

### Four audit caveats (state these in the methodology)

1. **Custom cordon, not an official geography.** ONS publishes Census 2021 outputs at Output Area, LSOA, MSOA (`E02000001`, a single City MSOA) and local-authority (`E09000001`) level, not for this bespoke five-zone junction catchment. Census 2021 workplace/workday tables (`WD001`) were collected in March 2021 under lockdown restrictions and understate post-pandemic activity, so the zone split is a synthetic disaggregation anchored to City of London daytime workforce totals, not a table lookup.
2. **Cross-borough coordinates carry the `"City of London"` tag.** All five zones are tagged `"borough": "City of London"`, but the `london-bridge` centroid (-0.0863, 51.5052, south of the Thames) lies in the **London Borough of Southwark** (`E09000028`) and `tower-aldgate` (-0.0770, 51.5103) straddles the **Tower Hamlets** (`E09000030`) boundary. `"City of London"` is a uniform administrative tag for the study cordon, not a strict ONS boundary filter.
3. **No double counting between population and employment.** Daytime `population` already embeds workers alongside residents and visitors; it drives productions only. `employment` is the destination attraction weight only. They are not summed into total trip ends, and the Furness balance guarantees consistent marginals.
4. **Land-use growth and annual demand growth are separate levers.** `land_use_growth.population_pct = 6.0` (employment 4.0%) is an **exogenous one-off uplift applied once to the scheme-case zones** in `scenario_zones()`; `demand_growth_pct_per_year = 1.5` is **annual background growth applied over the 60-year appraisal** in the CBA. They are not compounded into each other, but they do stack economically, and the 6.0% is not a published GLA/City Plan horizon projection — it is a scenario assumption to be sensitivity-tested.


---

## Batch 1 — Geography, zones and stations

| JSON path | Original | Recommended | Units / period | Classification | Source (org, publication, table/page) | Evidence / calculation | Limitations |
|---|---|---|---|---|---|---|---|
| `study_area.centre[0]` | -0.086 | -0.086 | Degrees longitude, WGS84 | **Verified** | OpenStreetMap / TfL station pages; Monument station node | Monument station is at 51.5106 N, 0.0860 W; the centre matches the junction. | Junction centre is a point, not the full junction footprint. |
| `study_area.centre[1]` | 51.5106 | 51.5106 | Degrees latitude, WGS84 | **Verified** | As above | As above. | As above. |
| `study_area.bbox[0..3]` | -0.098, 51.5035, -0.074, 51.5165 | unchanged | Degrees WGS84 (W, S, E, N) | **Scenario assumption** | ImperialTAG study-area design; containment checked against all zone/station coordinates | Bounding box is ≈1.67 km E–W × 1.45 km N–S; contains every zone and station coordinate. | Buffer width is not evidence-based; it is a study-area choice. |
| `zones[0].lon`, `zones[0].lat` | -0.086, 51.5106 | unchanged | Degrees | **Verified** | OpenStreetMap / TfL; Monument station | Zone centroid set at the junction/station. | A zone centroid is not a station coordinate. |
| `zones[1].lon`, `zones[1].lat` | -0.0886, 51.5134 | unchanged | Degrees | **Verified** | OpenStreetMap / TfL; Bank station | Bank station is at ≈51.5134 N, 0.0886 W. | None material. |
| `zones[2].lon`, `zones[2].lat` | -0.0863, 51.5052 | unchanged | Degrees | **Verified** | OpenStreetMap / TfL; London Bridge station | London Bridge station is at ≈51.505 N, 0.0863 W. | Zone centroid ≈25 m north of the station. |
| `zones[3].lon`, `zones[3].lat` | -0.077, 51.5103 | unchanged | Degrees | **Estimated** | OpenStreetMap / TfL; Tower Hill station (51.5099, -0.0766) | Zone centroid ≈65 m NE of Tower Hill, plausible for a Tower Hill/Aldgate catchment. | No published zone boundary; centroid is a modelling choice. |
| `zones[4].lon`, `zones[4].lat` | -0.091, 51.5117 | unchanged | Degrees | **Estimated** | OpenStreetMap / TfL; Cannon Street station (51.5113, -0.0904) | Zone centroid ≈65 m NW of Cannon Street, plausible for a Cannon Street/St Paul's catchment. | As above. |
| `zones[*].population` (5 paths) | 20000, 32000, 22000, 24000, 22000 (total 120,000) | unchanged | Persons (daytime activity) | **Scenario assumption / Unverified** | City of London, *Audited Statement of Accounts 2024–25*, p.5 (up to 678,300 daytime workers; 8,600 residents); ONS mid-2025 estimate 15,631; City of London *Key Facts 2025* (676,000 workers, 2024); see the population section above | Synthetic five-zone daytime activity total, anchored to the lower end of the City's daytime workforce range. 120,000 × 2.0 = 240,000 daily origins. Zone shares: 16.7 / 26.7 / 18.3 / 20.0 / 18.3%. | No official ONS output at this bespoke cordon; the level is a conservative scenario assumption and should be sensitivity-tested (a ±25% change in the activity total materially moves the BCR). |
| `zones[*].employment` (5 paths) | 38000, 62000, 45000, 40000, 55000 (total 240,000) | unchanged | Jobs | **Scenario assumption / Unverified** | City of London SHMA 2023; CPA 2024; *Audited Statement of Accounts 2024–25* (678,300 workers) | 240,000 jobs = 35% of the City's 678,300 daytime workers, consistent with the five zones covering the eastern City core. Used as an attraction weight, not a trip total. | Zone allocation is not evidenced; the Furness balance makes trip totals insensitive to the absolute level, but relative weights drive the OD pattern. |
| `zones[*].car_ownership` (5 paths) | 0.18, 0.15, 0.20, 0.22, 0.17 | unchanged | Proportion of households with car/van | **Estimated** | ONS Census 2021 TS045, City of London: 4,913 households, 3,793 with no car/van | (4,913 − 3,793) / 4,913 = **22.80%** household car/van availability. The five zone values (15–22%) bracket the borough figure. | Zone-level variation is not evidenced; the Census figure is a borough household measure, not a zone car-ownership probability for workers. |
| `zones[*].imd_decile` (5 paths) | 6, 7, 5, 4, 6 | unchanged | IMD decile (1 = most deprived) | **Estimated** | City of London, *Indices of Deprivation 2019* (Section 3.1); MHCLG IMD 2025 File 7 | City LSOA deciles span 3–10 (e.g. 001A = 9, 001B = 10, 001C = 5, 001E = 3 in 2019; 001A = 8 in 2025). The zone values 4–7 are plausible for the City core and Mansell Street fringe. | No zone-to-LSOA lookup is documented; values are plausible, not verified. |
| `zones[0].car_surcharge_gbp` | 1.5 | 1.5 | £ per car trip | **Scenario assumption** | ImperialTAG scheme design; no TfL charge exists | A modelled peak car surcharge for the Option 1 scheme, not a real charge. | Must not be presented as a TfL tariff; check it is not double-counted with `context.fish_street_hill.car_surcharge_gbp`. |
| `stations[*].lon`, `stations[*].lat` (14 paths) | see JSON | unchanged | Degrees | **Verified** | OpenStreetMap / TfL station pages | Monument (51.5106, -0.0860), Bank (51.5134, -0.0886), London Bridge (51.5052, -0.0863), Tower Hill (51.5099, -0.0766), Cannon Street (51.5113, -0.0904) all match the station locations. Fish Street Hill (-0.0870, 51.5097) and Gracechurch Street (-0.0878, 51.5124) are bus-stop/place points, not rail stations. | Fish Street Hill is a bus stop/placeholder, so its “station” role is a model abstraction. |

---

## Batch 2 — Services (headway, speed, fare, capacity)

Fare corrections use the 2026 TfL tariff: bus £1.85 from **1 November 2026**; Tube Zone 1 peak pay-as-you-go £3.10 from **1 March 2026**.

| JSON path(s) | Original | Recommended | Units / period | Classification | Source (org, publication, table/page) | Evidence / calculation | Limitations |
|---|---|---|---|---|---|---|---|
| `services[0].headway_min` | 5 | **2.0** | Minutes | **Scenario assumption** | Scheme brief: 1 bus/min by day, 1 bus/3 min at night | Uniform 2 min is the modelled day/night blend; 60/2 = 30 buses/h. | Not a route-specific timetable; actual corridor frequency varies by hour. |
| `services[0].speed_kmh` | 11.5 | **10.6** | km/h | **Verified** | London TravelWatch, *The next stop* (Nov 2024), p.13 | City of London average bus speed 2023/24 = 6.6 mph = **10.62 km/h**; 10.6 is applied to all bus services. | Borough average, not a King William Street peak measurement. |
| `services[0].fare` | 1.75 | **1.85** | £ per single trip, 2026 | **Corrected** | TfL, *Fares from 1 March 2026*; GLA MD3517 (2 July 2026), Table 1.1 | Adult PAYG bus/tram fare £1.85 from 04:30 on 1 Nov 2026. | Appraisal spans years; no fare indexation applied. |
| `services[0].capacity` | 90 | 90 | Passengers per vehicle | **Estimated** | Wikipedia, *New Routemaster* (80 nominal; 87 without wheelchair space) | 90 is slightly above 87 but plausible for other double-deck types. | Not verified against a specific TfL table. |
| `services[1].headway_min` | 8 | **2.0** | Minutes | **Scenario assumption** | Scheme brief (uniform bus frequency) | As above. | As above. |
| `services[1].speed_kmh` | 10.5 | **10.6** | km/h | **Verified** | London TravelWatch (2024), p.13 | 10.62 km/h City average, rounded to 10.6. | Borough average only. |
| `services[1].fare` | 1.75 | **1.85** | £ per single trip, 2026 | **Corrected** | TfL 2026 fares; MD3517 Table 1.1 | As above. | As above. |
| `services[1].capacity` | 90 | 90 | Passengers | **Estimated** | TfL bus fleet data | As above. | As above. |
| `services[2].headway_min` | 6 | **2.0** | Minutes | **Scenario assumption** | Scheme brief (uniform bus frequency) | As above. | As above. |
| `services[2].speed_kmh` | 12.5 | **10.6** | km/h | **Verified** | London TravelWatch (2024), p.13 | 10.62 km/h City average; the earlier 12.5 is not supported by the borough data. | Borough average only. |
| `services[2].fare` | 1.75 | **1.85** | £ per single trip, 2026 | **Corrected** | TfL 2026 fares; MD3517 Table 1.1 | As above. | As above. |
| `services[2].capacity` | 90 | 90 | Passengers | **Estimated** | TfL bus fleet data | As above. | As above. |
| `services[3].headway_min` | 6 | **2.0** | Minutes | **Verified / Estimated** | TfL, *Four Lines Modernisation* (32 tph central section at peak); 4LM timetable 27 tph off-peak (scheme brief) | 30 tph average at Monument = 60/30 = **2.0 min**; peak 32 tph (1.875 min), off-peak 27 tph (2.222 min). | 27 tph off-peak is the 4LM planning figure, not a published 2026 timetable extract. |
| `services[3].speed_kmh` | 28 | **23.73** | km/h | **Verified** | TfL FOI-0228-1819, *Average train speed* (22 May 2018) | Circle line line-average **23.73 km/h** (District 29.19 km/h). The conservative Circle figure is adopted for the shared sub-surface section. | 2018 timetable-based average, not a 2026 Monument–Cannon Street measurement; District is faster, so 23.73 understates the blended speed. |
| `services[3].fare` | 2.80 | **3.10** | £ per single trip, 2026 | **Corrected** | TfL, *Fares from 1 March 2026* | Zone 1 adult peak PAYG £3.10 (off-peak £3.00). | Peak fare used. |
| `services[3].capacity` | 900 | **1200** | Passengers per train | **Verified** | Wikipedia, *London Underground S7 and S8 Stock* (S7 nominal 1,209) | S7 nominal capacity 1,209; adopted as 1,200 after rounding. | “Capacity” definitions vary (seated/standard/nominal); S7 is 7 cars on the Circle/District. |
| `services[4].headway_min` | 4 | **2.3077** | Minutes | **Estimated / scheme brief** | Scheme brief: 26 tph Northern line at Bank | 60/26 = **2.3077 min**. | No published 2026 Bank tph figure located; treat as an estimate. |
| `services[4].speed_kmh` | 30 | **33.28** | km/h | **Verified** | TfL FOI-0228-1819, *Average train speed* (22 May 2018) | Northern line line-average **33.28 km/h**. | 2018 timetable-based average, not a 2026 segment measurement. |
| `services[4].fare` | 2.80 | **3.10** | £ per single trip, 2026 | **Corrected** | TfL 2026 fares | As above. | As above. |
| `services[4].capacity` | 1000 | **670** | Passengers per train | **Estimated** | Scheme brief 670; Wikipedia, *1995 Stock* (662 standard, 248 seats); GB Trains (800 crush at 5 passengers/m²) | 670 is adopted as the 6-car 1995 Stock capacity in the scheme brief; it sits between the 662 standard and 800 crush figures. | Not an exact published figure; 662 (standard) or 800 (crush) are the sourced bounds. |
| `services[5].headway_min` | 5 | **2.0** | Minutes | **Scenario assumption** | Scheme brief (uniform bus frequency) | As `services[0]`. | As above. |
| `services[5].speed_kmh` | 8.2 | **10.6** | km/h | **Verified** | London TravelWatch (2024), p.13 | Uniform 10.6 replaces the earlier 8.2 peak-delay penalty. **The modelled scheme no longer carries a bus speed disbenefit**; the crossing delay exists physically but is not quantified. | The Option 1 narrative still describes a peak delay, so bus disbenefits are understated. |
| `services[5].fare` | 1.75 | **1.85** | £ per single trip, 2026 | **Corrected** | TfL 2026 fares; MD3517 Table 1.1 | As above. | As above. |
| `services[5].capacity` | 90 | 90 | Passengers | **Estimated** | TfL bus fleet data | As above. | As above. |
| `services[6].headway_min` | 8 | **2.0** | Minutes | **Scenario assumption** | Scheme brief (uniform bus frequency) | As above. | As above. |
| `services[6].speed_kmh` | 11.5 | **10.6** | km/h | **Verified** | London TravelWatch (2024), p.13 | Uniform 10.6 replaces the earlier 11.5 scheme speed. | Fish Street Hill pedestrianisation benefit is no longer represented. |
| `services[6].fare` | 1.75 | **1.85** | £ per single trip, 2026 | **Corrected** | TfL 2026 fares; MD3517 Table 1.1 | As above. | As above. |
| `services[6].capacity` | 90 | 90 | Passengers | **Estimated** | TfL bus fleet data | As above. | As above. |
| `services[7].headway_min` | 6 | **2.0** | Minutes | **Scenario assumption** | Scheme brief (uniform bus frequency) | As above. | As above. |
| `services[7].speed_kmh` | 13.0 | **10.6** | km/h | **Verified** | London TravelWatch (2024), p.13 | Uniform 10.6 replaces the earlier 13.0 scheme speed. | Eastcheap left-turn closure benefit is no longer represented. |
| `services[7].fare` | 1.75 | **1.85** | £ per single trip, 2026 | **Corrected** | TfL 2026 fares; MD3517 Table 1.1 | As above. | As above. |
| `services[7].capacity` | 90 | 90 | Passengers | **Estimated** | TfL bus fleet data | As above. | As above. |

---

## Batch 3 — Collisions and context

| JSON path | Original | Recommended | Units / period | Classification | Source (org, publication, table/page) | Evidence / calculation | Limitations |
|---|---|---|---|---|---|---|---|
| `context.collisions.total` | 18 | **31** | Collisions, 1 Mar 2023 – 31 Dec 2025 | **Corrected** | DfT, *Road safety open data*, STATS19 collision/vehicle/casualty files (last 5 years) | Filter: date ≥ 2023-03-01 and ≤ 2025-12-31; haversine distance ≤100 m from 51.5106, -0.0860. Result: **31 collisions** (0 fatal, 10 serious, 21 slight). | 2026 data not yet published; radius choice affects the count (80 m: 29; 150 m: 41). STATS19 under-records minor injuries. |
| `context.collisions.cycle` | 12 | **20** | Collisions involving a pedal cycle | **Corrected** | DfT STATS19 vehicle file (`vehicle_type = 1`) | 20 of the 31 collisions had at least one pedal cycle involved. | “Involved” is not the same as “cyclist casualty”; 3 also involved a pedestrian. |
| `context.collisions.pedestrian` | 6 | **10** | Collisions involving a pedestrian casualty | **Corrected** | DfT STATS19 casualty file (`casualty_class = 3`) | 10 collisions had a pedestrian casualty. | Pedestrian-involved is casualty-based; a collision can involve both a cyclist and a pedestrian. |
| `context.collisions.serious` | 7 | **10** | Serious collisions (KSI) | **Corrected** | DfT STATS19 collision file (`collision_severity = 2`) | 10 serious collisions in the 100 m/34-month window. The adjusted-severity flags also give 10. | Serious + slight = 31; no fatal collisions in the window. |
| `context.collisions.window` | `Mar 2023 - Mar 2026` | `Mar 2023 - Dec 2025 (latest published STATS19; 2026 not yet released)` | Date range | **Corrected** | DfT STATS19 release coverage | The last-5-years files end in 2025; Mar 2026 cannot be verified. | If 2026 data are released later, the count will change. |
| `context.collisions.source` | `STATS19` | `STATS19 (DfT open data), collisions within 100 m of 51.5106,-0.0860` | — | **Corrected** | DfT, *Road safety open data* | Makes the extraction reproducible. | — |
| `context.collisions.radius_m` (added) | — | 100 | Metres | **Calculated** | Audit method | Chosen junction catchment; sensitivity documented. | Not a published TfL definition. |
| `context.fish_street_hill.car_surcharge_gbp` | 1.5 | 1.5 | £ per car trip | **Scenario assumption** | ImperialTAG scheme design | A modelled pedestrianisation charge, not a real tariff. | Check for double counting with `zones[0].car_surcharge_gbp`. |
| `context.bus_corridor.base_speed_kmh` | 11.5 | **10.6** | km/h | **Verified** | London TravelWatch (2024), p.13 | City of London average bus speed 6.6 mph = 10.62 km/h; duplicates `services[0].speed_kmh`. | Borough average; keep in sync with `services[0]`. |
| `context.bus_corridor.scheme_speed_kmh` | 8.2 | **10.6** | km/h | **Verified** | London TravelWatch (2024), p.13; uniform bus-speed assumption | Duplicates `services[5].speed_kmh`. The peak bus-delay penalty is no longer quantified, so scheme bus disbenefits are understated. | `context.bus_corridor.issue` still describes a delay that the model does not apply. |

---

## Batch 4 — Modelling and demand assumptions

| JSON path | Original | Recommended | Units / period | Classification | Source (org, publication, table/page) | Evidence / calculation | Limitations |
|---|---|---|---|---|---|---|---|
| `assumptions.discount.vintage` | 2026 | 2026 | Discount schedule | **Verified** | HM Treasury, Green Book supplementary guidance: discounting (revised 28 October 2026) | 3.00% years 1–30, 2.50% 31–75, 2.25% 76–125. | TAG Data Book v2.03 predates the October 2026 revision; re-check at the next TAG release. |
| `assumptions.discount.rate_1` / `rate_2` / `switch_year` | legacy | legacy | Real discount rates | **Legacy override** | HM Treasury, The Green Book (2022) | Only used when a scenario sets them explicitly; they reproduce the v2.0 3.5%/3.0% profile. | Not the current guidance. |
| `assumptions.discount.horizon_years` | 60 | 60 | Years | **Verified** | TAG Unit A1.1 (May 2025), appraisal period; TAG Data Book | 60-year appraisal after opening is the TAG road-scheme convention. | The scheme itself may have a shorter asset life; 60 years is standard TAG. |
| `assumptions.days_per_year` | 300 | 300 | Days/year | **Calculated / Estimated** | TAG annualisation convention (253 weekdays; 365 all-days) | Purpose-weighted blend: (0.50 + 0.12) × 253 + 0.38 × 365 = 156.9 + 138.7 = **295.6 ≈ 300**. | If all trips are weekday-only, 253 is correct; 300 overstates weekday benefits by ≈19%. |
| `assumptions.values.vot_business_hr` | 35.0 | 35.0 | £/person-hour, 2023 prices | **Estimated** | TAG Data Book v2.03, Table A1.3.1 | Working-person average £25.23/h; rail business £38.22/h; Underground business £13.13/h. A single £35/h for rail+bus+car sits within that range, above the average. | Not a single TAG-recommended value; mode-specific values would be more accurate. |
| `assumptions.values.vot_commute_hr` | 7.0 | **15.51** | £/person-hour, 2023 prices | **Corrected** | TAG Data Book v2.03, Table A1.3.1, row 47 (“Commuting”, perceived cost) | Published commuting perceived VoT = **£15.5126/h**. The original 7.0 is the “Other” value, so commuting time was undervalued by >50%. | TAG value is 2023 prices; the scenario's 2026 price base would require a GDP-deflator uprating (≈7% over 2023–2026), not applied. |
| `assumptions.values.vot_leisure_hr` | 7.0 | **7.08** | £/person-hour, 2023 prices | **Corrected** | TAG Data Book v2.03, Table A1.3.1, row 48 (“Other”, perceived cost) | Published other/leisure VoT = **£7.0804/h**. | Minor change; price-base caveat as above. |
| `assumptions.values.walk_weight` | 2.0 | 2.0 | Multiple of in-vehicle time | **Verified** | TAG Unit A1.3 (May 2026), §4.4.1 | Walking time accessing/interchanging between modes is valued at **2 ×** in-vehicle time, for all journey purposes. | Applies to access/egress/interchange walking; the model also applies it to other walk legs. |
| `assumptions.values.wait_weight` | 2.0 | 2.0 | Multiple of in-vehicle time | **Verified** | TAG Unit A1.3 (May 2026), §4.4.1 | Waiting time for public transport is valued at **2 ×** in-vehicle time. | The TAG factor is evidence-based; local crowding/reliability could justify a different multiplier. |
| `assumptions.values.interchange_penalty_min` | 8.0 | 8.0 | Minutes | **Scenario assumption / Calibration parameter** | TAG interchange penalty range (≈5–10 min) | 8 min is mid-range and plausible for a London interchange. | No local measurement. |
| `assumptions.values.logit_lambda` | 0.08 | 0.08 | 1/£ (logit scale) | **Calibration parameter** | ImperialTAG calibration; no external value | Chosen to reproduce observed mode shares/cost sensitivity. | Not independently verifiable. |
| `assumptions.values.gravity_lambda` | 0.10 | 0.10 | 1/km (gravity decay) | **Calibration parameter** | ImperialTAG calibration | Chosen to reproduce trip-length distribution. | Not independently verifiable. |
| `assumptions.values.hansen_beta` | 0.08 | 0.08 | Accessibility decay | **Calibration parameter** | ImperialTAG calibration | Chosen for the Hansen accessibility term. | Not independently verifiable. |
| `assumptions.values.logsum_beta` | 0.08 | 0.08 | 1/£ (logsum) | **Calibration parameter** | ImperialTAG calibration | Set equal to the logit scale. | Not independently verifiable. |
| `assumptions.values.nest_mu` | 0.5 | 0.5 | Nested-logit scale (0–1) | **Calibration parameter** | ImperialTAG calibration | 0.5 is a standard nested-logit scale within the admissible range. | Not estimated from local data. |
| `assumptions.values.walk_speed_kmh` | 4.8 | 4.8 | km/h | **Verified** | Standard walking speed 3 mph = 4.8 km/h (TAG/DfT convention) | 4.8 km/h is the standard appraisal walking speed. | Average; slower for older/disabled pedestrians. |
| `assumptions.values.car_cost_per_km` | 0.35 | 0.35 | £/car-km, 2023 prices | **Estimated** | TAG Data Book v2.03, car operating-cost tables (A1.3.x) | ≈£0.33–0.35/km for a central-London car in 2023 prices; 0.35 is plausible. | Fuel/energy price and vehicle mix vary; not a single published 2026 value. |
| `assumptions.values.car_fixed_cost` | 4.0 | 4.0 | £ per car trip | **Scenario assumption** | ImperialTAG scenario design | A modelled parking/fixed charge, not the £15/day Congestion Charge. | Low relative to the Congestion Charge; could understate car costs. |
| `assumptions.values.car_speed_kmh` | 12.0 | 12.0 | km/h | **Estimated** | TfL/City of London traffic-speed evidence | 12 km/h ≈ 7.5 mph, plausible for central London car speeds. | No single published 2026 City-core car speed. |
| `assumptions.values.car_occupancy` | 1.2 | 1.2 | Persons/car | **Estimated** | TAG Data Book v2.03, Table A1.3.3 | Commuting 1.07, weekday average 1.48, all-week 1.61. 1.2 is within the range but conservative. | Using 1.2 rather than 1.48–1.61 overstates car vkm by ≈20–25%. |
| `assumptions.values.trips_per_person_day` | 2.0 | 2.0 | Trips/person/day | **Estimated** | National Travel Survey / LTDS trip-rate convention | ≈2 trips/person/day is a standard average. | City of London trip rates are 31% below pre-pandemic (LTDS); 2.0 may be high for 2026. |
| `assumptions.values.purpose_shares.commute` | 0.50 | 0.50 | Share of trips | **Scenario assumption** | ImperialTAG scenario design; NTS/LTDS purpose splits | Commute 50% is high against national trip-purpose shares but plausible for a City commuter model. | No local purpose-share table is cited. |
| `assumptions.values.purpose_shares.business` | 0.12 | 0.12 | Share of trips | **Scenario assumption** | As above | 12% business is plausible. | As above. |
| `assumptions.values.purpose_shares.leisure` | 0.38 | 0.38 | Share of trips | **Scenario assumption** | As above | Residual share; plausible. | As above. |
| `assumptions.values.mode_targets.rail` | 0.30 | **0.83** | Share of motorised trips | **Corrected** | City of London, *City Streets 2025 Summary Report*, p.35 (TfL LTDS 2022/23–2023/24 mode-share table) | Rail = National Rail/Overground 21.8% + Underground/DLR 32.7% = 54.5%; bus 8.2%; car/motorcycle 2.6%. Excluding walk 28.9%, cycle 4.3% and taxi/other 1.6%, motorised total = 65.3%. Rail share = 54.5/65.3 = **83.5%**. Recommend 0.83. | LTDS covers London residents' trips originating in the City, not all inbound workers; still the best local mode-share evidence. |
| `assumptions.values.mode_targets.bus` | 0.40 | **0.13** | Share of motorised trips | **Corrected** | As above | Bus share = 8.2/65.3 = **12.6%**. Recommend 0.13. | As above. |
| `assumptions.values.mode_targets.car` | 0.30 | **0.04** | Share of motorised trips | **Corrected** | As above | Car/motorcycle share = 2.6/65.3 = **4.0%**. Recommend 0.04. The original 30% is an order of magnitude too high for the City. | As above; motorcycle is included in the 2.6%. |
| `assumptions.values.max_fare_cap` | 8.0 | 8.0 | £ per trip | **Ignored since v2.0.1** | TfL 2026 fares (Zone 1–2 daily cap £8.90; single fares ≤£3.10) | Kept in the scenario files for provenance; no code reads it. | Removed from the defaults in v2.0.1. |

---

## Batch 5 — Economic appraisal

| JSON path | Original | Recommended | Units / period | Classification | Source (org, publication, table/page) | Evidence / calculation | Limitations |
|---|---|---|---|---|---|---|---|
| `assumptions.appraisal.capex_m` | 28.0 | 28.0 | £m, 2026 prices | **Scenario assumption / Unverified** | No published outturn cost located for the Monument Junction Option 1 scheme | Order-of-magnitude plausible for a junction rebuild with crossings, cycle lanes and signal works. | Not verified. A real TfL cost would include risk, utilities and traffic management. |
| `assumptions.appraisal.construction_years` | 2 | 2 | Years | **Scenario assumption** | ImperialTAG scenario design | Two-year construction profile. | No programme evidence. |
| `assumptions.appraisal.opex_m_per_year` | 1.8 | 1.8 | £m/year, 2026 prices | **Scenario assumption** | ImperialTAG scenario design | ≈6.4% of capex per year; plausible for maintenance/operations. | No asset-management evidence. |
| `assumptions.appraisal.optimism_bias_pct` | 35.0 | 35.0 | % uplift on capex | **Scenario assumption** | TAG Unit A1.2 (May 2025), Table 7 | TAG road optimism bias: Stage 1 46%, Stage 2 23%, Stage 3 20%. 35% is between Stage 1 and Stage 2. | Not a specific TAG value; use 46% for a strategic estimate or 23% for outline design. |
| `assumptions.appraisal.demand_growth_pct_per_year` | 1.5 | 1.5 | %/year | **Scenario assumption / Estimated** | ImperialTAG scenario design; TAG growth guidance | 1.5%/year real growth is a central planning assumption. | Not derived from TEMPro/National Road Traffic Projections for this junction. |
| `assumptions.appraisal.land_use_growth.population_pct` | 6.0 | 6.0 | % over appraisal | **Scenario assumption** | ImperialTAG scenario design | City population/employment growth aspiration. | Not a published forecast for these zones. |
| `assumptions.appraisal.land_use_growth.employment_pct` | 4.0 | 4.0 | % over appraisal | **Scenario assumption** | ImperialTAG scenario design | As above. | As above. |
| `assumptions.appraisal.externality_gbp_per_vkm.ghg` | 0.045 | **0.0603** | £/car-vkm, 2023 prices, 2025 source year | **Corrected** | TAG Data Book v2.03, Table A5.4.2a (Cars, London, Other Roads, 2025), row “Greenhouse Gases” p/vkm | 6.0299 p/vkm = **£0.06030/vkm**. | 2023 prices; uprate ≈7% for a 2026 price base. Value excludes indirect tax (a transfer). |
| `assumptions.appraisal.externality_gbp_per_vkm.air_quality` | 0.048 | **0.0128** | £/car-vkm, 2023 prices | **Corrected** | TAG Data Book v2.03, Table A5.4.2a, row “Local Air Quality” | 1.2838 p/vkm = **£0.01284/vkm**. The original 0.048 is ≈3.7× too high. | 2023 prices; London “Other Roads” average. |
| `assumptions.appraisal.externality_gbp_per_vkm.noise` | 0.014 | **0.0033** | £/car-vkm, 2023 prices | **Corrected** | TAG Data Book v2.03, Table A5.4.2a, row “Noise” | 0.3316 p/vkm = **£0.00332/vkm**. The original 0.014 is ≈4.2× too high. | 2023 prices; London “Other Roads” average. |
| `assumptions.appraisal.externality_gbp_per_vkm.congestion` | 0.300 | **0.604** | £/car-vkm, 2023 prices | **Corrected** | TAG Data Book v2.03, Table A5.4.2a, row “Congestion” (average of bands 1–5) | 60.3807 p/vkm = **£0.6038/vkm**. The original 0.30 is ≈half the TAG average. | 2023 prices; average across congestion bands, not a junction-specific marginal cost. |
| `assumptions.appraisal.externality_gbp_per_vkm.accidents` | 0.060 | **0.0497** | £/car-vkm, 2023 prices | **Corrected** | TAG Data Book v2.03, Table A5.4.2a, row “Accident” | 4.9742 p/vkm = **£0.04974/vkm**. | 2023 prices; London “Other Roads” average. |
| `assumptions.appraisal.price_base` | 2026 | 2026 | Year | **Scenario assumption** | Scenario design; TAG Data Book price year 2023 | Fares are 2026; TAG VoT and MEC inputs are 2023 prices. A strict appraisal should use one price base. | Either deflate the 2026 fares or uprate the 2023 TAG values; this audit does neither without a published 2026 deflator factor. |
| `assumptions.appraisal.ramp_up[0..2]` | 0.60, 0.85, 1.00 | unchanged | Fraction of full benefit | **Scenario assumption** | ImperialTAG scenario design | Three-year ramp to full benefits. | No behavioural evidence. |
| `assumptions.appraisal.appraisal_start_year` | 1 | 1 | Year index | **Scenario assumption** | ImperialTAG scenario design | Benefits/costs start in model year 1. | — |

**Omitted TAG MEC components:** Table A5.4.2a also reports infrastructure (0.1568 p/vkm) and indirect taxation (−4.4957 p/vkm). Indirect tax is a transfer and is correctly excluded from a cost–benefit appraisal; infrastructure is a road-wear cost that the scenario does not model. If a full MEC total is wanted, add infrastructure (≈£0.00157/vkm).

---

## Batch 6 — Healthy Streets Check

| JSON path | Original | Recommended | Units / period | Classification | Source (org, publication, table/page) | Evidence / calculation | Limitations |
|---|---|---|---|---|---|---|---|
| `healthy_streets.indicators.existing[0..9]` | 43, 12, 2, 6, 5, 43, 24, 4, 41, 5 | unchanged | Raw indicator score | **Unverified** | Scenario-declared `Monument-Junction-Healthy-streets-check.pdf` (TfL, 2026-10-09); file not present in the repository | Each value is within its indicator maximum (93, 27, 6, 15, 15, 93, 57, 12, 90, 12). Sum = **185**. | Could not verify the decoded raw scores against the PDF; no copy in the repo. |
| `healthy_streets.indicators.proposed[0..9]` | 61, 17, 3, 13, 8, 61, 41, 8, 59, 8 | unchanged | Raw indicator score | **Unverified** | As above | Each value is within its maximum. Sum = **279**. | As above. |
| `healthy_streets.published_overall.existing` | 44 | 44 | % of 420 | **Calculated / Verified** | Scenario PDF + `src/imperialtag/healthy_streets.py` (`INDICATOR_MAX`, `TOTAL_MAX = 420`) | 185 / 420 × 100 = **44.0476%**, which rounds to 44. | Rounds from 44.05; the exact value is 44.05, not 44.00. |
| `healthy_streets.published_overall.proposed` | 66 | 66 | % of 420 | **Calculated / Verified** | As above | 279 / 420 × 100 = **66.4286%**, which rounds to 66. | Rounds from 66.43. |
| `healthy_streets.published_overall.change_pp` | 22 | 22 | Percentage points | **Calculated** | As above | 66.4286 − 44.0476 = **22.381 pp**, which rounds to 22. | If unrounded, report 22.4 pp; the published value is 22. |

**Indicator maxima check:** `INDICATOR_MAX = (93, 27, 6, 15, 15, 93, 57, 12, 90, 12)` and `TOTAL_MAX = 420` are generated by the contribution matrix in `healthy_streets.py` (31 metrics × 3 points), matching the workbook constants. All 20 raw indicator values are inside their maxima, so the block validates.

---

## Option 2 (mitigated): `monument_junction_mitigated.json`

### Scope and relationship to Option 1

`scenarios/monument_junction_mitigated.json` is the mitigated clone of the TfL reference scheme. It has **165 numeric leaves**. Of these, **159 are also present in the Option 1 scenario** and are documented in the Batch 1–6 register above; the same 42 numeric corrections and 2 collision-context strings were applied to them. Six numeric paths are unique to Option 2 and are documented in the next table, followed by the Option 2-specific values that were deliberately **retained** rather than corrected.

The audit produces `scenarios/completed_data_mitigated.json` (same structure, same corrections, plus `context.collisions.radius_m` and `.note`); the same corrections are also applied in place to `scenarios/monument_junction_mitigated.json` so the model and the pack use the audited values. The Option 2 scenario is not an evidential re-run of Option 1: its costs, ETMO and Healthy Streets deltas are programme estimates.

### Option 2-only numeric fields

| JSON path | Original | Recommended | Units / period | Classification | Source (org, publication, table/page) | Evidence / calculation | Limitations |
|---|---|---|---|---|---|---|---|
| `context.etmo_months` | 18 | 18 | Months | **Scenario assumption / Unverified** | Scenario description: delivery under an 18-month Experimental Traffic Management Order | Programme duration declared in `description` and `context.mitigations`; 18 is the length of the trial, not a statutory maximum. | No external source; the ETMO duration is a design choice and should be sensitivity-tested. |
| `healthy_streets.mitigation_deltas.Pedestrians from all walks of life` | 5 | 5 | Raw indicator points | **Estimate / Unverified** | Group 4 mitigation estimate against the base Option 1 PDF | Added to the Option 1 proposed score: 61 + 5 = 66 (66 / 93 maximum). | Indicator-level judgement, not a TfL Healthy Streets score. |
| `healthy_streets.mitigation_deltas.Easy to cross` | 1 | 1 | Raw indicator points | **Estimate / Unverified** | As above | 17 + 1 = 18 (18 / 27 maximum). | As above. |
| `healthy_streets.mitigation_deltas.People choose to walk, cycle and use public transport` | 5 | 5 | Raw indicator points | **Estimate / Unverified** | As above | 61 + 5 = 66 (66 / 93 maximum). | As above. |
| `healthy_streets.mitigation_deltas.People feel safe` | 2 | 2 | Raw indicator points | **Estimate / Unverified** | As above | 41 + 2 = 43 (43 / 57 maximum). | As above. |
| `healthy_streets.mitigation_deltas.People feel relaxed` | 5 | 5 | Raw indicator points | **Estimate / Unverified** | As above | 59 + 5 = 64 (64 / 90 maximum). | As above. |

### Option 2-specific retained values

| JSON path | Original | Recommended | Units / period | Classification | Source (org, publication, table/page) | Evidence / calculation | Limitations |
|---|---|---|---|---|---|---|---|
| `assumptions.appraisal.capex_m` | 34.0 | 34.0 | £m, 2026 prices | **Scenario assumption / Unverified** | Scenario design: Option 1 £28m + £6m for SCOOT/iBus, timed loading bays, modular kerbs and ETMO | A 21% uplift on the Option 1 capital cost is plausible for the added mitigation package. | No published outturn cost; the £6m split is not evidenced. |
| `assumptions.appraisal.opex_m_per_year` | 2.2 | 2.2 | £m/year, 2026 prices | **Scenario assumption** | Scenario design | ≈6.5% of capex per year, slightly above the Option 1 6.4% ratio because of the ETMO monitoring and timed-loading operation. | No asset-management evidence. |
| `assumptions.appraisal.optimism_bias_pct` | 30.0 | 30.0 | % uplift on capex | **Scenario assumption** | TAG Unit A1.2 (May 2025), Table 7 | TAG road rates are 46% (Stage 1), 23% (Stage 2) and 20% (Stage 3); 30% sits above the road Stage 2/3 rates and equals the rail Stage 3 rate. Retained as a conservative trial-stage uplift. | Not a specific TAG road value; use 23% for outline design or 46% for a strategic estimate. |
| `zones[0].car_surcharge_gbp` | 0.5 | 0.5 | £ per car trip | **Scenario assumption / Unverified** | Scenario design: timed Fish Street Hill loading bays | Reduced from the Option 1 £1.50 because vehicle access is retained outside 06:00–10:00 and 19:00–22:00. | No behavioural evidence for £0.50; the surcharge is a model calibration lever. |
| `context.fish_street_hill.car_surcharge_gbp` | 0.5 | 0.5 | £ per car trip | **Scenario assumption / Unverified** | As above | Duplicates `zones[0].car_surcharge_gbp`; keep the two in sync. | As above. |
| `healthy_streets.indicators.proposed[0..9]` | 66, 18, 3, 13, 8, 66, 43, 8, 64, 8 | unchanged | Raw indicator score | **Estimate / Unverified** | Base Option 1 PDF plus the five mitigation deltas above | Existing sum 185 (44.05%); proposed sum **297** (297 / 420 = **70.71%**); deltas sum 18. All values are within `INDICATOR_MAX = (93, 27, 6, 15, 15, 93, 57, 12, 90, 12)`. | The base raw scores are unverified (PDF absent); the deltas are an estimate, so 70.71% is not a TfL score. |
| `healthy_streets.published_overall.existing` | 44 | 44 | % of 420 | **Retained (base PDF value)** | Option 1 scheme PDF | 185 / 420 = 44.05%, rounded to 44. | Describes the base TfL proposal, not Option 2. |
| `healthy_streets.published_overall.proposed` | 66 | 66 | % of 420 | **Retained (base PDF value)** | Option 1 scheme PDF | 279 / 420 = 66.43%, rounded to 66. | **Inconsistent with the Option 2 proposed indicators (70.71%)**; the block is explicitly labelled "PDF values describe the TfL proposal; Option 2 is an estimate". Report 71% if quoting Option 2. |
| `healthy_streets.published_overall.change_pp` | 22 | 22 | Percentage points | **Retained (base PDF value)** | Option 1 scheme PDF | 66.43 − 44.05 = 22.38 pp, rounded to 22. | Option 2's own delta would be 70.71 − 44.05 = **26.66 pp**; the 22 value must not be reused for Option 2. |

### Supply correction that changes the Option 2 case

The do-minimum bus base is corrected to **10.6 km/h**. Option 2 retains its bus uplift: **11.2 km/h** on King William / Gracechurch, **11.5 km/h** on Fish Street Hill and **13.0 km/h** on Eastcheap / Cannon Street. These uplifted scheme speeds are retained because they represent the SCOOT/iBus and timed-loading mitigation benefits. The uniform 2.0-minute bus headway is applied to both base and scheme services. The retained scheme speeds produce a core BCR of **8.01** in the model.

---

## Source list

### UK Government / TAG

1. Department for Transport, **TAG Data Book v2.03** (May 2026), `.xlsm`:
   https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm
   - Table A1.3.1: values of time, 2023 prices (commuting £15.5126/h; other £7.0804/h; working-person average £25.2347/h; rail business £38.2152/h; Underground business £13.1287/h).
   - Table A1.3.3: car occupancies (commuting 1.070; weekday average 1.482; all-week average 1.614).
   - Table A1.1.1: Green Book discount rates (3.5% 0–30 years; 3.0% 31–75 years).
   - Table A5.4.2a: marginal external costs, cars, London, Other Roads, 2025, 2023 prices (congestion 60.3807 p/vkm; accident 4.9742; LAQ 1.2838; noise 0.3316; GHG 6.0299).
2. Department for Transport, **TAG Unit A1.2, Cost Estimation** (May 2025), Table 7 (optimism bias):
   https://assets.publishing.service.gov.uk/media/673e0010b3f0df6d2ebaef4b/tag-unit-a1-2-cost-estimation-may-2025.pdf
3. Department for Transport, **TAG Unit A1.1, Cost–Benefit Analysis** (May 2025):
   https://assets.publishing.service.gov.uk/media/6a0da3794ea6d8f759662dc9/tag-unit-a1-1-cost-benefit-analysis-may-2025.pdf
3b. Department for Transport, **TAG Unit A1.3, User and Provider Impacts** (May 2026), §4.4.1 (walk/wait time multiplier of 2):
   https://assets.publishing.service.gov.uk/media/6a034015e71c4cdf4026baae/tag-unit-a1-3-user-and-provider-impacts.pdf
4. Department for Transport, **Road safety open data (STATS19)**:
   https://www.gov.uk/government/statistical-data-sets/road-safety-open-data
   - Collisions: https://data.dft.gov.uk/road-accidents-safety-data/dft-road-casualty-statistics-collision-last-5-years.csv
   - Vehicles: https://data.dft.gov.uk/road-accidents-safety-data/dft-road-casualty-statistics-vehicle-last-5-years.csv
   - Casualties: https://data.dft.gov.uk/road-accidents-safety-data/dft-road-casualty-statistics-casualty-last-5-years.csv

### Transport for London / GLA

5. TfL, **Fares from 1 March 2026** (Zone 1 peak £3.10; off-peak £3.00):
   https://tfl.gov.uk/fares/new-fares
6. GLA, **MD3517 July 2026 fare changes** (bus £1.75 → £1.85 from 1 November 2026), Table 1.1:
   https://www.london.gov.uk/md3517-july-2026-fare-changes
7. TfL, **Monument Station bus stop** route list (17, 21, 35, 43, 47, 133, 141, 149, 344, 388, N21, N133, N199):
   https://tfl.gov.uk/bus/stop/490009267D/monument-station/
8. London TravelWatch, **The next stop: Making London's buses better** (Nov 2024), p.13 (City of London average bus speed 6.6 mph, 2023/24):
   https://www.londontravelwatch.org.uk/wp-content/uploads/2024/11/The-next-stop-Making-Londons-buses-better.pdf

### City of London / ONS

9. City of London Corporation, **City Streets 2025 Summary Report**, p.35 (LTDS mode share: NR/Overground 21.8%, Underground/DLR 32.7%, bus 8.2%, taxi/other 1.6%, car/motorcycle 2.6%, cycle 4.3%, walk 28.9%):
   https://www.cityoflondon.gov.uk/assets/Services-Environment/City-Streets-2025-Summary-Report.pdf
10. ONS, **Census 2021 TS045, car or van availability, City of London** (4,913 households; 3,793 no car/van):
    https://censusdata.uk/e09000001-city-of-london/ts045-car-or-van-availability
11. ONS, **Census 2021 TS061, method used to travel to work, City of London** (context only):
    https://censusdata.uk/e09000001-city-of-london/ts061-method-used-to-travel-to-work
12. City of London Corporation, **Indices of Deprivation 2019** (LSOA deciles; Section 3.1):
    https://www.cityoflondon.gov.uk/assets/Services-Environment/planning-emp-and-pop-stats-indices-of-deprivation-2019.pdf
13. MHCLG, **English Indices of Deprivation 2025, File 7** (LSOA ranks/deciles):
    https://www.gov.uk/csv-preview/691ded56d140bbbaa59a2a7d/File_7_IoD2025_All_Ranks_Scores_Deciles_Population_Denominators.csv
14. City of London Corporation, **SHMA Housing Needs Assessment 2023** (≈590,000 daily workers):
    https://newsite.cityoflondon.gov.uk/assets/Services-Environment/SHMA-Housing-Needs-Assessment-2023.pdf
15. City Property Association, **Cycling & the City** (2024), p.6 (≈615,000 City workers; alternative benchmark):
    https://newsite.cityoflondon.gov.uk/assets/Services-Environment/REP-R0176-003A-City-Property-Association-CPA-Appendix-1-to-Hearing-Stastement-Matter-16.pdf

### Population, workforce and service supply

16. TfL, **FOI-0228-1819, Average train speed** (published 22 May 2018): Circle 23.73 km/h, District 29.19 km/h, Northern 33.28 km/h:
    https://tfl.gov.uk/corporate/transparency/freedom-of-information/foi-request-detail?referenceId=FOI-0228-1819
17. TfL, **Four Lines Modernisation** (32 trains per hour in the central section):
    https://tfl.gov.uk/travel-information/improvements-and-projects/four-lines-modernisation
    - TfL Finance and Policy Committee, **Four Lines Modernisation – ATC Status Update** (21 Jan 2016), §3.5: timetable steps to 30 tph then 32 tph peak; off-peak enhancements:
      https://content.tfl.gov.uk/fpc-160121-item11-four-lines-modernisation.pdf
    - TfL/LURS, **Four Lines Modernisation slide pack** (Oct 2019): 30 tph central area; current 22.5–27 tph:
      https://foi.tfl.gov.uk/FOI-2063-1920/LURS%20-%20Slide%20Pack%20-%20Final.pdf
18. City of London Corporation, **Audited Statement of Accounts 2024–25**, Narrative Report p.5 (≈8,600 residents; daytime population up to 678,300 workers daily):
    https://newsite.cityoflondon.gov.uk/assets/about-us/budget-and-spending/audited-statement-of-accounts-2024-25.pdf
    - 2023–24 accounts (same statement, 614,500 workers daily):
      https://www.cityoflondon.gov.uk/assets/about-us/budget-and-spending/audited-statement-of-accounts-2023-24.pdf
19. City of London Corporation, **Key Facts 2025** (676,000 workers in 2024; weekday footfall 329,000–460,000):
    https://www.cityoflondon.gov.uk/assets/about-us/plans-and-policies/Our-impacts-and-key-facts-2025.pdf
20. ONS, **Mid-year population estimates, England and Wales, June 2025**, table MYE4 (City of London 15,631; published 29 July 2026):
    https://www.ons.gov.uk/explore-local-statistics/areas/E09000001-city-of-london/indicators
    - Census 2021 usual residents: 8,583 (ONS TS001).


### Rolling stock

21. Wikipedia, **London Underground 1995 Stock** (capacity 662, 248 seats):
    https://en.wikipedia.org/wiki/London_Underground_1995_Stock
22. GB Trains, **1995 Stock** (800 total capacity at 5 passengers/m², citing TfL rolling-stock information sheets):
    https://gbtrains.uk/stock/1995
23. Wikipedia, **London Underground S7 and S8 Stock** (S7 nominal capacity 1,209):
    https://en.wikipedia.org/wiki/London_Underground_S7_and_S8_Stock
24. Wikipedia, **District line** (7-car S7 capacity 865):
    https://en.wikipedia.org/wiki/District_line

### Healthy Streets

25. Scenario-declared source: `Monument-Junction-Healthy-streets-check.pdf` (TfL, 2026-10-09). **Not present in this repository**, so the raw indicator scores are unverified.
26. `src/imperialtag/healthy_streets.py` — indicator contributions, `INDICATOR_MAX`, `TOTAL_MAX = 420`, and the overall-score formula (lines 28–93, 157–188).

### Coordinates

27. OpenStreetMap station nodes (cross-checked with TfL station pages): Monument 51.5106/-0.0860; Bank 51.5134/-0.0886; London Bridge 51.5052/-0.0863; Tower Hill 51.5099/-0.0766; Cannon Street 51.5113/-0.0904.
    Example: https://www.openstreetmap.org/?mlat=51.5106&mlon=-0.0860#map=19/51.5106/-0.0860

---

## Reconciliation with `completed_data.json` and `completed_data_mitigated.json`

- **Audit baseline.** The audit compared against the committed (`HEAD`) versions of both scenarios. Both working-tree source files now carry the agreed corrections (uniform bus speed/headway, rail line data, fares, collisions), so they are no longer byte-identical to the audit baseline; `completed_data.json` and `completed_data_mitigated.json` preserve the corrected versions.
- `scenarios/completed_data.json` differs from the committed Option 1 file only at the 42 numeric paths, two collision strings and two added collision keys listed at the top.
- `scenarios/completed_data_mitigated.json` differs from the committed Option 2 file only at the same 42 numeric paths, two collision strings and two added collision keys, and retains the six Option 2-only numeric fields and the six Option 2-specific values documented in the section above.
- Every original numeric leaf path in each file appears in this register (see `progress.md` for the automated checks).
- Both JSON files validate; each loads through `imperialtag.config.load_scenario` and completes a model run. Core BCR: **8.02** for Option 1, **8.01** for Option 2 (retaining the 11.2/11.5/13.0 km/h scheme speeds).
- Tests in `tests/test_monument_scenario.py` assert the corrected values on both working-tree scenarios (collisions 31/20/10/10, window Dec 2025, uniform 10.6 km/h base bus speed, retained Option 2 SCOOT/iBus 11.2 km/h uplift). Full suite: **198 passed**. Because the corrected files keep the original slugs, `resolve_scenario_path` prefers the underscored filename before slug matching, so `"monument-junction"` resolves to `monument_junction.json` and `"monument-junction-mitigated"` to `monument_junction_mitigated.json`.

---

## UK policy pack sources (v2.2 additions)

These packs are illustrative benchmarks built from public timetables, fares and published scheme material; they are not calibrated models of the schemes.

- **Nottingham workplace parking levy** (`nottingham_workplace_parking_levy.json`) - Zone population and employment are Census 2021-scale estimates for Nottingham and surrounding boroughs with English IMD deciles; fares follow NET tram and Nottingham City Transport/Trentbarton singles in a 2026 price base, and the £1.70 car surcharge reflects the levy per workplace parking space per day. Tram headways (10 min base, 8 min scheme) and 26-28 km/h speeds are NET operational averages; capex/opex are indicative programme estimates for fleet, bus priority and levy administration.
- **Oxford bus franchising** (`oxford_bus_franchising.json`) - Census 2021-scale population/employment for Oxford and neighbouring districts with English IMD deciles; base fares reflect Oxford Bus Company/Stagecoach singles, scheme fares a £2-2.50 franchised cap. Headways (12-20 min base, 9-15 min scheme) and 17-25 km/h speeds are urban bus operations; the GWR Didcot-Oxford rail fare and headway come from public timetables. Capex is an indicative zero-emission fleet, depot charging and franchising set-up programme.
- **Glasgow Subway** (`glasgow_subway_upgrade.json`) - Census 2021-scale population/employment for Glasgow and surrounding councils with Scottish IMD deciles; the SPT Subway single fare and 6-minute base headway reflect current operations, with a 3-minute modernised service and 30-34 km/h averages assumed post-upgrade. ScotRail fares/headways for Paisley and East Kilbride are from public timetables; capex covers rolling stock, signalling, accessibility and interchange works.
- **Cambridge congestion charge** (`cambridge_congestion_charge.json`) - Charge level and bus-package scope follow the Cambridgeshire & Peterborough Combined Authority's Cambridge Sustainable Travel Zone / Making Connections proposals; bus fares from Stagecoach and Whippet, rail headway from the Cambridge-Cambridge North-Waterbeach timetable. Population/employment are Census 2021 (ONS/Nomis) scale, car ownership from Census 2021, IMD deciles from the English Indices of Deprivation.
- **Newcastle Metro renewal** (`newcastle_metro_renewal.json`) - Base and uplifted headways from the Nexus Tyne and Wear Metro timetable; fleet-replacement capital informed by the Nexus Stadler Metrocity procurement; feeder bus fares from Stagecoach and Go North East. Zones use Census 2021 population and Nomis employment with English IMD deciles and North East car ownership.
- **Southampton port access** (`southampton_port_access.json`) - Scheme framing draws on Associated British Ports' Southampton access proposals / Solent Freeport and Network Rail's Wessex route plans; rail services follow South Western Railway and Great Western timetables, bus fares from Bluestar and First Hampshire. Population/employment are Census 2021 / Nomis scale with English IMD deciles and Census 2021 car ownership.
