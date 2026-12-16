"""Runs every experiment in the report and writes tables, JSON and figures."""

import csv
import json
import os
import statistics

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from boss_sim import BOSS, Config, FIVE_PM, STATIONS, clock, ci, run_scenario, summarize

REPS = 30
SEED0 = 1000
ASSESSOR_DAY = 900
DAYS = 13
CHECKLIST_COST = 5000
SURGE_DAYS = 3

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
FIG = os.path.join(HERE, "figures")
os.makedirs(RES, exist_ok=True)
os.makedirs(FIG, exist_ok=True)

S4_KW = dict(assessors=7, checklist_catch=0.7, return_priority=True)

SCENARIOS = {
    "S0": (Config(name="S0 Baseline"), 0, "Current BOSS: 6 assessors, no online system"),
    "S1": (Config(name="S1 More assessors", assessors=8), 2 * ASSESSOR_DAY * DAYS, "8 assessors (smallest number that meets all targets)"),
    "S2": (Config(name="S2 Online pre-assessment", online_share=0.4), 150000, "e-BOSS with 40% adoption, 6 assessors"),
    "S3": (Config(name="S3 Appointment slots", even_arrivals=True), 50000, "Arrivals spread evenly at about 41 per hour, 6 assessors"),
    "S4": (Config(name="S4 Our to-be design", **S4_KW), ASSESSOR_DAY * DAYS + ASSESSOR_DAY * SURGE_DAYS + CHECKLIST_COST,
           "7 assessors, document checklist at screening, priority lane for returning applicants (8th assessor on the 3 deadline days)"),
}

EXTRA = {
    "S2 + S3": (Config(name="S2 + S3", online_share=0.4, even_arrivals=True), 200000),
    "S3 + 7 assessors": (Config(name="S3 + 7 assessors", even_arrivals=True, assessors=7), 50000 + ASSESSOR_DAY * DAYS),
    "S2 with 2 express counters": (Config(name="S2 express", online_share=0.4, assessors=4, express_assessors=2), 150000),
    "S2 + checklist + priority": (Config(name="S2 + checklist", online_share=0.4, checklist_catch=0.7, return_priority=True), 150000 + CHECKLIST_COST),
    "7 assessors only": (Config(name="7 assessors", assessors=7), ASSESSOR_DAY * DAYS),
    "7 assessors + priority only": (Config(name="7 + priority", assessors=7, return_priority=True), ASSESSOR_DAY * DAYS),
}


def stat(summary, key):
    v = summary[key]
    return {"mean": round(v["mean"], 2), "half": round(v["half"], 2), "sd": round(v["sd"], 2), "min": round(v["min"], 2), "max": round(v["max"], 2)}


def targets(summary):
    avg = summary["avg_time"]
    pct = summary["pct_within_2h"]
    last = summary["last_release"]
    return {
        "avg_ok": avg["mean"] <= 45,
        "avg_ok_ci": avg["mean"] + avg["half"] <= 45,
        "pct_ok": pct["mean"] >= 95,
        "pct_ok_ci": pct["mean"] - pct["half"] >= 95,
        "last_ok": last["mean"] <= FIVE_PM,
        "last_ok_ci": last["mean"] + last["half"] <= FIVE_PM,
    }


def pack(summary, cost=None):
    keys = ["arrivals", "departures", "avg_time", "pct_within_2h", "max_time", "last_release", "assess_queue_10am", "second_assessments", "checklist_catches"]
    for st in STATIONS:
        keys += [f"{st}_avg_queue", f"{st}_max_queue", f"{st}_util", f"{st}_avg_wait"]
    d = {k: stat(summary, k) for k in keys}
    d["reps_meeting_all"] = round(summary["reps_meeting_all"], 1)
    d["reps_by_5pm"] = round(summary["reps_by_5pm"], 1)
    d["targets"] = targets(summary)
    d["all_targets_met"] = all(d["targets"][k] for k in ("avg_ok", "pct_ok", "last_ok"))
    d["last_release_clock"] = clock(summary["last_release"]["mean"])
    if cost is not None:
        d["season_cost"] = cost
    return d


def queue_series(results, horizon=660, step=5):
    times = list(range(0, horizon + 1, step))
    means, halves = [], []
    for t in times:
        vals = []
        for r in results:
            v = 0
            for tt, q in r["series"]:
                if tt <= t + 1e-9:
                    v = q
                else:
                    break
            if t > r["series"][-1][0]:
                v = 0
            vals.append(v)
        m, s, h = ci(vals)
        means.append(m)
        halves.append(h)
    return times, means, halves


def main():
    out = {"reps": REPS, "seeds": [SEED0, SEED0 + REPS - 1]}

    ver = {}
    base_results = run_scenario(Config(), REPS, SEED0)
    ver["arrivals_total"] = sum(r["arrivals"] for r in base_results)
    ver["departures_total"] = sum(r["departures"] for r in base_results)
    ver["all_reps_balanced"] = all(r["arrivals"] == r["departures"] for r in base_results)
    zero = run_scenario(Config(missing_rate=0.0), REPS, SEED0)
    ver["zero_missing_second_assessments"] = sum(r["second_assessments"] for r in zero)
    ver["base_second_assessments_mean"] = statistics.mean(r["second_assessments"] for r in base_results)
    ver["base_second_share"] = 100 * sum(r["second_assessments"] for r in base_results) / sum(r["arrivals"] for r in base_results)
    few = run_scenario(Config(arrival_scale=0.05), REPS, SEED0)
    few_s = summarize(few)
    ver["few_arrivals_mean"] = few_s["arrivals"]["mean"]
    ver["few_avg_time"] = few_s["avg_time"]["mean"]
    ver["few_assess_wait"] = few_s["Assessment_avg_wait"]["mean"]
    ver["few_expected_time"] = 2 + 8 + 4 + 3 + 0.15 * (30 + 8)
    ver["max_in_service"] = {st: max(r[f"{st}_max_in_service"] for r in base_results) for st in STATIONS}
    busy = sum(r["Assessment_busy"] for r in base_results)
    served = sum(r["Assessment_served"] for r in base_results)
    ver["assessment_mean_service"] = busy / served
    ver["assessment_served_vs_expected"] = [served, ver["arrivals_total"] + sum(r["second_assessments"] for r in base_results)]
    trace = None
    for k in range(5, 400):
        b = BOSS(Config(trace_id=k), SEED0)
        b.run()
        if any("incomplete" in line for _, line in b.trace):
            trace = [(clock(t), round(t, 1), line) for t, line in b.trace]
            ver["trace_applicant"] = k + 1
            break
    ver["trace"] = trace
    out["verification"] = ver

    bs = summarize(base_results)
    obs = {"served": 334, "avg_time": 76, "queue_10am": 31, "last_release": 550}
    out["validation"] = {
        "model": {"served": bs["departures"]["mean"], "avg_time": bs["avg_time"]["mean"], "avg_time_half": bs["avg_time"]["half"],
                  "queue_10am": bs["assess_queue_10am"]["mean"], "last_release": bs["last_release"]["mean"],
                  "avg_time_min": bs["avg_time"]["min"], "avg_time_max": bs["avg_time"]["max"]},
        "observed": obs,
        "error_pct": {
            "served": abs(bs["departures"]["mean"] - obs["served"]) / obs["served"] * 100,
            "avg_time": abs(bs["avg_time"]["mean"] - obs["avg_time"]) / obs["avg_time"] * 100,
            "queue_10am": abs(bs["assess_queue_10am"]["mean"] - obs["queue_10am"]) / obs["queue_10am"] * 100,
            "last_release": abs(bs["last_release"]["mean"] - obs["last_release"]) / obs["last_release"] * 100,
        },
    }
    single_rate = summarize(run_scenario(Config(even_arrivals=True), REPS, SEED0))
    out["validation"]["single_rate_avg_time"] = single_rate["avg_time"]["mean"]
    out["validation"]["single_rate_error"] = abs(single_rate["avg_time"]["mean"] - 76) / 76 * 100

    scen = {}
    series = {}
    for key, (cfg, cost, desc) in SCENARIOS.items():
        res = base_results if key == "S0" else run_scenario(cfg, REPS, SEED0)
        scen[key] = pack(summarize(res), cost)
        scen[key]["description"] = desc
        series[key] = queue_series(res)
    out["scenarios"] = scen

    s1 = {}
    for a in range(6, 11):
        s1[a] = pack(summarize(run_scenario(Config(assessors=a), REPS, SEED0)), (a - 6) * ASSESSOR_DAY * DAYS)
    out["s1_search"] = s1

    out["extra"] = {k: pack(summarize(run_scenario(cfg, REPS, SEED0)), cost) for k, (cfg, cost) in EXTRA.items()}

    sens = {"missing": {}, "volume": {}, "adoption": {}, "catch": {}}
    for m in [0.05, 0.10, 0.15, 0.20, 0.25]:
        sens["missing"][m] = {
            "S0": pack(summarize(run_scenario(Config(missing_rate=m), REPS, SEED0))),
            "S4": pack(summarize(run_scenario(Config(missing_rate=m, **S4_KW), REPS, SEED0))),
        }
    for v in [0.8, 0.9, 1.0, 1.1, 1.2]:
        sens["volume"][v] = {
            "S0": pack(summarize(run_scenario(Config(arrival_scale=v), REPS, SEED0))),
            "S4": pack(summarize(run_scenario(Config(arrival_scale=v, **S4_KW), REPS, SEED0))),
            "S4_8": pack(summarize(run_scenario(Config(arrival_scale=v, **{**S4_KW, "assessors": 8}), REPS, SEED0))),
        }
    for a in [0.2, 0.4, 0.6]:
        sens["adoption"][a] = {"S2": pack(summarize(run_scenario(Config(online_share=a), REPS, SEED0)))}
    for c in [0.0, 0.5, 0.7, 0.9]:
        sens["catch"][c] = {"S4": pack(summarize(run_scenario(Config(**{**S4_KW, "checklist_catch": c}), REPS, SEED0)))}
    out["sensitivity"] = sens
    out["series"] = {k: {"t": v[0], "mean": v[1], "half": v[2]} for k, v in series.items()}

    with open(os.path.join(RES, "results.json"), "w") as f:
        json.dump(out, f, indent=1, default=str)

    with open(os.path.join(RES, "scenario_comparison.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Scenario", "Avg time (min)", "95% CI +/-", "% within 2 h", "95% CI +/-", "Last release", "Days ending by 5 PM (%)",
                    "Season cost (PHP)", "All targets met"] + [f"{s} util (%)" for s in STATIONS] + [f"{s} avg queue" for s in STATIONS] + [f"{s} max queue" for s in STATIONS])
        for k, d in scen.items():
            w.writerow([SCENARIOS[k][0].name, d["avg_time"]["mean"], d["avg_time"]["half"], d["pct_within_2h"]["mean"], d["pct_within_2h"]["half"],
                        d["last_release_clock"], d["reps_by_5pm"], d["season_cost"], "Yes" if d["all_targets_met"] else "No"]
                       + [d[f"{s}_util"]["mean"] for s in STATIONS] + [d[f"{s}_avg_queue"]["mean"] for s in STATIONS] + [d[f"{s}_max_queue"]["mean"] for s in STATIONS])

    make_figures(out)
    print(json.dumps({k: {"avg": v["avg_time"]["mean"], "pct": v["pct_within_2h"]["mean"], "last": v["last_release_clock"], "met": v["all_targets_met"]} for k, v in scen.items()}, indent=1))


BLUE, ORANGE, AQUA, YELLOW, MAGENTA = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
SC_COLORS = {"S0": BLUE, "S1": ORANGE, "S2": AQUA, "S3": YELLOW, "S4": MAGENTA}
LABELS = {"S0": "S0 Baseline", "S1": "S1 8 assessors", "S2": "S2 e-BOSS 40%", "S3": "S3 Appointments", "S4": "S4 Our design"}
TICKS = {"S0": "S0\nBaseline", "S1": "S1\n8 assessors", "S2": "S2\ne-BOSS", "S3": "S3\nSlots", "S4": "S4\nOur design"}


def style(ax):
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#999999")
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def make_figures(out):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    sc = out["scenarios"]
    keys = list(sc)

    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.4))
    panels = [
        ("avg_time", "Average time in BOSS", "Minutes", 45, "Target: 45 min or less", (0, 90)),
        ("pct_within_2h", "Applicants finished within 2 hours", "Percent of applicants", 95, "Target: at least 95%", (0, 112)),
        ("last_release", "Time the last applicant is released", "Clock time (bars start at 8:00 AM opening)", 540, "Target: 5:00 PM", (0, 660)),
    ]
    for ax, (k, title, unit, tgt, tlabel, ylim) in zip(axes, panels):
        vals = [sc[s][k]["mean"] for s in keys]
        errs = [sc[s][k]["half"] for s in keys]
        bars = ax.bar(range(len(keys)), vals, yerr=errs, capsize=4, color=BLUE, width=0.62, error_kw={"ecolor": INK, "elinewidth": 1})
        line = ax.axhline(tgt, color=INK, linestyle="--", linewidth=1.2, label=tlabel)
        for b, v, e in zip(bars, vals, errs):
            txt = clock(v).replace(" ", "\n") if k == "last_release" else (f"{v:.1f}" if k != "pct_within_2h" else f"{v:.1f}%")
            if k == "avg_time":
                ax.text(b.get_x() + b.get_width() / 2, v + e + ylim[1] * 0.012, txt, ha="center", va="bottom", fontsize=8.5, color=INK)
            else:
                ax.text(b.get_x() + b.get_width() / 2, v - ylim[1] * 0.12, txt, ha="center", va="top", fontsize=8.5, color="white", fontweight="bold")
        ax.set_xticks(range(len(keys)))
        ax.set_xticklabels([TICKS[s] for s in keys], fontsize=8.5)
        ax.set_title(title, fontsize=11, color=INK, loc="left")
        ax.set_ylabel(unit, color=MUTED)
        ax.set_ylim(*ylim)
        if k == "last_release":
            ax.set_yticks(range(0, 661, 120))
            ax.set_yticklabels([clock(x).replace(":00", "") for x in range(0, 661, 120)])
        ax.legend(handles=[line], frameon=False, fontsize=8.5, loc="upper right")
        style(ax)
    fig.text(0.01, 0.005, f"Bars show the mean of {out['reps']} replications; error bars are 95% confidence intervals. Value axes start at zero (8:00 AM for clock time).", fontsize=8.5, color=MUTED)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(os.path.join(FIG, "fig_scenario_comparison.png"), dpi=200)
    plt.close(fig)

    for k, title, fname, unit in [("avg_time", "Average time in BOSS by scenario", "fig_avg_time.png", "Average time in BOSS (minutes)")]:
        fig, ax = plt.subplots(figsize=(6.4, 3.8))
        vals = [sc[s][k]["mean"] for s in keys]
        errs = [sc[s][k]["half"] for s in keys]
        bars = ax.bar(range(len(keys)), vals, yerr=errs, capsize=4, color=BLUE, width=0.6, error_kw={"ecolor": INK, "elinewidth": 1})
        tl = ax.axhline(45, color=INK, linestyle="--", linewidth=1.2, label="Target: 45 min or less")
        ax.legend(handles=[tl], frameon=False, fontsize=8.5, loc="upper right")
        for b, v, e in zip(bars, vals, errs):
            ax.text(b.get_x() + b.get_width() / 2, v + e + 1.2, f"{v:.1f}", ha="center", fontsize=9)
        ax.set_xticks(range(len(keys)))
        ax.set_xticklabels([TICKS[s] for s in keys], fontsize=8.5)
        ax.set_ylabel(unit, color=MUTED)
        ax.set_title(title, fontsize=11, loc="left")
        ax.set_ylim(0, max(v + e for v, e in zip(vals, errs)) * 1.15)
        style(ax)
        fig.tight_layout()
        fig.savefig(os.path.join(FIG, fname), dpi=200)
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.4))
    for s in keys:
        ser = out["series"][s]
        t = [480 / 60 + x / 60 for x in ser["t"]]
        m = ser["mean"]
        h = ser["half"]
        ax.plot(t, m, color=SC_COLORS[s], linewidth=2, label=LABELS[s])
        ax.fill_between(t, [max(0, a - b) for a, b in zip(m, h)], [a + b for a, b in zip(m, h)], color=SC_COLORS[s], alpha=0.12, linewidth=0)
    ax.axvline(16, color=MUTED, linestyle=":", linewidth=1)
    ax.text(15.95, ax.get_ylim()[1] * 0.93, "Gate closes\n4:00 PM", fontsize=8.5, color=MUTED, ha="right", va="top")
    ax.axvline(17, color=MUTED, linestyle=":", linewidth=1)
    ax.text(17.05, ax.get_ylim()[1] * 0.93, "5:00 PM\ntarget", fontsize=8.5, color=MUTED, va="top")
    ax.set_xticks(range(8, 19))
    ax.set_xticklabels([f"{h if h <= 12 else h - 12} {'AM' if h < 12 else 'PM'}" for h in range(8, 19)])
    ax.set_xlim(8, 18)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("Time of day", color=MUTED)
    ax.set_ylabel("Applicants waiting for assessment", color=MUTED)
    ax.set_title("Assessment queue length over the day (mean of 30 replications, shaded band = 95% CI)", fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=9, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.16))
    style(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig_queue_over_day.png"), dpi=200)
    plt.close(fig)

    sens = out["sensitivity"]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=False)
    ax = axes[0]
    xs = sorted(sens["missing"], key=float)
    for key, col, lab in (("S0", BLUE, "S0 Baseline"), ("S4", MAGENTA, "S4 Our design")):
        ax.errorbar([float(x) * 100 for x in xs], [sens["missing"][x][key]["avg_time"]["mean"] for x in xs],
                    yerr=[sens["missing"][x][key]["avg_time"]["half"] for x in xs], color=col, marker="o", markersize=6, linewidth=2, capsize=3, label=lab)
    ax.set_xlabel("Missing-documents rate (%)", color=MUTED)
    ax.set_title("A. Missing-documents rate", fontsize=11, loc="left")
    ax = axes[1]
    xs = sorted(sens["volume"], key=float)
    for key, col, lab in (("S0", BLUE, "S0 Baseline"), ("S4", MAGENTA, "S4 Our design"), ("S4_8", ORANGE, "S4 with 8th assessor")):
        ax.errorbar([(float(x) - 1) * 100 for x in xs], [sens["volume"][x][key]["avg_time"]["mean"] for x in xs],
                    yerr=[sens["volume"][x][key]["avg_time"]["half"] for x in xs], color=col, marker="o", markersize=6, linewidth=2, capsize=3, label=lab)
    ax.set_xlabel("Change in arrival volume (%)", color=MUTED)
    ax.set_title("B. Arrival volume", fontsize=11, loc="left")
    ax = axes[2]
    xs = sorted(sens["adoption"], key=float)
    ax.errorbar([float(x) * 100 for x in xs], [sens["adoption"][x]["S2"]["avg_time"]["mean"] for x in xs],
                yerr=[sens["adoption"][x]["S2"]["avg_time"]["half"] for x in xs], color=AQUA, marker="o", markersize=6, linewidth=2, capsize=3, label="S2 e-BOSS")
    ax.set_xlabel("Online pre-assessment adoption (%)", color=MUTED)
    ax.set_title("C. Online adoption (S2)", fontsize=11, loc="left")
    for ax in axes:
        ax.axhline(45, color=INK, linestyle="--", linewidth=1.1)
        ax.set_ylabel("Average time in BOSS (minutes)", color=MUTED)
        ax.set_ylim(bottom=0)
        style(ax)
        ax.legend(frameon=False, fontsize=8.5, loc="upper left" if ax is not axes[2] else "upper right")
    axes[2].text(axes[2].get_xlim()[0] + 1, 45.8, "45-min target", ha="left", fontsize=8.5)
    fig.text(0.01, 0.005, "Points are means of 30 replications; error bars are 95% confidence intervals; dashed line is the 45-minute target.", fontsize=8.5, color=MUTED)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(os.path.join(FIG, "fig_sensitivity.png"), dpi=200)
    plt.close(fig)

    s1 = out["s1_search"]
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    xs = sorted(s1, key=int)
    vals = [s1[x]["avg_time"]["mean"] for x in xs]
    errs = [s1[x]["avg_time"]["half"] for x in xs]
    bars = ax.bar([int(x) for x in xs], vals, yerr=errs, capsize=4, color=ORANGE, width=0.6, error_kw={"ecolor": INK, "elinewidth": 1})
    for b, v, e in zip(bars, vals, errs):
        ax.text(b.get_x() + b.get_width() / 2, v + e + 1.2, f"{v:.1f}", ha="center", fontsize=9)
    ax.axhline(45, color=INK, linestyle="--", linewidth=1.2)
    ax.text(10.4, 45.8, "Target: 45 min", ha="right", fontsize=8.5)
    ax.set_xlabel("Number of assessors", color=MUTED)
    ax.set_ylabel("Average time in BOSS (minutes)", color=MUTED)
    ax.set_title("S1 search: average time by number of assessors", fontsize=11, loc="left")
    ax.set_ylim(0, max(v + e for v, e in zip(vals, errs)) * 1.15)
    style(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig_s1_search.png"), dpi=200)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    x = np.arange(len(STATIONS))
    w = 0.16
    for i, s in enumerate(keys):
        ax.bar(x + (i - 2) * w, [sc[s][f"{st}_util"]["mean"] for st in STATIONS], width=w - 0.02, color=SC_COLORS[s], label=LABELS[s])
    ax.set_xticks(x)
    ax.set_xticklabels(STATIONS)
    ax.set_ylabel("Utilization (%)", color=MUTED)
    ax.set_ylim(0, 100)
    ax.set_title("Station utilization by scenario", fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.12))
    style(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig_utilization.png"), dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    main()
