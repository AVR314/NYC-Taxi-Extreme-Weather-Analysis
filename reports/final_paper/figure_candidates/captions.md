# Candidate figure captions

## Candidate A. Primary adjusted associations with daily Yellow Taxi demand

Points show exact percentage associations, `100 * (exp(beta) - 1)`, from the prespecified log-demand OLS model controlling for categorical month, categorical weekday, and the frozen 17-day special-calendar indicator. Bars are **pointwise 95% HAC confidence intervals** using lag 7, Bartlett weights, finite-sample correction, and t-based inference. Event-day counts appear beside each weather label. Formal individual significance decisions use a BH-adjusted p-value across exactly five primary weather hypotheses at q=0.05; filled points survive that correction. The joint five-weather robust HAC Wald test gives F(5,342)=4.958586, p=0.000213337. Associations are observational, not causal.

**Purpose and recommendation:** Central final-paper Results figure. It is the most compact visual answer to the primary hypothesis family.

## Candidate B. Unadjusted event-day contrasts versus calendar-adjusted associations

Diamonds show the unadjusted mean difference in daily trips between event and non-event days, expressed as a percent. Circles show the exact percentage association from the final calendar-adjusted model; bars are pointwise 95% HAC confidence intervals. The unadjusted mean difference and adjusted model association are different estimands and should not be interpreted as interchangeable estimates of one parameter. Heat provides the clearest illustration: its unadjusted mean difference is -1.03%, whereas its adjusted association is +7.80% after month, weekday, and special-day control. Unadjusted comparisons are descriptive and do not replace the primary adjusted model. Adjusted associations are observational, not causal.

**Purpose and recommendation:** Strong final-paper candidate because it explains why the Stage-1 raw-versus-adjusted progression matters statistically.

## Candidate C. Stage-1-to-final decomposition of weather point estimates

The exact Stage-1 benchmark (A), final taxi layer with Stage-1 weather exposure (B), and final multi-station weather design (C) are compared on the exact percent-association scale. A-to-B changes are small. Because the point-estimate outcome, rows, calendar controls, and design dimensions are held fixed from B to C, B-to-C differences isolate weather-exposure measurement for OLS point estimates. Changes in confidence intervals, p-values, or significance cannot be attributed solely to weather measurement because HAC reporting, reference distributions, and BH-family definitions also changed. All associations are observational, not causal.

**Purpose and recommendation:** Methodological continuity figure. Keep repository-only unless the final layout has room after the substantive demand and behavior results.

## Candidate D. Robustness of adjusted demand associations

Panel A compares the frozen primary mean-composite estimates and pointwise 95% HAC intervals with median-station exposure estimates and prespecified 7-day and 14-day circular moving-block residual-bootstrap percentile intervals. Each bootstrap configuration completed 2,000 of 2,000 replications. `5/5 lags` means that the coefficient is BH-significant at all five prespecified HAC lags (1, 3, 7, 14, 21), using the corresponding within-lag five-weather BH family; `0/5 lags` means it is BH-significant at none of them. OLS point estimates are identical across lags. Panel B shows point estimates across the frozen threshold grid, with primary definitions marked by squares. No sensitivity threshold replaces the primary definition. Wind is the most consistently robust result; rain is strong but its 7-day bootstrap interval narrowly crosses zero; heat is less robust; snow and cold remain imprecise. These robustness associations are observational, not causal.

**Purpose and recommendation:** High-value robustness candidate. Include only if space permits; otherwise summarize the hierarchy in prose and retain the figure in the repository.

## Candidate E. Secondary trip-behavior associations across all 20 prespecified tests

Panel A shows adjusted percent associations for three average daily trip characteristics—average duration, average distance, and average total amount—across all five weather events; stars identify results that survive the prespecified 20-test behavior BH correction. Panel B displays all five adjusted card-tip-ratio associations on their correct percentage-point scale with pointwise 95% HAC confidence intervals; filled markers survive BH correction. Extreme rain is associated with 6.73% shorter average trip distance, 2.78% lower average total amount, and a 0.214 percentage-point higher card-tip ratio. Average duration is not BH significant. Snow is associated with a 0.378 percentage-point higher card-tip ratio, but it has only nine event days and remains secondary and sparse/low-power. All models use the same calendar controls and HAC lag 7. These secondary associations are observational, not causal.

**Purpose and recommendation:** Essential final-paper figure because trip characteristics are an explicit half of the research question. It retains all null outcomes rather than displaying significant results alone.

## Optional Candidate F decision — descriptive correlation heatmap not created

A continuous weather-demand correlation heatmap does not deserve main-paper space. The frozen result set does not contain the requested continuous weather-plus-demand correlation matrix, and calculating one now solely for a figure would add a new descriptive statistic after the results freeze. Correlation would also be unadjusted and largely duplicate the raw-versus-adjusted message in Candidate B. The existing frozen predictor-correlation matrix can remain repository-only as a multicollinearity diagnostic.
