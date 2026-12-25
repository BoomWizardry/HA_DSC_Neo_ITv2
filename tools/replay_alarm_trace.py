"""Review private DSC traces or startup diagnostics offline using Python's standard library."""

import argparse
import json
from pathlib import Path
import re

EVENTS = {"initial", "connection", "partition", "zones", "memory", "disarm", "list"}
STEPS = {
    "stale_notification_ignored",
    "disarm_check_queued",
    "recovery_cancel_requested",
    "recovery_skipped",
    "recovery_offline",
    "recovery_sent",
    "recovery_failed",
    "programming_begin",
    "enter_sent",
    "read_body_returned",
    "exit_sent",
    "exit_offline",
    "session_cleanup",
    "request_interrupted",
    "reply_timeout",
}
REASONS = {"stopped", "timeout", "error", "limit"}
VERSIONS = {f"dsc_neo_itv2.alarm-trace/{n}": n for n in range(1, 8)}
TROUBLE = {"system_trouble", "zone_trouble", "partition_trouble", "unknown_detail"}
OBSERVATIONS = {"bypass_map", "bypass", "opening", "ready", "programming"}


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


def flag(value):
    require(value is None or type(value) is bool)
    return "unknown" if value is None else "yes" if value else "no"


def startup(data):
    """Print only the allowlisted handshake history, never other HA export fields."""
    attempts = data["coordinator"]["startup_attempts"]
    require(isinstance(attempts, list) and len(attempts) <= 16)
    lines = []
    for attempt in attempts:
        ms, outcome = attempt["incoming_ms"], attempt["outcome"]
        require(type(ms) is int and 0 <= ms <= 300000)
        require(
            outcome
            in {
                "pending",
                "connected",
                "closed",
                "eof",
                "failed",
                "repeated_open",
                "cancelled",
                "error",
            }
        )
        lines.append(f"+{ms:6d} ms  incoming handshake={outcome}")
    return lines or ["No startup attempts recorded"]


def trouble_observation(row, partitions, zones):
    event = row["event"]
    if event == "system_trouble":
        groups, extra = row["groups"], row["extra"]
        require(isinstance(groups, list) and len(groups) <= 12)
        require(type(extra) is int and 0 <= extra <= 65535 and (not extra or len(groups) == 12))
        fields = []
        for number, bits in enumerate(groups, 1):
            require(isinstance(bits, list) and len(bits) <= 8)
            require(all(type(bit) is int and 0 <= bit < 8 for bit in bits))
            require(bits == sorted(set(bits)))
            value = ",".join(map(str, bits)) if bits else "clear"
            fields.append(f"G{number:02d}={value}")
        return " ".join([f"reported={len(groups)}/12", *fields, f"extra={extra}"])
    if event == "unknown_detail":
        length = row["length"]
        require(type(length) is int and 0 <= length <= 65535)
        return f"length={length}"
    require(type(row["active"]) is bool)
    if event == "zone_trouble":
        require(row["kind"] in {"tamper", "low_battery"})
        name = zones.setdefault(alias(row["zone"], "z"), f"Z{len(zones) + 1}")
        return f"{name} {row['kind']}={flag(row['active'])}"
    name = partitions.setdefault(alias(row["partition"], "p"), f"P{len(partitions) + 1}")
    return f"{name} active={flag(row['active'])}"


def observation(row, partitions, zones, version):
    event = row["event"]
    if event == "bypass_map":
        keys = ("valid", "before_zones", "all_clear")
        return " ".join(f"{key}={flag(row[key])}" for key in keys)
    if event in {"opening", "bypass"}:
        name = zones.setdefault(alias(row["zone"], "z"), f"Z{len(zones) + 1}")
        keys = ("snapshot", "bypassed", "alarm", "fault")
        detail = name + " " + " ".join(f"{key}={flag(row[key])}" for key in keys)
        if version >= 7 and event == "opening":
            require("open" in row and (row["open"] is None or type(row["open"]) is bool))
            state = {True: "open", False: "closed", None: "unknown"}[row["open"]]
            detail += f" state={state}"
        return detail
    name = partitions.setdefault(alias(row["partition"], "p"), f"P{len(partitions) + 1}")
    if event == "programming":
        require(row["phase"] in {"enter", "exit", "unknown"})
        require(row["mode"] in {"installer", "bypass", "other"})
        return f"{name} {row['phase']} mode={row['mode']}"
    if event == "partition":
        name += f" programming={flag(row['programming'])}"
    detail = f"{name} ready={flag(row['ready'])}"
    if version >= 7:
        state = row.get("readiness")
        require(state in ("ready", "ready_to_force_arm", "not_ready", "unknown"))
        detail += f" readiness={state}"
    return detail


def replay(trace):
    """Compare recorded decisions with the evidence available after each update."""
    require(isinstance(trace, dict))
    if "format" not in trace:
        return startup(trace.get("data", trace))
    version = VERSIONS.get(trace["format"])
    require(version is not None)
    require(trace["reason"] in REASONS)
    rows = trace["events"]
    require(isinstance(rows, list) and len(rows) <= 256)
    previous = differences = 0
    names = {}
    zones = {}
    target = None
    lines = []
    for index, row in enumerate(rows):
        ms, event = row["ms"], row["event"]
        require(type(ms) is int and previous <= ms <= 300000)
        previous = ms
        if event in {"initial", "connection"}:
            target = None
        if event == "bypass_request":
            require(index > 0 and version >= 5 and type(row["requested"]) is bool)
            target = zones.setdefault(alias(row["zone"], "z"), f"Z{len(zones) + 1}")
            lines.append(f"+{ms:6d} ms  {event} {target} requested={flag(row['requested'])}")
            continue
        if event in {"bypass_confirmed", "bypass_timeout"}:
            require(target is not None)
            lines.append(f"+{ms:6d} ms  {event} {target}")
            continue
        report = ""
        if "reported" in row:
            require(target is not None and event in {"zones", "bypass_map"})
            report = f" {target} reported={flag(row['reported'])}"
        if event == "power_detail":
            require(index > 0 and version >= 6)
            require(row["kind"] in {"ac_failure", "battery_missing"})
            require(type(row["active"]) is bool)
            lines.append(f"+{ms:6d} ms  power_detail {row['kind']}={flag(row['active'])}")
            continue
        if event in TROUBLE:
            require(index > 0 and version >= 4)
            lines.append(f"+{ms:6d} ms  {event} {trouble_observation(row, names, zones)}")
            continue
        if event in OBSERVATIONS:
            require(index > 0 and version >= 3)
            lines.append(f"+{ms:6d} ms  {event} {observation(row, names, zones, version)}{report}")
            continue
        if event in STEPS:
            require(index > 0 and version >= 2)
            line = f"+{ms:6d} ms  {event}"
            if event in {"session_cleanup", "request_interrupted", "reply_timeout"}:
                require(type(row["waiters_pending"]) is bool)
                line += f" waiters_pending={row['waiters_pending']}"
            if event == "session_cleanup":
                require(type(row["captures_released"]) is bool)
                line += f" captures_released={row['captures_released']}"
            lines.append(line)
            continue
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
        line = f"+{ms:6d} ms  {event}"
        if event in {"initial", "connection"}:
            require(row["connection"] in {"connected", "disconnected", "handshaking", "failed"})
            line += f" {row['connection']}"
        elif version >= 3 and event == "partition":
            line += " " + observation(row, names, zones, version)
            if version >= 4:
                line += f" trouble={flag(row['trouble'])}"
        elif version >= 3 and event == "zones":
            require(type(row["records"]) is int and 0 <= row["records"] <= 65535)
            line += f" records={row['records']} incomplete={flag(row['incomplete'])}{report}"
        lines.append(line)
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
        parser.error("Unreadable, oversized or incompatible trace or diagnostics.")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
