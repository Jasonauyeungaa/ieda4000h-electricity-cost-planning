---
name: formulate-gpu-scheduling
description: Formulate a small site's flexible GPU scheduling request as a checked electricity-cost LP. Use for NSW1 forecast exports, GPU-hours, job deadlines, electricity tariffs and site capacity planning.
---

# Formulate and check a GPU scheduling LP

Work from `Project` in the extracted source archive or repository, with `requirements-agent-tools.txt` installed. Ask for missing inputs that affect feasibility or cost. Obtain the user's confirmation for assumptions that you infer.

1. Read `references/changed-request.json` for the request structure. For each site, record base IT kW, incremental kW/GPU, PUE, total GPU capacity and grid kW cap (`null` only when the user confirms there is no cap). Record each job's ID, release and deadline as full timestamps, required GPU-hours and max parallel GPUs. Use a declared flat A$/kWh tariff or wholesale-linked multiplier and floor.
2. State the LP before running it. The variable is the average GPUs assigned to each job per slot. The objective is the sum of forecast tariff × grid kW × slot hours. Enforce work equalities, allowed windows, per-job parallelism, site capacity and the stated power cap. Continuous allocations assume the work can be interrupted and divided.
3. Save the request JSON in a new output directory. Use the project Python from `Project` and run `python -m agent_tools.lp --request REQUEST.json --forecast NSW1_FORECAST.json --output NEW_RESULT.json`. The forecast must be `electricity.forecast.v2`; locate the chosen file and pass its real path. Use the example commands in the repository README for the first run.
4. Read the result. Report the solver, forecast origin, feasibility, required and delivered work, forecast budgets and observed replay bills if available. Compare the frozen schedules at the same observed prices. Require the independent checker to pass for every scheme reported as feasible. Report infeasibility or an unavailable baseline honestly, and leave missing replay values pending. Return the command, exit code and output path. Use the JSON values as authority.

For a market handoff, take the saved review JSON from `monitor-nsw-electricity`. Confirm the remaining job windows and GPU-hours and which candidate forecast to compare. Follow the [same-window example](../README.md#market-alert-to-checked-replan) and run `python -m agent_tools.replan` with the market review, current forecast, candidate forecast, request, decision time and a fresh output path. Explain the job × half-hour matrix in [the model](../../ai_compute/model.py), then read both LP checks and compare the frozen allocations at the candidate tariff. Label the result as a budget comparison and report the issue times, active slots and whether the candidate is feasible. Keep a checked candidate separate from any decision to apply it to a workload.
