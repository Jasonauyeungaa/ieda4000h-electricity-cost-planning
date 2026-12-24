# Run the two regular Skills

Follow the [installation guide](../../README.md) first. All commands below run from Project. Use a fresh output path. The [WorkSwarm prompt](SWARM-PROMPT.md) describes the two roles.

## Project news to a formulated LP

The News Agent checks the profile, notice timestamp, tariff and remaining job window. AEMO notice 135948 warrants a forecast review at 11:50 NEM. The LP Agent takes the saved review, the same confirmed request and two synthetic forecasts. The 11:55 decision precedes the noon scheduling window.

```sh
RUN=../manual-01
EXAMPLE=skills/formulate-gpu-scheduling/references
REQUEST="$EXAMPLE/remaining-work.json"
.venv/bin/python -m agent_tools.news --list-sources
.venv/bin/python -m agent_tools.news \
  --snapshot skills/monitor-nsw-electricity/references/snapshot-2026-03-23.json \
  --as-of 2026-03-23T11:50:00+10:00 \
  --request "$REQUEST" --output "$RUN/news.json"
.venv/bin/python -m agent_tools.lp --formulate-only \
  --request "$REQUEST" --forecast "$EXAMPLE/forecast-candidate.json" \
  --output "$RUN/formulation.json"
.venv/bin/python -m agent_tools.replan \
  --market-review "$RUN/news.json" --formulation "$RUN/formulation.json" \
  --decision-at 2026-03-23T11:55:00+10:00 \
  --current-forecast "$EXAMPLE/forecast-current.json" \
  --candidate-forecast "$EXAMPLE/forecast-candidate.json" \
  --request "$REQUEST" --output "$RUN/replan.json"
```

For the 7.5 GPU-hour case, change RUN to ../manual-02 and REQUEST to ../Evidence/news-lp-fresh/request.json before running all three stages again. Keep the site, tariff and time window unchanged.

## Market alert to checked replan

The commands above use a workload-specific review. For a market-only handoff, reuse EXAMPLE and REQUEST from the 6 GPU-hour case and run the following separately.

```sh
RUN=../market-01
.venv/bin/python -m agent_tools.market \
  --snapshot skills/monitor-nsw-electricity/references/snapshot-2026-03-23.json \
  --as-of 2026-03-23T11:50:00+10:00 --swing 150 --high-price 300 \
  --output "$RUN/market.json"
.venv/bin/python -m agent_tools.replan \
  --market-review "$RUN/market.json" --decision-at 2026-03-23T11:55:00+10:00 \
  --current-forecast "$EXAMPLE/forecast-current.json" \
  --candidate-forecast "$EXAMPLE/forecast-candidate.json" \
  --request "$REQUEST" --output "$RUN/replan.json"
```

Inspect current.plans.minimum_cost.verification and candidate.plans.minimum_cost.verification. Both should return PASS. The [checker](../ai_compute/checker.py) recalculates each job's work, deadlines, parallelism, site capacity, power, energy and cost independently of the [solver](../ai_compute/model.py). Under the same synthetic candidate rates the 6 GPU-hour budget falls by A$0.961875. The schedules move three GPUs from 12:00-14:00 to 14:00-16:00. The comparison uses 6 GPU-hours x 0.45 kW/GPU x 1.25 PUE x A$0.285/kWh.

## Standalone LP and October control

```sh
INPUT=outputs/fixtures_20261114/2026-10-22_standard/forecast_7bd4a665621df0c8aab77780.json
.venv/bin/python -m agent_tools.lp \
  --request skills/formulate-gpu-scheduling/references/standard-request.json \
  --forecast "../Data/$INPUT" --output ../standalone-01/lp.json
.venv/bin/python run_case.py --input "$INPUT" --scenario standard \
  --hedge-strike 100 --out-root ../october-01
```

The saved historical LSTM export contains 48 observed prices for evaluating the two frozen schedules. See the [expected results and separate swap settlement](../../README.md#expected-results).

## Optional current NSW1 check

The March demo is entirely archived. To check current conditions, prepare your own confirmed request with a future job window. With permission to contact AEMO and save a new file, run the following from Project. Replace the request path with your own file.

```sh
.venv/bin/python -m agent_tools.news --live --request ../my-job.json --output ../current-news.json
```

Check source coverage, freshness and publication time. A missing source is a gap. A current review needs two independently supplied current forecasts before any comparison. Do not reuse the March forecasts.
