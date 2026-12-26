"""Streaming VCD sampler. Floats never enter the timestamp path."""

from collections import defaultdict
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
import gzip
from vcd.reader import TokenKind as K, tokenize

FACTORS = {"s": 10**15, "ms": 10**12, "us": 10**9, "ns": 10**6, "ps": 10**3, "fs": 1}


@dataclass(frozen=True)
class Decl:
    full: str
    short: str
    code: str
    width: int
    kind: str


@dataclass
class Sample:
    ordinal: int
    cycle: int
    time_fs: int
    key: tuple[str, ...]
    values: dict[str, str]


def bits(raw, width):
    if isinstance(raw, int):
        if raw < 0 or raw.bit_length() > width:
            raise ValueError("Value exceeds VCD width")
        return format(raw, f"0{width}b")
    value = raw.lower()
    if not value or len(value) > width or set(value) - set("01xz"):
        raise ValueError(f"Invalid {width}-bit change: {value[:40]}")
    return value.rjust(width, value[0] if value[0] in "xz" else "0")


class Trace:
    """Open one binary or gzip stream, read declarations once, lazily sample transitions."""

    def __init__(self, path):
        self.path = Path(path)
        self.stream = None
        self.cycle = self.skipped = self.accepted = self.unknown_clocks = 0
        self.scale = None
        self.decls = []
        self.index = defaultdict(list)

    def __enter__(self):
        self.stream = (
            gzip.open(self.path, "rb")
            if self.path.suffix.lower() == ".gz"
            else self.path.open("rb")
        )
        try:
            self.tokens = tokenize(self.stream)
            self.header()
        except BaseException:
            self.stream.close()
            raise
        return self

    def __exit__(self, *exc):
        self.stream.close()

    def header(self):
        scope = []
        for tok in self.tokens:
            if tok.kind is K.TIMESCALE:
                t = tok.timescale
                unit = t.unit.value
                if self.scale is not None or unit not in FACTORS or t.magnitude <= 0:
                    raise ValueError("Expected a single positive timescale, fs or coarser")
                self.scale = t.magnitude * FACTORS[unit]
            elif tok.kind is K.SCOPE:
                scope.append(tok.scope.ident)
            elif tok.kind is K.UPSCOPE:
                if not scope:
                    raise ValueError("Unbalanced VCD scope")
                scope.pop()
            elif tok.kind is K.VAR:
                v = tok.var
                full = ".".join([*scope, v.ref_str])
                short = ".".join([*scope, v.reference])
                decl = Decl(full, short, v.id_code, v.size, v.type_.value)
                self.decls.append(decl)
                for path in {full, short}:
                    self.index[path].append(decl)
            elif tok.kind is K.ENDDEFINITIONS:
                if scope or not self.decls:
                    raise ValueError("Missing declarations or unclosed scope")
                if not self.scale:
                    raise ValueError(f"{self.path.name}: no $timescale")
                return
            elif tok.kind not in (K.COMMENT, K.DATE, K.VERSION, K.END, K.ATTRBEGIN, K.ATTREND):
                raise ValueError("Unexpected token in VCD header")
        raise ValueError("VCD ended before $enddefinitions")

    def resolve(self, path):
        found = self.index.get(path, [])
        if len(found) > 1:
            raise ValueError(f"Ambiguous signal {path}. Specify the declared range or index.")
        if not found:
            close = get_close_matches(path, self.index, n=3)
            raise ValueError(f"{self.path.name}: cannot find {path}. Nearby: {close}")
        d = found[0]
        if d.kind in ("real", "realtime", "string", "event") or not 1 <= d.width <= 4096:
            raise ValueError(f"Unsupported signal {d.full} ({d.kind}, width {d.width})")
        return d

    def bind(self, cfg, side):
        self.cfg = cfg
        self.connected = {k: self.resolve(pair[side]) for k, pair in cfg.signals.items()}
        self.codes = {d.code: d.width for d in self.connected.values()}
        for k, d in self.connected.items():
            if self.codes[d.code] != d.width:
                raise ValueError("Conflicting VCD alias widths")
            if k in ("clock", *cfg.conditions) and d.width != 1:
                raise ValueError(f"{k} must be one bit")
        self.clock = self.connected["clock"].code
        if any(d.code == self.clock and name != "clock" for name, d in self.connected.items()):
            raise ValueError("Clock cannot be used as data")
        self.values = {i: "x" * size for i, size in self.codes.items()}
        self.when = {k: self.connected[k].code for k in cfg.conditions}
        self.edge = ("0", "1") if cfg.edge == "rising" else ("1", "0")
        return {k: d.width for k, d in self.connected.items()}

    def sample(self, tick):
        self.cycle += 1
        # A definite false dominates unknown gates, e.g. reset while valid is X.
        flags = [(self.values[code], self.cfg.conditions[k]) for k, code in self.when.items()]
        if any(x in "01" and x != y for x, y in flags):
            self.skipped += 1
            return
        if any(x in "xz" for x, _ in flags):
            raise ValueError(f"{self.path.name}: ambiguous transaction enable at tick {tick}")
        key = tuple(self.values[self.connected[k].code] for k in self.cfg.key)
        if any("x" in s or "z" in s for s in key):
            raise ValueError(f"{self.path.name}: unknown transaction key at tick {tick}")
        self.accepted += 1
        payload = {k: self.values[self.connected[k].code] for k in self.cfg.check}
        return Sample(self.accepted, self.cycle, tick * self.scale, key, payload)

    def finish_tick(self, tick, changes):
        old = self.values[self.clock]
        new = changes.get(self.clock, old)
        if old in "01" and new in "xz":
            raise ValueError(f"{self.path.name}: clock became unknown at tick {tick}")
        if old in "xz" and new in "01":
            self.unknown_clocks += 1
        edge = (old, new) == self.edge
        result = None
        if edge and self.cfg.sample == "pre":
            result = self.sample(tick)
        self.values.update(changes)
        if edge and self.cfg.sample == "post":
            result = self.sample(tick)
        return result

    def __iter__(self):
        tick = 0
        changes = {}
        for token in self.tokens:
            k = token.kind
            if k is K.CHANGE_TIME:
                t = token.time_change
                if t < tick:
                    raise ValueError("Non-monotonic VCD timestamps")
                if t == tick:
                    continue
                if changes:
                    sample = self.finish_tick(tick, changes)
                    if sample:
                        yield sample
                    changes = {}
                tick = t
            elif k in (K.CHANGE_VECTOR, K.CHANGE_SCALAR, K.CHANGE_REAL, K.CHANGE_STRING):
                code, value = token.data
                if code not in self.codes:
                    continue
                if k not in (K.CHANGE_VECTOR, K.CHANGE_SCALAR):
                    raise ValueError("A selected signal has a non-digital value")
                val = bits(value, self.codes[code])
                if code == self.clock and code in changes and val != changes[code]:
                    raise ValueError(f"{self.path.name}: multiple clock changes at tick {tick}")
                changes[code] = val
            elif k in (K.DUMPOFF, K.DUMPON):
                raise ValueError(
                    "Comparison across $dumpoff/$dumpon is ambiguous. Use a continuous trace."
                )
            elif k not in (K.DUMPALL, K.DUMPVARS, K.COMMENT, K.END):
                raise ValueError(f"Unexpected VCD token after header: {k.name}")
        if changes:
            sample = self.finish_tick(tick, changes)
            if sample:
                yield sample
        if not self.cycle:
            raise ValueError(f"{self.path.name}: no known {self.cfg.edge} clock edges")

    def stats(self):
        return {
            "file": self.path.name,
            "scale_fs": str(self.scale),
            "edges": self.cycle,
            "accepted": self.accepted,
            "skipped": self.skipped,
            "initializations": self.unknown_clocks,
        }
