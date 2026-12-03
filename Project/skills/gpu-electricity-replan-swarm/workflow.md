# Market-to-LP workflow

## Overview

```mermaid
graph TD
    L[Leader checks inputs] --> M[Market role reads snapshot and runs market tool]
    M --> G{Fresh review recommends forecast check?}
    G -->|Yes| P[LP role runs two forecast paths on confirmed work]
    G -->|No| R[Leader reports decision and reason]
    P --> V{Both LP plans independently verified?}
    V -->|Yes| O[Report budgets at candidate rates]
    V -->|No| R
```

## Detailed Steps

1. **Leader, before dispatch.** Check the project dependencies, market snapshot, review time, thresholds and fresh destination. Confirm the candidate forecast and remaining workload with the user. Use the project README for the example.
2. **Market role, first.** Run the market tool and read the saved output. The gate is `review_new_forecast` with fresh NSW1 observations. Deliver the path and source timing directly to the LP role. A quiet or stale review ends the comparison with the recorded reason.
3. **LP role, after the handoff.** Save the confirmed job request and call the replan command. Python checks the two target windows, both issue times, the review's freshness and both LP schedules. Preserve any tool error or infeasibility reason.
4. **Leader, after the LP run.** Report each agent's command, exit code and output path. Report the cutoff and notice ID, issue times, delivered work, active intervals, checker verdicts, and both budgets valued at the candidate tariff. Label budgets as forecast estimates.

## Acceptance Criteria

- Eligible source and cutoff are supported by an actual market JSON output.
- The LP run consumes that review and the approved remaining work.
- Both feasible allocations pass independently and use the same price basis when compared.
- The bundled example delivers 6 GPU-hours on both paths and yields A$34.0575 versus A$33.095625 at candidate rates.
