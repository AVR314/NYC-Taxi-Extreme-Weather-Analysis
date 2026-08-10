# Reproducibility guide

This project has two deliberate reproduction paths. Run commands from the repository root in Windows PowerShell. The validated environment is Python 3.12.13.

## Environment

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## A. FAST / canonical reproduction

The FAST path starts from the four frozen, Git-tracked CSVs in `data/processed/`. It is the canonical reproduction route for the submitted manuscript because it isolates the frozen analysis from large downloads and possible upstream data revisions.

```powershell
.\.venv\Scripts\python.exe scripts\run_final_statistical_analysis.py
.\.venv\Scripts\python.exe scripts\build_final_paper_figures.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "*.py" -v
```

Expected products:

- `reports/statistical_analysis/`: primary, robustness, continuous-dose, interaction, diagnostic, and secondary behavior results, plus `output_manifest.json`.
- `reports/final_paper/figure_candidates/`: five figure records, each rendered as PNG and SVG, plus a deterministic source manifest.
- Test baseline: 107 passed, 0 failed, 0 skipped.

The analysis and figure scripts verify frozen source hashes before producing outputs. Running them intentionally regenerates files within their output directories; use a clean clone or compare against the manifests when checking reproducibility.

## B. FULL raw-to-results reproduction

The FULL path reacquires official raw data, validates it, rebuilds daily taxi outcomes and weather exposures, and then performs the FAST path. It requires network access, substantial disk space, and more runtime.

### 1. Acquire raw inputs

```powershell
.\.venv\Scripts\python.exe scripts\download_raw_data.py zone
.\.venv\Scripts\python.exe scripts\download_raw_data.py weather
1..12 | ForEach-Object {
  .\.venv\Scripts\python.exe scripts\download_raw_data.py taxi --year 2024 --month $_
}
.\.venv\Scripts\python.exe scripts\audit_noaa_station_candidates.py all --workers 4
```

This obtains the TLC Taxi Zone Lookup, all twelve 2024 Yellow Taxi monthly Parquet files, Central Park GHCN-Daily data, NOAA station metadata, and the 2015–2024 candidate-station Daily Summaries batches. See `data/README.md` for the exact layout.

### 2. Validate raw inputs

```powershell
.\.venv\Scripts\python.exe scripts\validate_raw_data.py zone
.\.venv\Scripts\python.exe scripts\validate_raw_data.py weather
1..12 | ForEach-Object {
  .\.venv\Scripts\python.exe scripts\validate_raw_data.py taxi --year 2024 --month $_
}
.\.venv\Scripts\python.exe scripts\validate_raw_data.py taxi-year --year 2024
```

Central Park's standalone weather validation is expected to retain a failed completeness status specifically because historical AWND is incomplete. The final wind exposure does not weaken that check or impute Central Park AWND; it uses the prespecified three-airport design.

### 3. Rebuild processed datasets

```powershell
.\.venv\Scripts\python.exe scripts\build_clean_taxi_daily.py
.\.venv\Scripts\python.exe scripts\characterize_shortlisted_weather_stations.py
.\.venv\Scripts\python.exe scripts\build_final_weather_exposure.py
```

The taxi script performs the prespecified cleaning and daily aggregation. The station-characterization and weather scripts implement the frozen multi-station design and historical thresholds.

### 4. Reproduce results, figures, and tests

```powershell
.\.venv\Scripts\python.exe scripts\run_final_statistical_analysis.py
.\.venv\Scripts\python.exe scripts\build_final_paper_figures.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "*.py" -v
```

`run_final_statistical_analysis.py` is the single canonical inference entry point. It fits the primary binary-weather demand model, all prespecified robustness and continuous-dose models, secondary trip-characteristic models, and diagnostics. `build_final_paper_figures.py` uses only frozen statistical outputs.

## Historical path strings in frozen artifacts

Four frozen provenance reports preserve historical local strings beginning with `C:/Users/avish/...`. They are retained byte-for-byte to preserve approved hashes. These strings are metadata describing the development run; they are not execution dependencies and do not need to exist on another machine. The public workflow resolves project paths from the repository root.

## Verification anchors

- Inferential sample: 366 NYC city-days.
- Validated primary total: 41,169,660 completed Yellow Taxi trips.
- Statistical output manifest SHA-256: `6834474CE9E17294F91198A7D55061D98CF16DF01218B4D77B15A94FD286CD6A`.
- Figure/source manifest SHA-256: `B4965DCBD98E18205301133B6138BC22684532387D3A358146F01CD6A8B0F07D`.

Additional frozen identifiers are recorded in `docs/frozen_checksums.md`.
