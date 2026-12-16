"""San Gabriel BOSS discrete-event simulation (SimPy).

One simulated day starts at 8:00 AM (t = 0 minutes). Applicants arrive until the
gate closes at 4:00 PM (t = 480) and the run continues until the last permit is
released. Station names, staffing and distributions follow the PC27 capstone brief.
"""

import math
import random
import statistics
from dataclasses import dataclass, field

import simpy

HOURLY_ARRIVALS = [50, 60, 55, 40, 25, 45, 35, 20]
GATE_CLOSE = 480
FIVE_PM = 540
STATIONS = ["Screening", "Assessment", "Payment", "Releasing"]
SAMPLE_STEP = 5


@dataclass
class Config:
    name: str = "S0 Baseline"
    screeners: int = 3
    assessors: int = 6
    tellers: int = 4
    releasers: int = 3
    missing_rate: float = 0.15
    hourly_arrivals: list = field(default_factory=lambda: list(HOURLY_ARRIVALS))
    arrival_scale: float = 1.0
    even_arrivals: bool = False
    online_share: float = 0.0
    online_missing_rate: float = 0.05
    express_assessors: int = 0
    checklist_catch: float = 0.0
    return_priority: bool = False
    trace_id: int = -1


class Station:
    def __init__(self, env, name, capacity):
        self.env = env
        self.name = name
        self.capacity = capacity
        self.resource = simpy.PriorityResource(env, capacity=capacity)
        self.waiting = 0
        self.area = 0.0
        self.last_t = 0.0
        self.max_waiting = 0
        self.busy_minutes = 0.0
        self.waits = []
        self.served = 0
        self.max_in_service = 0

    def _update(self, delta):
        now = self.env.now
        self.area += self.waiting * (now - self.last_t)
        self.last_t = now
        self.waiting += delta
        self.max_waiting = max(self.max_waiting, self.waiting)

    def serve(self, duration_fn, log=None, label=None, priority=1):
        start_wait = self.env.now
        self._update(+1)
        with self.resource.request(priority=priority) as req:
            yield req
            self._update(-1)
            self.max_in_service = max(self.max_in_service, len(self.resource.users))
            self.waits.append(self.env.now - start_wait)
            duration = duration_fn()
            if log is not None:
                log.append((self.env.now, f"starts {label or self.name} (waited {self.env.now - start_wait:.1f} min, service {duration:.1f} min)"))
            yield self.env.timeout(duration)
            self.busy_minutes += duration
            self.served += 1

    def close(self, end_time):
        self.area += self.waiting * (end_time - self.last_t)
        self.last_t = end_time


class BOSS:
    def __init__(self, cfg: Config, seed: int):
        self.cfg = cfg
        self.rng = random.Random(seed)
        self.env = simpy.Environment()
        env = self.env
        self.st = {
            "Screening": Station(env, "Screening", cfg.screeners),
            "Assessment": Station(env, "Assessment", cfg.assessors),
            "Payment": Station(env, "Payment", cfg.tellers),
            "Releasing": Station(env, "Releasing", cfg.releasers),
        }
        self.express = Station(env, "Express assessment", cfg.express_assessors) if cfg.express_assessors > 0 else None
        self.records = []
        self.arrivals = 0
        self.second_assessments = 0
        self.checklist_catches = 0
        self.samples = []
        self.trace = []

    def screening_time(self):
        if self.cfg.checklist_catch > 0:
            return self.rng.uniform(1.5, 3.5)
        return self.rng.uniform(1, 3)

    def assessment_time(self, online):
        if online:
            return self.rng.triangular(2, 5, 3)
        return self.rng.triangular(4, 13, 7)

    def payment_time(self):
        return self.rng.triangular(2, 6, 4)

    def release_time(self):
        return self.rng.uniform(2, 4)

    def arrival_times(self):
        cfg = self.cfg
        if cfg.even_arrivals:
            total = sum(cfg.hourly_arrivals)
            rates = [total / 8.0] * 8
        else:
            rates = list(cfg.hourly_arrivals)
        rates = [r * cfg.arrival_scale for r in rates]
        times = []
        for h, rate in enumerate(rates):
            t = h * 60.0
            end = (h + 1) * 60.0
            if rate <= 0:
                continue
            while True:
                t += self.rng.expovariate(rate / 60.0)
                if t >= end:
                    break
                times.append(t)
        return times

    def source(self):
        for i, t in enumerate(self.arrival_times()):
            yield self.env.timeout(t - self.env.now)
            self.arrivals += 1
            online = self.rng.random() < self.cfg.online_share
            self.env.process(self.applicant(i, online))

    def applicant(self, i, online):
        cfg = self.cfg
        env = self.env
        log = self.trace if i == cfg.trace_id else None
        arrive = env.now
        if log is not None:
            log.append((env.now, f"arrives ({'online pre-assessed' if online else 'walk-in'})"))
        missing = self.rng.random() < (cfg.online_missing_rate if online else cfg.missing_rate)
        yield env.process(self.st["Screening"].serve(self.screening_time, log))
        assess = self.express if (online and self.express is not None) else self.st["Assessment"]
        rp = 0 if cfg.return_priority else 1
        caught_early = missing and cfg.checklist_catch > 0 and self.rng.random() < cfg.checklist_catch
        if caught_early:
            self.checklist_catches += 1
            away = self.rng.uniform(15, 45)
            if log is not None:
                log.append((env.now, f"screening checklist finds a missing document; away {away:.1f} min"))
            yield env.timeout(away)
            yield env.process(assess.serve(lambda: self.assessment_time(online), log, "assessment", rp))
        else:
            yield env.process(assess.serve(lambda: self.assessment_time(online), log, "first assessment"))
            if missing:
                self.second_assessments += 1
                away = self.rng.uniform(15, 45)
                if log is not None:
                    log.append((env.now, f"documents incomplete; leaves for {away:.1f} min"))
                yield env.timeout(away)
                yield env.process(assess.serve(lambda: self.assessment_time(online), log, "second assessment", rp))
        yield env.process(self.st["Payment"].serve(self.payment_time, log))
        yield env.process(self.st["Releasing"].serve(self.release_time, log))
        if log is not None:
            log.append((env.now, "permit released; leaves BOSS"))
        self.records.append((arrive, env.now, online, missing))

    def sampler(self):
        while True:
            row = {"t": self.env.now}
            for name, s in self.st.items():
                row[name] = s.waiting
            if self.express is not None:
                row["Express"] = self.express.waiting
            self.samples.append(row)
            if self.env.now >= GATE_CLOSE and len(self.records) == self.arrivals and self.env.now > 0:
                break
            yield self.env.timeout(SAMPLE_STEP)

    def run(self):
        self.env.process(self.source())
        self.env.process(self.sampler())
        self.env.run()
        end = max(r[1] for r in self.records)
        span = max(end, FIVE_PM)
        for s in list(self.st.values()) + ([self.express] if self.express else []):
            s.close(end)
        times = [d - a for a, d, _, _ in self.records]
        out = {
            "arrivals": self.arrivals,
            "departures": len(self.records),
            "avg_time": statistics.mean(times),
            "pct_within_2h": 100.0 * sum(1 for x in times if x <= 120) / len(times),
            "max_time": max(times),
            "last_release": end,
            "second_assessments": self.second_assessments,
            "checklist_catches": self.checklist_catches,
            "assess_queue_10am": next(r["Assessment"] for r in self.samples if r["t"] >= 120),
        }
        for name, s in self.st.items():
            cap = s.capacity + (self.express.capacity if (name == "Assessment" and self.express) else 0)
            busy = s.busy_minutes + (self.express.busy_minutes if (name == "Assessment" and self.express) else 0)
            out[f"{name}_avg_queue"] = s.area / end
            out[f"{name}_max_queue"] = s.max_waiting
            out[f"{name}_util"] = 100.0 * busy / (cap * span)
            out[f"{name}_avg_wait"] = statistics.mean(s.waits)
            out[f"{name}_served"] = s.served
            out[f"{name}_busy"] = busy
            out[f"{name}_max_in_service"] = s.max_in_service
        if self.express is not None:
            out["Express_avg_queue"] = self.express.area / end
            out["Express_max_queue"] = self.express.max_waiting
            out["Express_avg_wait"] = statistics.mean(self.express.waits) if self.express.waits else 0.0
        out["series"] = [(r["t"], r["Assessment"] + r.get("Express", 0)) for r in self.samples]
        out["series_all"] = self.samples
        return out


T_CRIT = {
    2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571, 7: 2.447, 8: 2.365, 9: 2.306, 10: 2.262,
    11: 2.228, 12: 2.201, 13: 2.179, 14: 2.160, 15: 2.145, 16: 2.131, 17: 2.120, 18: 2.110, 19: 2.101,
    20: 2.093, 21: 2.086, 22: 2.080, 23: 2.074, 24: 2.069, 25: 2.064, 26: 2.060, 27: 2.056, 28: 2.052,
    29: 2.048, 30: 2.045,
}


def ci(values):
    n = len(values)
    m = statistics.mean(values)
    s = statistics.stdev(values) if n > 1 else 0.0
    h = T_CRIT.get(n, 1.96) * s / math.sqrt(n)
    return m, s, h


def run_scenario(cfg: Config, reps: int = 30, seed0: int = 1000):
    results = [BOSS(cfg, seed0 + r).run() for r in range(reps)]
    return results


def summarize(results):
    keys = [k for k in results[0] if not k.startswith("series")]
    summary = {}
    for k in keys:
        vals = [r[k] for r in results]
        m, s, h = ci(vals)
        summary[k] = {"mean": m, "sd": s, "half": h, "min": min(vals), "max": max(vals)}
    met = [r["avg_time"] <= 45 and r["pct_within_2h"] >= 95 and r["last_release"] <= FIVE_PM for r in results]
    summary["reps_meeting_all"] = 100.0 * sum(met) / len(met)
    summary["reps_by_5pm"] = 100.0 * sum(r["last_release"] <= FIVE_PM for r in results) / len(results)
    return summary


def clock(minutes):
    total = int(round(480 + minutes))
    h, m = divmod(total, 60)
    suffix = "AM" if h < 12 else "PM"
    h12 = h if 1 <= h <= 12 else (h - 12 if h > 12 else 12)
    return f"{h12}:{m:02d} {suffix}"
