# Reusable JiuwenSwarm skills for electricity planning

## Project news to a formulated LP

The News Agent reads the project profile, looks at official AEMO sources and rates an event against the actual remaining job windows and tariff. It saves the relevant source, time, severity, affected inputs and recommended action. The LP Agent reads that handoff and the confirmed workload. It saves the objective coefficients and constraints before solving. Both frozen plans are then checked and evaluated at the same candidate rates.

The [NSW1 project profile](monitor-nsw-electricity/references/nsw1-project.json) defines sources, affected inputs and rules. The reviewed items use low, medium, high and critical severity. High pricing evidence can recommend a forecast review when it applies to a floating tariff and remaining work. A relevant warning with uncertain timing asks for verification. Critical is reserved for a configured primary source which can confirm a project capacity or deadline change. The bundled NSW1 market notices do not establish site limits.

From Project, run the three steps with a fresh output directory.

~~~sh
RUN=../runs/news-lp-example
EXAMPLE=skills/formulate-gpu-scheduling/references/market-replan
.venv/bin/python -m agent_tools.news --list-sources
.venv/bin/python -m agent_tools.news \
  --snapshot skills/monitor-nsw-electricity/references/snapshot-2026-03-23.json \
  --as-of 2026-03-23T11:50:00+10:00 \
  --request "$EXAMPLE/remaining-work.json" --output "$RUN/news.json"
.venv/bin/python -m agent_tools.lp --formulate-only \
  --request "$EXAMPLE/remaining-work.json" --forecast "$EXAMPLE/forecast-candidate.json" \
  --output "$RUN/formulation.json"
.venv/bin/python -m agent_tools.replan \
  --market-review "$RUN/news.json" --formulation "$RUN/formulation.json" \
  --decision-at 2026-03-23T11:55:00+10:00 \
  --current-forecast "$EXAMPLE/forecast-current.json" \
  --candidate-forecast "$EXAMPLE/forecast-candidate.json" \
  --request "$EXAMPLE/remaining-work.json" --output "$RUN/replan.json"
~~~

The news output rates AEMO notice 135948 high for the example’s wholesale-linked tariff and 12:00–16:00 job window. Replaying the source at 11:40 excludes the later notice. The LP output states the continuous job × slot variable, the cost coefficients and the workload, time window, GPU and power limits. Both schedules deliver 6 GPU-hours and pass verification. They cost A$34.0575 and A$33.095625 at the same synthetic candidate rates. The notice is historical and the forecast paths, tariff and workload are simulated.

For a changed-input run, use [the 7.5 GPU-hour request](../../Evidence/news-lp-fresh/request.json) in all three commands and pick a fresh output directory. Both plans pass and the candidate-rate budgets are A$34.13765625 and A$33.41625. The [fresh-run summary](../../Evidence/news-lp-fresh/summary.json) records the inputs and checks.

For current news, use `python -m agent_tools.news --live --request CONFIRMED.json --output NEW_REVIEW.json` with real remaining job windows. It reads the recent AEMO notice files and NSW1 Dispatch, and reports coverage per source. The optional weather and Pre-dispatch sources are listed for the agent to consult as needed. A current comparison also requires both independently supplied forecast issues and confirmed remaining work. The notice search and review run on demand.

Use the [WorkSwarm prompt](SWARM-PROMPT.md) to run the two roles.

These two regular Skills work separately. The LP Skill takes a user-confirmed site and workload and returns an independently checked CVXPY schedule. The market Skill reviews timestamped NSW1 prices and source items before suggesting a forecast refresh. Use the market result as information for a future workload request when needed. Both are callable from the terminal or as tools in [openJiuwen JiuwenSwarm](https://github.com/openJiuwen-ai/jiuwenswarm).

The [same-window example](#market-alert-to-checked-replan) connects the two Skills through a saved market review and compares the current LP plan with a plan based on a new forecast. The [coursework mapping](#how-the-lp-uses-ieda-4000h) explains the model and points to the solver and checker code.

The [Team Skill candidate](gpu-electricity-replan-swarm/SKILL.md) packages that handoff as a
WorkSwarm team with two roles. The official Skill creator validated its structure. The
3 December Cluster evidence comes from actual execution with the two regular Skills.

## Where the agents run

The 4000H Workbench serves the prediction, scheduling and comparison pages. **Run → Saved forecast**
calls the Python scheduling endpoint directly. The two agents run in JiuwenSwarm Desktop using
Cluster mode. Swarm assigns the tasks and passes the market alert between roles. Python validates
the inputs, calculates the schedules and checks the results.

- `monitor-nsw-electricity` guides the market role. It calls `python -m agent_tools.market` with
  a timestamped snapshot, a cutoff and price thresholds. The tool emits the eligible notices,
  threshold crossings and a forecast-review decision as JSON.
- `formulate-gpu-scheduling` guides the LP role. It calls `python -m agent_tools.lp` with a
  workload request and saved price prediction. The tool returns the CVXPY/HiGHS plan,
  a start-early plan and independent checks as JSON.

See the [execution records](../../Evidence/README.md) and the [Team Skill](gpu-electricity-replan-swarm/SKILL.md).

## Set up the tools

From `Project`, use Python 3.12. Use the existing project environment or create one for the smaller Skill package.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-agent-tools.txt
```

In Skills → Import local skill, import each of `formulate-gpu-scheduling` and `monitor-nsw-electricity` from `Project/skills` using its absolute path on the machine running JiuwenSwarm. Check both are enabled in My Skills. The imported instructions refer to the extracted project, so keep the project folder accessible to the terminal tool. The ZIP bundles two regular Skills, their examples and Python dependencies list. See the [official Skills guide](https://github.com/openJiuwen-ai/jiuwenswarm/blob/develop/docs/en/Skills.md).

## Reproduce the examples

Run these from `Project`. Use a fresh output folder for each test.

```sh
.venv/bin/python -m agent_tools.lp --request skills/formulate-gpu-scheduling/references/standard-request.json --forecast ../Data/outputs/fixtures_20261114/2026-10-22_standard/forecast_7bd4a665621df0c8aab77780.json --output ../runs/standard-lp.json
.venv/bin/python -m agent_tools.lp --request skills/formulate-gpu-scheduling/references/changed-request.json --forecast ../Data/outputs/fixtures_20261114/2026-09-17_more-work/forecast_dac208de43ef51b134c1d421.json --output ../runs/changed-lp.json
.venv/bin/python -m agent_tools.market --snapshot skills/monitor-nsw-electricity/references/snapshot-2026-03-23.json --as-of 2026-03-23T11:50:00+10:00 --swing 150 --high-price 300 --output ../runs/notice-market.json
.venv/bin/python -m agent_tools.market --snapshot skills/monitor-nsw-electricity/references/snapshot-2026-10-22.json --as-of 2026-10-22T00:30:00+10:00 --swing 150 --high-price 300 --output ../runs/quiet-market.json
.venv/bin/python -m agent_tools.market --snapshot skills/monitor-nsw-electricity/references/snapshot-2026-03-23.json --as-of 2026-03-23T11:40:00+10:00 --swing 150 --high-price 300 --output ../runs/before-notice.json
.venv/bin/python -m agent_tools.market --snapshot skills/monitor-nsw-electricity/references/snapshot-2025-06-26.json --as-of 2025-06-26T21:05:00+10:00 --swing 150 --high-price 300 --output ../runs/price-spike.json
```

- Standard LP case. Both plans pass, deliver 25 GPU-hours and replay at A$55.89 (start early) and A$55.61 (optimised).
- Changed LP case. Both plans pass and deliver 23.5 GPU-hours under a new 8-GPU, 11-kW site limit. Both replay at A$22.87.
- Notice replay. At 11:50 NEM, the review includes AEMO notice 135948. At 11:40 NEM, it excludes the same notice because its recorded publication time is 11:41:01.
- Price-spike replay. The tool measures a five-minute drop of A$13,808.26/MWh ending at 21:00 NEM and flags other large moves in the excerpt.
- Quiet control. The 22 October snapshot has six observations, no supplied notices and no threshold crossings.

Use the [WorkSwarm Team Skill](gpu-electricity-replan-swarm/SKILL.md) to run the same-window example in WorkSwarm. Record the Skill paths, tool commands, exit codes and result JSON paths. The numerical checks above can be run independently in local Python.

## Market alert to checked replan

Use the news and market monitoring role to produce the `market.json` handoff. The LP role compares two supplied price paths for the same future window and the same confirmed remaining work. In this offline example AEMO notice 135948 is real. Both price forecasts and the remaining workload are synthetic. The result is a forecast-budget comparison.

From `Project`, pick a new output directory and run:

```sh
RUN=../runs/march-replan
EXAMPLE=skills/formulate-gpu-scheduling/references/market-replan
.venv/bin/python -m agent_tools.market \
  --snapshot skills/monitor-nsw-electricity/references/snapshot-2026-03-23.json \
  --as-of 2026-03-23T11:50:00+10:00 --swing 150 --high-price 300 \
  --output "$RUN/market.json"
.venv/bin/python -m agent_tools.replan \
  --market-review "$RUN/market.json" --decision-at 2026-03-23T11:55:00+10:00 \
  --current-forecast "$EXAMPLE/forecast-current.json" \
  --candidate-forecast "$EXAMPLE/forecast-candidate.json" \
  --request "$EXAMPLE/remaining-work.json" --output "$RUN/replan.json"
.venv/bin/python -m unittest agent_tools.test_replan
```

The notice is eligible at 11:50 NEM. The replan requires a fresh market review, both forecasts covering the same window beginning at the next full half-hour and both issues available by the decision. The already-issued forecast puts three GPUs on the indexing job from 12:00 to 14:00. The candidate shifts that work to 14:00–16:00. Both deliver 6 GPU-hours and pass. Repriced at the **same candidate forecast**, the old allocation costs A$34.0575 and the new one costs A$33.095625. The A$0.961875 difference is a simulated change in the forecast budget. It can be checked independently as 6 GPU-hours × 0.45 kW/GPU × 1.25 PUE × A$0.285/kWh.

## How the LP uses IEDA 4000H

The modelling pattern is from IEDA 4000H Homework 1, Question 1 (p. 1), and Tutorial 1, `T1_cvxpy.ipynb` (the product-mix LP example). Homework 1 minimises total payments, with a nonnegative payment and balance for each card and month, a monthly payment cap and zero terminal balances. This project applies the same CVXPY workflow to another cost problem.

| Model element | GPU electricity scheduler |
| --- | --- |
| Decision variable | `allocation[j, t]` is the average number of active GPUs for job `j` in half-hour `t`. It is continuous and nonnegative. |
| Objective | Minimise the sum of each forecast tariff in A$/kWh multiplied by grid kW and interval hours. The grid draw is PUE × (base IT kW + kW per GPU × total allocated GPUs). |
| Job constraints | Each job receives its required GPU-hours. Allocation is zero outside its release and deadline window and stays within its parallel GPU limit. |
| Site constraints | Per half-hour, total GPUs stay within available capacity and meter power stays within the declared kW cap. |
| Independent check | Recompute job completion, time windows, capacity, grid power, energy and cost from the saved schedule. |

See the [CVXPY model](../ai_compute/model.py), [independent checker](../ai_compute/checker.py), [request-to-model code](../agent_tools/lp.py) and [market-to-LP handoff](../agent_tools/replan.py). T3 supplies the role, input, output and handoff pattern for the WorkSwarm prompt.

## Sources and limits

The sample five-minute record excerpts come from [AEMO Aggregated Price and Demand Data](https://www.aemo.com.au/energy-systems/electricity/national-electricity-market-nem/data-nem/aggregated-data). AEMO owns the data. See [AEMO copyright permissions](https://www.aemo.com.au/privacy-and-legal-notices/copyright-permissions). Each example identifies the source. Recorded prices in the examples are finalized archive values. The replay demonstrates the publication cutoff and alert handling, with no measurement of live feed latency or forecast improvement.

The market tool processes supplied snapshots on demand. The optional `--refresh` uses AEMO Pre-dispatch for a current alert and stores a candidate for review when available. There is no polling service in this pack. Prices and news are context for checking an updated forecast. The LP assumes divisible, preemptible jobs and uses confirmed remaining work for any mid-day request. The base project documents the optional simulated swap separately.

## Saved price predictions and agent handoff

Use the Market Monitoring Agent for the alert decision and the LP Scheduling Agent for the
checked workload plan. The market role hands over a source, its timestamp, and a recommendation.
A new schedule needs a forecast for the same future window and confirmed remaining work.

The working skill archive includes an already-issued rolling price prediction. From `Project`,
run this additional changed-input example using the installed tool dependencies.

```sh
.venv/bin/python - <<'PY'
from study.core import solve

result = solve('imports/forecast_1da7518818d11ea4309e8640.json', out_dir='../runs/forward')
print(result['output_file'])
for row in result['plans']:
    print(row['name'], row['check']['verdict'], row['forecast_cost'], row['actual_cost'])
PY
```

The two budgets should round to A$30.74 and A$30.55. Both plans should pass, and the
bundled issue has no observed replay bill. This example uses saved prices and runs offline.
See the [WorkSwarm evidence records](../../Evidence/README.md).

The [public course contribution](https://github.com/Jasonauyeungaa/ieda4000h-electricity-cost-planning/tree/f61dba472c1b6de34c10e7251eb899ed8c161c04)
contains the `compare-ai-electricity-cost` Skill, a worked example and fresh-run evidence. The two regular
Skills described here are the working extension. The [openJiuwen project](https://github.com/openJiuwen-ai/jiuwenswarm)
links to its Skills Hub.
