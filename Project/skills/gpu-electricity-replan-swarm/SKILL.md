---
name: gpu-electricity-replan-swarm
description: |
  Coordinate a project-scoped NSW1 news review, an explicit GPU scheduling LP formulation, and a checked replan.
  Use when relevant market evidence may warrant comparing two forecasts for the same future window and remaining workload.
  Do not use to dispatch jobs, trade electricity, or estimate realised savings without observed prices.
version: "0.2.0"
kind: swarm-skill
roles:
  - id: market-monitor
    kind: ai_agent
    purpose: Choose official sources from the project profile, assess relevance and severity, and hand off the saved evidence and decision.
    skills: [monitor-nsw-electricity]
    tools: [bash, python]
  - id: lp-scheduler
    kind: ai_agent
    purpose: Save the objective and constraints from the confirmed workload and candidate rates, then compare independently checked LP plans.
    skills: [formulate-gpu-scheduling]
    tools: [bash, python]
---

# GPU electricity replan

Run the market review before scheduling. Pass its saved result to the LP role alongside the current forecast, a candidate forecast and the confirmed remaining GPU jobs.

## Workflow

0. Read [dependencies.yaml](dependencies.yaml). Verify the two local Skills, Python dependencies, project directory and inputs. Show missing requirements before dispatch.
1. Read [workflow.md](workflow.md) and [bind.md](bind.md). Extract the inline persona from each role file before dispatching it.
2. Send the confirmed request and review mode to the market role. Use the [scoped workflow commands](../README.md#project-news-to-a-formulated-lp). Read its saved JSON and pass the path, eligible source and affected inputs to the LP role for a fresh forecast-review decision.
3. Give the LP role the two forecast paths and decision time. Have it state and save the model for the confirmed request and candidate forecast before running the comparison.
4. Summarise the source and severity, model objective and constraints, forecast timing, checker verdicts and same-price cost comparison from the actual tool results.

## Roles

| Role | Handoff | Role file |
| --- | --- | --- |
| Market monitoring | Saved review JSON, cutoff, severity and affected inputs | [market-monitor](roles/market-monitor.md) |
| LP scheduling | Saved LP model, two frozen schedules and repriced comparison | [lp-scheduler](roles/lp-scheduler.md) |

## Files

| File | Purpose |
| --- | --- |
| [workflow.md](workflow.md) | Order of tool runs and acceptance checks |
| [bind.md](bind.md) | Execution limits and failure handling |
| [dependencies.yaml](dependencies.yaml) | Local Skills and tools to verify |
| [Project Skills README](../README.md#project-news-to-a-formulated-lp) | Setup, runnable example and expected results |
