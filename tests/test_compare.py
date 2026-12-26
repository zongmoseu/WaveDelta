"""End-to-end and property tests with real Icarus dumps and tiny hand-checked traces."""

from contextlib import redirect_stdout, redirect_stderr
import gzip
from io import StringIO
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest

from wavedelta import Config, compare, render
from wavedelta.compare import align, delta
from wavedelta.trace import bits, Sample, Trace
from wavedelta.__main__ import main

EX = Path(__file__).resolve().parents[1] / "examples"
SPEC = Config.load(EX / "retire.json")
HEADER = """$timescale 10 ps $end
$scope module t $end
$var wire 1 ! clk $end
$var reg 1 " ok $end
$var reg 4 # data [3:0] $end
$var reg 4 # alias [3:0] $end
$upscope $end
$enddefinitions $end
$dumpvars
0!
1"
b0001 #
$end
"""
DATA = """#5
b0011 #
1!
#10
0!
#15
1!
b1101 #
"""


def config(**custom):
    raw = {"signals": {"clock": "t.clk", "d": "t.data"}, "check": ["d"]}
    return Config.from_dict({**raw, **custom})


class Comparison(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.temp = Path(work.name)
        self.a = self.temp / "A.vcd"
        self.b = self.temp / "B.vcd"
        self.a.write_text(HEADER + DATA)
        self.b.write_text(HEADER + DATA)

    def diff(self, **kwargs):
        return compare(self.a, self.b, config(**kwargs))

    def test_published_demo(self):
        for trace, jsonfile in [("stalls", "equal"), ("broken", "report")]:
            result = compare(EX / "reference.vcd", EX / (trace + ".vcd"), SPEC)
            self.assertEqual(result, json.loads((EX / (jsonfile + ".json")).read_bytes()))
            if trace == "stalls":
                self.assertEqual(result["differences"], 0)
                self.assertEqual(result["total"], 40)
                self.assertNotEqual(
                    result["sides"][0]["scale_fs"], result["sides"][1]["scale_fs"]
                )
            else:
                failures = [r for r in result["rows"] if r["status"] != "equal"]
                self.assertEqual(
                    [(r["index"], r["status"]) for r in failures],
                    [(8, "value"), (13, "missing"), (25, "extra"), (31, "value")],
                )
                self.assertEqual(failures[0]["diff"], {"data": [5]})
                self.assertEqual(failures[-1]["diff"], {"data": [7, 12]})
                self.assertEqual(failures[0]["a"]["fs"], "105000000")
                self.assertEqual(result["counts"]["equal"], 37)
                self.assertEqual(
                    render(result), (EX.parent / "WaveDelta.html").read_text(encoding="utf8")
                )

    def test_bounded_report(self):
        r = compare(EX / "reference.vcd", EX / "broken.vcd", SPEC, context=1, limit=1)
        self.assertEqual([row["index"] for row in r["rows"]], [7, 8, 9])
        self.assertEqual(r["differences"], 4)
        self.assertEqual(r["omitted"], 3)
        self.assertEqual(r["signals"]["data"]["bits"], {"5": 1, "7": 1, "12": 1})

    def test_zero_context(self):
        r = compare(self.a, self.b, config(), context=0)
        self.assertEqual(r["rows"], [])
        self.b.write_text(HEADER + DATA.replace("0011", "0111"))
        self.assertEqual(compare(self.a, self.b, config(), context=0)["first"], 2)

    def test_pre_post_and_same_timestamp(self):
        self.assertEqual(
            [row["a"]["values"]["d"] for row in self.diff()["rows"]], ["0001", "0011"]
        )
        self.assertEqual(
            [row["a"]["values"]["d"] for row in self.diff(sample="post")["rows"]],
            ["0011", "1101"],
        )
        self.b.write_text(HEADER + DATA.replace("1!\nb1101 #", "b1101 #\n#15\n1!"))
        self.assertEqual(self.diff(sample="post")["status"], "PASS")
        self.assertEqual(self.diff(edge="falling")["total"], 1)

    def test_exact_large_time(self):
        ts = 10**18 + 1111
        self.a.write_text(HEADER + f"#{ts}\n1!\n")
        self.assertEqual(self.diff()["rows"][0]["a"]["fs"], str(ts * 10000))

    def test_alias_range_and_gzip(self):
        gz = self.temp / "d.vcd.gz"
        gz.write_bytes(gzip.compress(self.b.read_bytes()))
        cfg = config(signals={"clock": "t.clk", "d": ["t.data[3:0]", "t.alias"]})
        self.assertEqual(compare(self.a, gz, cfg)["status"], "PASS")
        with Trace(self.a) as tr:
            self.assertRaisesRegex(ValueError, "Nearby", tr.resolve, "t.dat")

    def test_gates(self):
        self.b.write_text(HEADER + DATA.replace("#10", '#10\n0"'))
        c = {"signals": {"clock": "t.clk", "ok": "t.ok", "d": "t.data"}, "when": {"ok": "1"}}
        self.assertEqual(self.diff(**c)["counts"]["missing"], 1)
        self.b.write_text(HEADER + DATA.replace("#10", '#10\nx"'))
        with self.assertRaisesRegex(ValueError, "enable"):
            self.diff(**c)
        with self.assertRaisesRegex(ValueError, "No accepted"):
            self.b.write_text(HEADER + DATA)
            self.diff(signals=c["signals"], when={"ok": "0"})

    def test_unknown_key_stops(self):
        self.b.write_text(HEADER.replace("b0001", "bx") + DATA)
        with self.assertRaisesRegex(ValueError, "unknown transaction"):
            self.diff(key=["d"])

    def test_wildcards_never_pass_with_no_bits(self):
        self.a.write_text(HEADER.replace("b0001", "bx") + DATA.replace("b0011", "bz"))
        with self.assertRaisesRegex(ValueError, "No known reference bits"):
            self.diff(unknown="ref-wildcard")
        self.a.write_text(HEADER.replace("b0001", "bx") + DATA)
        self.assertEqual(self.diff(unknown="ref-wildcard")["alignment"]["ignored_bits"], 4)

    def test_xz_policy(self):
        self.assertEqual(bits("x0", 4), "xxx0")
        self.assertEqual(bits("Z", 4), "zzzz")
        self.assertEqual(bits("0x", 4), "000x")
        self.assertEqual(delta("1zx1", "1zx1", "strict"), ([1, 2], 0))
        self.assertEqual(delta("1zx1", "1zx1", "literal"), ([], 0))
        self.assertEqual(delta("10x1", "1zx1", "ref-wildcard"), ([2], 1))
        self.assertRaises(ValueError, bits, 8, 3)

    def test_widths_and_no_clock(self):
        self.b.write_text(HEADER.replace("4 #", "5 #") + DATA)
        with self.assertRaisesRegex(ValueError, "Width mismatch"):
            self.diff()
        self.b.write_text(HEADER)
        with self.assertRaisesRegex(ValueError, "no known rising"):
            self.diff()

    def test_unsupported_inputs(self):
        for trace, pattern in [
            (HEADER + DATA + "#12\n", "monotonic"),
            (HEADER + "#5\nx!\n", "clock became"),
            (HEADER + "#6\n1!\n0!\n", "multiple clock"),
            (HEADER + "$dumpoff\n$end\n", "continuous"),
            (HEADER.split("\n", 1)[1] + DATA, "timescale"),
        ]:
            with self.subTest(pattern=pattern):
                self.b.write_text(trace)
                with self.assertRaisesRegex(ValueError, pattern):
                    self.diff()

    def test_config_guardrails(self):
        for bad in [
            dict(window=True),
            dict(when={"d": 1}),
            dict(edge="negative"),
            dict(signals={}),
            dict(check=["d", "d"]),
            dict(typo=True),
            dict(key=["unknown"]),
        ]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    config(**bad)
        p = self.temp / "spec.json"
        p.write_text('{"key":[],"key":[]}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            Config.load(p)

    def test_cli_and_input_protection(self):
        args = [
            "compare",
            str(EX / "reference.vcd"),
            str(EX / "broken.vcd"),
            "--spec",
            str(EX / "retire.json"),
        ]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(main(args + ["--json", str(self.temp / "out.json")]), 1)
            self.assertEqual(main(["inspect", str(self.a), "--contains", "t.data"]), 0)
            self.assertEqual(main(args + ["--html", args[1]]), 2)
            self.assertEqual(main(args + ["--html", str(self.a), "--json", str(self.a)]), 2)
            args[2] = args[1]
            self.assertEqual(main(args), 0)
            self.b.write_text("garbage\n")
            args[2] = str(self.b)
            self.assertEqual(main(args), 2)

    def test_json_does_not_escape_script(self):
        result = self.diff()
        result["sides"][0]["file"] = "</script><script>window.bad=true</script>"
        html = render(result)
        self.assertNotIn("<script>window.bad", html)
        self.assertIn(r"\u003c/script>", html)

    def test_ambiguous_anchors_reported(self):
        def sequence(keys):
            return (Sample(i, i, i, (key,), {}) for i, key in enumerate(keys))

        stats = {"no_anchor": 0, "ties": 0}
        rows = list(align(sequence("ab"), sequence("ba"), 2, stats))
        self.assertEqual(stats["ties"], 1)
        self.assertEqual(len(rows), 3)
        rows = list(align(sequence("ab"), sequence("cd"), 0, stats))
        self.assertEqual(stats["no_anchor"], 2)

    def test_alignment_never_hides_or_reorders(self):
        rng = random.Random(0xF064)
        for i in range(500):

            def generate():
                return [
                    Sample(j, j, j, (str(rng.randrange(6)),), {})
                    for j in range(rng.randrange(40))
                ]

            a, b = generate(), generate()
            rows = list(align(iter(a), iter(b), rng.randint(0, 8), {"ties": 0, "no_anchor": 0}))
            self.assertEqual(a, [x for x, y in rows if x])
            self.assertEqual(b, [y for x, y in rows if y])
            self.assertLessEqual(len(rows), len(a) + len(b))


if __name__ == "__main__":
    unittest.main()
