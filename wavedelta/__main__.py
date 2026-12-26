"""Command line entry. 0 = pass, 1 = functional differences, 2 = input or tool error."""

from argparse import ArgumentParser
from pathlib import Path
import json
import sys
import os
import tempfile
from vcd.reader import VCDParseError
from .config import Config
from .compare import compare
from .trace import Trace
from .render import render


def write(path, data):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data.encode("utf8"))
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def main(args=None):
    parser = ArgumentParser(prog="wavedelta", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("inspect", help="List exact VCD signal paths, widths and types")
    ls.add_argument("path", type=Path)
    ls.add_argument("--contains", default="")
    diff = sub.add_parser("compare", help="Compare accepted edges using a JSON specification")
    diff.add_argument("reference", type=Path)
    diff.add_argument("candidate", type=Path)
    diff.add_argument("--spec", type=Path, required=True)
    diff.add_argument("--html", type=Path)
    diff.add_argument("--json", type=Path)
    diff.add_argument("--context", type=int, default=3)
    diff.add_argument("--limit", type=int, default=100)
    opt = parser.parse_args(args)
    try:
        if opt.cmd == "inspect":
            with Trace(opt.path) as t:
                print(f"timescale: {t.scale} fs")
                for d in t.decls:
                    if opt.contains in d.full:
                        print(f"{d.width:5d} {d.kind:<10} {d.full}")
            return 0
        used = {p.resolve() for p in (opt.reference, opt.candidate, opt.spec)}
        for p in (opt.html, opt.json):
            if p is None:
                continue
            if p.resolve() in used:
                raise ValueError("Report paths must differ from inputs and from each other")
            used.add(p.resolve())
        result = compare(
            opt.reference,
            opt.candidate,
            Config.load(opt.spec),
            limit=opt.limit,
            context=opt.context,
        )
        if opt.html:
            write(opt.html, render(result))
        if opt.json:
            write(opt.json, json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        print(
            result["status"],
            "aligned",
            result["total"],
            "differences",
            result["differences"],
            "first",
            result["first"] or "-",
        )
        print(" ".join(f"{k}={n}" for k, n in result["counts"].items()))
        if result["first"]:
            first = next(r for r in result["rows"] if r["index"] == result["first"])
            print("first difference:", json.dumps(first, ensure_ascii=True))
        if result["omitted"]:
            print("Additional differences outside recorded windows:", result["omitted"])
        return int(bool(result["differences"]))
    except (OSError, ValueError, EOFError, VCDParseError, UnicodeError, OverflowError) as error:
        print("wavedelta:", error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
