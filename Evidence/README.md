# WorkSwarm evidence

- 22 October historical demonstration. WorkSwarm's original tool call and a separate
  recalculation of both bills are in `01_swarm_2026-10-22.json`. The current CVXPY rerun
  reproduced the A$0.281099 observed-price difference.
- 15 October clean-copy fresh case. `fresh-skill-run.json` records the command, input hash
  and per-job checks for the 37.5 GPU-hour manual reuse.
- 3 December WorkSwarm Cluster. `workswarm-2026-12-03/market.json` is the Market Agent's
  review of NSW1 notice 135948. The agent sent that output path and review decision to
  the LP Agent. The LP Agent wrote `request.json` from the confirmed site and job
  requirements and ran the replan tool. `replan.json` records the checked allocation
  and input hashes. Both commands exited successfully. Both LP paths and both start-early
  paths passed. The market data are archival. The candidate prices and workload are synthetic.

The public course workflow and the deployment of a proposed Team Skill are different stages.
The Team Skill folder passed a structural check. The 3 December Cluster run used the two
regular Skills and their project instructions.
