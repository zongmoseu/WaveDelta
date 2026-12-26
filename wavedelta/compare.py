"""Align sampled transactions using bounded lookahead. Keep only diagnostic windows."""

from collections import Counter, deque
from .trace import Trace


def align(a, b, window, stats):
    """Prefer the nearest future common key. Never discard a row without reporting it."""
    left, right = deque(), deque()

    def fill(q, it, n):
        while len(q) < n:
            row = next(it, None)
            if row is None:
                break
            q.append(row)

    while True:
        fill(left, a, 1)
        fill(right, b, 1)
        if not left and not right:
            return
        if not right:
            yield left.popleft(), None
            continue
        if not left:
            yield None, right.popleft()
            continue
        if left[0].key == right[0].key:
            yield left.popleft(), right.popleft()
            continue
        fill(left, a, window + 1)
        fill(right, b, window + 1)
        anchors = [
            (i + j, max(i, j), i, j)
            for i, x in enumerate(left)
            for j, y in enumerate(right)
            if x.key == y.key
        ]
        if not anchors:
            stats["no_anchor"] += 1
            yield left.popleft(), right.popleft()
            continue
        distance, _, i, j = min(anchors)
        if sum(1 for item in anchors if item[0] == distance) > 1:
            stats["ties"] += 1
        # Pair comparable prefixes as key replacements before classifying gaps.
        for _ in range(min(i, j)):
            yield left.popleft(), right.popleft()
        for _ in range(i - j):
            yield left.popleft(), None
        for _ in range(j - i):
            yield None, right.popleft()


def delta(a, b, policy):
    """Return bit indices from the LSB and how many reference wildcard bits were skipped."""
    failed = []
    ignored = 0
    for bit, (x, y) in enumerate(zip(reversed(a), reversed(b))):
        if policy == "ref-wildcard" and x in "xz":
            ignored += 1
        elif x != y or (policy == "strict" and x in "xz"):
            failed.append(bit)
    return failed, ignored


def pack(row):
    if row is None:
        return None
    return {
        "n": row.ordinal,
        "cycle": row.cycle,
        "fs": str(row.time_fs),
        "key": list(row.key),
        "values": row.values,
    }


def compare(reference, candidate, cfg, *, context=3, limit=100):
    if (
        type(limit) is not int
        or type(context) is not int
        or not (1 <= limit <= 5000 and 0 <= context <= 50)
    ):
        raise ValueError("Use 1..5000 recorded differences and 0..50 context rows")
    counts = {k: 0 for k in ("equal", "value", "missing", "extra", "key")}
    notes = {"no_anchor": 0, "ties": 0, "ignored_bits": 0, "compared_bits": 0}
    fields = {k: Counter() for k in cfg.check}
    field_count = Counter()
    first = None
    rows = []
    with Trace(reference) as a, Trace(candidate) as b:
        sizes = a.bind(cfg, 0)
        other = b.bind(cfg, 1)
        if sizes != other:
            raise ValueError(
                "Width mismatch: " + ", ".join(k for k in sizes if sizes[k] != other[k])
            )
        frame_width = sum(sizes[k] for k in cfg.check + cfg.key)
        # Prevent a huge report if the user selects very wide buses.
        if frame_width > 16384:
            raise ValueError("Reduce selected fields to 16384 bits")
        cap = max(context * 2 + 1, min(20000, 3000000 // max(1, frame_width)))
        before = deque(maxlen=context)
        through = 0
        included = 0

        def remember(row):
            if len(rows) < cap and (not rows or rows[-1]["index"] < row["index"]):
                rows.append(row)

        for i, (x, y) in enumerate(align(iter(a), iter(b), cfg.window, notes), 1):
            diffs = {}
            if x is None:
                kind = "extra"
            elif y is None:
                kind = "missing"
            elif x.key != y.key:
                kind = "key"
            else:
                for name in cfg.check:
                    bad, ignored = delta(x.values[name], y.values[name], cfg.unknown)
                    notes["ignored_bits"] += ignored
                    notes["compared_bits"] += sizes[name] - ignored
                    if bad:
                        diffs[name] = bad
                        field_count[name] += 1
                        fields[name].update(bad)
                kind = "value" if diffs else "equal"
            counts[kind] += 1
            row = {"index": i, "status": kind, "a": pack(x), "b": pack(y), "diff": diffs}
            if kind != "equal":
                if first is None:
                    first = i
                if included < limit:
                    for previous in before:
                        remember(previous)
                    through = i + context
                    included += 1
            if i <= through:
                remember(row)
            before.append(row)
        if not a.accepted and not b.accepted:
            raise ValueError("No accepted transactions in either trace")
        if first is None:
            if not notes["compared_bits"]:
                raise ValueError("No known reference bits were compared")
            for row in before:
                remember(row)
        left, right = a.stats(), b.stats()
    total = sum(counts.values())
    different = total - counts["equal"]
    return {
        "format": "wavedelta/1",
        "status": "DIFF" if different else "PASS",
        "sides": [left, right],
        "policy": {
            "edge": cfg.edge,
            "sample": cfg.sample,
            "unknown": cfg.unknown,
            "window": cfg.window,
            "key": list(cfg.key),
            "when": cfg.conditions,
            "paths": {k: list(v) for k, v in cfg.signals.items()},
        },
        "widths": {k: sizes[k] for k in cfg.check},
        "counts": counts,
        "alignment": notes,
        "total": total,
        "first": first,
        "differences": different,
        "context": context,
        "omitted": different - sum(row["status"] != "equal" for row in rows),
        "signals": {
            k: {"count": field_count[k], "bits": {str(i): n for i, n in sorted(v.items())}}
            for k, v in fields.items()
        },
        "rows": rows,
    }
