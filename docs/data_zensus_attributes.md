# Zensus 2022 Attribute Grids

## Overview

Six demographic and housing attributes from the 2022 German Census (Zensus), published by the Federal Statistical Office (Destatis) on the same 100 m grid as the population counts (`data_zensus_population.md`). The pipeline turns them into 500 m cells; the model uses them as the `census` feature group (resident-weighted mean within 1 km, `params.EXTRA_FEATURE_GROUPS`).

## Source

- **URL:** `https://www.destatis.de/static/DE/zensus/gitterdaten/<name>.zip`, downloaded by `save_census_grid()` (names in `extract.CENSUS_ATTRIBUTES`)
- **License:** Datenlizenz Deutschland Namensnennung 2.0
- **Date:** Census reference date 15 May 2022
- **Format:** ZIP per attribute, each with CSV files at 100 m, 1 km and 10 km resolution and an xlsx description
- **Downloaded:** 21 Dec 2026, 107 MB in total

## Contents

Columns of every 100 m CSV: `GITTER_ID_100m;x_mp_100m;y_mp_100m;<value>;werterlaeuternde_Zeichen` (`;` separator, `,` decimal, cp1252). `–` marks a withheld or empty value; `KLAMMERN` in the last column marks a value of limited reliability (few cases).

| Output column | ZIP (`zensus2022_<name>.zip` in `data/raw/`) | Value | 100 m cells (Germany) | Withheld (BW area) | Flagged `KLAMMERN` (BW area) |
|---|---|---|---|---|---|
| `age_mean` | `Durchschnittsalter_in_Gitterzellen` | average age (years) | 3,088,036 | 0 % | 0 % |
| `share_65plus` | `Anteil_ab_65-jaehrige_in_Gitterzellen` | share aged 65+ (%) | 3,088,037 | 32 % | 48 % |
| `share_under18` | `Anteil_unter_18-jaehrige_in_Gitterzellen` | share under 18 (%) | 3,088,037 | 39 % | 45 % |
| `household_size` | `Durchschnittliche_Haushaltsgroesse_in_Gitterzellen` | persons per household | 2,557,138 | 0 % | 54 % |
| `living_space_pp` | `Durchschnittliche_Wohnflaeche_je_Bewohner_in_Gitterzellen` | living space per resident (m²) | 2,554,606 | 0 % | 0 % |
| `rent_sqm` | `Zensus2022_Durchschn_Nettokaltmiete` | net rent (€ per m²) | 1,287,342 | 0 % | 5 % |

## Processing (`save_census_grid()`)

1. Read the 100 m and 1 km CSV of each attribute; `–` becomes missing.
2. Each 500 m cell takes the mean of its 100 m children with a value, weighted by their residents (population grid). The values are means and shares, so they are averaged, never summed. Residents also weight the rent, as a stand-in for dwellings (assumed).
3. Where no child has a value, the cell takes the value of its 1 km parent (grids are aligned in EPSG:3035, so no cell is split).
4. Same 49,074 populated BW cells as `bevoelkerung_500m.json`.

- Processed output: `data/processed/zensus_merkmale_500m_bw.json` (3.3 MB), `{"columns", "rows"}` with lat, lon, residents and the six attributes

| Attribute | From 100 m | From 1 km | Missing | Residents in missing cells |
|---|---|---|---|---|
| age_mean | 100 % | 0 % | 0.0 % | 0 % |
| share_65plus | 72 % | 19 % | 8.8 % | 0.35 % |
| share_under18 | 71 % | 18 % | 11.1 % | 0.39 % |
| household_size | 84 % | 13 % | 3.2 % | 0.10 % |
| living_space_pp | 83 % | 13 % | 3.3 % | 0.10 % |
| rent_sqm | 58 % | 23 % | 19.4 % | 1.00 % |

Resident-weighted BW means: age 43.3, share 65+ 23.2 %, share under 18 19.6 %, household size 2.28, living space 55.8 m², rent €7.77 per m².

## Quality notes

- Missing cells are almost empty (median 4–7 residents), so the 1 km feature buffer rarely lacks a value (0.5–1.2 % of training sites).
- Destatis perturbs published counts for privacy and flags low-reliability values; averaging over a 1 km disc smooths much of this noise.
- **Ownership rate** (`Eigentuemerquote_in_Gitterzellen`) was tested and dropped (21 Dec 2026): rank correlation 0.91 with the home-charging share `house_share_1km`.

## Usage in project

- `census` feature group of the demand model (6 features, `<attribute>_1km`); value check in `docs/results/new_features_check.md`
