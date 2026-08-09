# Final Card-Tip Estimand Decision

## Purpose and scope

This document records the required human decision following the prespecified Tip Influence Gate. It is a documentation and prespecification checkpoint completed before any weather or inferential modeling. It does not change the taxi cleaning rules, processed datasets, or statistical models.

## 1. Gate result

The prespecified candidate tip outcome was the daily arithmetic mean of individual trip-level card tip percentages, where

\[
\text{trip\_tip\_pct}_i = 100 \times \frac{\text{tip\_amount}_i}{\text{fare\_amount}_i},
\]

calculated over eligible card transactions.

The Tip Influence Gate returned:

`tip_gate_status = "requires_human_review"`

The gate produced the following evidence:

- Candidate card trips: 30,450,777
- Maximum trip-level tip percentage: 4,280,000%
- Trips above 100%: 50,075
- Trips above 500%: 5,505
- Trips above 1,000%: 2,077

The daily estimators behaved as follows:

| Daily estimator | Range | Standard deviation |
|---|---:|---:|
| Arithmetic mean of trip-level percentages | 23.4956% to 89.4732% | 4.5118 |
| Ratio of sums | 20.4759% to 23.6238% | 0.5508 |
| Median trip-level percentage | 24.7059% to 27.4766% | 0.4183 |

Their correlations were:

- Arithmetic mean versus ratio of sums: 0.1911
- Arithmetic mean versus median: 0.1981
- Ratio of sums versus median: 0.7913

A critical influence example occurred on 2024-01-29. Among 67,411 candidate trips, only 7 trips exceeded a 1,000% tip percentage. The arithmetic daily mean was 89.4732% with those trips and 25.6750% without them, a change of 63.7982 percentage points.

## 2. Final human decision

The arithmetic mean of individual trip-level percentages is **not approved** as the primary inferential tip outcome.

Rare observations with very small positive fare denominators can dominate the daily arithmetic mean. The estimator is therefore not sufficiently stable for the primary weather-tip analysis.

This decision was made without using a p-value, weather result, weather coefficient, confidence interval, or significance result. No trimming, winsorization, clipping, or post-hoc fare floor will be introduced.

## 3. Final primary tip estimand

The approved **primary** daily tip estimand is, for each date \(d\):

\[
\text{tip\_pct\_card\_ratio}_d =
100 \times
\frac{\sum_{i \in d} \text{tip\_amount}_i}
     {\sum_{i \in d} \text{fare\_amount}_i}.
\]

The sums include only trips satisfying all of the following conditions:

- `payment_type == 1`
- `fare_amount` is finite
- `fare_amount > 0`
- `tip_amount` is finite
- `tip_amount >= 0`

This estimand is the aggregate gratuity-to-fare ratio among eligible card transactions. It is **not mathematically identical** to the arithmetic mean of individual trip percentages. It weights trips according to fare exposure and is much less vulnerable to tiny individual denominators.

## 4. Robustness tip estimand

The approved **robustness** estimand is the daily median of

\[
100 \times \frac{\text{tip\_amount}_i}{\text{fare\_amount}_i}
\]

over the same eligible card transactions used for the primary tip estimand.

The daily median provides a robust equal-trip summary without allowing extreme individual ratios to dominate.

## 5. Diagnostic and Stage-1 comparison

The original daily arithmetic mean of individual trip percentages is retained for **diagnostic and Stage-1 comparison only**. It may be reported to explain why the final project changed the tip estimand, but it must not be treated as the primary tip outcome.

## 6. Negative tips

The primary eligibility rule remains `tip_amount >= 0`. Negative card tips remain excluded and are not recoded to zero.

As prespecified, signed negative tips may be retained in a separate robustness calculation. That sensitivity does not replace or redefine the primary estimand.

## 7. Prespecification history

1. Stage 1 used the mean trip-level card tip percentage.
2. The final cleaning specification retained that estimator conditionally, subject to an influence gate.
3. The influence gate was run before weather inference.
4. The gate demonstrated severe denominator-driven instability.
5. Human review therefore selected the ratio of sums as the primary estimand and the daily median as the robustness estimand.
6. No weather coefficient, p-value, confidence interval, or significance result influenced this choice.

## 8. Implementation status

This decision has not yet been implemented in the cleaning pipeline or processed daily datasets. No inferential or weather model has been run. Implementation requires a separate approved step.
