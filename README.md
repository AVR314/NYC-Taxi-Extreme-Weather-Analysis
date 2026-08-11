# Extreme Weather and NYC Yellow Taxi Activity

An observational study of how different types of extreme weather relate to daily
New York City Yellow Taxi activity during 2024, with a fully reproducible
data-to-results pipeline.

**Authors:** Avishay Rachmany and Ofir Aharoni
**Course:** Statistical Theory

## Final paper

[Open the final submitted paper (PDF)](FINAL_REPORT.pdf)

## Research question

How are different types of extreme weather associated with daily NYC Yellow Taxi
activity and trip characteristics?

The study treats each of the 366 NYC city-days in 2024 as one inferential unit and
relates daily taxi outcomes to historically defined extreme-weather exposures.
Thresholds for extreme rain, wind, heat, and cold are defined from the fixed
2015-2023 reference period, while snow days are defined by positive snowfall. The
2024 study year is excluded from threshold selection. The primary outcome is log
daily completed-trip volume; secondary analyses cover trip duration, distance,
total amount, and the card-tip ratio.

The prespecified primary model adjusts for month, day of week, and calendar
special days and uses HAC inference to account for heteroskedasticity and serial
dependence. Multiple-testing correction is applied within the prespecified
hypothesis families.

## Data

| Source | Coverage | Role |
|---|---|---|
| [NYC TLC Yellow Taxi Trip Records](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) | 2024, twelve monthly files plus the Taxi Zone Lookup | Daily taxi outcomes |
| [NOAA GHCN-Daily](https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily) | 2015-2024 | Weather exposures and historical thresholds |

After the prespecified cleaning rules, **41,169,660 completed Yellow Taxi trips**
are aggregated into 366 daily observations. Weather exposure is a multi-station
NYC-area proxy: Central Park, LaGuardia, Newark, and JFK for precipitation,
temperature, and snow, and the three airport stations for average wind. Extreme
thresholds are quantiles of the 2015-2023 historical distribution.

### Included datasets

Every analysis-ready dataset required to reproduce the reported statistical
results is included in this repository under `data/processed/`:

| File | Rows | Content |
|---|---:|---|
| `data/processed/taxi_daily_primary_2024.csv` | 366 | Daily trip volume and trip-characteristic outcomes |
| `data/processed/taxi_daily_stage1_strict_2024.csv` | 366 | Strict Stage-1 daily-volume benchmark series |
| `data/processed/weather_daily_final_2024.csv` | 366 | Final 2024 exposures, event indicators, and robustness variants |
| `data/processed/weather_historical_primary_2015_2023.csv` | 3,287 | Historical composites used to derive the frozen thresholds |

The upstream TLC and NOAA raw files are several gigabytes and are not duplicated
in ordinary Git. They are not required to reproduce any reported number: the
exact statistical results in the paper are regenerated from the four processed
datasets above. For independent verification of the whole chain, the raw files
are reacquired from the official providers by the included acquisition scripts,
and the complete raw-to-results pipeline is documented and executable below.
Source URLs, expected layout, and provenance notes are in
[data/README.md](data/README.md).

## Reproducible analysis workflow

| Stage | Script | Function | Main output |
|---|---|---|---|
| 1. Raw acquisition | `scripts/download_raw_data.py` | Downloads the official TLC and NOAA source files and records retrieval metadata and file hashes | `data/raw/`, `data_manifest.json` |
| 2. Station audit | `scripts/audit_noaa_station_candidates.py` | Defines the NYC candidate-station universe geographically and screens each station-year against a 90 percent clean-completeness rule | `reports/data_validation/noaa_station_candidate_inventory.*` |
| 3. Raw validation | `scripts/validate_raw_data.py` | Validates file structure, ranges, completeness, and duplicate records for every raw input | `reports/data_validation/*.validation.json` |
| 4. Taxi cleaning | `scripts/build_clean_taxi_daily.py` | Applies the frozen cleaning specification and aggregates validated trips to city-days | `data/processed/taxi_daily_*.csv`, `reports/data_validation/final_cleaning_attrition.json` |
| 5. Station characterization | `scripts/characterize_shortlisted_weather_stations.py` | Describes agreement, spread, and missingness across the four shortlisted stations | `reports/data_validation/noaa_shortlist_*`, `reports/figures/weather_diagnostics/` |
| 6. Weather exposure | `scripts/build_final_weather_exposure.py` | Builds multi-station composites, derives 2015-2023 thresholds, and emits event indicators | `data/processed/weather_*.csv`, `reports/data_validation/final_weather_*.json` |
| 7. Statistical analysis | `scripts/run_final_statistical_analysis.py` | Single inference entry point: primary, continuous-dose, interaction, robustness, bootstrap, and secondary models with diagnostics | `reports/statistical_analysis/` |
| 8. Paper figures | `scripts/build_final_paper_figures.py` | Generates the frozen manuscript figures and supporting visual materials from approved statistical outputs without fitting new models. | `reports/final_paper/figure_candidates/` |
| 9. Validation tests | `tests/` | 107 tests covering cleaning, weather construction, inference, and environment guarantees | Test report |

Stages 6 to 8 verify the SHA-256 checksum of their frozen inputs before writing
any output. The pipeline stops if a frozen input does not match its expected
checksum.

## Environment

The validated environment is **Python 3.12.13**. From the repository root in
PowerShell:

```powershell
py -3.12 -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

All direct dependencies are pinned in `requirements.txt`.

## Quick reproduction of reported results

This is the shortest reliable route from a fresh clone to the reported statistical
outputs, the paper figures, and the test suite. It uses only the processed
datasets included in this repository and requires no downloads.

```powershell
.\.venv\Scripts\python.exe scripts\run_final_statistical_analysis.py
```

```powershell
.\.venv\Scripts\python.exe scripts\build_final_paper_figures.py
```

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "*.py" -v
```

Expected result: every file in `reports/statistical_analysis/` and
`reports/final_paper/figure_candidates/` is regenerated identically, and the test
suite reports 107 passed, 0 failed, 0 skipped.

## Complete raw-to-results reproduction

This path reacquires the official raw inputs and rebuilds every processed dataset
before running the analysis. It requires network access, substantial disk space,
and considerably more runtime.

Acquisition:

```powershell
.\.venv\Scripts\python.exe scripts\download_raw_data.py zone
```

```powershell
.\.venv\Scripts\python.exe scripts\download_raw_data.py weather
```

```powershell
1..12 | ForEach-Object { .\.venv\Scripts\python.exe scripts\download_raw_data.py taxi --year 2024 --month $_ }
```

```powershell
.\.venv\Scripts\python.exe scripts\audit_noaa_station_candidates.py all --workers 4
```

Validation:

```powershell
.\.venv\Scripts\python.exe scripts\validate_raw_data.py zone
```

```powershell
.\.venv\Scripts\python.exe scripts\validate_raw_data.py weather
```

```powershell
1..12 | ForEach-Object { .\.venv\Scripts\python.exe scripts\validate_raw_data.py taxi --year 2024 --month $_ }
```

```powershell
.\.venv\Scripts\python.exe scripts\validate_raw_data.py taxi-year --year 2024
```

Reconstruction, analysis, figures, and tests:

```powershell
.\.venv\Scripts\python.exe scripts\build_clean_taxi_daily.py
```

```powershell
.\.venv\Scripts\python.exe scripts\characterize_shortlisted_weather_stations.py
```

```powershell
.\.venv\Scripts\python.exe scripts\build_final_weather_exposure.py
```

```powershell
.\.venv\Scripts\python.exe scripts\run_final_statistical_analysis.py
```

```powershell
.\.venv\Scripts\python.exe scripts\build_final_paper_figures.py
```

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "*.py" -v
```

Central Park's standalone weather validation is expected to report a failed
completeness status, because its historical wind record is incomplete. This is
by design: the final wind exposure uses the prespecified three-airport
composite and never imputes Central Park wind.

Sequencing details, the expected raw directory layout, and frozen-path notes are
in [docs/reproducibility.md](docs/reproducibility.md).

## Outputs

- `reports/statistical_analysis/` - all inferential results: primary and
  continuous-dose models, robustness and threshold sensitivity, block bootstrap,
  weekend interactions, secondary trip-characteristic models, regression
  diagnostics, and `output_manifest.json`.
- `reports/data_validation/` - raw-input validation, cleaning attrition, weather
  threshold and robustness records, and Stage-1 reproduction reports.
- `reports/final_paper/` - manuscript figure candidates, supporting tables, and
  reproducibility materials.
- `FINAL_REPORT.pdf` - the submitted manuscript.

Variable definitions are in [docs/data_dictionary.md](docs/data_dictionary.md);
the prespecified cleaning, weather, and model specifications are the other files
in `docs/`.

## Interpretation and scope

Completed Yellow Taxi trips measure realized taxi activity, not pure latent
passenger demand: a day with few completed trips may reflect reduced willingness
to travel, reduced driver supply, or both. The design is observational, so the
reported associations describe how taxi activity differs on extreme-weather days
after calendar adjustment; they do not establish causal effects of weather on
travel behavior.

## Reproducibility verification

| Anchor | Value |
|---|---|
| Inferential sample | 366 NYC city-days |
| Validated completed trips | 41,169,660 |
| Statistical output manifest SHA-256 | `6834474CE9E17294F91198A7D55061D98CF16DF01218B4D77B15A94FD286CD6A` |
| Paper figure manifest SHA-256 | `B4965DCBD98E18205301133B6138BC22684532387D3A358146F01CD6A8B0F07D` |
| Test baseline | 107 passed, 0 failed, 0 skipped |

A reproduction run is correct when
`reports/statistical_analysis/output_manifest.json` matches the value above; that
manifest records the hash and size of every other statistical output. Checksums
for the processed datasets and frozen specifications are in
[docs/frozen_checksums.md](docs/frozen_checksums.md).
