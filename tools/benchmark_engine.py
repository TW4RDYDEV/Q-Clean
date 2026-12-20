"""Non-destructive development benchmark: create only synthetic temporary fixtures."""
from pathlib import Path
import json
import platform
import statistics
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from test_engine import FakePlatform
from qclean.engine import Cleaner

def main():
    n = 2000
    times = []
    with TemporaryDirectory(prefix="qclean-fixture-") as tmp:
        root = Path(tmp)
        folder = root / "temp"
        folder.mkdir()
        for index in range(n):
            (folder / f"fixture-{index:04d}.tmp").write_bytes(b"x" * 512)
        cleaner = Cleaner(FakePlatform(root))
        for _ in range(3):
            start = perf_counter()
            plan = cleaner.scan({"user_temp"}, Event())
            times.append(perf_counter() - start)
            assert len(plan.files) == n
        tracemalloc.start()
        plan = cleaner.scan({"user_temp"}, Event())
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert len(plan.files) == n
        assert len(list(folder.iterdir())) == n
    print(json.dumps({"environment":platform.system(),"files":n,"runs":3,"scan_seconds_median":round(statistics.median(times),4),"python_traced_peak_mib":round(peak/1024**2,3),"scope":"Synthetic fixture scan only, mock platform; not a Windows UI/real-world benchmark."},indent=2))

if __name__ == "__main__":
    main()
