"""Rebuild the three Icarus traces, removing only the non-reproducible header date."""

from pathlib import Path
from tempfile import TemporaryDirectory
import re
import subprocess

here = Path(__file__).resolve().parent
with TemporaryDirectory() as directory:
    d = Path(directory)
    for name, flags in [
        ("reference", []),
        ("stalls", ["-DSTALL"]),
        ("broken", ["-DSTALL", "-DFAULT"]),
    ]:
        subprocess.run(
            ["iverilog", "-g2012", "-s", "retire", "-o", "dut", *flags, str(here / "retire.sv")],
            check=True,
            cwd=d,
        )
        subprocess.run(["vvp", "dut"], check=True, cwd=d)
        vcd = (d / "trace.vcd").read_bytes()
        vcd = re.sub(rb"\$date.*?\$end\s*", b"", vcd, count=1, flags=re.S)
        (here / (name + ".vcd")).write_bytes(vcd.replace(b"\r\n", b"\n"))
