#!/usr/bin/env python3
# Copyright 2027 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
"""Compare two cargo-rattle strength --message-format json runs on the same sources."""

import argparse
import json
import sys
from pathlib import Path


def unique_fields(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate JSON field")
    return row


def invalid_number(value):
    raise ValueError(f"invalid JSON number {value}")


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def identity(row):
    if not isinstance(row, dict) or not all(nonempty(row.get(k)) for k in ("crate", "place", "function")):
        raise ValueError("expected a crate, place and function")
    path, _, line = row["place"].rpartition(":")
    if not path.strip() or not line.isascii() or not line.isdecimal() or int(line) < 1:
        raise ValueError("expected a source file and line number in place")
    # Function titles omit enclosing modules. Two in one file can share a name.
    return row["crate"], path, int(line), row["function"]


def validate(row):
    if row.get("verdict") not in ("fixed", "loose", "open") or not isinstance(row.get("total"), bool):
        raise ValueError("expected a strength verdict and a boolean total flag")
    if "on_purpose" not in row or (row["on_purpose"] is not None and not nonempty(row["on_purpose"])):
        raise ValueError("expected a reason or null in on_purpose")
    if row["verdict"] == "open" and not nonempty(row.get("why")):
        raise ValueError("missing reason for an open verdict")
    # An open verdict can show two outcomes for an input with private fields.
    # Only a loose verdict says the checker established a counterexample.
    witness = row.get("witness")
    if row["verdict"] == "fixed" and witness is not None:
        raise ValueError("unexpected witness for a fixed contract")
    if witness is not None or row["verdict"] == "loose":
        if (not isinstance(witness, dict) or not isinstance(witness.get("inputs"), str)
                or not all(nonempty(witness.get(k)) for k in ("first", "second"))
                or witness["first"].strip() == witness["second"].strip()):
            raise ValueError("expected a witness with inputs and two distinct outcomes")


def read(path):
    rows = {}
    with path.open("rb") as stream:
        for number, data in enumerate(stream, 1):
            try:
                row = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields,
                                 parse_constant=invalid_number)
                key = identity(row)
                if key in rows:
                    raise ValueError("duplicate function at the same source location")
                validate(row)
                rows[key] = row
            except (ValueError, RecursionError) as error:
                raise ValueError(f"{path}:{number}: {error}") from error
    if not rows:
        raise ValueError(f"{path}: empty strength report")
    return rows


def changes(old, new):
    if new is None:
        yield "missing"
        return
    if old["verdict"] != new["verdict"] and old["verdict"] != "open":
        reason = f" ({new['why']})" if new["verdict"] == "open" else ""
        yield f"{old['verdict']} -> {new['verdict']}{reason}"
    if old["total"] and not new["total"]:
        yield "lost #[total]"
    if old["on_purpose"] != new["on_purpose"]:
        yield "on_purpose changed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    try:
        before, after = read(args.before), read(args.after)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2

    review = answered = 0
    for key in sorted(before):
        old, new = before[key], after.get(key)
        if new and old["verdict"] == "open" and new["verdict"] != "open":
            answered += 1
        reasons = list(changes(old, new))
        if reasons:
            review += 1
            crate, path, line, function = key
            print(f"{crate} {path}:{line} {function}: {', '.join(reasons)}")
    added = len(after.keys() - before.keys())
    print(f"{len(before)} functions before, {len(after)} after, {added} added, "
          f"{answered} newly answered, {review} to review")
    return int(review != 0)


if __name__ == "__main__":
    sys.exit(main())
