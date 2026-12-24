"""Run the two regular Skills' CLI workflow in a new directory, without live data."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import platform
import shlex
import subprocess
import sys
import time

os.chdir(Path(__file__).resolve().parent)
if len(sys.argv) != 2 or Path(sys.argv[1]).is_absolute():
    raise SystemExit("Usage: .venv/bin/python replay.py ../run-01  (new relative directory)")
dest = Path(sys.argv[1])
dest.mkdir(parents=True, exist_ok=False)
env = dict(os.environ, PYTHONPATH=str(Path("offline_guard").resolve()), PYTHONNOUSERSITE="1",
           PYTHONDONTWRITEBYTECODE="1", PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
           PYTHONIOENCODING="utf-8")
start = time.monotonic()
log = (dest / "terminal.txt").open("x", encoding="utf-8")
cast = (dest / "terminal.cast").open("x", encoding="utf-8")
print(json.dumps({"version": 2, "width": 110, "height": 32, "timestamp": int(time.time()),
                  "title": "NSW1 GPU scheduling | offline CLI replay"}), file=cast)

def show(line):
    print(line, flush=True)
    print(line, file=log, flush=True)
    print(json.dumps([round(time.monotonic()-start, 5),"o",line+"\r\n"]), file=cast, flush=True)

def run(*args):
    args = list(map(str, args))
    show("$ "+shlex.join([".venv/bin/python", *args]))
    p = subprocess.Popen([sys.executable, *args], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", env=env)
    for line in p.stdout:
        show(line.rstrip())
    show("Exit code " + str(p.wait()))
    if p.returncode:
        raise SystemExit(p.returncode)

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def check(condition, message):
    if not condition:
        raise ValueError(message)

def equal(value, expected):
    check(abs(value - expected) < 1e-7, f"Expected {expected}, got {value}")

show("UTC " + datetime.now(timezone.utc).isoformat())
show(f"{platform.system()} {platform.mac_ver()[0] or platform.release()} {platform.machine()} | Python {platform.python_version()}")
show("Working directory: Project | snapshot inputs only | Python network audit hook enabled")
run("-c", "import sys,cvxpy; sys.exit(1) if not sys.replay_offline or 'HIGHS' not in cvxpy.installed_solvers() else print('Offline guard and HiGHS ready')")
run("-m","pip","--no-cache-dir","list","--format=freeze")
run("-m","pip","--no-cache-dir","check")
run("-m","unittest","-v","study.test_optimization","agent_tools.test_tools",
    "agent_tools.test_replan","agent_tools.test_news")
monitor = Path("skills/monitor-nsw-electricity/scripts")
scheduler = Path("skills/formulate-gpu-scheduling/scripts")
run(monitor/"test_review.py")
run(scheduler/"test_schedule.py")
run(monitor/"review.py", "--out", dest/"news.json")
run(scheduler/"schedule.py", "--out", dest/"solo")
run(scheduler/"schedule.py", "--review", dest/"news.json", "--out", dest/"pair")
solo, pair = (read(dest/folder/"replan.json") for folder in ("solo","pair"))
check(solo["comparison"] == pair["comparison"], "Standalone result differs from handoff")
check(pair["market_review"] == read(dest/"news.json"), "Did not use the supplied review")
check(pair["input_sha256"]["review"] == hashlib.sha256((dest/"news.json").read_bytes()).hexdigest(), "Review digest changed")
run(monitor/"review.py", "--as-of", "2026-03-23T11:40:00+10:00", "--out", dest/"early.json")
run(scheduler/"schedule.py", "--review", dest/"early.json")
check(read(dest/"early.json")["decision"] == "keep_current_forecast", "Unexpected early review")
def pipe(*extra):
    show("$ .venv/bin/python "+str(monitor/"review.py")+" --handoff "+" ".join(extra)+" | .venv/bin/python "+str(scheduler/"schedule.py")+" --review -")
    first = subprocess.run([sys.executable,monitor/"review.py","--handoff",*extra],env=env,capture_output=True,check=True)
    second = subprocess.run([sys.executable,scheduler/"schedule.py","--review","-"],input=first.stdout,env=env,capture_output=True,check=True)
    text = second.stdout.decode("utf-8")
    report = json.loads(text[text.index("{"):])
    show("Both exit codes 0 | "+json.dumps(report["comparison"]))
    return report
check(pipe()["comparison"] == pair["comparison"], "Piped review did not reproduce the comparison")
early = pipe("--as-of","2026-03-23T11:40:00+10:00")
check(early["matching_notices"] == 0 and early["comparison"] == "skipped", "Unexpected fallback")
for args, reason in [([monitor/"review.py","--snapshot",dest/"missing.json","--request",monitor.parent/"references/remaining-work.json","--as-of","2026-03-23T11:50:00+10:00"],"Missing missing.json"),
                     ([scheduler/"schedule.py","--review",dest/"missing.json"],"Missing missing.json"),
                     ([scheduler/"schedule.py","--review","-"],"No review received")]:
    bad = subprocess.run([sys.executable,*args],env=env,input=b"",capture_output=True)
    check(bad.returncode == 2 and reason in bad.stderr.decode("utf-8"),"Expected input error")
    show("$ .venv/bin/python "+shlex.join(list(map(str,args)))+" < /dev/null")
    show("Expected exit 2 | "+bad.stderr.decode("utf-8").splitlines()[-1])
run("-m","agent_tools.news","--list-sources")
base = Path("skills/formulate-gpu-scheduling/references")
snapshot = Path("skills/monitor-nsw-electricity/references/snapshot-2026-03-23.json")
old, new = base/"forecast-current.json", base/"forecast-candidate.json"
results = {}
for label, request, hours, costs in [
        ("standard", base/"remaining-work.json", 6, (34.0575,33.095625)),
        ("changed", Path("../Evidence/news-lp-fresh/request.json"), 7.5, (34.13765625,33.41625))]:
    case = dest/label
    news, form, output = case/"news.json", case/"formulation.json", case/"replan.json"
    show(f"Archived AEMO notice | synthetic site, workload ({hours} GPU-hours), tariff and both forecasts")
    run("-m","agent_tools.news","--snapshot",snapshot,"--as-of","2026-03-23T11:50:00+10:00",
        "--request",request,"--output",news)
    review = read(news)
    check(review["source_items"][0]["id"] == "135948" and review["news_triage"]["highest_severity"] == "high"
          and review["decision"] == "review_new_forecast", "Unexpected news decision")
    show("Notice 135948 | high | review_new_forecast")
    run("-m","agent_tools.lp","--formulate-only","--request",request,"--forecast",new,"--output",form)
    run("-m","agent_tools.replan","--market-review",news,"--formulation",form,
        "--decision-at","2026-03-23T11:55:00+10:00","--current-forecast",old,
        "--candidate-forecast",new,"--request",request,"--output",output)
    record = read(output)
    check(record["market_review"] == review and record["lp_formulation"] == read(form), "Handoff mismatch")
    for name, file in dict(review=news, formulation=form, current=old, candidate=new, request=request).items():
        check(record["input_sha256"][name] == hashlib.sha256(file.read_bytes()).hexdigest(), name)
    comparison = record["comparison"]
    check(comparison["original_repricing_check"] == "PASS", "Repricing failed")
    for name, expected in zip(("current","candidate"),costs):
        plan = record[name]["plans"]["minimum_cost"]
        verify = plan["verification"]
        check(verify["verdict"] == "PASS" and plan["observed_replay_bill_aud"] is None, name)
        equal(verify["summary"]["total_gpu_hours"],hours)
        show(f"{name} LP | {hours} GPU-hours | independent checker PASS")
    equal(comparison["original_schedule_aud"],costs[0])
    equal(comparison["replanned_schedule_aud"],costs[1])
    equal(comparison["forecast_cost_reduction_aud"],costs[0]-costs[1])
    show(f"Common synthetic candidate tariff | AUD {costs[0]} -> {costs[1]} | repricing PASS")
    if label == "standard":
        check(comparison == pair["comparison"], "Skill and full Project costs differ")
        for key in ("current", "candidate"):
            check(record[key]["plans"]["minimum_cost"]["schedule"] == pair[key]["plans"]["minimum_cost"]["schedule"], "Skill and Project schedules differ")
        show("Standalone, paired and full Project schedules agree")
    results[label] = comparison

forecast = "outputs/fixtures_20261114/2026-10-22_standard/forecast_7bd4a665621df0c8aab77780.json"
show("22 October | saved historical LSTM export | synthetic jobs, site, tariff and fixed-volume swap")
run("run_case.py","--input",forecast,"--scenario","standard","--hedge-strike","100","--out-root",dest/"october")
summary, = (dest/"october").glob("*/summary.json")
s = read(summary)
check(s["checker_verdicts"] == {"asap":"PASS","lp":"PASS"}, "October verification failed")
equal(s["gpu_hours_delivered"],25)
equal(s["observed_priced"]["asap_cost_aud"],55.888966489583)
equal(s["observed_priced"]["lp_cost_aud"],55.607867427083)
equal(s["observed_priced"]["saving_aud"],0.2810990625)
equal(s["hedge"]["observed_payoff_aud"],1.98187916666667)
equal(s["hedge"]["observed_net_cost_aud"],53.625988260416)
results["october"] = {k:s[k] for k in ("checker_verdicts","forecast_priced","observed_priced","hedge")}
(dest/"results.json").write_text(json.dumps(results,indent=2)+"\n")
show("Observed-price scheduling difference AUD 0.281099 | separate simulated swap receipt AUD 1.981879")
show("PASS | both workload cases and October control | UTC " + datetime.now(timezone.utc).isoformat())
