"""Generate traces much longer than the retained report window.
Run from the project root with: python -m tests.stress (or put the root on PYTHONPATH).
"""

import argparse
from pathlib import Path
from time import perf_counter
from tempfile import TemporaryDirectory
from wavedelta import Config, compare


def generate(path, n, broken):
    with path.open("w", encoding="ascii", newline="\n") as file:
        file.write("""$timescale 1 ps $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 16 # data [15:0] $end
$upscope $end
$enddefinitions $end
$dumpvars
0!
b0 #
$end
""")
        for i in range(n):
            x = i & 65535
            if broken and i in (n // 2, n - 1):
                x ^= 4
            file.write(f"#{2 * i + 1}\n1!\nb{x:b} #\n#{2 * i + 2}\n0!\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("n", type=int, nargs="?", default=100000)
    n = parser.parse_args().n
    if n < 16:
        parser.error("Use at least 16 edges")
    with TemporaryDirectory() as root:
        a = Path(root) / "a.vcd"
        b = Path(root) / "b.vcd"
        generate(a, n, False)
        generate(b, n, True)
        cfg = Config.from_dict(
            {
                "signals": {"clock": "top.clk", "data": "top.data"},
                "check": ["data"],
                "sample": "post",
            }
        )
        start = perf_counter()
        r = compare(a, b, cfg, limit=1)
        assert r["first"] == n // 2 + 1 and r["differences"] == 2 and r["total"] == n
        assert (
            len(r["rows"]) == 7 and r["omitted"] == 1 and r["signals"]["data"]["bits"] == {"2": 2}
        )
        print(
            "STRESS_PASS",
            2 * n,
            "sampled edges, 2 differences, 7 rows retained,",
            round(perf_counter() - start, 3),
            "seconds",
        )
        try:
            import resource
        except ImportError:
            return
        print("Peak RSS (KiB on Linux)", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    main()
