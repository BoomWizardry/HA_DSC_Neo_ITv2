"""Replay a private alarm timeline offline, with only the Python standard library."""

import argparse
import json
from pathlib import Path
import re

EVENTS = {"initial", "connection", "partition", "zones", "memory", "disarm", "list"}
REASONS = {"stopped", "timeout", "error", "limit"}


def require(condition):
    if not condition:
        raise ValueError("Invalid trace")


def alias(value, prefix):
    require(isinstance(value, str) and re.fullmatch(prefix + "[0-9a-f]{12}", value))
    return value


def kind(alarm, fire, burglary):
    if not alarm:
        return "clear"
    return "+".join(k for k, flag in (("fire", fire), ("burglary", burglary)) if flag) or "unknown"


def replay(trace):
    """Compare recorded decisions with the evidence available after each update."""
    require(trace["format"] == "dsc_neo_itv2.alarm-trace/1")
    require(trace["reason"] in REASONS)
    rows = trace["events"]
    require(isinstance(rows, list) and len(rows) <= 256)
    previous = differences = 0
    names = {}
    lines = []
    for index, row in enumerate(rows):
        ms, event = row["ms"], row["event"]
        require(type(ms) is int and previous <= ms <= 300000)
        previous = ms
        require(event in EVENTS and (event == "initial") == (index == 0))
        evidence = {}
        require(isinstance(row["active_zones"], list))
        for zone in row["active_zones"]:
            alias(zone["zone"], "z")
            category = zone["category"]
            require(category in {"fire", "burglary", "other"})
            require(isinstance(zone["members"], list))
            for member in zone["members"]:
                evidence.setdefault(alias(member, "p"), set()).add(category)
        require(isinstance(row["partitions"], dict))
        lines.append(f"+{ms:6d} ms  {event}")
        for pid, state in row["partitions"].items():
            name = names.setdefault(alias(pid, "p"), f"P{len(names) + 1}")
            require(state["alarm_bit"] is None or type(state["alarm_bit"]) is bool)
            for key in ("latched", "alarm", "fire", "burglary"):
                require(type(state[key]) is bool)
            active = state["alarm_bit"] or state["latched"]
            categories = evidence.get(pid, set())
            current = kind(active, "fire" in categories, "burglary" in categories)
            observed = kind(state["alarm"], state["fire"], state["burglary"])
            if state["alarm_bit"] is None and not state["latched"]:
                current = "unconfirmed"
                if not state["alarm"]:
                    observed = "unconfirmed"
            differences += current != observed
            lines.append(f"  {name} recorded={observed} evidence={current}")
    lines.append(f"{len(rows)} events, {differences} partition differences, stop={trace['reason']}")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    try:
        with args.trace.open("rb") as stream:
            data = stream.read(1024 * 1024 + 1)
        require(len(data) <= 1024 * 1024)
        lines = replay(json.loads(data))
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        parser.error("Unreadable, oversized or incompatible alarm trace.")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
