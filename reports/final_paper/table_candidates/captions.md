# Candidate table captions

## Table 1. Data and exposure summary

The final primary demand sample contains 41,169,660 Yellow Taxi records aggregated to 366 city-days. Primary city-day weather exposures were fixed before taxi-weather inference. PRCP, TMAX, TMIN, and SNOW use the equally weighted mean across Central Park, LaGuardia, Newark, and JFK; AWND uses LaGuardia, Newark, and JFK because Central Park did not satisfy the prespecified historical wind-completeness rule. Quantile thresholds use 2015-2023 only and the NumPy linear convention. Snow and cold each have nine 2024 event days and are labeled sparse/low-power.

**Recommended use:** Compact final-paper context table. It gives the sample size, inferential unit, historical reference, exposure design, and event counts without requiring a separate exposure-definition figure.

## Table 2. Primary calendar-adjusted associations between extreme-weather days and daily Yellow Taxi trips

Associations are exact `100 * (exp(beta) - 1)` transformations from the prespecified log-demand OLS model with categorical month, categorical weekday, and the frozen special-calendar-day indicator. Standard errors and pointwise 95% confidence intervals use HAC covariance with lag 7, Bartlett weights, finite-sample correction, and `use_t=True`. Raw p-values are adjusted across exactly five primary weather hypotheses using Benjamini-Hochberg at q=0.05. The joint five-weather robust HAC Wald test gives F(5, 342)=4.958586 and p=0.000213337; model R-squared=0.629024 and adjusted R-squared=0.604075. Snow and cold are sparse/low-power.

**Recommended use:** Essential final-paper table. It is the numerical companion to Figure C; if space is tight, keep the figure in the main text and place the full table in a repository supplement.
