# Final NYC Yellow Taxi Cleaning Specification

## Prespecification status

This document freezes the approved trip-level cleaning, outcome-eligibility,
aggregation, attrition, and sensitivity rules for the 2024 NYC Yellow Taxi
analysis. These decisions were fixed **before any new inferential results were
generated**. At the time of this checkpoint, none of these rules had been
implemented, no cleaned dataset had been created, and no new statistical model
had been run.

The immutable raw inventory contains 41,169,720 rows across the 12 official
2024 monthly Parquet files. The annual read-only audit found:

- 56 pickup timestamps outside calendar year 2024;
- 4 complete-row exact duplicate excess rows, all within monthly files;
- 0 cross-file exact duplicate excess rows;
- 0 additional duplicate excess rows from the approved diagnostic composite
  key;
- 364 pickups inside 2024 but stored in the adjacent nominal monthly file;
- 4,091,232 rows with missing `passenger_count`, exactly co-occurring with
  `payment_type == 0` and aligned provider-field missingness.

The audit-implied primary demand count is 41,169,660. This is an expected
implementation check, not a cleaned dataset produced by this specification.

## Approved decision summary

| Area | Classification | Approved decision |
|---|---|---|
| Analytical time | PRIMARY | Use actual pickup timestamp in calendar 2024; never use the nominal filename to assign analytical date. |
| Exact duplicates | PRIMARY | Remove complete-row exact duplicate excess records and retain one deterministic copy. |
| Composite-key matches | REJECT | Do not remove a row solely because the seven diagnostic composite-key fields match. |
| General demand | PRIMARY | Apply only the pickup-year rule and deterministic exact full-row deduplication. |
| Duration | PRIMARY | Finite duration, strictly positive, and no more than 180 minutes. |
| Distance | PRIMARY | Finite distance, strictly positive, and no more than 100 miles. |
| Total amount | PRIMARY, OUTCOME-SPECIFIC | Finite total amount in `[0.01, 500]`; never use this rule for primary demand. |
| Payment type 0 | PRIMARY | Retain in primary demand and do not impute its structurally missing fields. |
| Card tip | CONDITIONAL PRIMARY | Equal-trip arithmetic mean of eligible trip-level `100 * tip / fare`, subject to the mandatory Tip Influence Gate. |
| Negative card tips | PRIMARY | Exclude from the primary card-tip outcome; never recode to zero. |
| Boundary dropoffs | PRIMARY | Do not exclude solely for crossing a month or year boundary. |
| Daily aggregation | PRIMARY | Combine annual eligible trip-level records logically before aggregation and use outcome-specific denominators. |
| Stage 1 strict sample | SENSITIVITY | Reproduce the original complete cleaning cascade and its 39,119,562-trip count as a demand robustness check only. |

## 1. Primary general-demand sample

### 1.1 Parse and assign pickup time

Parse `tpep_pickup_datetime` to a timestamp. A record is eligible for the
calendar-year component of primary demand exactly when:

```python
pickup_2024 = (
    pickup_dt.notna()
    & (pickup_dt >= "2024-01-01 00:00:00")
    & (pickup_dt <  "2025-01-01 00:00:00")
)
pickup_date = pickup_dt.dt.floor("D")
```

Pickup time is the weather-exposure time and therefore determines the
analytical date. The nominal monthly filename is only a storage partition. The
364 in-year pickups stored in an adjacent nominal file remain eligible and are
assigned to their actual pickup dates. The 56 out-of-year pickups are excluded.

### 1.2 Deterministic exact full-row deduplication

Within the pickup-eligible records, compare every original Parquet data column
using null-safe equality. The source filename and processing-lineage columns are
not part of the substantive row comparison. For each group of fully identical
raw rows, retain one canonical record and remove only the excess copies.

The canonical record must be selected deterministically by ascending source
month, Parquet row-group number, and row offset within that row group. These
lineage values select which byte-identical copy is retained; they do not affect
whether two substantive rows are equal.

The annual audit found 4 in-year exact duplicate excess rows. The expected
primary demand count is therefore:

```text
41,169,720 raw rows
-        56 pickups outside calendar 2024
-         4 in-year complete-row exact duplicate excess rows
=41,169,660 primary demand records
```

The seven-field diagnostic composite key is:

```text
tpep_pickup_datetime
tpep_dropoff_datetime
PULocationID
DOLocationID
trip_distance
fare_amount
total_amount
```

A composite-key match alone is not an exclusion rule. It does not independently
prove that two records are the same observation.

### 1.3 Variables that do not determine primary demand eligibility

Primary demand must not be restricted by:

- dropoff month or year;
- duration;
- trip distance;
- fare, tip, or total amount;
- passenger count;
- payment type, including `payment_type == 0`;
- missing `RatecodeID`, `store_and_fwd_flag`, `congestion_surcharge`, or
  `Airport_fee` associated with the payment-type-0 provider pattern.

Daily demand measures recorded pickups. A record may be unusable for one trip
behavior outcome without ceasing to be evidence of a pickup.

## 2. Approved outcome-specific primary rules

Outcome eligibility flags are evaluated independently from the same primary
general-demand sample. They are not a single destructive cascade.

### 2.1 Duration outcome

```python
duration_min = (dropoff_dt - pickup_dt).dt.total_seconds() / 60.0
duration_eligible_primary = (
    np.isfinite(duration_min)
    & (duration_min > 0)
    & (duration_min <= 180)
)
```

Rationale: nonpositive elapsed time is incompatible with an interpretable trip
duration. The three-hour upper bound was prespecified in Stage 1 and is retained
as the approved primary behavioral bound. It is outcome-specific, not a demand
rule. Month/year boundary crossing is not itself invalid; duration eligibility
depends only on timestamp-derived elapsed time.

Audit evidence includes 13,510 raw nonpositive durations, 230 durations longer
than 24 hours, and a maximum observed duration of approximately 162.79 hours.

### 2.2 Distance outcome

```python
distance_eligible_primary = (
    np.isfinite(trip_distance)
    & (trip_distance > 0)
    & (trip_distance <= 100)
)
```

Rationale: zero distance does not provide a positive traveled-distance outcome,
and extreme raw values can dominate daily arithmetic means. The annual audit
found no negative distances, 776,305 zero distances, 1,613 distances above 100
miles, and a maximum of 398,608.62 miles. This rule affects distance outcomes
only.

### 2.3 Total-amount outcome

```python
total_amount_eligible_primary = (
    np.isfinite(total_amount)
    & (total_amount >= 0.01)
    & (total_amount <= 500)
)
```

Rationale: the primary outcome represents a positive, interpretable customer
charge while avoiding highly influential extremes. Negative amounts may be
corrections or reversals; they are not automatically invalid trip records and
therefore remain in primary demand. This amount rule applies only to the
`avg_total_amount` outcome.

### 2.4 Passenger-specific outcomes

Missing `passenger_count` is not a general exclusion criterion and must not be
imputed. If a passenger-count outcome is analyzed, its eligible sample is:

```python
passenger_eligible = (
    passenger_count.notna()
    & np.isfinite(passenger_count)
    & passenger_count.between(1, 8, inclusive="both")
)
```

The payment-type-0/provider-field missingness is structural and must not be
described as missing completely at random without evidence.

## 3. Payment type

The project uses the official TLC meanings already recorded by the validator:

```text
1 Credit card
2 Cash
3 No charge
4 Dispute
5 Unknown
6 Voided trip
```

Observed code 0 is a real recorded code value outside the documented 1--6
codes, not an ordinary missing numeric value. It is retained in primary demand.
Its structurally missing passenger/provider fields are not imputed. Payment type
determines card-tip eligibility but otherwise does not determine primary demand
eligibility.

## 4. Conditional primary card-tip outcome and mandatory Tip Influence Gate

### 4.1 Candidate equal-trip estimand

The candidate primary card-tip sample is:

```python
card_tip_eligible = (
    (payment_type == 1)
    & np.isfinite(fare_amount)
    & (fare_amount > 0)
    & np.isfinite(tip_amount)
    & (tip_amount >= 0)
)

trip_tip_pct = 100 * tip_amount / fare_amount
```

Zero card tips are retained. Negative card tips are excluded from the candidate
primary outcome and are not recoded to zero. Non-card payments are outside the
card-tip outcome, not excluded from demand.

If the gate is passed, the candidate daily equal-trip estimand is:

```text
avg_tip_pct_card(d)
  = sum(trip_tip_pct for eligible card trips on d)
    / n_card_tip_eligible(d)
```

Every eligible card trip receives equal weight. This differs from a ratio of
sums, which weights trips through their fare denominators.

### 4.2 Mandatory gate diagnostics

The gate must run before any inference involving the card-tip outcome. It must
report at least:

1. `fare_amount` quantiles among candidate-eligible card trips at percentages
   `0, 0.1, 1, 5, 25, 50, 75, 95, 99, 99.5, 99.9, 99.99, 100`.
2. Cumulative counts and fractions satisfying:
   - `0 < fare_amount < 0.5`;
   - `0 < fare_amount < 1`;
   - `0 < fare_amount < 2`;
   - `0 < fare_amount < 5`.
3. `trip_tip_pct` quantiles at percentages
   `0, 0.1, 1, 5, 25, 50, 75, 95, 99, 99.5, 99.9, 99.99, 100`.
4. The maximum `trip_tip_pct`.
5. Counts and fractions with `trip_tip_pct` strictly greater than
   `50%, 100%, 200%, 500%, and 1000%`.
6. For each threshold in item 5, daily counts and fractions of affected card
   trips and the absolute and relative change in the daily arithmetic mean when
   those above-threshold observations are omitted **for diagnostics only**.
   Report the maximum, median, 95th percentile, and 99th percentile of those
   daily changes, plus the number of affected days.
7. A date-aligned daily comparison of:
   - arithmetic mean of eligible trip-level percentages;
   - `100 * sum(tip_amount) / sum(fare_amount)`;
   - median eligible trip-level percentage.

The comparison in item 7 must report descriptive distributions of all three
daily series and their pairwise absolute and relative differences. No
winsorization, trimming, new minimum fare floor, or automatic exclusion based
on a tip-percentage threshold is permitted by the gate.

### 4.3 Mandatory stop condition

If the arithmetic mean is materially dominated by tiny fare denominators or
extreme trip-level ratios, work must stop before card-tip inference. The gate
evidence must then be presented for approval of the final primary tip estimand.
No numeric definition of "materially dominated" has yet been approved; this is
an explicit human decision gate rather than an automated cleaning threshold.

Audit context for the gate:

- 30,452,159 card rows;
- 186 card rows with negative tips;
- 1,108 card rows with fare exactly zero;
- 1,347 card rows with nonpositive fare;
- positive recorded cash tips exist, but cash tips are not reliably captured.

## 5. Approved sensitivity samples and estimands

Sensitivity analyses are prespecified robustness checks, not replacements for
the primary rules unless the conditional tip gate requires a later approved
decision.

### 5.1 Duration

```python
duration_stage1_sensitivity = (
    np.isfinite(duration_min)
    & (duration_min >= 1)
    & (duration_min <= 180)
)

duration_360_sensitivity = (
    np.isfinite(duration_min)
    & (duration_min > 0)
    & (duration_min <= 360)
)
```

### 5.2 Distance

```python
distance_stage1_sensitivity = (
    np.isfinite(trip_distance)
    & (trip_distance >= 0.1)
    & (trip_distance <= 100)
)
```

Also calculate the exact daily median from all finite positive trip distances:

```python
distance_positive_for_median = (
    np.isfinite(trip_distance) & (trip_distance > 0)
)
```

There is no upper-bound approximation for this median. It must be computed from
the combined underlying trip-level observations for each date.

### 5.3 Total amount

```python
total_amount_1000_sensitivity = (
    np.isfinite(total_amount)
    & (total_amount > 0)
    & (total_amount <= 1000)
)

total_amount_signed_sensitivity = (
    np.isfinite(total_amount)
    & (np.abs(total_amount) <= 500)
)
```

### 5.4 Payment type 0

Repeat the weather-demand analysis using:

```python
demand_without_payment_zero = primary_demand & (payment_type != 0)
```

This sensitivity quantifies the influence of the structurally different
provider records. It is not the primary demand definition.

### 5.5 Negative card tips and alternative tip estimands

The signed-tip sensitivity uses the candidate card criteria but includes finite
negative tips as recorded:

```python
card_tip_signed_sensitivity = (
    (payment_type == 1)
    & np.isfinite(fare_amount)
    & (fare_amount > 0)
    & np.isfinite(tip_amount)
)
```

Negative tips must not be recoded to zero. The gate also compares the candidate
equal-trip arithmetic mean against the daily ratio of sums and daily median.

### 5.6 Stage 1 strict demand robustness sample

Construct this sensitivity independently from the raw records using the exact
original notebook cascade, in this order:

```python
stage1_strict = (
    (pickup_dt >= "2024-01-01")
    & (pickup_dt < "2025-01-01")
)

# Apply the remaining masks sequentially to the surviving rows:
(dropoff_dt >= "2024-01-01") & (dropoff_dt < "2025-01-02")
dropoff_dt > pickup_dt
duration_min.between(1, 180, inclusive="both")
trip_distance.between(0.1, 100, inclusive="both")
total_amount.between(0.01, 500, inclusive="both")
fare_amount.between(0, 500, inclusive="both")
tip_amount.between(0, 200, inclusive="both")
passenger_count.isna() | passenger_count.between(1, 8, inclusive="both")
```

As in the original notebook, nonnumeric values are coerced to missing before
their numeric mask and therefore fail unless missingness is explicitly allowed
for `passenger_count`. This sensitivity does not add exact deduplication, because
the purpose is to reproduce the original 39,119,562-trip Stage 1 sample exactly.

After sample construction, assign actual pickup date and aggregate the strict
sample correctly at the annual trip level. Do not reproduce the original
weighted-median or denominator errors. Compare the principal weather-demand
conclusions between:

1. the primary record-based demand sample; and
2. the Stage 1 strict cleaned-trip sensitivity sample.

The strict sample is not the new primary sample and must not be selected based
on which version yields preferred statistical significance.

## 6. Daily aggregation contract

Logically assemble all annual trip-level records, apply actual pickup dates and
the relevant eligibility flags, and only then aggregate. For date `d`:

```text
daily_trips(d)
  = count(primary-demand records on d)

avg_duration_min(d)
  = sum(duration_min for primary-duration-eligible records on d)
    / n_duration_eligible(d)

avg_trip_distance(d)
  = sum(trip_distance for primary-distance-eligible records on d)
    / n_distance_eligible(d)

avg_total_amount(d)
  = sum(total_amount for primary-total-eligible records on d)
    / n_total_amount_eligible(d)

avg_tip_pct_card(d)
  = sum(trip_tip_pct for candidate-primary card-tip-eligible records on d)
    / n_card_tip_eligible(d)
```

Persist at least these denominators:

```text
n_primary_demand
n_duration_eligible
n_distance_eligible
n_total_amount_eligible
n_card_tip_eligible
```

If processing is streamed, retain the outcome-specific numerator and eligible
denominator for every partial aggregate. Never weight card-only or other
outcome-specific means by all-trip counts.

Any retained daily median must be computed from the combined underlying
trip-level observations for that date. A weighted average of monthly subset
medians is mathematically rejected as a substitute for a combined median.

## 7. Attrition and overlap reporting contract

### 7.1 General demand

Produce a sequential table with:

```text
starting_rows
rule_name
rows_failing_at_this_stage
rows_remaining
stage_retention_percentage
cumulative_retention_percentage
```

The expected checkpoints are 41,169,720 raw rows, 41,169,664 in-year pickup
rows, and 41,169,660 exact-deduplicated primary-demand rows.

### 7.2 Outcome-specific eligibility

Starting from the same primary-demand records, report separate non-destructive
eligibility tables for duration, distance, total amount, passenger count, and
card tips. Each table must distinguish missing/nonfinite values, lower-bound
failures, upper-bound failures, eligible rows, and eligible percentage.

### 7.3 Overlaps and monthly structure

Report:

- pairwise intersections among major exclusion/failure flags;
- records failing exactly one versus multiple criteria;
- a compact multi-criterion intersection summary;
- marginal counts as well as sequential counts;
- month-by-month general and outcome-specific attrition;
- the Stage 1 strict sample count and its difference from primary demand.

These tables prevent readers from adding overlapping marginal exclusions and
misinterpreting them as a sequential cleaned count.

## 8. Explicitly rejected rules and practices

The following are not approved:

- assigning analytical date from the nominal source filename;
- excluding an otherwise eligible record solely because dropoff crosses a
  month or year boundary;
- using a dropoff-calendar-year restriction for primary demand;
- removing composite-key matches without complete-row identity or independent
  justification;
- applying duration, distance, monetary, passenger-count, or payment-type
  restrictions to primary demand;
- treating `payment_type == 0` as ordinary numeric missingness;
- imputing the structurally missing passenger/provider fields;
- interpreting unrecorded cash tips as observed zero tips;
- recoding negative card tips to zero;
- automatically winsorizing, trimming, clipping, or imposing a new fare floor
  before the Tip Influence Gate decision;
- combining monthly subset medians through weighted averaging;
- weighting card-only or outcome-specific means by all-trip counts;
- selecting cleaning rules because they produce convenient sample sizes,
  preferred p-values, or preferred statistical conclusions;
- forcing the primary analysis to reproduce the Stage 1 count of 39,119,562.

## 9. Reproducibility and inferential separation

Implementation must preserve immutable raw files and record:

- input file hashes and row counts;
- exact software/dependency versions;
- rule-by-rule and month-by-month attrition;
- deterministic duplicate lineage;
- primary and sensitivity sample identifiers;
- outcome-specific eligible denominators;
- the complete Tip Influence Gate report before card-tip inference.

Cleaning, sensitivity definitions, and the tip decision gate are method choices,
not responses to p-values. Weather hypotheses, confidence intervals, model
diagnostics, and inferential results will be developed only after the approved
pipeline has reproduced its prespecified integrity and attrition checkpoints.
