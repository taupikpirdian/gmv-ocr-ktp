import threading
from statistics import mean, median
import numpy as np
import psutil

class ResourceMonitor:
    """Process tree RSS (shared pages may be counted twice), CPU % of one logical core."""
    def __init__(self, interval=.05):
        self.interval = interval
        self.stop = threading.Event()
        self.cpu = []
        self.rss = []
        self.processes = {}
        self.children_observable = True

    def sample(self):
        root = psutil.Process()
        cpu, rss = 0., 0
        try:
            children = root.children(recursive=True)
        except (psutil.Error, OSError):
            children = []
            self.children_observable = False
        for p in [root] + children:
            try:
                key = (p.pid, p.create_time())
                proc = self.processes.setdefault(key, p)
                cpu += proc.cpu_percent()
                rss += proc.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        self.cpu.append(cpu)
        self.rss.append(rss)

    def __enter__(self):
        self.sample()
        def run():
            while not self.stop.wait(self.interval):
                self.sample()
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join()
        self.sample()

    def result(self):
        samples = self.cpu[1:]
        return {"average_cpu_percent": mean(samples) if samples else None,
                "peak_cpu_percent": max(samples) if samples else None,
                "peak_memory_bytes": max(self.rss, default=0),
                "child_processes_observable": self.children_observable}


def summarize(rows: list[dict], initialization_ms: float | None, resources: dict) -> dict:
    times = [r["total_ms"] for r in rows if r["total_ms"] is not None]
    total = sum(times)/1000 if times else None
    success = sum(r["success"] for r in rows)
    return {"total_images": len({r["image_id"] for r in rows}), "attempts": len(rows),
            "successful_images": success, "failed_images": len(rows)-success,
            "success_rate": success/len(rows) if rows else None,
            "initialization_time_ms": initialization_ms, "total_processing_time_s": total,
            "average_time_ms": mean(times) if times else None,
            "median_time_ms": median(times) if times else None,
            "p95_time_ms": float(np.percentile(times,95)) if times else None,
            "p99_time_ms": float(np.percentile(times,99)) if times else None,
            "images_per_second": len(rows)/total if total else None,
            "images_per_minute": 60*len(rows)/total if total else None,
            "estimated_50000_seconds": 50000*total/len(rows) if total and rows and success == len(rows) else None,
            **resources}
