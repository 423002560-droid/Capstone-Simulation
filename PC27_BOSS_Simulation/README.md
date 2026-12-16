# Beat the January Rush: San Gabriel BOSS Simulation

PC27 Modelling and Simulation, Final Capstone Project (Milestone 2)
Group members: Seno, Mary Csarley A.; Malaluan, Prince Marlou G.; De Gracia, Jomari Tristan; Asilod, Ralph (4.3 BSIT)

A discrete-event simulation of the City of San Gabriel Business One-Stop Shop (BOSS) during the January business permit renewal season, built in Python with SimPy. The model is used to test improvement options against the Mayor's targets.

## Requirements

- Python 3.10 or later
- Packages in `requirements.txt` (SimPy, Matplotlib, NumPy)

```
pip install -r requirements.txt
```

## How to run

Run every experiment in the report (verification, validation, scenarios S0 to S4, the S1 staffing search, extra combinations and sensitivity analysis):

```
python run_experiments.py
```

The full run takes about 30 seconds. It writes:

| Output | Contents |
|---|---|
| `results/results.json` | Every number in the report: verification checks, one traced applicant, validation errors, scenario summaries (mean, standard deviation, 95% CI half-width, min, max), S1 search, sensitivity results and the assessment queue over the day |
| `results/scenario_comparison.csv` | Scenario comparison table with all performance measures, season cost and target check |
| `figures/fig_scenario_comparison.png` | Average time, percent finished within 2 hours and last release time by scenario, with 95% CI error bars |
| `figures/fig_queue_over_day.png` | Assessment queue length over the day for S0 to S4 |
| `figures/fig_sensitivity.png` | Sensitivity of average time to missing-documents rate, arrival volume and online adoption |
| `figures/fig_s1_search.png` | Average time by number of assessors |
| `figures/fig_utilization.png` | Station utilization by scenario |

To run one scenario yourself:

```python
from boss_sim import Config, run_scenario, summarize

s = summarize(run_scenario(Config(assessors=8), reps=30))
print(s["avg_time"])
```

## Model summary

| Item | Value |
|---|---|
| Simulated day | 8:00 AM (t = 0) until the last permit is released; gate closes at 4:00 PM (t = 480 min) |
| Arrivals | Poisson, hour-by-hour rates 50, 60, 55, 40, 25, 45, 35, 20 per hour |
| Screening | 3 staff, Uniform(1, 3) min |
| Assessment | 6 assessors, Triangular(4, 7, 13) min, first and second assessment |
| Missing documents | 15% leave after the first assessment for Uniform(15, 45) min, then are assessed again (always passes) |
| Payment | 4 tellers, Triangular(2, 4, 6) min |
| Releasing | 3 staff, Uniform(2, 4) min |
| Queues | First come, first served at every station |
| Replications | 30 per scenario, seeds 1000 to 1029 (common random numbers across scenarios) |
| Confidence interval | mean ± t(0.975, n − 1) × s ÷ √n, with t = 2.045 for 30 replications |

## Scenarios

| Code | Description | `Config` settings |
|---|---|---|
| S0 | Baseline | `Config()` |
| S1 | Smallest number of assessors meeting all targets (8) | `Config(assessors=8)` |
| S2 | Online pre-assessment, 40% adoption | `Config(online_share=0.4)` |
| S3 | Appointment slots, even arrivals of about 41 per hour | `Config(even_arrivals=True)` |
| S4 | Our to-be design: 7 assessors, document checklist at screening, priority lane for returning applicants | `Config(assessors=7, checklist_catch=0.7, return_priority=True)` |

`Config` also supports `missing_rate`, `arrival_scale`, `online_missing_rate`, `express_assessors` and `trace_id` (prints one applicant's path into `BOSS.trace`).

## Files

| File | Purpose |
|---|---|
| `boss_sim.py` | The simulation model (`Config`, `Station`, `BOSS`) and statistics helpers |
| `run_experiments.py` | Runs all experiments and makes the tables and figures |
| `requirements.txt` | Python packages |
