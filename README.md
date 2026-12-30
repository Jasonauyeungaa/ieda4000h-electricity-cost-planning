# Electricity Cost Planning for AI Computing

IEDA 4000H, HKUST. The workbench estimates an electricity budget and schedules flexible GPU jobs.
It compares starting early and a CVXPY/HiGHS linear program on the same workload. A separate
checker recalculates work, deadlines, GPU and power limits, energy and costs.

The AEMO wholesale prices are historical observations. The workload, site, linked retail tariff
and electricity swap are simulation inputs. The market-to-LP example uses a historical AEMO notice
and two synthetic forecasts.

## Try the two Skills on Agentic Hub · v0.2.2

> Should I move my GPU job in the March example? Will it still finish by 4 pm?

**Yes. In the March simulation, moving three GPUs from noon–2 pm to 2–4 pm saves about A$0.96.** Both schedules use the same revised electricity rates. The later start leaves no time for a restart.

- [NSW Electricity Monitor](https://agentichub.openjiuwen.com/skills/54b1fc5a515a48e0be445101555b3e05?version=0.2.2) checks whether an NSW electricity notice affects the job and explains when to review the forecast.
- [GPU Cost Scheduler](https://agentichub.openjiuwen.com/skills/3f9d9ea69416427aa6fefefb528feb20?version=0.2.2) compares the schedules and checks the deadline, available GPUs, power limit and cost.

Download either Skill from its Hub page. In WorkSwarm, go to **Skills → My Skills → Create → Upload Skill**, import the ZIP and enable the Skill. The scheduler includes a saved review, so you can try it on its own.

[Setup and example prompts](https://github.com/Jasonauyeungaa/ieda4000h-electricity-cost-planning/blob/v0.2.2/README.md) · [Watch the demo](https://github.com/Jasonauyeungaa/ieda4000h-electricity-cost-planning/releases/download/v0.2.2/WorkSwarm-Demo-v0.2.2.mp4) · [Download v0.2.2 and the test results](https://github.com/Jasonauyeungaa/ieda4000h-electricity-cost-planning/releases/tag/v0.2.2)

![NSW Electricity Monitor and GPU Cost Scheduler, both v0.2.2, marked Published and Public on Agentic Hub](Evidence/Agentic-Hub-v0.2.2-Published.png)

## Run from Project

The commands below use the original course project on this branch. For the two standalone Skills, follow the v0.2.2 setup linked above.

Use Python 3.12. To reproduce the offline LP, study and agent examples, run:

```sh
cd Project
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-agent-tools.txt
.venv/bin/python -m unittest study.test_optimization agent_tools.test_tools agent_tools.test_replan agent_tools.test_news
.venv/bin/python run_case.py --input outputs/fixtures_20261114/2026-10-22_standard/forecast_7bd4a665621df0c8aab77780.json --scenario standard --hedge-strike 100
```

Expect 25 GPU-hours per plan and observed-price replay bills of A$55.8890 and A$55.6079.
For a fresh case, use the [regular comparison Skill](Project/skills/compare-ai-electricity-cost/SKILL.md).
Its 15 October case delivers 37.5 GPU-hours. Both plans pass, and their observed-price bills are
A$45.7258 and A$45.6035.

To build the historical forecast from the bundled training artifacts, install `requirements.txt`
and run `python run_case.py --day 2026-10-22 --scenario standard --hedge-strike 100`.
To open the workbench, run `python start_webapp.py` from `Project`.

## Reuse in WorkSwarm

These examples document the original course workflow.

- The [News Skill](Project/skills/monitor-nsw-electricity/SKILL.md) selects official NSW1 sources from a project profile. It checks the event's timing, affected inputs and severity against the confirmed workload.
- The [LP Skill](Project/skills/formulate-gpu-scheduling/SKILL.md) saves the candidate objective and constraints, then solves and independently verifies the two schedules.
- The [v0.2.0 Team Skill](Project/skills/gpu-electricity-replan-swarm/SKILL.md) describes the two-role handoff and lists its local dependencies.
- The [three-step example](Project/skills/README.md#project-news-to-a-formulated-lp), [Cluster prompt](Project/skills/SWARM-PROMPT.md) and [coursework mapping](Project/skills/README.md#how-the-lp-uses-ieda-4000h) provide commands and expected results.

On 3 December 2026 the two regular Skills ran in WorkSwarm Cluster. The News Agent rated AEMO notice 135948 high and passed the saved review to the LP Agent. The LP Agent saved a formulation and ran the checked replan. Both schedules delivered 6 GPU-hours. A separate clean extraction ran the same workflow with a changed 7.5 GPU-hour request. The [execution and fresh reuse records](Evidence/README.md) contain the inputs, recorded results and validation notes.

## Rebuild the evaluation

From `Project`, use a fresh destination for each re-run.

```sh
.venv/bin/python -m study.forecast_handoff backtest \
  --depth ../Data/evaluation/depth-study/results.json \
  --notices ../Data/evaluation/agent-study/results.json \
  --output ../runs/backtest.json

.venv/bin/python -m study.forecast_handoff forward \
  --issue ../Data/evaluation/forward-study/issues/rolling_20261121T2030.json \
  --outcome ../Data/evaluation/forward-study/outcomes/rolling_20261121T2030.json \
  --output ../runs/forward.json
```

[Data sources, units and limitations](Data/README.md).

## Attribution

- [openJiuwen JiuwenSwarm / WorkSwarm](https://github.com/openJiuwen-ai/jiuwenswarm)
- IEDA 4000H Homework 1 and Tutorial 1 supply the modelling pattern. The report references list the course methods used for forecasting and scheduling comparisons.
- WorkSwarm assisted with implementation and tool execution, Codex with integration and checking,
  and Gemma via Ollama with the optional notice study.
- [Project code license](LICENSE). AEMO and third-party libraries retain their own terms.
