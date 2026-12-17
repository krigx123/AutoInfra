"""
Dataset-evaluation runs for the Fleet Overview "Dataset evaluation" mode.

This module orchestrates the EXISTING generalisation pipeline; it trains and scores nothing itself.
For every dataset family in a job it runs, as subprocesses and in order:

    python -m ml.generalization.run       --version <job>-<family> --families <family> --seeds ...
    python -m ml.generalization.summarize --version <job>-<family>

so each dataset gets its own run folder under outputs/generalization/runs/ (run.py refuses to reuse
a folder, so saved results are never overwritten) and one dataset failing cannot lose the others.

Job records (status, per-dataset progress, commands, git commit, seeds) are JSON files under
outputs/generalization/jobs/, with one log file per dataset. Only one job runs at a time per
results folder (an exclusive lock file), because every job trains models on the same CPU and
writes to the same runs folder. A job left "running" by a server that stopped is reported as
"interrupted" when the next server starts; it is never reported as completed.

A dataset counts as completed only when both commands exited 0, the run's manifest.json says
"completed" and summary.json exists. Every other outcome is reported as failed with the reason.

Nothing here reads or writes PostgreSQL, live telemetry or the production model.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
GEN_DIR = Path(os.environ.get("AUTOINFRA_GEN_DIR", ROOT / "outputs" / "generalization"))

# The seven dataset families of ml/generalization/protocol.py (FAMILIES), in that order.
FAMILIES = ["ims_test1", "ims_test2", "ims_test3", "ims_test3_readme", "cwru_normal12k", "cwru_normal48k", "femto"]
# ml/generalization/run.py SCENARIOS; run.py always evaluates all four together.
SCENARIOS = ["S1_zero_shot", "S2_target_scaling", "S3_target_threshold", "S4_retrained"]
# The seeds of the published run v1 (outputs/generalization/runs/v1/manifest.json), the default for reproducibility.
DEFAULT_SEEDS = [42, 43, 44, 45, 46]

# Source artifacts run.py reads (production IMS Test 2 model, scaler and threshold). Checked, never written.
SOURCE_ARTIFACTS = [
    "outputs/models/autoencoder_SHARED.pt",
    "data/processed/bearing_scalers.joblib",
    "outputs/predictions/threshold_definitions.json",
]

SCENARIO_INFO = {
    "S1_zero_shot": {
        "label": "Zero-shot", "kind": "transfer", "uses_target_data": False,
        "description": "The production IMS Test 2 scaler, model and threshold applied unchanged. No data from the "
                       "target dataset is used: this is pure generalization.",
    },
    "S2_target_scaling": {
        "label": "Target scaling", "kind": "transfer", "uses_target_data": True,
        "description": "Feature scaler re-fitted on the target dataset's training rows; the IMS Test 2 model and "
                       "threshold are unchanged. Adapts the input range only.",
    },
    "S3_target_threshold": {
        "label": "Target threshold", "kind": "transfer", "uses_target_data": True,
        "description": "Target scaling plus a threshold set to the 99th percentile of the IMS Test 2 model's errors "
                       "on the target's validation rows. The model itself is not retrained.",
    },
    "S4_retrained": {
        "label": "Retrained", "kind": "within-dataset", "uses_target_data": True,
        "description": "A new autoencoder (production architecture) trained on the target dataset's own training "
                       "rows, one model per seed. This is target-specific retraining, not generalization of the "
                       "IMS Test 2 model.",
    },
}

# Static, source-documented facts (docs/datasets/README.md). No machine-health information.
FAMILY_INFO: Dict[str, Dict] = {
    "ims_test1": {
        "label": "IMS Test 1", "feature_table": "ims_test1", "data_type": "Run to failure",
        "description": "NASA IMS rig, test 1: four Rexnord ZA-2115 bearings at 2000 rpm under 6000 lbf until "
                       "two bearings failed (B3 inner race, B4 roller). x-axis channel per bearing.",
        "label_kind": "proxy", "units": 1, "lead_time_applicable": True,
    },
    "ims_test2": {
        "label": "IMS Test 2 (baseline)", "feature_table": "ims_test2", "data_type": "Run to failure",
        "description": "NASA IMS rig, test 2: the dataset the production autoencoder is trained on. B1 failed "
                       "with an outer-race defect at the end of the test.",
        "label_kind": "proxy", "units": 1, "lead_time_applicable": True,
    },
    "ims_test3": {
        "label": "IMS Test 3 (all files)", "feature_table": "ims_test3", "data_type": "Run to failure",
        "description": "NASA IMS rig, test 3, all 6,324 files in the archive (1,876 more than the readme "
                       "documents). B3 failed with an outer-race defect.",
        "label_kind": "proxy", "units": 1, "lead_time_applicable": True,
    },
    "ims_test3_readme": {
        "label": "IMS Test 3 (readme period)", "feature_table": "ims_test3", "data_type": "Run to failure",
        "description": "NASA IMS test 3 truncated to the 4,448 files of the period the readme documents "
                       "(ending 2004-04-04 19:01:57).",
        "label_kind": "proxy", "units": 1, "lead_time_applicable": True,
    },
    "cwru_normal12k": {
        "label": "CWRU (normal @ 12 kHz)", "feature_table": "cwru_normal12k", "data_type": "Seeded faults, short recordings",
        "description": "Case Western Reserve University drive-end bearing: short stationary recordings of normal "
                       "operation and of machined faults (inner race, ball, outer race; 0.007-0.021 in). Normal "
                       "baseline read as 12 kHz.",
        "label_kind": "real", "units": 4, "lead_time_applicable": False,
    },
    "cwru_normal48k": {
        "label": "CWRU (normal @ 48 kHz)", "feature_table": "cwru_normal48k", "data_type": "Seeded faults, short recordings",
        "description": "Same CWRU recordings, with the normal baseline read as 48 kHz and decimated to 12 kHz "
                       "(the source does not state the normal baseline's rate, so both assumptions are run).",
        "label_kind": "real", "units": 4, "lead_time_applicable": False,
    },
    "femto": {
        "label": "FEMTO / PRONOSTIA", "feature_table": "femto", "data_type": "Accelerated run to failure",
        "description": "PRONOSTIA platform (PHM 2012 challenge) learning set: six bearings under three operating "
                       "conditions, run until vibration exceeded 20 g. No failure mode is given.",
        "label_kind": "proxy", "units": 6, "lead_time_applicable": True,
    },
}

LABEL_NOTE = {
    "real": "Seeded-fault labels: each window comes from a recording with a known machined fault or from a normal "
            "recording.",
    "proxy": "Proxy labels: the source states only which bearing failed at the end of the run. Positives are the "
             "last snapshots of failed runs, negatives are healthy controls or early life. They are not verified "
             "fault diagnoses.",
}

JOB_RE = re.compile(r"^j\d{8}T\d{6}-[0-9a-f]{4}$")
VERSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
UNIT_DONE_RE = re.compile(r"^(\S+): done \(", re.M)
ACTIVE = {"queued", "running"}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        # On Windows os.kill(pid, 0) is not a probe: 0 is CTRL_C_EVENT, so it sends Ctrl+C to the
        # whole console and stops the API server. Ask the process table instead.
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return kernel32.GetLastError() == 5  # ERROR_ACCESS_DENIED: it exists, owned by someone else
        try:
            code = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def default_commands(version: str, family: str, seeds: List[int]) -> List[List[str]]:
    """The two existing pipeline entry points, run from the repository root."""
    return [
        [sys.executable, "-m", "ml.generalization.run", "--version", version, "--families", family,
         "--seeds", *[str(s) for s in seeds]],
        [sys.executable, "-m", "ml.generalization.summarize", "--version", version],
    ]


class JobConflict(Exception):
    def __init__(self, job_id: str):
        super().__init__(f"Evaluation job {job_id} is still running; wait for it or cancel it first.")
        self.job_id = job_id


class NotRunnable(Exception):
    def __init__(self, reasons: List[str]):
        super().__init__("Cannot start: " + " ".join(reasons))
        self.reasons = reasons


@dataclass
class _Live:
    job_id: str
    cancel: threading.Event
    proc: Optional[subprocess.Popen] = None


class JobManager:
    """File-backed job store plus a single background worker thread."""

    def __init__(self, gen_dir: Path = GEN_DIR, root: Path = ROOT,
                 commands: Callable[[str, str, List[int]], List[List[str]]] = default_commands,
                 preflight: bool = True, timeout_s: Optional[float] = None):
        self.gen = Path(gen_dir)
        self.root = Path(root)
        self.runs_dir = self.gen / "runs"
        self.jobs_dir = self.gen / "jobs"
        self.commands = commands
        self.check_prerequisites = preflight
        self.timeout_s = timeout_s if timeout_s is not None else (
            float(os.environ["AUTOINFRA_GEN_RUN_TIMEOUT_S"]) if os.environ.get("AUTOINFRA_GEN_RUN_TIMEOUT_S") else None)
        self._lock = threading.Lock()
        self._live: Optional[_Live] = None
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ storage
    def _job_path(self, job_id: str) -> Path:
        return self.jobs_dir / f"{job_id}.json"

    def _write(self, job: Dict) -> None:
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        tmp = self._job_path(job["job_id"]).with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(job, indent=2))
        os.replace(tmp, self._job_path(job["job_id"]))

    def _read(self, job_id: str) -> Optional[Dict]:
        p = self._job_path(job_id)
        if not JOB_RE.match(job_id) or not p.exists():
            return None
        return json.loads(p.read_text())

    @property
    def _lock_file(self) -> Path:
        return self.jobs_dir / ".active.lock"

    def _acquire(self, job_id: str) -> None:
        """Exclusive lock across processes (several API workers share one results folder)."""
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(self._lock_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                held = self._lock_holder()
                if held and held.get("pid") and _pid_alive(int(held["pid"])):
                    job = self._read(held.get("job_id", "")) if held.get("job_id") else None
                    if job is None or job["status"] in ACTIVE:
                        raise JobConflict(held.get("job_id", "unknown"))
                self._lock_file.unlink(missing_ok=True)  # stale: holder died or its job ended
                continue
            with os.fdopen(fd, "w") as f:
                json.dump({"job_id": job_id, "pid": os.getpid(), "since": utcnow()}, f)
            return
        raise JobConflict("unknown")

    def _lock_holder(self) -> Optional[Dict]:
        try:
            return json.loads(self._lock_file.read_text())
        except Exception:  # noqa: BLE001
            return None

    def _release(self, job_id: str) -> None:
        held = self._lock_holder()
        if held and held.get("job_id") == job_id:
            self._lock_file.unlink(missing_ok=True)

    def recover(self) -> None:
        """Mark jobs that a stopped server left queued/running as interrupted (never as completed).
        A job is still live only while the lock file names it and its process is alive."""
        if not self.jobs_dir.exists():
            return
        held = self._lock_holder()
        holder_alive = bool(held and held.get("pid") and _pid_alive(int(held["pid"])))
        for p in self.jobs_dir.glob("j*.json"):
            job = json.loads(p.read_text())
            if job["status"] not in ACTIVE:
                continue
            if holder_alive and held.get("job_id") == job["job_id"]:
                continue  # a live API process (this one or another worker) owns it
            if self._live and self._live.job_id == job["job_id"]:
                continue
            for d in job["datasets"]:
                if d["status"] in ACTIVE:
                    d["status"], d["error"] = "interrupted", "The API process stopped before this dataset finished."
                    d["finished_utc"] = d.get("finished_utc") or utcnow()
            job["status"], job["finished_utc"] = "interrupted", utcnow()
            self._write(job)
            self._release(job["job_id"])

    # ------------------------------------------------------------------ catalog
    def prerequisites(self, family: Optional[str] = None) -> List[str]:
        """Reasons a run cannot start in this environment (empty when it can)."""
        if not self.check_prerequisites:
            return []
        out = []
        missing = [a for a in SOURCE_ARTIFACTS if not (self.root / a).exists()]
        if missing:
            out.append("Source model artifacts not found: " + ", ".join(missing) + ".")
        if importlib.util.find_spec("torch") is None:
            out.append("PyTorch is not installed in the API's Python environment (requirements/ml.txt).")
        if family:
            ft = self.gen / "features" / f"{FAMILY_INFO[family]['feature_table']}.csv.gz"
            if not ft.exists():
                out.append(f"Feature table {self._rel(ft)} not found; run python -m ml.generalization.extract.")
        return out

    def runs(self) -> List[Dict]:
        """Every run folder with a manifest, newest first, with the families it holds."""
        out = []
        jobs = {d["version"]: j["job_id"] for j in self._all_jobs() for d in j["datasets"]}
        for m in sorted(self.runs_dir.glob("*/manifest.json")):
            try:
                man = json.loads(m.read_text())
            except Exception:  # noqa: BLE001
                continue
            fams = list(dict.fromkeys(u["family"] for u in man.get("units", [])))
            out.append({"version": man.get("version", m.parent.name), "generated_utc": man.get("generated_utc"),
                        "status": man.get("status"), "has_summary": (m.parent / "summary.json").exists(),
                        "families": fams, "seeds": man.get("seeds"), "git_commit": man.get("git_commit"),
                        "protected_artifacts_unchanged": man.get("protected_artifacts_unchanged"),
                        "job_id": jobs.get(man.get("version")), "_mtime": m.stat().st_mtime_ns})
        out.sort(key=lambda r: (r["generated_utc"] or "", r.pop("_mtime")), reverse=True)
        return out

    def latest_run_for(self, family: str, version: Optional[str] = None) -> Optional[Dict]:
        for r in self.runs():
            if version and r["version"] != version:
                continue
            if r["status"] == "completed" and r["has_summary"] and family in r["families"]:
                return r
        return None

    def load_run(self, version: str):
        run = self.runs_dir / version
        return json.loads((run / "manifest.json").read_text()), json.loads((run / "summary.json").read_text())

    def _provenance(self, family: str) -> Optional[Dict]:
        p = self.gen / "features" / f"{FAMILY_INFO[family]['feature_table']}.provenance.json"
        return json.loads(p.read_text()) if p.exists() else None

    def family_entry(self, family: str, active_job: Optional[Dict] = None, runs: Optional[List[Dict]] = None) -> Dict:
        info = FAMILY_INFO[family]
        prov = self._provenance(family)
        meta = (prov or {}).get("adapter_metadata", {})
        runs = runs if runs is not None else self.runs()
        latest = next((r for r in runs if r["status"] == "completed" and r["has_summary"] and family in r["families"]), None)
        evaluation = None
        scenarios_available: List[str] = []
        if latest:
            man, summ = self.load_run(latest["version"])
            units = [u for u in man["units"] if u["family"] == family]
            evaluation = {
                "version": latest["version"], "generated_utc": latest["generated_utc"], "seeds": man.get("seeds"),
                "units": len(units), "rows": sum(u["n_rows"] for u in units),
                "test_rows": sum(int(u["splits"].get("test", 0)) for u in units),
                "scored_positives": sum(u["scored_pos"] for u in units),
                "scored_negatives": sum(u["scored_neg"] for u in units),
            }
            scenarios_available = [s for s in SCENARIOS if s in summ["families"].get(family, {}).get("scenarios", {})]
        state = "evaluated" if latest else "not_evaluated"
        job_state = None
        if active_job:
            d = next((x for x in active_job["datasets"] if x["family"] == family), None)
            if d and d["status"] in ACTIVE:
                state, job_state = d["status"], {"job_id": active_job["job_id"], **self._progress(d)}
        last_attempt = self._last_attempt(family)
        fs = meta.get("fs_hz")
        return {
            "family": family, "label": info["label"], "description": info["description"],
            "data_type": info["data_type"], "label_kind": info["label_kind"], "label_note": LABEL_NOTE[info["label_kind"]],
            "lead_time_applicable": info["lead_time_applicable"], "evaluation_units": info["units"],
            "source": meta.get("source"), "sampling_hz": fs,
            "sampling_note": meta.get("normal_fs_note"),
            "normal_sampling_assumed_hz": meta.get("normal_fs_assumed_hz"),
            "feature_rows": (prov or {}).get("rows"), "feature_table": f"outputs/generalization/features/{info['feature_table']}.csv.gz",
            "evaluation": evaluation, "scenarios_available": scenarios_available,
            "status": {"state": state, "job": job_state, "last_attempt": last_attempt},
            "blocked_reasons": self.prerequisites(family),
        }

    def _last_attempt(self, family: str) -> Optional[Dict]:
        for j in self._all_jobs():
            d = next((x for x in j["datasets"] if x["family"] == family), None)
            if d and d["status"] not in ACTIVE:
                return {"job_id": j["job_id"], "status": d["status"], "version": d["version"],
                        "finished_utc": d.get("finished_utc"), "error": d.get("error")}
        return None

    def families(self) -> List[Dict]:
        active = self.active()
        runs = self.runs()
        return [self.family_entry(f, active, runs) for f in FAMILIES]

    # ------------------------------------------------------------------ jobs
    def _all_jobs(self) -> List[Dict]:
        if not self.jobs_dir.exists():
            return []
        jobs = []
        for p in self.jobs_dir.glob("j*.json"):
            try:
                jobs.append(json.loads(p.read_text()))
            except Exception:  # noqa: BLE001
                continue
        return sorted(jobs, key=lambda j: (j["created_utc"], j.get("created_ns", 0)), reverse=True)

    def list_jobs(self, limit: int = 50) -> List[Dict]:
        self.recover()
        return [self._view(j) for j in self._all_jobs()[:limit]]

    def get(self, job_id: str) -> Optional[Dict]:
        self.recover()
        j = self._read(job_id)
        return self._view(j) if j else None

    def active(self) -> Optional[Dict]:
        self.recover()
        for j in self._all_jobs():
            if j["status"] in ACTIVE:
                return self._view(j)
        return None

    def _progress(self, d: Dict) -> Dict:
        done = d.get("units_done", 0)
        if d["status"] == "running" and d.get("log"):
            log = self._log_path(d)
            try:
                done = len(set(UNIT_DONE_RE.findall(log.read_text(errors="replace"))))
            except OSError:
                pass
        total = d.get("units_total") or 1
        if d["status"] == "completed":
            frac = 1.0
        elif d["status"] == "running":
            frac = (0.95 if d.get("phase") == "summarize" else 0.9 * min(done, total) / total)
        else:
            frac = 0.0
        return {"phase": d.get("phase"), "units_done": min(done, total), "units_total": total, "progress": round(frac, 3)}

    def _view(self, job: Dict) -> Dict:
        ds = [{**d, **self._progress(d)} for d in job["datasets"]]
        counts = {s: sum(1 for d in ds if d["status"] == s) for s in
                  ("queued", "running", "completed", "failed", "cancelled", "interrupted")}
        return {**job, "datasets": ds, "counts": counts,
                "progress": round(sum(d["progress"] for d in ds) / max(len(ds), 1), 3)}

    def start(self, families: List[str], seeds: List[int], kind: str, requested_by: str) -> Dict:
        bad = [f for f in families if f not in FAMILY_INFO]
        if bad or not families:
            raise ValueError(f"Unknown dataset families: {bad}" if bad else "No dataset family given.")
        families = list(dict.fromkeys(families))
        global_reasons = self.prerequisites()
        if global_reasons:
            raise NotRunnable(global_reasons)
        with self._lock:
            self.recover()
            if self._live is not None:
                raise JobConflict(self._live.job_id)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            job_id = f"j{stamp}-{secrets.token_hex(2)}"
            while self._job_path(job_id).exists() or any((self.runs_dir / f"{job_id}-{f}").exists() for f in families):
                job_id = f"j{stamp}-{secrets.token_hex(2)}"
            self._acquire(job_id)
            job = {
                "job_id": job_id, "kind": kind, "families": families, "seeds": seeds,
                "scenarios": SCENARIOS, "requested_by": requested_by, "created_utc": utcnow(), "created_ns": time.time_ns(),
                "started_utc": None, "finished_utc": None, "status": "queued",
                "git_commit": _git_commit(), "python": sys.version.split()[0],
                "note": "Each dataset runs ml.generalization.run then ml.generalization.summarize into its own run "
                        "folder; all four scenarios are evaluated together.",
                "datasets": [],
            }
            for f in families:
                version = f"{job_id}-{f}"
                assert VERSION_RE.match(version), version
                job["datasets"].append({
                    "family": f, "version": version, "status": "queued", "phase": None,
                    "units_total": FAMILY_INFO[f]["units"], "units_done": 0,
                    "started_utc": None, "finished_utc": None, "returncode": None, "error": None,
                    # interpreter shown as "python" so the record is portable; run from the repository root
                    "commands": [["python", *cmd[1:]] for cmd in self.commands(version, f, seeds)],
                    "log": self._rel(self.jobs_dir / job_id / f"{f}.log"),
                    "run_folder": self._rel(self.runs_dir / version),
                })
            self._write(job)
            self._live = _Live(job_id, threading.Event())
            self._thread = threading.Thread(target=self._work, args=(job_id,), name=f"gen-{job_id}", daemon=True)
            self._thread.start()
            return self._view(job)

    def cancel(self, job_id: str) -> Optional[Dict]:
        with self._lock:
            job = self._read(job_id)
            if job is None:
                return None
            if job["status"] not in ACTIVE:
                return self._view(job)
            if self._live and self._live.job_id == job_id:
                self._live.cancel.set()
                if self._live.proc and self._live.proc.poll() is None:
                    self._live.proc.terminate()
        return self._view(self._read(job_id))

    def wait(self, timeout: Optional[float] = None) -> None:
        """Block until the worker thread ends (tests and the command-line entry point)."""
        if self._thread:
            self._thread.join(timeout)

    # ------------------------------------------------------------------ worker
    def _rel(self, p: Path) -> str:
        return str(p.relative_to(self.root)) if p.is_relative_to(self.root) else str(p)

    def _log_path(self, d: Dict) -> Path:
        p = Path(d["log"])
        return p if p.is_absolute() else self.root / p

    def _work(self, job_id: str) -> None:
        live = self._live
        job = self._read(job_id)
        try:
            job["status"], job["started_utc"] = "running", utcnow()
            self._write(job)
            for d in job["datasets"]:
                if live.cancel.is_set():
                    d["status"], d["error"] = "cancelled", "Cancelled before it started."
                    continue
                self._run_dataset(job, d, live)
            done = [d["status"] for d in job["datasets"]]
            if live.cancel.is_set():
                job["status"] = "cancelled"
            elif all(s == "completed" for s in done):
                job["status"] = "completed"
            elif any(s == "completed" for s in done):
                job["status"] = "partial"
            else:
                job["status"] = "failed"
        except Exception as e:  # noqa: BLE001  never leave a job "running" because of an orchestration bug
            for d in job["datasets"]:
                if d["status"] in ACTIVE:
                    d["status"], d["error"] = "failed", f"Orchestration error: {e}"
            job["status"] = "failed"
        finally:
            job["finished_utc"] = utcnow()
            self._write(job)
            with self._lock:
                self._release(job_id)
                self._live = None

    def _run_dataset(self, job: Dict, d: Dict, live: _Live) -> None:
        reasons = self.prerequisites(d["family"])
        d["started_utc"] = utcnow()
        if reasons:
            d["status"], d["error"], d["finished_utc"] = "failed", " ".join(reasons), utcnow()
            self._write(job)
            return
        log = self._log_path(d)
        log.parent.mkdir(parents=True, exist_ok=True)
        d["status"] = "running"
        self._write(job)
        cmds = self.commands(d["version"], d["family"], job["seeds"])
        for phase, cmd in zip(("run", "summarize"), cmds):
            d["phase"] = phase
            self._write(job)
            with open(log, "a") as fh:
                fh.write(f"$ {' '.join(cmd)}\n")
                fh.flush()
                live.proc = subprocess.Popen(cmd, cwd=self.root, stdout=fh, stderr=subprocess.STDOUT,
                                             env={**os.environ, "PYTHONUNBUFFERED": "1"})
                try:
                    rc = live.proc.wait(timeout=self.timeout_s)
                except subprocess.TimeoutExpired:
                    live.proc.kill()
                    rc = live.proc.wait()
                    d["error"] = f"{phase} exceeded the {self.timeout_s:.0f} s time limit."
                live.proc = None
            d["returncode"] = rc
            if live.cancel.is_set():
                d["status"], d["error"] = "cancelled", f"Cancelled during {phase}."
                break
            if rc != 0:
                d["status"] = "failed"
                d["error"] = d["error"] or f"{phase} exited with code {rc}: {self._tail(log)}"
                break
        else:
            run = self.runs_dir / d["version"]
            try:
                man = json.loads((run / "manifest.json").read_text())
                ok = man.get("status") == "completed" and (run / "summary.json").exists()
            except Exception:  # noqa: BLE001
                ok = False
            if ok:
                d["status"], d["units_done"] = "completed", d["units_total"]
                d["protected_artifacts_unchanged"] = man.get("protected_artifacts_unchanged")
            else:
                d["status"], d["error"] = "failed", "The commands exited 0 but the run has no completed manifest and summary."
        if d["status"] != "completed" and d["status"] != "cancelled":
            d["units_done"] = self._progress({**d, "status": "running"})["units_done"]
        d["phase"] = None
        d["finished_utc"] = utcnow()
        self._write(job)

    @staticmethod
    def _tail(log: Path, n: int = 400) -> str:
        try:
            text = log.read_text(errors="replace").strip()
        except OSError:
            return "no log"
        lines = [ln for ln in text.splitlines() if ln and not ln.startswith("$ ")]
        return (lines[-1] if lines else "no output")[-n:]


_manager: Optional[JobManager] = None


def get_manager() -> JobManager:
    global _manager
    if _manager is None:
        _manager = JobManager()
    return _manager
