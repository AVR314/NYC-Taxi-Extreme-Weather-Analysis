# Literature-review evidence matrix: review draft

## Scope and status

This is the literature-review gate for the final paper. It does not draft the manuscript, change a scientific result, refit a model, or alter any frozen figure or table. The matrix is designed for review before prose is written.

The search was structured around five evidence needs:

1. direct evidence on weather and NYC taxi activity;
2. evidence that observed taxi trips combine passenger demand and vehicle supply;
3. evidence on temporal, spatial, and trip-characteristic heterogeneity;
4. evidence on rain, wind, snow, heat, and cold across taxi or adjacent urban modes; and
5. foundational citations for HAC covariance, false-discovery-rate control, and Mann-Whitney benchmarks.

The evidence base contains 17 sources: 14 topical sources and 3 statistical-method anchors. Twelve topical sources are peer-reviewed journal articles or reviews, one is a peer-reviewed proceedings article, and one is a Transportation Research Board conference paper retained only as supporting NYC-specific context. Evidence was checked against journal/publisher pages, DOI records, university repositories, TRID, or open full text. No course-reference dataset, result, or conclusion was treated as project evidence.

## Frozen outcome-terminology rule

The directly observed primary outcome is **daily completed NYC Yellow Taxi trips**. It may be described as `daily completed Yellow Taxi trips`, `realized taxi activity`, or `observed taxi-trip volume`. It is a demand-related outcome, not a pure latent measure of passenger demand: completed trips can reflect both passenger travel demand and available taxi supply or driver behavior. The frozen variable name `daily_trips` does not change. Farber (2015) is the main NYC supply-side contextual reference.

## Evidence hierarchy

| Tier | Purpose | Sources |
|---|---|---|
| Essential direct | Closest evidence for NYC taxis, extreme weather, and the supply-demand interpretation | T03 Brodeur & Nield; T04 Bian et al.; T05 Farber |
| Core synthesis and context | Establishes mixed/context-dependent weather responses and NYC transport heterogeneity | T01 Koetse & Rietveld; T02 Böcker et al.; T06 Singhal et al. |
| Core taxi/ride-hailing heterogeneity | Supports temporal, spatial, distance, weekend, rain, wind, and heat comparisons | T07 Chen et al.; T09 Liu et al.; T10 Oda & Yoshimura |
| Supporting evidence | Useful for mechanisms or design, but less transferable or lower priority under the eight-page limit | T08 Sun et al.; T11 Arana et al.; T12 Lin et al.; T13 Kamga et al.; T14 Faghih et al. |
| Statistical methods | Canonical citations for implemented methods | M01 Newey & West; M02 Benjamini & Hochberg; M03 Mann & Whitney |

## What the literature supports

### 1. There is no defensible universal sign for weather and urban ridership

The broad reviews describe weather responses as mode-, purpose-, population-, climate-, and context-dependent. The empirical taxi literature is likewise mixed: rain is associated with more NYC taxi trips in Brodeur and Nield, fewer trips during severe hurricane conditions in Bian et al., different peak and off-peak patterns in Chen et al., and no aggregate demand difference in Sun et al. This makes the project's two-sided hypotheses, local 2024 setting, and association language statistically and substantively appropriate.

### 2. Completed Yellow Taxi trips are not a pure passenger-demand measure

Brodeur and Nield compare fixed-price taxis with more supply-responsive ride-hailing platforms; Farber studies NYC driver labor supply; Sun et al. distinguish hailing difficulty from aggregate trips. Together, they show that completed trips reflect an equilibrium of requests, driver availability, traffic, pricing, and service conditions. The final paper should therefore use `daily completed Yellow Taxi trips`, `realized taxi activity`, or `observed taxi-trip volume` and explicitly acknowledge unobserved supply.

### 3. Calendar, time, and spatial heterogeneity are central

NYC taxi and subway studies report differences by weekend, time of day, station, storm timing, and area. Studies from China and Spain similarly report weekday/weekend, peak/off-peak, distance, user-type, and urban/suburban heterogeneity. This supports the frozen month and weekday controls and justifies reporting the exploratory weekend analysis without promoting it after its null BH result.

### 4. Trip characteristics can change even when aggregate activity rises

Chen et al., Liu et al., Kamga et al., and Oda and Yoshimura show that rainfall or heat relationships vary with trip distance, trip timing, user type, or operating conditions. Oda and Yoshimura specifically provide contextual evidence that weather-related taxi-demand responses can be concentrated among short-distance trips; they do not estimate or establish that average trip distance declines. These sources make the project's secondary distance, duration, amount, and tip analyses scientifically motivated, but none directly validates the project's rain-distance, rain-amount, or tip estimates. Those findings remain project-specific associations.

## Audited source-specific claims

- **Brodeur and Nield (2018):** NYC taxi rides per hour were about 5% higher during rainy hours, while Uber and Lyft responses were larger. Their estimate is not a benchmark for this project's daily extreme-rain coefficient because the temporal unit, rain definition, market and service conditions, and study period differ.
- **Bian, Wilmot, and Wang (2019):** NYC taxi ridership declined as Hurricanes Irene and Sandy approached, and heavy rain or strong wind was associated with fewer trips within that severe-disaster setting. Hurricane conditions are much more severe than an ordinary historically extreme weather day.
- **Chen et al. (2017):** rainfall-taxi relationships differed by time and location in Wuxi and Kunming, including contrasting rush-hour and off-peak patterns. Their Chinese-city estimates are not generalized to NYC.
- **Farber (2015):** the paper is used primarily for NYC driver labor supply and supply-side response, explaining why completed taxi trips need not equal pure passenger demand. It is not treated as a directly comparable weather-demand effect estimate.
- **Oda and Yoshimura (2026):** weather-related demand responses were particularly pronounced among short-distance trips and varied by user frequency, density, and transit accessibility. The paper is not used as direct external validation of the project's extreme-rain decline in average trip distance.

## Verified foundational references

| Method | Verified bibliographic record | Placement |
|---|---|---|
| HAC covariance | Newey, W. K., & West, K. D. (1987). *A simple, positive semi-definite, heteroskedasticity and autocorrelation consistent covariance matrix*. **Econometrica, 55**(3), 703-708. https://doi.org/10.2307/1913610 | Methods/references |
| False-discovery-rate control | Benjamini, Y., & Hochberg, Y. (1995). *Controlling the false discovery rate: A practical and powerful approach to multiple testing*. **Journal of the Royal Statistical Society: Series B, 57**(1), 289-300. https://doi.org/10.1111/j.2517-6161.1995.tb02031.x | Methods/references |
| Rank-based two-sample benchmark | Mann, H. B., & Whitney, D. R. (1947). *On a test of whether one of two random variables is stochastically larger than the other*. **The Annals of Mathematical Statistics, 18**(1), 50-60. https://doi.org/10.1214/aoms/1177730491 | Methods/references if the descriptive benchmark warrants space |

These foundational sources should not be explained at length in the Introduction.

### 5. Serial dependence and multiplicity require explicit treatment

Faghih et al. document strong temporal structure in NYC Yellow Taxi demand and improved fit from time-series errors. Newey and West provide the methodological anchor for HAC covariance, while Benjamini and Hochberg provide the false-discovery-rate procedure. These citations explain why naive daily OLS standard errors and isolated unadjusted p-values are inadequate, without implying that HAC or BH makes the design causal.

## Tensions the manuscript should preserve

| Tension | Evidence | Required treatment |
|---|---|---|
| Rain may raise or reduce trips | T03 positive NYC rainy-hour association; T04 hurricane declines; T07 peak/off-peak reversal; T08 no aggregate difference | Present the literature as mixed and scale-dependent; do not claim prior consensus. |
| Wind signs differ | T04 fewer hurricane-period trips; T09 negative continuous wind association; the project finds positive extreme-wind association | Emphasize different weather severity, geography, service type, and temporal aggregation. Avoid a mechanism claim. |
| Heat evidence is newer and context-sensitive | T10 strong positive app-taxi response in Japan; transit studies report varying temperature relationships | Compare cautiously and foreground that the project's heat result is less robust than rain and wind. |
| Weekend modification is plausible but not established here | T04, T06, T09, T11, and T12 report calendar heterogeneity; the project's interaction family is null after BH | Use literature to motivate the prespecified analysis, not to rescue its null result. |
| Daily completed trips combine demand and supply | T03, T05, and T08 | State this explicitly as a limitation and avoid individual-level rider claims. |

## Recommended eight-page citation set

The paper cannot carry every screened source. A compact main-text set is:

- Introduction topical core: T02 Böcker et al.; T03 Brodeur & Nield; T04 Bian et al.; T05 Farber; T06 Singhal et al.; T07 Chen et al.
- Targeted Discussion additions: T09 Liu et al. for weekend and trip-distance heterogeneity; T10 Oda & Yoshimura for heat and concentration of weather-related demand responses among short-distance trips.
- Methods: M01 Newey & West; M02 Benjamini & Hochberg; M03 Mann & Whitney only if the descriptive benchmark is named in enough detail to warrant the citation.

T01, T08, T11-T14 should remain available for targeted support, repository documentation, or replacement if the manuscript's emphasis changes. They should not be added merely to enlarge the reference list.

## Proposed Introduction logic after approval

1. Weather changes the generalized cost and feasibility of urban travel, but responses vary across modes and contexts (T01-T02).
2. NYC-specific studies show that rain and severe storms can coincide with materially different taxi activity, with signs depending on platform, severity, and time scale (T03-T04).
3. Daily completed Yellow Taxi trips reflect both rider behavior and supply response and therefore measure realized taxi activity rather than pure latent passenger demand (T03, T05, T08).
4. Prior studies find temporal, spatial, weekend, and trip-distance heterogeneity (T06-T10), motivating calendar adjustment and secondary trip-characteristic analyses.
5. The gap is a reproducible city-day study of multiple historically defined extreme-weather types using multi-station exposure, prespecified HAC inference, and explicit multiplicity control. This final sentence describes the project's contribution; it does not claim that no prior study used any one of these elements.

## Claim-language guardrails

- Use `associated with`, `coincided with`, or `relationship`; do not translate source titles containing “impact” or “effect” into causal claims about this project.
- Do not say prior research agrees that bad weather raises taxi demand. It does not.
- Do not call completed trips pure latent passenger demand. Prefer `daily completed Yellow Taxi trips`, `realized taxi activity`, or `observed taxi-trip volume`.
- Do not infer mechanisms such as modal substitution, transit disruption, driver response, or hailing difficulty unless labeled as plausible explanations from prior work rather than tested mechanisms here.
- Do not use the 2026 heat study to alter or post-rationalize the already frozen temperature specification.
- Do not treat public-transit or app-based ride-hailing estimates as numerical benchmarks for Yellow Taxi coefficients.

## Review questions before manuscript drafting

1. Is the six-source Introduction topical core appropriately balanced between direct NYC evidence and broader heterogeneity evidence?
2. Should the new 2026 heat study be retained in the eight-page paper or left as a targeted Discussion/supporting repository citation because it postdates the project's study year?
3. Is one paragraph of literature context sufficient, or should the Introduction allocate two short paragraphs while preserving the eight-page budget?
