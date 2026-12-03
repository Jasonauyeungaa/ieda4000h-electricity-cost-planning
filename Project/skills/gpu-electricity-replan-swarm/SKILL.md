---
name: gpu-electricity-replan-swarm
description: |
  Coordinate a NSW1 market review and a checked GPU electricity schedule.
  Use when a market alert may warrant comparing two forecasts for the same future window and remaining workload.
  Do not use to dispatch jobs, trade electricity, or estimate realised savings without observed prices.
version: "0.1.0"
kind: swarm-skill
roles:
  - id: market-monitor
    kind: ai_agent
    purpose: Check timestamped NSW1 prices and sources, then hand off the saved forecast-review decision.
    skills: [monitor-nsw-electricity]
    tools: [bash, python]
  - id: lp-scheduler
    kind: ai_agent
    purpose: Formulate the confirmed workload and compare independent-checked LP plans on the candidate tariff.
    skills: [formulate-gpu-scheduling]
    tools: [bash, python]
---

# GPU electricity replan

Run the market review before scheduling. Pass its saved result to the LP role alongside the current forecast, a candidate forecast and the confirmed remaining GPU jobs.

## Workflow

0. Read [dependencies.yaml](dependencies.yaml). Verify the two local Skills, Python dependencies, project directory and inputs. Show missing requirements before dispatch.
1. Read [workflow.md](workflow.md) and [bind.md](bind.md). Extract the inline persona from each role file before dispatching it.
2. Send the snapshot, thresholds and cutoff to the market role. Read its saved JSON and pass the path and review decision to the LP role if it qualifies.
3. Give the LP role the two forecast paths, decision time and remaining workload confirmed by the user. Have it write a new request and run the comparison.
4. Summarise the files, forecast timing, checker verdicts and same-price cost comparison from the actual tool results.

## Roles

| Role | Handoff | Role file |
| --- | --- | --- |
| Market monitoring | Saved review JSON, cutoff and source | [market-monitor](roles/market-monitor.md) |
| LP scheduling | Confirmed request, two frozen schedules and repriced comparison | [lp-scheduler](roles/lp-scheduler.md) |

## Files

| File | Purpose |
| --- | --- |
| [workflow.md](workflow.md) | Order of tool runs and acceptance checks |
| [bind.md](bind.md) | Execution limits and failure handling |
| [dependencies.yaml](dependencies.yaml) | Local Skills and tools to verify |
| [Project Skills README](../README.md#market-alert-to-checked-replan) | Setup, runnable example and expected results |
