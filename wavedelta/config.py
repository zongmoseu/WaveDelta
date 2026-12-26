"""Strict specification format shared by the two sides."""

from dataclasses import dataclass
import json
import re


def unique(pairs):
    obj = {}
    for key, v in pairs:
        if key in obj:
            raise ValueError(f"Duplicate key: {key}")
        obj[key] = v
    return obj


def path_pair(value):
    if type(value) is str:
        value = [value, value]
    if not (
        isinstance(value, list)
        and len(value) == 2
        and all(isinstance(s, str) and s.strip() for s in value)
    ):
        raise ValueError("Each signal needs a path or [reference path, candidate path]")
    return tuple(value)


@dataclass(frozen=True)
class Config:
    signals: dict[str, tuple[str, str]]
    conditions: dict[str, str]
    key: tuple[str, ...]
    check: tuple[str, ...]
    edge: str
    sample: str
    unknown: str
    window: int

    @classmethod
    def load(cls, path):
        return cls.from_dict(
            json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        )

    @classmethod
    def from_dict(cls, obj):
        if not isinstance(obj, dict):
            raise ValueError("Spec must be a JSON object")
        extra = set(obj) - {
            "signals",
            "when",
            "key",
            "check",
            "edge",
            "sample",
            "unknown",
            "window",
        }
        if extra:
            raise ValueError(f"Unknown spec fields: {sorted(extra)}")
        signals = obj.get("signals")
        if not isinstance(signals, dict) or "clock" not in signals or len(signals) > 64:
            raise ValueError("signals must include clock and have at most 64 entries")
        if not all(
            isinstance(k, str)
            and re.fullmatch(r"[A-Za-z][A-Za-z_0-9]{0,47}", k)
            and k not in ("constructor", "prototype")
            for k in signals
        ):
            raise ValueError("Invalid signal alias")
        paths = {k: path_pair(v) for k, v in signals.items()}
        when = obj.get("when", {})
        if not isinstance(when, dict) or not all(v in ("0", "1") for v in when.values()):
            raise ValueError('when requires single-bit strings "0" or "1"')
        check = obj.get("check")
        key = obj.get("key", [])
        for names in (check, key):
            if (
                not isinstance(names, list)
                or not all(isinstance(s, str) for s in names)
                or len(set(names)) != len(names)
            ):
                raise ValueError("Use distinct names in check and key arrays")
        if not check:
            raise ValueError("Select at least one field to check")
        used = set(check) | set(key) | set(when)
        if used != set(signals) - {"clock"}:
            raise ValueError(
                f"Missing or unused signal aliases: {sorted(used ^ (set(signals) - {'clock'}))}"
            )
        if set(check) & set(when):
            raise ValueError("Do not compare a constant gating signal")

        def choice(k, *vals):
            v = obj.get(k, vals[0])
            if v not in vals:
                raise ValueError(f"{k} must be one of {vals}")
            return v

        window = obj.get("window", 8)
        if type(window) is not int or not 0 <= window <= 64:
            raise ValueError("window must be 0..64")
        return cls(
            paths,
            dict(when),
            tuple(key),
            tuple(check),
            choice("edge", "rising", "falling"),
            choice("sample", "pre", "post"),
            choice("unknown", "strict", "literal", "ref-wildcard"),
            window,
        )
