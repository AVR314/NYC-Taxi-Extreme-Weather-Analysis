# Extreme Weather and NYC Yellow Taxi Activity

**Authors:** Avishay Rachmany and Ofir Aharoni  
**Course:** Statistical Theory final project

## Final paper

**[Open the final submitted paper (PDF)](FINAL_REPORT.pdf)**

## Research question

How are different types of extreme weather associated with daily NYC Yellow Taxi trip volume and trip characteristics?

The final analysis uses **366 NYC city-days** in 2024 as its inferential units. It aggregates 41,169,660 validated completed Yellow Taxi trips and relates daily taxi outcomes to historically defined, multi-station weather exposures. Rain, wind, and heat were positively associated with completed-trip volume after calendar adjustment; snow and cold estimates were not statistically distinguishable from zero after the prespecified multiple-testing correction. Secondary analyses examine trip duration, distance, total amount, and card-tip ratio.

Completed trips measure **realized taxi activity** or **observed taxi-trip volume**. They are demand-related outcomes, but they are not a direct measure of pure latent passenger demand. The study is observational; reported associations should not be interpreted causally.

## Data sources

- [NYC Taxi and Limousine Commission Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page): 2024 monthly Yellow Taxi Parquet files and the Taxi Zone Lookup.
- [NOAA Global Historical Climatology Network Daily](https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily): daily precipitation, wind, temperature, and snow observations for 2015–2024.

All four frozen datasets required to reproduce the reported manuscript results are included under `data/processed/` and are the canonical inputs for exact reproduction. Large raw TLC and NOAA files are intentionally excluded from ordinary Git and are obtained from official sources using the documented acquisition workflow. See [data/README.md](data/README.md) for provenance and layout details.

## Repository structure

```text
FINAL_REPORT.pdf              Final submitted manuscript
data/
  processed/                 Frozen CSV inputs for canonical reproduction
  raw/                       Locally acquired official inputs; Git-ignored
docs/                        Prespecified methods and reproducibility records
reports/
  data_validation/           Acquisition, cleaning, and weather validation
  statistical_analysis/      Frozen model results and output manifest
  final_paper/               Figure/table candidates and literature evidence
scripts/                     Acquisition, validation, analysis, and figures
tests/                       Standard-library unittest suite
```

## Environment setup

The validated environment is **Python 3.12.13** on Windows. From PowerShell in the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

All direct dependencies are pinned in `requirements.txt`.

## FAST / canonical reproduction

This path begins with the four tracked processed CSVs, reproduces the frozen statistical outputs and paper figures, and runs the test suite:

```powershell
.\.venv\Scripts\python.exe scripts\run_final_statistical_analysis.py
.\.venv\Scripts\python.exe scripts\build_final_paper_figures.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "*.py" -v
```

The frozen test status at packaging is **107 passed, 0 failed, 0 skipped**. The analysis script covers the primary model, prespecified robustness analyses, continuous-dose analyses, weekend interactions, and secondary trip-characteristic models.

## FULL raw-to-results reproduction

The full path downloads official raw inputs, validates them, reconstructs taxi and weather datasets, and then runs the canonical analysis. It is substantially slower and requires network access and disk space.

```powershell
.\.venv\Scripts\python.exe scripts\download_raw_data.py zone
.\.venv\Scripts\python.exe scripts\download_raw_data.py weather
1..12 | ForEach-Object {
  .\.venv\Scripts\python.exe scripts\download_raw_data.py taxi --year 2024 --month $_
}
.\.venv\Scripts\python.exe scripts\audit_noaa_station_candidates.py all --workers 4

.\.venv\Scripts\python.exe scripts\validate_raw_data.py zone
.\.venv\Scripts\python.exe scripts\validate_raw_data.py weather
1..12 | ForEach-Object {
  .\.venv\Scripts\python.exe scripts\validate_raw_data.py taxi --year 2024 --month $_
}
.\.venv\Scripts\python.exe scripts\validate_raw_data.py taxi-year --year 2024

.\.venv\Scripts\python.exe scripts\build_clean_taxi_daily.py
.\.venv\Scripts\python.exe scripts\characterize_shortlisted_weather_stations.py
.\.venv\Scripts\python.exe scripts\build_final_weather_exposure.py
.\.venv\Scripts\python.exe scripts\run_final_statistical_analysis.py
.\.venv\Scripts\python.exe scripts\build_final_paper_figures.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "*.py" -v
```

Detailed sequencing, expected raw layout, and frozen-path notes are in [docs/reproducibility.md](docs/reproducibility.md).

## Frozen processed datasets

| File | Role |
|---|---|
| `data/processed/taxi_daily_primary_2024.csv` | Primary daily demand-related and trip-characteristic outcomes |
| `data/processed/taxi_daily_stage1_strict_2024.csv` | Strict Stage-1 daily-trip reproduction benchmark |
| `data/processed/weather_daily_final_2024.csv` | Final 2024 multi-station exposures and event indicators |
| `data/processed/weather_historical_primary_2015_2023.csv` | Historical weather composites used to define thresholds |

Field definitions are in [docs/data_dictionary.md](docs/data_dictionary.md). Frozen identifiers and checksums are in [docs/frozen_checksums.md](docs/frozen_checksums.md).

## Outputs

- Statistical results: `reports/statistical_analysis/`
- Validation and provenance reports: `reports/data_validation/`
- Reproducible paper figures and tables: `reports/final_paper/figure_candidates/` and `reports/final_paper/table_candidates/`
- Canonical statistical output manifest: `reports/statistical_analysis/output_manifest.json`

Key frozen SHA-256 values are:

- Statistical output manifest: `6834474CE9E17294F91198A7D55061D98CF16DF01218B4D77B15A94FD286CD6A`
- Final-paper figure/source manifest: `B4965DCBD98E18205301133B6138BC22684532387D3A358146F01CD6A8B0F07D`
- Results Freeze commit: `d69bd8d81d79ce0001f03b01fc1829aae14888f0`

## Legacy notebook and manuscript

`NYC_Taxi_Extreme_Weather_FINAL_clean_Avishay_Ofir (1).ipynb` is the **Legacy Stage-1 exploratory notebook - retained for provenance, not the canonical final reproduction entry point.** The scripted workflow above supersedes its machine-specific and exploratory execution path.

The final submitted manuscript is available at [`FINAL_REPORT.pdf`](FINAL_REPORT.pdf), with LaTeX source at [`paper/main.tex`](paper/main.tex) and figure assets under [`paper/figures/`](paper/figures/).

No software license is included at this packaging stage.
