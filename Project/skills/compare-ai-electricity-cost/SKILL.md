---
name: compare-ai-electricity-cost
description: Compare and independently verify electricity expense for flexible GPU jobs using a validated NSW1 forecast.
---

# Compare and verify electricity expense

Use the bundled `Data` folder as described in the project README. Run the tool from `Project` after installing its dependencies.

1. Choose a NSW1 `electricity.forecast.v2` file under `Data/imports`. Confirm the forecast origin, time zone, 48 target intervals and AUD/MWh.
2. Run `python optimize.py --input imports/forecast_aac8fe2222acaca756808516.json --scenario more-work --tariff linked` for the 15 October 2026 example. For a new run, obtain the user's chosen forecast and workload assumptions.
3. Read the generated JSON. Both independent verdicts should be `PASS`. The bundled changed-workload example requires 37.5 GPU-hours. If actual prices are incomplete, report observed-price replay as pending.
4. Report baseline expense, optimized expense, the checked workload, and the assumptions. For a requested hedge, report the settlement and net expense separately from the bill.

[openJiuwen JiuwenSwarm](https://github.com/openJiuwen-ai/jiuwenswarm)
