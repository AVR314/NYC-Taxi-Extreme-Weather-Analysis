# Frozen identifiers and checksums

This record collects approved scientific and presentation freeze anchors. SHA-256 values are uppercase hexadecimal. Packaging documentation must not change the referenced artifacts.

## Git checkpoints

| Checkpoint | Commit |
|---|---|
| Statistical Results Freeze | `d69bd8d81d79ce0001f03b01fc1829aae14888f0` |
| Literature/final pre-packaging HEAD | `ebf3891011e5a15f2d19548169cd1ff6d2eb8eb0` |

## Canonical manifests and evidence

| Artifact | SHA-256 |
|---|---|
| `reports/statistical_analysis/output_manifest.json` | `6834474CE9E17294F91198A7D55061D98CF16DF01218B4D77B15A94FD286CD6A` |
| `reports/statistical_analysis/block_bootstrap_metadata.json` | `5A1218414B6794CDF9BE129E238B84FDF08E8EBCC2C58C3DC79846E6572C2035` |
| `reports/final_paper/figure_candidates/source_manifest.json` | `B4965DCBD98E18205301133B6138BC22684532387D3A358146F01CD6A8B0F07D` |
| `reports/final_paper/literature_review/evidence_matrix.csv` | `4D4A92A06E046BEAF09CF6F35C648C82F60DB299C42D5E3B1E542A750DF9E993` |
| `reports/final_paper/literature_review/evidence_matrix_review.md` | `BFF2A45C496B83BD5DE3480B3AD7F52B259F45D800346FF2A991B8C70399BACE` |

## Frozen specifications and provenance

| Artifact | SHA-256 |
|---|---|
| `docs/final_cleaning_specification.md` | `47FE37BDBD47B529CE91072EDF5F111BEDAF4AFBC8BD84458CF1814A3CA74CAB` |
| `docs/final_tip_estimand_decision.md` | `E4D1070D876F06423198947787C0F4DDB116EE4C0BB999A972E095E0D3A72810` |
| `docs/final_weather_design_specification.md` | `EA80D6F0BA9766851DE78FD10FF15BFC4DF9B51C1C5590C46289D3E56E6D47AD` |
| `docs/final_weather_variable_specification.md` | `E875685AE40DA1E782B64ACBEF4841DB8FC769E0FE06D7504EE9B45ADDCEB8CF` |
| `docs/final_statistical_model_specification.md` | `2D17BD7DA5DFA1D92C5F045BFC194C658B42D5595C5F1DD7476716EFC3500E5D` |

## Historical Stage-1 provenance

The Stage-1 exploratory notebook that preceded this study is not part of the
repository and is not read by any script. Its identity is recorded here, and in
`analysis_metadata.json` and `stage1_weather_replication.json`, so that the
Stage-1 comparison reported in the paper remains attributable to a specific
historical artifact. The Stage-1 weather thresholds and event indicators used in
that comparison are recomputed from raw Central Park observations by
`scripts/build_final_weather_exposure.py`; the notebook itself is never executed
or parsed.

| Historical artifact | SHA-256 |
|---|---|
| `NYC_Taxi_Extreme_Weather_FINAL_clean_Avishay_Ofir (1).ipynb` | `E2C15C117BAF4496773736A3256FB1779E87FF2FA472F924142F8617A1C66E67` |

## Frozen processed data

| Artifact | SHA-256 |
|---|---|
| `data/processed/taxi_daily_primary_2024.csv` | `225A7EA77CF00E8DD88EBDF4966F6E6479478318C5A78F8E790FC7F0ED3A85BB` |
| `data/processed/taxi_daily_stage1_strict_2024.csv` | `CCD7C542A3042DAD390C533FCF58680482009D8A067C45F212E514A81B27C59A` |
| `data/processed/weather_daily_final_2024.csv` | `A0DFDF4A64B0E2C61959E8F84BCBADE401308CB1A9537AD58668E7ADDC1520AC` |
| `data/processed/weather_historical_primary_2015_2023.csv` | `3CF0ADB7EE4E82D938A941AF99D5D6D23F9CEA2B6A65CAE3B84F978178441EBB` |

## Frozen weather-layer outputs

| Artifact | SHA-256 |
|---|---|
| `reports/data_validation/final_weather_thresholds.json` | `B3E5BC56967D3476DF49CA6FA6BFEAE0F1D60D66602159B7CEBD97596E5A0E95` |
| `reports/data_validation/final_weather_event_overlap.csv` | `395A9F6F8A010CEC9BEF4985FDCDB0FA06D2EACB3C85E1C4537C636FC78037F4` |
| `reports/data_validation/final_weather_robustness.json` | `5AB1D5CBAB97E9728D971760AE2EAC49D31548E60A84207FE33D8E6ED153B502` |
| `reports/data_validation/stage1_weather_replication.json` | `E5D607501AADCD0B3CAD267CB8AD4B0D50FF9D8B55B00C6194370D76B106CA69` |

The statistical manifest is the canonical inventory for the complete frozen statistical output directory. Individual output hashes and sizes are recorded inside that manifest.
