# Data guide

The repository supports two reproducibility paths. The FAST path uses four small, frozen processed CSVs tracked by Git. The FULL path reacquires large raw files from official providers and reconstructs those datasets.

## Canonical processed datasets

These files are the canonical inputs for exact reproduction of the submitted manuscript results:

| File | Rows | Purpose | SHA-256 |
|---|---:|---|---|
| `processed/taxi_daily_primary_2024.csv` | 366 | Primary daily trip-volume and trip-characteristic outcomes | `225A7EA77CF00E8DD88EBDF4966F6E6479478318C5A78F8E790FC7F0ED3A85BB` |
| `processed/taxi_daily_stage1_strict_2024.csv` | 366 | Stage-1 strict daily-demand reproduction series | `CCD7C542A3042DAD390C533FCF58680482009D8A067C45F212E514A81B27C59A` |
| `processed/weather_daily_final_2024.csv` | 366 | Final 2024 multi-station exposures, event indicators, and robustness variants | `A0DFDF4A64B0E2C61959E8F84BCBADE401308CB1A9537AD58668E7ADDC1520AC` |
| `processed/weather_historical_primary_2015_2023.csv` | 3,287 | Historical multi-station composites used to derive frozen weather thresholds | `3CF0ADB7EE4E82D938A941AF99D5D6D23F9CEA2B6A65CAE3B84F978178441EBB` |

The canonical statistical script reads the primary taxi CSV, the Stage-1 benchmark CSV, the final 2024 weather CSV, and frozen specifications/reports. The historical weather CSV records the threshold-construction baseline and supports full weather-layer reconstruction.

## Official raw inputs

### NYC TLC

- Twelve Yellow Taxi monthly Parquet files for January–December 2024:
  `yellow_tripdata_2024-01.parquet` through `yellow_tripdata_2024-12.parquet`.
- Taxi Zone Lookup: `taxi_zone_lookup.csv`.
- Provider: [NYC Taxi and Limousine Commission](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page).
- Monthly file pattern: `https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2024-MM.parquet`.
- Zone lookup URL: `https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv`.

### NOAA/GHCN-Daily

- Central Park daily CSV: `USW00094728.csv`.
- Official GHCN station/inventory metadata.
- Candidate-station Daily Summaries batches for 2015–2024, acquired by `audit_noaa_station_candidates.py`.
- Provider: [NOAA National Centers for Environmental Information](https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily).
- Central Park URL: `https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/USW00094728.csv`.

The final weather design uses Central Park, LaGuardia, Newark, and JFK for PRCP/TMAX/TMIN/SNOW, and LaGuardia, Newark, and JFK for AWND. Raw inputs are not stored in ordinary Git because they are large and reproducibly obtainable from official sources.

## Expected local layout

```text
data/
  README.md
  processed/
    taxi_daily_primary_2024.csv
    taxi_daily_stage1_strict_2024.csv
    weather_daily_final_2024.csv
    weather_historical_primary_2015_2023.csv
  raw/                                      # Git-ignored
    metadata/
      taxi_zone_lookup.csv
      noaa/
        acquisition_provenance.json
        ghcnd-inventory.txt
        ghcnd-stations.txt
        ghcnd-version.txt
        readme.txt
    taxi/
      yellow_tripdata_2024-01.parquet
      ...
      yellow_tripdata_2024-12.parquet
    weather/
      USW00094728.csv
      candidate_audit_api/
        noaa_daily_summaries_nyc_2015_batch_01.csv
        ...
        noaa_daily_summaries_nyc_2024_batch_05.csv
```

The four zero-byte `data/raw/weather/candidates/*.part` remnants observed in the development workspace are incomplete temporary artifacts. They are **not inputs**, are excluded from the required layout, and must not be copied into a public reproduction dataset.

## Acquisition commands

Run from the repository root after installing `requirements.txt`:

```powershell
.\.venv\Scripts\python.exe scripts\download_raw_data.py zone
.\.venv\Scripts\python.exe scripts\download_raw_data.py weather
1..12 | ForEach-Object {
  .\.venv\Scripts\python.exe scripts\download_raw_data.py taxi --year 2024 --month $_
}
.\.venv\Scripts\python.exe scripts\audit_noaa_station_candidates.py all --workers 4
```

The download tooling records retrieval metadata, file size, and SHA-256 provenance where supported. `data_manifest.json` and `reports/data_validation/` preserve the development acquisition and validation record.

## Provenance and upstream mutability

Official providers may replace a file at the same URL or revise data after this repository is released. A future download can therefore differ byte-for-byte from the acquisition recorded during the project. Compare retrieved hashes and validation reports with `data_manifest.json`; do not assume URL identity guarantees byte identity.

For exact manuscript-result reproduction, use the four tracked processed CSVs above. The FULL raw path is provided for transparency and independent reconstruction, but upstream revisions can prevent exact byte-level agreement even when the same commands are used.
