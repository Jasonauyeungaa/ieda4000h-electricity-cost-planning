# NSW electricity notices and GPU scheduling · v0.2.2

> Should I move my GPU job in the March example? Will it still finish by 4 pm?

**Yes. Start at 2 pm instead of noon.** In this simulation, three GPUs finish at 4 pm with no time to spare. Moving the job saves about **A$0.96**. If you need a buffer, keep the earlier start or change the deadline and check again.

On 23 March 2026, AEMO notice 135948 announced a suspension of the NSW spot market from 11:45 am. It overlapped the job window, so the monitor recommended a fresh look at prices. The notice supplied no forecast. The scheduler used two separate synthetic forecasts and checked both schedules independently. All times use NEM time (UTC+10).

## Try it in WorkSwarm

1. Extract **GPU-Skills-v0.2.2.zip**. Use [WorkSwarm 0.2.10](https://github.com/openJiuwen-ai/jiuwenswarm/releases/tag/v0.2.10) with a configured model and terminal access. The model provider may charge for chat. The archived calculations run locally with no model key or market data subscription.
2. In **Skills → My Skills → Create → Upload Skill**, select `monitor-nsw-electricity.zip` or `formulate-gpu-scheduling.zip` and click **Import**. Check that the Skill is enabled. To use both, repeat for the other ZIP. If you only have the full project, zip the contents of each individual folder below with `SKILL.md` at the root. Keep the full project ZIP for setup and replay.
3. The monitor only needs Python. For scheduling, follow [Python setup](#set-up-python-for-the-scheduler-and-full-replay) below. If asked, provide the full path to the extracted `Project` directory and its Python interpreter. On macOS or Linux, run `pwd` inside `Project` to get the path.
4. Open **Tasks → New task → Agent**. Paste a question below. The March example needs no attachments. Read the result in chat. By default the Skills do not write files, change a running job or fetch live data.

### [NSW Electricity Monitor](Project/skills/monitor-nsw-electricity/SKILL.md)

Source folder `Project/skills/monitor-nsw-electricity`. Check a dated NSW1 snapshot against the remaining GPU work and tariff. Find out which notices matter and whether a price review is justified. This is a one-time check.

> In the March example, did any NSW electricity notice affect my GPU job at 11:50 am? Should I review my forecast?

Expect one matching notice, 135948, and a recommendation to review the forecast. At 11:40 am it was still unpublished, so the same snapshot gives zero matches.

### [GPU Cost Scheduler](Project/skills/formulate-gpu-scheduling/SKILL.md)

Source folder `Project/skills/formulate-gpu-scheduling`. Compare start times, deadlines and cost for a divisible, interruptible GPU workload. The opening question runs the example using a saved review. It should give the 2–4 pm plan and the simulated saving above.

### Run both together

> Should I move my GPU job in the March example? Will it still finish by 4 pm? Check the NSW notice first, then use that review to compare both schedules at the same rates.

The agent selects the tools and passes the review to the scheduler. The monitor applies timing, market, tariff and job rules. A linear program chooses the schedule. A separate checker recalculates work, deadlines, capacity, grid power and cost. The agent should skip the comparison if the review is missing, stale or quiet. Only the user decides whether to move real work.

**Why use the same rates?** First plan the job under each forecast. Then hold both schedules fixed and price both at the revised rates. This isolates the effect of moving the job. Three GPUs for two hours use 6 GPU-hours. The extra grid energy is 6 × 0.45 × 1.25 = 3.375 kWh. The rates for the two windows differ by A$0.380 − A$0.095 per kWh. The difference is 3.375 × 0.285 = A$0.961875. Base load is identical.

## Bring your own NSW1 inputs

Copy the JSON examples in the two `references` folders. Replace the sample job, site and tariff with your confirmed values. Use [AEMO market notices](https://www.aemo.com.au/market-notices) and [NSW1 dispatch data](https://www.nemweb.com.au/Reports/CURRENT/DispatchIS_Reports/) for the snapshot. For planning, use two dated exports from your forecast provider or model. [AEMO pre-dispatch](https://www.aemo.com.au/energy-systems/electricity/national-electricity-market-nem/data-nem/market-management-system-mms-data/pre-dispatch) is another source. Convert the prices to the forecast JSON format first. The Skills do not read raw report ZIPs. Check units, issue times and the common 48 half-hours. Remove private details before sharing files with a model.

> Use my attached NSW1 snapshot and job request. Ask me for the review and decision times. If a price review is warranted, compare my two forecast files for that same job. Tell me the finish time, buffer and cost difference at the revised rates. Ask before saving anything.

For a saved run, approve a new path for `news.json` and a new folder for `formulation.json` and `replan.json`. Look in `comparison` for the two costs at the same rates.

## Set up Python for the scheduler and full replay

Use CPython 3.12 with venv and pip. Commands use a macOS or Linux shell. Run from the extracted GPU-Skills-v0.2.2 folder in a writable directory. The first install uses the package index.

```sh
cd Project
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python replay.py ../run-01
```

On Windows PowerShell use `py -3.12 -m venv .venv` and substitute `.venv\Scripts\python.exe` for `.venv/bin/python`. Only macOS arm64 was tested. The lock includes the dependencies in requirements-agent-tools.txt plus the tested transitive packages. If pip cannot find a compatible wheel, check the Python version and platform. Use the same OS and architecture as the replay for the closest comparison.

### Install without network access

On a connected machine with the same operating system, CPU architecture and Python 3.12, run the following from Project. Transfer the wheels directory alongside Project to the offline machine. Wheels are platform-specific and excluded from the ZIP.

```sh
python3.12 -m pip download --only-binary=:all: -r requirements-lock.txt -d ../wheels
```

In a fresh extraction on the offline machine, run from Project.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links ../wheels -r requirements-lock.txt
.venv/bin/python replay.py ../run-01
```

Use a new output directory for each replay. See [individual commands](Project/skills/README.md) and the separate **GPU-Replay-v0.2.2.zip** for the run record. The Python replay uses an offline audit hook. Chat still requires the configured model. The original Cluster outputs in `Evidence/workswarm-news-lp` are historical. Only the two regular Skills above are part of this submission.

## Expected results

On 23 March 2026 at 11:50 NEM time (UTC+10), archived AEMO notice 135948 triggers a high-severity review of forecast prices. At 11:40 the notice is still outside the cutoff. The notice does not generate a price path. At 11:55 both simulated forecasts are available for the same 48 half-hours starting at noon. Both schedules use the same confirmed workload. Only divisible, preemptible jobs are modelled.

| Synthetic work | Original LP at candidate rates | Revised LP at candidate rates | Forecast budget reduction | Independent checks |
| --- | ---: | ---: | ---: | --- |
| 6 GPU-hours | A$34.057500 | A$33.095625 | A$0.961875 | PASS / PASS |
| 7.5 GPU-hours | A$34.13765625 | A$33.41625000 | A$0.72140625 | PASS / PASS |

These are simulated 24-hour budgets including base load. Both original schedules also pass repricing. No observed bills exist for either March scenario. In replan.json, use comparison for common prices. Each plan's forecast_bill_aud uses its own forecast.

For 22 October 2026, a saved retrospective LSTM forecast determines two schedules for 25 synthetic GPU-hours. Both pass. At observed NSW1 prices, starting early costs A$55.888966 and the LP costs A$55.607867. The scheduling difference is A$0.281099. The separate simulated fixed-volume swap pays A$1.981879 at a strike of A$100/MWh for 0.12 MWh. Subtracting that receipt from the LP cost gives A$53.625988. No realized commercial saving is claimed.

## Licence and provenance

[MIT](LICENSE) covers original code and documentation. AEMO and third-party material retain their own terms. Sources include [AEMO Market Notices](https://www.aemo.com.au/market-notices), [AEMO Aggregated Price and Demand Data](https://www.aemo.com.au/energy-systems/electricity/national-electricity-market-nem/data-nem/aggregated-data) and [AEMO copyright permissions](https://www.aemo.com.au/privacy-and-legal-notices/copyright-permissions). Times use fixed NEM time. All site limits, GPU requests, retail tariffs and swap terms are simulated. The March forecast paths are synthetic. The October export is a historical reconstruction created after the target day. Observed prices enter only during evaluation. The example uses saved exports and omits model training and the web app.

IEDA 4000H Homework 1 and Tutorial 1 informed the LP. JiuwenSwarm supported development and the original Cluster run. Codex assisted with integration, packaging and verification. From the package root use `shasum -a 256 -c SHA256SUMS` to check the files. The original [source commit](https://github.com/Jasonauyeungaa/ieda4000h-electricity-cost-planning/commit/161d021eb9c55766c339cbab87543b48337cec59) provides the baseline. The versioned download and source links in the Skills become available when the release is published.
