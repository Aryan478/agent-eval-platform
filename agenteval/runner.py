"""Queue-based parallel runner.

Jobs go on a queue.Queue, N worker threads pull them, each job gets its own
provider instance and sandbox workdir. Infrastructure exceptions are retried
at the job level. Results are written to the store as they complete.
(For multi-machine scale, swap Queue for Redis/RQ or Celery; the job and
result shapes stay the same.)
"""
import queue
import threading
import time
import traceback

from .agent import RunResult, run_task
from .providers import make_provider


def run_experiment(store, name, cfg, model, tasks, sandbox, workers=4, seed=0,
                   model_id=None, repeats=1, job_retries=1, progress=None, provider_opts=None):
    store.start_experiment(name, cfg.to_dict(), model + (f":{model_id}" if model_id else ""),
                           sandbox.name)
    jobs = queue.Queue()
    for rep in range(repeats):
        for t in tasks:
            jobs.put((t, rep))
    total = jobs.qsize()
    done = []
    lock = threading.Lock()

    def worker():
        while True:
            try:
                task, rep = jobs.get_nowait()
            except queue.Empty:
                return
            result = None
            for attempt in range(job_retries + 1):
                try:
                    provider = make_provider(model, seed + rep, model_id, **(provider_opts or {}))
                    result = run_task(cfg, provider, task, sandbox)
                    break
                except Exception:
                    err = traceback.format_exc(limit=3)
                    result = RunResult(task=task["id"], status="PROVIDER_ERROR",
                                       events=[{"step": 0, "kind": "worker_error",
                                                "detail": err[-400:]}])
                    time.sleep(0.2)
            store.add_run(name, result)
            with lock:
                done.append(result)
                if progress:
                    progress(len(done), total, result)

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, workers))]
    t0 = time.time()
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    return done, time.time() - t0
