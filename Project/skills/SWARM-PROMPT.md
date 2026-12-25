# Run the market-to-LP workflow in WorkSwarm

For a single Agent in WorkSwarm 0.2.10, import each Skill ZIP under **Skills → My Skills → Create → Upload Skill**. Select **Import** and enable both. Use the [March question](../../README.md#run-both-together) for the normal demo. The optional two-role prompt below is for the original Cluster workflow.

Give WorkSwarm the absolute path to the extracted `Project` directory and a new output directory. Then use this prompt.

> Run the **Project news to a formulated LP** example in the Skills README. Use two teammates in order, a News and Market Monitoring Agent and an LP Scheduling Agent. Read the current project copies of both Skills explicitly and use the project Python. Work in the supplied directory and use the new output path for the run.
>
> **News and Market Monitoring Agent.** Run `agent_tools.news --list-sources` and read the project profile to determine the NSW1 sources. Run the archived 23 March review at 11:50 NEM with the example confirmed request. From the output, explain the notice ID, scope, relevance to the remaining job, affected input, impact level and action. Send the saved news JSON path and these findings to the LP teammate.
>
> **LP Scheduling Agent.** I confirm the remaining work, site and tariff in the example request. Use both supplied synthetic price paths and the same workload at 11:55 NEM. Read the News Agent's handoff to identify which input is affected. Run the formulation-only command first. Explain the job × slot variable, forecast-cost objective, work equalities and site and time-window limits from the saved model. Then run the replan command with that formulation and the saved news result. Report the GPU-hours, active time windows, checker verdicts and simulated budgets at the common candidate rates.
>
> **Evidence.** Save both tool commands, exit codes, output paths, Skill paths and the handoff message. If the review fails or required inputs are unavailable, stop the replan and report the reason. This is a historical notice with simulated price paths. Keep the result as a candidate for review.
