# TAG Parameters for ImperialTAG v2.1

Verified parameter table for UK transport appraisal, prepared 15 December 2026 and
imported into `src/imperialtag/params.py` (roadmap TAG-02): the registry is now
authoritative for every scenario default, `params.to_price_base` converts 2023
prices with the GDP deflator series and `params.vot_uprating` applies the
1.5%/yr real value-of-time growth. This document stays as the research record
behind those entries.

**Authority used:** TAG Data Book v2.03 (May 2026), downloaded from GOV.UK and read
directly from its worksheets, together with the current TAG units (A1.1 May 2026,
A1.2 May 2025, A1.3 May 2026, A5.4 Nov 2025), the Green Book supplementary guidance
on optimism bias (2013) and the HM Treasury 2026 discounting guidance.

**Price base:** all TAG monetary values below are in **2023 prices** unless stated,
because the May 2026 data book states `Price year = 2023`, `Value year = 2023` and
`GDP Base Year = 2023`. ImperialTAG currently stores values in a **2026** price base
(`params.py`: `appraisal.price_base = 2026`), so every imported TAG value needs the
conversion in the next section.

**Carbon:** TAG A3.4.1 and the greenhouse-gas element of TAG A5.4.2 are **owned by
the carbon task** and are deliberately not filled in here.

## Confidence labels

- **verified official** - value read directly from an official TAG, HM Treasury or
  Green Book document and applies to this parameter.
- **indicative** - an official value exists but maps only approximately onto the
  ImperialTAG parameter (different definition, aggregation, or stage-dependent
  value), so the mapping needs a decision.
- **unverified** - no official TAG value was found for this parameter. The
  ImperialTAG value is a model assumption and must not be labelled official.

Current ImperialTAG values are the effective defaults of
`config.DEFAULT_ASSUMPTIONS`, which reads some of them from the `params.py` registry.
The "ImperialTAG" column below records the values the benchmark scenarios carried
when this audit was written; scenario files can override the defaults, so treat it
as a snapshot, not as the current default set.

## How to uprate to 2026 prices

### 1. Price base: GDP deflator

The TAG Annual Parameters sheet gives the GDP deflator (`2023 = 100`):

| Year | GDP deflator (2023 = 100) |
|---|---:|
| 2023 | 100.0000 |
| 2024 | 103.8953 |
| 2025 | 107.7551 |
| **2026** | **110.1075** |

Source: [TAG Data Book v2.03](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm),
Annual Parameters, column D (rows for 2023-2026). The 2026 value comes from the OBR
March 2026 Economic and Fiscal Outlook.

To convert a 2023-price value to a 2026 price base:

```
value_2026 = value_2023 x (GDP deflator 2026 / GDP deflator 2023)
           = value_2023 x 110.10752684186977 / 100
           = value_2023 x 1.1010752684
```

Use the GDP deflator for all real-price conversion. Do not use CPI or RPI (TAG A1.1
section 2.6 and the Annual Parameters notes).

### 2. Values of time: 1.5% per year real uprating

TAG Table A1.3.1 states: "The values in this table are uplifted in future years at a
constant 1.5% per annum (real terms) in appraisal" ([TAG A1.3](https://assets.publishing.service.gov.uk/media/6a034015e71c4cdf4026baae/tag-unit-a1-3-user-and-provider-impacts.pdf)
section 4.5.1 and [TAG Data Book v2.03](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm)
A1.3.1 note F18; Annual Parameters notes E30-E32). From the appraisal year onwards
the Annual Parameters VoT index grows at exactly 1.5% a year (appraisal index
columns X-AA, 2027 onwards; 2026 is the "appraisal start year" input `Z41`).

So for a benefit in appraisal year `Y >= 2026`:

```
VoT(Y) = VoT_2023 x 1.1010752684 x 1.015^(Y - 2026)
```

Notes:

- This is a real uprating on top of the GDP deflator; apply both.
- If an implementation instead uprates from the 2023 value year, the extra
  factor for 2026 is `1.015^3 = 1.045678`. This document uses the stricter reading
  above ("from the appraisal year onwards"), which gives no extra real growth for 2026.
- The income-grown VoT series in A1.3.2 (modelling index) must **not** be used for
  appraisal; A1.3.2 says it is for modelling purposes only.

### 3. Worked examples (values per person-hour)

| TAG A1.3.1 value (2023 £) | Purpose | 2026 price base (x 1.1011) | 2031, after 1.5%/yr real growth (x 1.015^5) |
|---|---:|---:|---:|
| 15.51 | Commuting | 17.08 | 18.40 |
| 7.08 | Other non-work | 7.80 | 8.40 |
| 27.57 | Business, car (market price) | 30.36 | 32.70 |
| 45.48 | Business, rail (market price) | 50.07 | 53.94 |

These 2026 figures are derived arithmetic, not official published values.

### 4. MECs and other annual series

MEC tables are published for 2025, 2030, 2035 ... Use linear interpolation for
intermediate years (TAG A5.4 section 2.5.2, and section 2.4.8 for traffic
proportions). TAG A5.4 section 2.5.3 says congestion, accident, air quality and noise
components should be extrapolated with value-of-time growth, infrastructure and
indirect tax held constant in real terms, and greenhouse gases grown per TAG A3.4.

## 1. Values of time

TAG values are per person-hour, 2023 prices and 2023 value year. "Perceived" is the
factor-cost value; "market" multiplies by the indirect-tax correction of 1.19. TAG
A1.3 section 4.2.1 says working-time values must be converted to the market-price
unit of account for appraisal; non-working values are already perceived = market
(A1.3 section 4.3.5).

| ImperialTAG parameter | ImperialTAG now (£/h, 2026) | Verified TAG value (£/h, 2023) | Unit | Price base | TAG source | Confidence |
|---|---:|---:|---|---|---|---|
| `vot_business_hr` - car driver/passenger | 35.0 | 23.17 perceived / 27.57 market | £ per person-hour | 2023 | [TAG Data Book v2.03, Table A1.3.1, "Car driver"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `vot_business_hr` - rail passenger | 35.0 | 38.22 perceived / 45.48 market | £ per person-hour | 2023 | [TAG Data Book v2.03, Table A1.3.1, "Rail passenger"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `vot_business_hr` - bus (PSV passenger) | 35.0 | 13.13 perceived / 15.62 market | £ per person-hour | 2023 | [TAG Data Book v2.03, Table A1.3.1, "PSV passenger"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `vot_business_hr` - London Underground | 35.0 | 13.13 perceived / 15.62 market | £ per person-hour | 2023 | [TAG Data Book v2.03, Table A1.3.1, "Underground passenger"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `vot_business_hr` - working person average (passenger only) | 35.0 | 25.23 perceived / 30.03 market | £ per person-hour | 2023 | [TAG Data Book v2.03, Table A1.3.1, row "Working person average"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `vot_commute_hr` | 7.0 | 15.51 | £ per person-hour | 2023 | [TAG Data Book v2.03, Table A1.3.1, "Commuting"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `vot_leisure_hr` | 7.0 | 7.08 | £ per person-hour | 2023 | [TAG Data Book v2.03, Table A1.3.1, "Other"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |

Notes:

- TAG gives business values by mode (car, rail, bus, Underground, walker, cyclist,
  motorcycle, LGV/OGV), but only one non-work value per purpose (commuting, other),
  not by mode.
- Walker, cyclist and Underground passenger share the PSV passenger business value
  (13.13 / 15.62); motorcycle and taxi passengers share the car value.
- ImperialTAG uses one business value for every mode. TAG's spread is large
  (bus/Underground 15.62 to rail 45.48 market price), so mode-specific business
  values matter if the model reports mode-specific benefits.
- `vot_commute_hr` at 7.0 is less than half the TAG commuting value, and
  `vot_leisure_hr` at 7.0 is close to the TAG "other" value.
- TAG's recommended sensitivity tests are +/-25% for passenger working time,
  +/-15% for freight and professional drivers, +/-25% for commuting and +/-60% for
  other non-work (A1.3 sections 4.2.22 and 4.3.6).

## 2. Marginal external costs for cars

TAG MEC values are **pence per car vehicle-kilometre**, 2023 prices, from
Table A5.4.2a ("Marginal External Costs & Indirect Tax - Cars") for 2025, weighted
average across road types and congestion bands (column O). £ per vehicle-km is the
same number / 100.

| ImperialTAG parameter | ImperialTAG now (£/vkm) | Verified TAG value 2025 (pence/vkm) | Unit | Price base | TAG source | Confidence |
|---|---:|---:|---|---|---|---|
| `externality_gbp_per_vkm.congestion` | 0.30 | 22.68 (0.2268 £) | pence per car vkm | 2023 | [TAG Data Book v2.03, A5.4.2a, 2025 weighted average, "Congestion"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `externality_gbp_per_vkm.accidents` | 0.06 | 2.60 (0.0260 £) | pence per car vkm | 2023 | [TAG Data Book v2.03, A5.4.2a, 2025 weighted average, "Accident"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `externality_gbp_per_vkm.air_quality` | 0.048 | 0.276 (0.00276 £) | pence per car vkm | 2023 | [TAG Data Book v2.03, A5.4.2a, 2025 weighted average, "Local Air Quality"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `externality_gbp_per_vkm.noise` | 0.014 | 0.183 (0.00183 £) | pence per car vkm | 2023 | [TAG Data Book v2.03, A5.4.2a, 2025 weighted average, "Noise"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `externality_gbp_per_vkm.ghg` | 0.045 | **owned by the carbon task** (row "Greenhouse Gases" exists in A5.4.2a) | - | 2023 | [TAG Data Book v2.03, A5.4.2a](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | n/a - owned by carbon task |
| (context) infrastructure | not modelled | 0.126 (0.00126 £) | pence per car vkm | 2023 | [TAG Data Book v2.03, A5.4.2a, 2025 weighted average](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| (context) indirect taxation | not modelled | -3.147 (-0.03147 £) | pence per car vkm | 2023 | [TAG Data Book v2.03, A5.4.2a, 2025 weighted average](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| (context) total incl. tax and infrastructure | - | 27.12 (0.2712 £) | pence per car vkm | 2023 | [TAG Data Book v2.03, A5.4.2a, 2025 weighted average, "Total"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| (reference) congestion by time of day, GB all-week average | 0.30 | 32.17 (0.3217 £) | pence per car vkm | 2023 | [TAG Data Book v2.03, Table A5.4.4, 2025, Great Britain, "All Week"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |

Notes:

- 2025 is the closest published year to a 2026 appraisal. Linear interpolation to
  2026 gives congestion 23.25 p/vkm (0.2325 £/vkm) from the A5.4.2 weighted average.
- A5.4.2 and A5.4.4 do not agree (22.68 vs 32.17 p/vkm for congestion). The data book
  explains that the weighting across traffic differs; A5.4.4 is only for time-of-day
  or day-of-week analysis (TAG A5.4 section 2.4.9), while A5.4.2 is for average
  impacts across the week.
- MECs are per **car** vehicle-km. Do not apply them unchanged to bus or HGV vkm.
- The "Total" includes negative indirect taxation and infrastructure. ImperialTAG's
  dictionary has neither, so its sum is not comparable to TAG's Total.
- Relative to TAG, the current ImperialTAG values are about +32% for congestion,
  +131% for accidents, about 17x for air quality and about 8x for noise.
  These are large discrepancies that should be resolved before they are labelled
  TAG values.

## 3. Annual parameters

| ImperialTAG parameter | ImperialTAG now | Verified TAG value | Unit | Price base | TAG source | Confidence |
|---|---:|---:|---|---|---|---|
| (GDP deflator, not stored) | `price_base = 2026` | 110.1075 for 2026 (2023 = 100) | index | 2023 = 100 | [TAG Data Book v2.03, Annual Parameters, column D](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `appraisal.price_base` | 2026 | 2023 (DfT's current base year) | year | - | [TAG Data Book v2.03, Annual Parameters B14/B16](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) and [TAG A1.1 section 2.7.6](https://assets.publishing.service.gov.uk/media/683833d2c99c4f37ab4e864a/tag-unit-a1-1-cost-benefit-analysis-may-2026.pdf) | verified official |
| `days_per_year` | 300 | No fixed TAG value. TAG A1.3 section 9 requires project-specific annualisation factors. The standard road-scheme convention in TUBA is 253 peaked weekdays, 52 weekends and 8 bank holidays (8,760 hours). | days per year | - | [TAG A1.3 section 9](https://assets.publishing.service.gov.uk/media/6a034015e71c4cdf4026baae/tag-unit-a1-3-user-and-provider-impacts.pdf); [TUBA General Guidance and Advice](https://www.gov.uk/government/publications/tuba-downloads-and-user-manuals) | unverified (no TAG single value; 300 is an ImperialTAG convention) |
| `discount.horizon_years` | 60 | 60 years after scheme opening (plus the years up to opening) | years | - | [TAG A1.1 section 2.3.3](https://assets.publishing.service.gov.uk/media/683833d2c99c4f37ab4e864a/tag-unit-a1-1-cost-benefit-analysis-may-2026.pdf) | verified official |
| `discount.2026.schedule` | 3.00% / 2.50% / 2.25% | TAG A1.1.1 May 2026 still shows 3.5% / 3.0% / 2.5%. HM Treasury's October 2026 revision (effective 28 October 2026) sets 3.00% (years 1-30), 2.50% (31-75), 2.25% (76-125). | fraction per year | - | [TAG Data Book v2.03, A1.1.1](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm); [HMT discounting guidance 2026](https://assets.publishing.service.gov.uk/media/6ae0b34016428df537606216/Green_Book_supplementary_guidance_-_discounting.pdf) | verified official (HMT 2026); not yet reflected in TAG v2.03 |
| Value of working time (working person average) | 35.0 | 25.23 perceived / 30.03 market | £ per person-hour | 2023 | [TAG Data Book v2.03, Table A1.3.1, row "Working person average"](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| 1.5% real value-of-time uprating | not stored | 1.5% per year from the appraisal year | % per year | real | [TAG Data Book v2.03, A1.3.1 note F18 and Annual Parameters E30-E32](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm); [TAG A1.3 section 4.5.1](https://assets.publishing.service.gov.uk/media/6a034015e71c4cdf4026baae/tag-unit-a1-3-user-and-provider-impacts.pdf) | verified official |
| Indirect tax correction | not stored | 0.19 (multiply by 1.19) | factor | - | [TAG Data Book v2.03, Default Pars L22 and A1.3.1 C16](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |

Notes:

- `days_per_year = 300` has no TAG backing as a single number. TAG expects the analyst
  to derive factors by modelled period, purpose, mode and flow. TUBA's
  253/52/8 convention (with 8,760 hours) is the usual road-scheme starting point.
- The discount schedule in `params.py` matches HM Treasury's 2026 revision, not the
  May 2026 TAG data book. Keep the vintage label so results remain reproducible.

## 4. Optimism bias

Two official sources apply. TAG A1.2 Table 7 (May 2025) is transport-specific and
varies by scheme type and development stage. The Green Book supplementary guidance
(21 April 2013) gives generic project-category ranges.

ImperialTAG currently has `optimism_bias_pct = 40.0` by default (30.0 in the
scaffolded template).

### 4a. TAG A1.2 Table 7 - recommended uplifts by scheme type and stage

Stage 1 = SOBC (or equivalent), Stage 2 = OBC, Stage 3 = FBC.

| Scheme type | TAG Stage 1 | TAG Stage 2 | TAG Stage 3 | ImperialTAG now | Unit | Source | Confidence |
|---|---:|---:|---:|---:|---|---|---|
| Roads (motorway, trunk, local roads; active mode uses roads rate) | 46% | 23% | 20% | 40.0 | % capex uplift | [TAG A1.2 Table 7](https://assets.publishing.service.gov.uk/media/681b53303f1c73824ee3e501/tag-unit-a1-2-cost-estimation.pdf) | verified official |
| Rail (metro, light rail, guided bus, line upgrades, high-speed rail) | 56% | 33% | 30% | 40.0 | % capex uplift | [TAG A1.2 Table 7](https://assets.publishing.service.gov.uk/media/681b53303f1c73824ee3e501/tag-unit-a1-2-cost-estimation.pdf) | verified official |
| Fixed links (bridges and tunnels) | 55% | 32% | 28% | 40.0 | % capex uplift | [TAG A1.2 Table 7](https://assets.publishing.service.gov.uk/media/681b53303f1c73824ee3e501/tag-unit-a1-2-cost-estimation.pdf) | verified official |
| Building projects (stations and terminals) | 70% | 48% | 44% | 40.0 | % capex uplift | [TAG A1.2 Table 7](https://assets.publishing.service.gov.uk/media/681b53303f1c73824ee3e501/tag-unit-a1-2-cost-estimation.pdf) | verified official |
| IT system development | 69% | 50% | 42% | 40.0 | % capex uplift | [TAG A1.2 Table 7](https://assets.publishing.service.gov.uk/media/681b53303f1c73824ee3e501/tag-unit-a1-2-cost-estimation.pdf) | verified official |
| Land and property purchases | 33% | 14% | 0% | 40.0 | % capex uplift | [TAG A1.2 Table 7](https://assets.publishing.service.gov.uk/media/681b53303f1c73824ee3e501/tag-unit-a1-2-cost-estimation.pdf) | verified official |
| Rolling stock (new procurement) | 61% | 38% | 35% | 40.0 | % capex uplift | [TAG A1.2 Table 7](https://assets.publishing.service.gov.uk/media/681b53303f1c73824ee3e501/tag-unit-a1-2-cost-estimation.pdf) | verified official |

### 4b. Green Book supplementary guidance (2013) - generic ranges

Upper-bound optimism bias for capital expenditure (lower bound in brackets).

| Project category | Capital expenditure | Works duration | ImperialTAG now | Unit | Source | Confidence |
|---|---:|---:|---:|---|---|---|
| Standard civil engineering | 44% (3%) | 20% (1%) | 40.0 | % uplift | [Green Book supplementary guidance: optimism bias, Table 1](https://assets.publishing.service.gov.uk/media/5a74dae740f0b65f61322c72/Optimism_bias.pdf) | verified official |
| Non-standard civil engineering | 66% (6%) | 25% (3%) | 40.0 | % uplift | [Green Book supplementary guidance: optimism bias, Table 1](https://assets.publishing.service.gov.uk/media/5a74dae740f0b65f61322c72/Optimism_bias.pdf) | verified official |
| Standard buildings | 24% (2%) | 4% (1%) | 40.0 | % uplift | [Green Book supplementary guidance: optimism bias, Table 1](https://assets.publishing.service.gov.uk/media/5a74dae740f0b65f61322c72/Optimism_bias.pdf) | verified official |
| Non-standard buildings | 51% (4%) | 39% (2%) | 40.0 | % uplift | [Green Book supplementary guidance: optimism bias, Table 1](https://assets.publishing.service.gov.uk/media/5a74dae740f0b65f61322c72/Optimism_bias.pdf) | verified official |
| Equipment / development | 200% (10%) | 54% (10%) | 40.0 | % uplift | [Green Book supplementary guidance: optimism bias, Table 1](https://assets.publishing.service.gov.uk/media/5a74dae740f0b65f61322c72/Optimism_bias.pdf) | verified official |

Notes:

- 40% is inside the TAG roads range (SOBC 46% to FBC 20%) but is not a TAG value for
  any stage. A stage-aware value would be more defensible.
- TAG A1.2 says the 2013 percentages have largely been superseded by
  reference-class forecasting (Oxford Global Projects, 2020) and the OPTIMISM BIAS
  workbook (Nov 2023); Table 7 above is the transport-specific current advice.

## 5. Other parameters ImperialTAG hard-codes

| ImperialTAG parameter | ImperialTAG now | Verified TAG value | Unit | Price base | TAG source | Confidence |
|---|---:|---:|---|---|---|---|
| `wait_weight` | 2.0 | 2.0 (waiting for public transport) | multiplier | - | [TAG A1.3 section 4.4.1](https://assets.publishing.service.gov.uk/media/6a034015e71c4cdf4026baae/tag-unit-a1-3-user-and-provider-impacts.pdf) | verified official |
| `walk_weight` | 2.0 | 2.0 (access, interchange and walking/cycling stages) | multiplier | - | [TAG A1.3 section 4.4.1](https://assets.publishing.service.gov.uk/media/6a034015e71c4cdf4026baae/tag-unit-a1-3-user-and-provider-impacts.pdf) | verified official |
| `car_occupancy` | 1.2 | 1.6145 all-week average per vehicle-km (work 1.12, commuting 1.07, other 1.87) | persons per car | - | [TAG Data Book v2.03, Table A1.3.3](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | verified official |
| `car_cost_per_km` | 0.35 | No flat TAG value. Speed-dependent formulae: non-fuel resource VOC 5.36 p/km (non-work) or 6.92 + 189.30/V p/km (work); fuel cost from the A1.3.13 formula. | £ per car-km | 2023 | [TAG Data Book v2.03, A1.3.14 and A1.3.13](https://assets.publishing.service.gov.uk/media/6a576e102f6185941a9a6569/tag-data-book-v2-03.xlsm) | indicative |
| `car_fixed_cost` | 4.0 | No TAG equivalent found (TAG costs are per km plus capital saving per hour) | £ per trip | - | - | unverified |
| `reliability_factor` | 1.2 | Car/non-freight LGV reliability ratio 0.4; public transport ratio 1.4; public transport average lateness 2.5 x in-vehicle time | ratio | - | [TAG A1.3 sections 6.3.4 and 6.5.3](https://assets.publishing.service.gov.uk/media/6a034015e71c4cdf4026baae/tag-unit-a1-3-user-and-provider-impacts.pdf) | indicative |
| `schedule_late_factor` | 2.0 | 2.5 (public transport average lateness as a multiple of in-vehicle time) | multiplier | - | [TAG A1.3 section 6.5.3](https://assets.publishing.service.gov.uk/media/6a034015e71c4cdf4026baae/tag-unit-a1-3-user-and-provider-impacts.pdf) | indicative |
| `schedule_early_factor` | 0.6 | Not specified by TAG | multiplier | - | - | unverified |
| `interchange_penalty_min` | 8.0 | Not specified in TAG A1.3 (rail interchange treatment is in PDFH/A5.3) | minutes | - | - | unverified |
| `ict_ivt_discount` | 0.85 | No TAG data book default found | multiplier | - | - | unverified |
| `rti_wait_discount` | 0.85 | No TAG data book default found | multiplier | - | - | unverified |
| `walk_speed_kmh` | 4.8 | Not checked (TAG A5.1 active mode) | km/h | - | - | unverified |
| `cycle_speed_kmh` | 15.5 | Not checked (TAG A5.1 active mode) | km/h | - | - | unverified |
| `cycle_ivt_weight` / `cycle_ivt_weight_segregated` | 1.35 / 0.95 | Not checked (TAG A5.1 active mode) | multiplier | - | - | unverified |
| `health_gbp_per_cycle_km` | 0.18 | Not verified (TAG A5.1 health values) | £ per cycle-km | - | - | unverified |
| `cycle_casualty_gbp_per_km` | 0.06 | Not verified (TAG A4.1.6/A4.1.7) | £ per cycle-km | - | - | unverified |
| `trips_per_person_day` | 1.8 | Not a TAG parameter (NTS statistic territory) | trips | - | - | unverified |
| `purpose_shares` | 0.50 / 0.12 / 0.38 | Not a TAG parameter | share | - | - | unverified |
| `mode_targets` | rail 0.20, bus 0.25, car 0.55, walk 0.15 | Not a TAG parameter | share | - | - | unverified |
| Choice-model parameters: `logit_lambda` 0.08, `gravity_lambda` 0.10, `sue_theta` 1.0, `hansen_beta` 0.08, `logsum_beta` 0.08, `nest_mu` 0.5, `path_size_beta` 0.5 | as listed | No TAG data book values (model-specific) | varies | - | - | unverified |
| `car_speed_kmh` | 24.0 | No TAG default (speeds come from the network model) | km/h | - | - | unverified |
| `demand_growth_pct_per_year` | 1.0 | TAG uses NTEM and M4 scenario forecasts, not a flat rate | % per year | - | - | unverified |
| `ramp_up` | 0.6 / 0.85 / 1.0 | TAG A2.4 ramp-up applies to dynamic agglomeration benefits and reaches 1.0 in year 11; not a general benefit profile | factor | - | [TAG A2.4](https://www.gov.uk/government/publications/tag-unit-a2-4-productivity-impacts) | indicative |

Notes:

- The wait/walk multiplier of 2 applies to all journey purposes (A1.3 section 4.4.1).
- The occupancy discrepancy matters: with 1.2 instead of 1.6145, person-based car
  benefits are converted to vehicle benefits with about 25% too few people per car.
- The reliability parameters in ImperialTAG are not on the same definition as TAG's
  ratios (TAG's car ratio is 0.4, not 1.2), so import needs a mapping decision.

## Minimum set to import first

1. **GDP deflator and price base** - store the 2023=100 series and set
   `price_base = 2023`, converting to 2026 at the point of use (x 1.101075).
   Everything else depends on this.
2. **Values of time** - business (car, rail, bus, Underground), commuting and other
   from A1.3.1, with the market-price conversion for working time.
3. **1.5% per year real VoT uprating** - a single rule reused by all benefit streams.
4. **Car occupancy** - A1.3.3 (1.6145 all-week average per vkm).
5. **MEC per car vkm** - A5.4.2 weighted average for 2025, interpolated to the
   appraisal year, excluding greenhouse gases (carbon task).
6. **Optimism bias** - TAG A1.2 Table 7 by scheme type and stage, replacing the
   single 40% default.
7. **Discount schedule** - already in `params.py`; keep the HMT 2026 vintage label.
8. **Wait/walk multiplier 2.0** - already correct; record it as official.

Defer: reliability parameters, active-mode parameters, choice-model parameters and
the annualisation convention (needs a modelling decision before it can be called
official).

## Verification summary

Counting the parameter rows in the tables above (context rows included; the
greenhouse-gas row is excluded because it belongs to the carbon task):

- **37 verified official**
- **4 indicative**
- **17 unverified**
- 1 owned by the carbon task

The label describes the provenance of the TAG value, not whether the current
ImperialTAG value matches it: several verified TAG values differ sharply from what
ImperialTAG uses today (values of time, air quality, noise, accidents, occupancy).

In short: values of time, MECs, the GDP deflator, the 1.5% uprating, occupancy and
optimism bias are all directly checkable against v2.03. The annualisation "days per
year", active-mode values, reliability mapping and choice-model parameters are not,
and should stay labelled as ImperialTAG assumptions until separately researched.
