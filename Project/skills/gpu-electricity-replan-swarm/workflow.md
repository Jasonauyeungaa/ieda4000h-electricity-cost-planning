# Market-to-LP workflow

## Overview

```mermaid
graph TD
    L[Leader checks inputs] --> M[News role chooses project sources and rates events]
    M --> G{Fresh review recommends forecast check?}
    G -->|Yes| P[LP role saves the model and runs both forecasts on confirmed work]
    G -->|No| R[Leader reports decision and reason]
    P --> V{Both LP plans independently verified?}
    V -->|Yes| O[Report budgets at candidate rates]
    V -->|No| R
```

## Detailed Steps

1. **Leader, before dispatch.** Check the project dependencies, live or replay mode, and fresh destination. Confirm the candidate forecast and remaining workload with the user. Use [the scoped example](../README.md#project-news-to-a-formulated-lp).
2. **News role, first.** Open the profile source list, then run the scoped news review. Report its coverage, relevant event, timestamp, severity, affected inputs and recommendation. Deliver the saved path directly to the LP role if the chosen decision is `review_new_forecast` with fresh NSW1 observations.
3. **LP role, after the handoff.** Use the confirmed job request to save the candidate objective and constraints. Call the replan command with both forecasts and the saved formulation. Python checks the model coefficients, request and review freshness before solving and independently checking both plans.
4. **Leader, after the LP run.** Report each agent's command, exit code and output path. Report the cutoff and notice ID, severity, objective, constraints, both issue times, delivered work, active intervals, checker verdicts, and both budgets valued at the candidate tariff. Label budgets as forecast estimates.

## Acceptance Criteria

- Eligible source, cutoff, severity and affected inputs appear in the saved news result.
- The LP run consumes that review, the approved remaining work and the candidate formulation.
- Both feasible allocations pass independently and use the same price basis when compared.
- The bundled example delivers 6 GPU-hours on both paths and yields A$34.0575 versus A$33.095625 at candidate rates.
