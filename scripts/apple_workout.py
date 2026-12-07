#!/usr/bin/env python3
"""
Unpacer Apple Watch Support:
1. Zero-dependency pure-Python Apple WorkoutKit (.workout) binary encoder
   (compatible with iOS 17-26 / watchOS 10-26 Share Workout / WorkoutKit Transferable format;
   wire field layout informed by MIT-licensed @bibixx/workoutkit).
2. Streaming Apple Health export.zip / export.xml parser (low-memory iterparse).
3. Intervals.icu structured running workout text formatter (for Watchletic / Intervals Companion sync).
"""
from __future__ import annotations

import json
import os
import struct
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

# Protobuf wire types
_WIRE_VARINT = 0
_WIRE_I64 = 1
_WIRE_LEN = 2

# Apple HKWorkoutActivityType numeric enums
ACTIVITY_TYPE: dict[str, int] = {
    "cycling": 13,
    "functionalStrengthTraining": 20,
    "hiking": 24,
    "mindAndBody": 29,
    "preparationAndRecovery": 33,
    "rowing": 35,
    "running": 37,
    "swimming": 46,
    "trackAndField": 49,
    "traditionalStrengthTraining": 50,
    "walking": 52,
    "yoga": 57,
    "coreTraining": 59,
    "flexibility": 62,
    "highIntensityIntervalTraining": 63,
    "pilates": 66,
    "mixedCardio": 73,
    "cooldown": 80,
    "swimBikeRun": 82,
    "other": 3000,
}

LOCATION_PROTO = {"unknown": 0, "indoor": 2, "outdoor": 3}
SWIM_LOCATION_PROTO = {"unknown": 0, "pool": 1, "openWater": 2}
PURPOSE_PROTO = {"work": 1, "recovery": 2}
GOAL_TYPE_PROTO = {
    "time": 1,
    "energy": 2,
    "distance": 3,
    "open": 4,
    "poolSwimDistanceWithTime": 5,
}
LENGTH_UNIT_PROTO = {"meters": 1, "kilometers": 2, "feet": 3, "yards": 4, "miles": 5}
DURATION_UNIT_PROTO = {"seconds": 1, "minutes": 2, "hours": 3}
ENERGY_UNIT_PROTO = {"kilocalories": 1, "kilojoules": 2}
POWER_UNIT_PROTO = {"watts": 1, "kilowatts": 2}

GOAL_VALUE_FIELD = {
    "time": 2,
    "energy": 3,
    "distance": 4,
    "poolSwimDistanceWithTime": 5,
}
PLAN_FIELD = {"goal": 10, "custom": 11, "pacer": 13, "swimBikeRun": 14}
ALERT_TARGET_TYPE = {
    "averageSpeed": 1,
    "currentSpeed": 2,
    "currentCadence": 3,
    "currentPower": 4,
    "currentHeartRate": 5,
    "averagePower": 6,
}
ALERT_TARGET_KIND = {"value": 1, "range": 2, "zone": 3}
WORKOUT_ALERT_FIELD = {"speed": 4, "cadence": 5, "power": 6, "heartRate": 7}


class _ProtoWriter:
    def __init__(self) -> None:
        self._buf = bytearray()

    def _varint(self, value: int) -> None:
        if value < 0:
            value &= (1 << 64) - 1
        while value >= 0x80:
            self._buf.append((value & 0x7F) | 0x80)
            value >>= 7
        self._buf.append(value)

    def _tag(self, field: int, wire: int) -> None:
        self._varint((field << 3) | wire)

    def uint32(self, field: int, value: int) -> None:
        if value == 0:
            return
        self._tag(field, _WIRE_VARINT)
        self._varint(int(value))

    def uint32_required(self, field: int, value: int) -> None:
        self._tag(field, _WIRE_VARINT)
        self._varint(int(value))

    def double_required(self, field: int, value: float) -> None:
        self._tag(field, _WIRE_I64)
        self._buf.extend(struct.pack("<d", float(value)))

    def string(self, field: int, value: str | None) -> None:
        if not value:
            return
        raw = value.encode("utf-8")
        self._tag(field, _WIRE_LEN)
        self._varint(len(raw))
        self._buf.extend(raw)

    def message(self, field: int, fn) -> None:
        sub = _ProtoWriter()
        fn(sub)
        raw = sub.finish()
        self._tag(field, _WIRE_LEN)
        self._varint(len(raw))
        self._buf.extend(raw)

    def finish(self) -> bytes:
        return bytes(self._buf)


def _write_quantity(w: _ProtoWriter, unit_enum: int, value: float) -> None:
    w.uint32_required(1, unit_enum)
    w.double_required(2, float(value))


def _write_length(w: _ProtoWriter, q: dict[str, Any]) -> None:
    _write_quantity(w, LENGTH_UNIT_PROTO[q["unit"]], q["value"])


def _write_duration(w: _ProtoWriter, q: dict[str, Any]) -> None:
    _write_quantity(w, DURATION_UNIT_PROTO[q["unit"]], q["value"])


def _write_energy(w: _ProtoWriter, q: dict[str, Any]) -> None:
    _write_quantity(w, ENERGY_UNIT_PROTO[q["unit"]], q["value"])


def _write_goal(w: _ProtoWriter, g: dict[str, Any]) -> None:
    gtype = g["type"]
    w.uint32_required(1, GOAL_TYPE_PROTO[gtype])
    if gtype == "open":
        return
    if gtype == "time":
        w.message(GOAL_VALUE_FIELD["time"], lambda s: _write_duration(s, g["time"]))
    elif gtype == "distance":
        w.message(GOAL_VALUE_FIELD["distance"], lambda s: _write_length(s, g["distance"]))
    elif gtype == "energy":
        w.message(GOAL_VALUE_FIELD["energy"], lambda s: _write_energy(s, g["energy"]))
    elif gtype == "poolSwimDistanceWithTime":
        ps = g["poolSwimDistanceWithTime"]
        w.message(
            GOAL_VALUE_FIELD["poolSwimDistanceWithTime"],
            lambda s: (
                s.message(1, lambda d: _write_length(d, ps["distance"])),
                s.message(2, lambda t: _write_duration(t, ps["time"])),
            ),
        )
    else:
        raise ValueError(f"Unsupported Apple goal type: {gtype}")


def _write_speed(w: _ProtoWriter, s: dict[str, Any]) -> None:
    w.message(1, lambda d: _write_length(d, s["distance"]))
    w.message(2, lambda t: _write_duration(t, s["time"]))


def _write_power(w: _ProtoWriter, p: dict[str, Any]) -> None:
    w.uint32_required(1, POWER_UNIT_PROTO[p["unit"]])
    w.double_required(2, float(p["value"]))


def _write_hr(w: _ProtoWriter, hr: dict[str, Any]) -> None:
    w.double_required(1, float(hr["value"]))


def _write_cadence(w: _ProtoWriter, c: dict[str, Any]) -> None:
    w.uint32_required(1, round(float(c["value"])))
    w.message(2, lambda d: _write_duration(d, {"value": 1, "unit": "minutes"}))


def _write_alert(w: _ProtoWriter, a: dict[str, Any]) -> None:
    atype = a["type"]
    metric = a.get("metric")
    if atype == "heartRateZone":
        w.uint32_required(1, ALERT_TARGET_TYPE["currentHeartRate"])
        w.uint32_required(2, ALERT_TARGET_KIND["zone"])
        w.message(
            WORKOUT_ALERT_FIELD["heartRate"],
            lambda sub: sub.message(1, lambda zt: zt.uint32_required(1, int(a["zone"]))),
        )
    elif atype == "heartRateRange":
        w.uint32_required(1, ALERT_TARGET_TYPE["currentHeartRate"])
        w.uint32_required(2, ALERT_TARGET_KIND["range"])
        w.message(
            WORKOUT_ALERT_FIELD["heartRate"],
            lambda sub: sub.message(
                2,
                lambda rng: (
                    rng.message(1, lambda m: _write_hr(m, a["min"])),
                    rng.message(2, lambda m: _write_hr(m, a["max"])),
                ),
            ),
        )
    elif atype == "speedRange":
        ttype = ALERT_TARGET_TYPE["averageSpeed"] if metric == "average" else ALERT_TARGET_TYPE["currentSpeed"]
        w.uint32_required(1, ttype)
        w.uint32_required(2, ALERT_TARGET_KIND["range"])
        w.message(
            WORKOUT_ALERT_FIELD["speed"],
            lambda sub: sub.message(
                2,
                lambda rng: (
                    rng.message(1, lambda m: _write_speed(m, a["min"])),
                    rng.message(2, lambda m: _write_speed(m, a["max"])),
                ),
            ),
        )
    elif atype == "speedThreshold":
        ttype = ALERT_TARGET_TYPE["averageSpeed"] if metric == "average" else ALERT_TARGET_TYPE["currentSpeed"]
        w.uint32_required(1, ttype)
        w.uint32_required(2, ALERT_TARGET_KIND["value"])
        w.message(
            WORKOUT_ALERT_FIELD["speed"],
            lambda sub: sub.message(1, lambda m: _write_speed(m, a["threshold"])),
        )
    elif atype == "powerZone":
        w.uint32_required(1, ALERT_TARGET_TYPE["currentPower"])
        w.uint32_required(2, ALERT_TARGET_KIND["zone"])
        w.message(
            WORKOUT_ALERT_FIELD["power"],
            lambda sub: sub.message(3, lambda zt: zt.uint32_required(1, int(a["zone"]))),
        )
    elif atype == "powerRange":
        ttype = ALERT_TARGET_TYPE["averagePower"] if metric == "average" else ALERT_TARGET_TYPE["currentPower"]
        w.uint32_required(1, ttype)
        w.uint32_required(2, ALERT_TARGET_KIND["range"])
        w.message(
            WORKOUT_ALERT_FIELD["power"],
            lambda sub: sub.message(
                2,
                lambda rng: (
                    rng.message(1, lambda m: _write_power(m, a["min"])),
                    rng.message(2, lambda m: _write_power(m, a["max"])),
                ),
            ),
        )
    elif atype == "powerThreshold":
        ttype = ALERT_TARGET_TYPE["averagePower"] if metric == "average" else ALERT_TARGET_TYPE["currentPower"]
        w.uint32_required(1, ttype)
        w.uint32_required(2, ALERT_TARGET_KIND["value"])
        w.message(
            WORKOUT_ALERT_FIELD["power"],
            lambda sub: sub.message(1, lambda m: _write_power(m, a["threshold"])),
        )
    elif atype == "cadenceThreshold":
        w.uint32_required(1, ALERT_TARGET_TYPE["currentCadence"])
        w.uint32_required(2, ALERT_TARGET_KIND["value"])
        w.message(
            WORKOUT_ALERT_FIELD["cadence"],
            lambda sub: sub.message(1, lambda m: _write_cadence(m, a["threshold"])),
        )
    elif atype == "cadenceRange":
        w.uint32_required(1, ALERT_TARGET_TYPE["currentCadence"])
        w.uint32_required(2, ALERT_TARGET_KIND["range"])
        w.message(
            WORKOUT_ALERT_FIELD["cadence"],
            lambda sub: sub.message(
                2,
                lambda rng: (
                    rng.message(1, lambda m: _write_cadence(m, a["min"])),
                    rng.message(2, lambda m: _write_cadence(m, a["max"])),
                ),
            ),
        )
    else:
        raise ValueError(f"Unsupported Apple alert type: {atype}")


def _write_step(w: _ProtoWriter, s: dict[str, Any]) -> None:
    w.message(1, lambda sub: _write_goal(sub, s["goal"]))
    if s.get("alert"):
        w.message(2, lambda sub: _write_alert(sub, s["alert"]))
    w.string(3, s.get("displayName"))


def _write_interval_step(w: _ProtoWriter, is_obj: dict[str, Any]) -> None:
    w.uint32_required(1, PURPOSE_PROTO[is_obj["purpose"]])
    w.message(2, lambda sub: _write_step(sub, is_obj["step"]))


def _write_block(w: _ProtoWriter, b: dict[str, Any]) -> None:
    for step in b["steps"]:
        w.message(1, lambda sub, st=step: _write_interval_step(sub, st))
    w.uint32(2, int(b["iterations"]))


def _write_custom_workout(w: _ProtoWriter, c: dict[str, Any]) -> None:
    w.uint32(1, ACTIVITY_TYPE[c["activity"]])
    w.uint32(2, LOCATION_PROTO[c.get("location", "outdoor")])
    w.string(3, c.get("displayName"))
    if c.get("warmup"):
        w.message(4, lambda sub: _write_step(sub, c["warmup"]))
    for block in c.get("blocks", []):
        w.message(5, lambda sub, blk=block: _write_block(sub, blk))
    if c.get("cooldown"):
        w.message(6, lambda sub: _write_step(sub, c["cooldown"]))


def _write_single_goal_workout(w: _ProtoWriter, g: dict[str, Any]) -> None:
    w.uint32(1, ACTIVITY_TYPE[g["activity"]])
    w.uint32(2, LOCATION_PROTO[g.get("location", "outdoor")])
    w.uint32(3, SWIM_LOCATION_PROTO[g.get("swimmingLocation", "unknown")])
    w.message(4, lambda sub: _write_goal(sub, g["goal"]))


def _write_pacer_workout(w: _ProtoWriter, p: dict[str, Any]) -> None:
    w.uint32(1, ACTIVITY_TYPE[p["activity"]])
    w.uint32(2, LOCATION_PROTO[p.get("location", "outdoor")])
    w.message(3, lambda sub: _write_length(sub, p["distance"]))
    w.message(4, lambda sub: _write_duration(sub, p["time"]))


def encode_workout_plan(plan: dict[str, Any]) -> bytes:
    """Encode a WorkoutPlan JSON dict into Apple Watch WorkoutKit .workout binary bytes."""
    variants = [k for k in ("custom", "goal", "pacer") if plan.get(k) is not None]
    if len(variants) != 1:
        raise ValueError("WorkoutPlan must contain exactly one of: custom | goal | pacer")
    w = _ProtoWriter()
    w.string(9, plan.get("referenceId") or str(uuid.uuid4()))
    if plan.get("custom") is not None:
        w.message(PLAN_FIELD["custom"], lambda sub: _write_custom_workout(sub, plan["custom"]))
    elif plan.get("goal") is not None:
        w.message(PLAN_FIELD["goal"], lambda sub: _write_single_goal_workout(sub, plan["goal"]))
    elif plan.get("pacer") is not None:
        w.message(PLAN_FIELD["pacer"], lambda sub: _write_pacer_workout(sub, plan["pacer"]))
    # Version gate matching iOS 17-26 / watchOS 10-26 WorkoutKit binary envelopes
    w.uint32_required(1000, 1)
    w.uint32_required(1002, 5)
    return w.finish()


def save_apple_workout(plan: dict[str, Any], out_path: str, also_write_json: bool = False) -> str:
    """Write a binary .workout file (and optional .workout.json sidecar) to disk."""
    raw = encode_workout_plan(plan)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(raw)
    if also_write_json:
        json_path = out_path + ".json"
        with open(json_path, "w") as f:
            json.dump(plan, f, indent=2)
    return out_path


def _pace_str_to_seconds(pace_str: str) -> float:
    parts = pace_str.strip().split(":")
    return int(parts[0]) * 60 + float(parts[1])


def make_apple_pace_alert(
    pace_fast: str,
    pace_slow: str,
    metric: str = "current",
) -> dict[str, Any]:
    """
    Build an Apple SpeedRangeAlert from 'M:SS' per km bounds.
    Note: Speed min is the SLOWER speed (larger sec/km), max is the FASTER speed (smaller sec/km).
    """
    fast_sec = _pace_str_to_seconds(pace_fast)
    slow_sec = _pace_str_to_seconds(pace_slow)
    lo_sec, hi_sec = (min(fast_sec, slow_sec), max(fast_sec, slow_sec))
    out: dict[str, Any] = {
        "type": "speedRange",
        "min": {
            "distance": {"value": 1, "unit": "kilometers"},
            "time": {"value": round(hi_sec, 2), "unit": "seconds"},
        },
        "max": {
            "distance": {"value": 1, "unit": "kilometers"},
            "time": {"value": round(lo_sec, 2), "unit": "seconds"},
        },
    }
    if metric == "average":
        out["metric"] = "average"
    return out


def _garmin_step_to_apple_step(gstep: dict[str, Any]) -> dict[str, Any]:
    """Convert one Garmin ExecutableStepDTO into an Apple WorkoutKit StepJson."""
    ec = gstep.get("endCondition") or {}
    ckey = ec.get("conditionTypeKey", "lap.button")
    cval = gstep.get("endConditionValue")
    if ckey == "time" and cval:
        goal: dict[str, Any] = {"type": "time", "time": {"value": float(cval), "unit": "seconds"}}
    elif ckey == "distance" and cval:
        goal = {"type": "distance", "distance": {"value": float(cval), "unit": "meters"}}
    else:
        goal = {"type": "open"}

    alert: dict[str, Any] | None = None
    tt = gstep.get("targetType") or {}
    tkey = tt.get("workoutTargetTypeKey", "no.target")
    v1 = gstep.get("targetValueOne")
    v2 = gstep.get("targetValueTwo")
    znum = gstep.get("zoneNumber")

    if tkey == "pace.zone" and v1 and v2:
        slow_mps = min(float(v1), float(v2))
        fast_mps = max(float(v1), float(v2))
        slow_sec = round(1000.0 / slow_mps, 2)
        fast_sec = round(1000.0 / fast_mps, 2)
        alert = {
            "type": "speedRange",
            "min": {
                "distance": {"value": 1, "unit": "kilometers"},
                "time": {"value": slow_sec, "unit": "seconds"},
            },
            "max": {
                "distance": {"value": 1, "unit": "kilometers"},
                "time": {"value": fast_sec, "unit": "seconds"},
            },
        }
    elif tkey == "heart.rate.zone":
        if znum is not None:
            alert = {"type": "heartRateZone", "zone": int(znum)}
        elif v1 and v2:
            lo, hi = min(float(v1), float(v2)), max(float(v1), float(v2))
            alert = {
                "type": "heartRateRange",
                "min": {"value": lo, "unit": "beatsPerMinute"},
                "max": {"value": hi, "unit": "beatsPerMinute"},
            }

    step: dict[str, Any] = {"goal": goal}
    if alert:
        step["alert"] = alert
    desc = (gstep.get("description") or "").strip()
    if desc:
        if len(desc) > 80:
            desc = desc[:79].rsplit(" ", 1)[0].rstrip(".,;:") + "..."
        step["displayName"] = desc
    return step


def garmin_workout_to_apple_plan(
    garmin_payload: dict[str, Any],
    activity_override: str | None = None,
    location_override: str | None = None,
) -> dict[str, Any]:
    """
    Convert any Unpacer Garmin workout JSON (running intervals, multi-gear race pacer,
    easy+strides, or yoga/meditation timer) into an Apple Watch WorkoutPlan JSON dict.
    """
    st_key = ((garmin_payload.get("sportType") or {}).get("sportTypeKey") or "running").lower()
    sport_map = {
        "running": ("running", "outdoor"),
        "cycling": ("cycling", "outdoor"),
        "swimming": ("swimming", "indoor"),
        "strength_training": ("traditionalStrengthTraining", "indoor"),
        "cardio_training": ("mixedCardio", "indoor"),
        "yoga": ("yoga", "indoor"),
        "pilates": ("pilates", "indoor"),
        "hiit": ("highIntensityIntervalTraining", "indoor"),
        "mobility": ("flexibility", "indoor"),
        "other": ("other", "indoor"),
    }
    default_act, default_loc = sport_map.get(st_key, ("running", "outdoor"))
    activity = activity_override or default_act
    location = location_override or default_loc

    segments = garmin_payload.get("workoutSegments") or []
    raw_steps = list(segments[0].get("workoutSteps", [])) if segments else []

    warmup: dict[str, Any] | None = None
    cooldown: dict[str, Any] | None = None
    blocks: list[dict[str, Any]] = []

    if raw_steps and raw_steps[0].get("type") == "ExecutableStepDTO":
        first_key = ((raw_steps[0].get("stepType") or {}).get("stepTypeKey") or "").lower()
        if first_key == "warmup":
            warmup = _garmin_step_to_apple_step(raw_steps.pop(0))

    if raw_steps and raw_steps[-1].get("type") == "ExecutableStepDTO":
        last_key = ((raw_steps[-1].get("stepType") or {}).get("stepTypeKey") or "").lower()
        if last_key == "cooldown":
            cooldown = _garmin_step_to_apple_step(raw_steps.pop())

    for item in raw_steps:
        if item.get("type") == "RepeatGroupDTO":
            iters = int(item.get("numberOfIterations") or 1)
            child_steps = []
            for ch in item.get("workoutSteps", []):
                ck = ((ch.get("stepType") or {}).get("stepTypeKey") or "interval").lower()
                purpose = "recovery" if ck in ("rest", "recovery") else "work"
                child_steps.append({"purpose": purpose, "step": _garmin_step_to_apple_step(ch)})
            if child_steps:
                blocks.append({"iterations": iters, "steps": child_steps})
        elif item.get("type") == "ExecutableStepDTO":
            sk = ((item.get("stepType") or {}).get("stepTypeKey") or "interval").lower()
            purpose = "recovery" if sk in ("rest", "recovery") else "work"
            blocks.append({"iterations": 1, "steps": [{"purpose": purpose, "step": _garmin_step_to_apple_step(item)}]})

    custom: dict[str, Any] = {
        "activity": activity,
        "location": location,
        "displayName": garmin_payload.get("workoutName") or "Unpacer Workout",
        "blocks": blocks,
    }
    if warmup is not None:
        custom["warmup"] = warmup
    if cooldown is not None:
        custom["cooldown"] = cooldown

    return {
        "referenceId": str(uuid.uuid4()),
        "custom": custom,
    }


def format_intervals_icu_workout(garmin_payload: dict[str, Any]) -> str:
    """
    Convert an Unpacer running workout JSON into Intervals.icu workout text format
    (for syncing to Apple Watch via Watchletic / Intervals Companion).
    """
    lines: list[str] = []
    desc = (garmin_payload.get("description") or "").strip()
    if desc:
        lines.append(desc.splitlines()[0])
        lines.append("")

    def fmt_step(st: dict[str, Any]) -> str:
        ec = st.get("endCondition") or {}
        ckey = ec.get("conditionTypeKey", "lap.button")
        cval = st.get("endConditionValue")
        if ckey == "distance" and cval:
            val_f = float(cval)
            if val_f >= 1000:
                km_num = f"{val_f/1000:.2f}".rstrip("0").rstrip(".")
                dur_str = f"{km_num}km"
            else:
                dur_str = f"{int(round(val_f))}m"
        elif ckey == "time" and cval:
            sec = int(round(float(cval)))
            if sec % 60 == 0 and sec >= 60:
                dur_str = f"{sec // 60}m"
            else:
                dur_str = f"{sec}s"
        else:
            dur_str = "15m press lap"

        tt = st.get("targetType") or {}
        tkey = tt.get("workoutTargetTypeKey", "no.target")
        target_str = ""
        if tkey == "pace.zone" and st.get("targetValueOne") and st.get("targetValueTwo"):
            v1, v2 = float(st["targetValueOne"]), float(st["targetValueTwo"])
            fast_s = int(round(1000.0 / max(v1, v2)))
            slow_s = int(round(1000.0 / min(v1, v2)))
            target_str = f" {fast_s//60}:{fast_s%60:02d}-{slow_s//60}:{slow_s%60:02d}/km Pace"
        elif tkey == "heart.rate.zone":
            if st.get("zoneNumber") is not None:
                target_str = f" Z{int(st['zoneNumber'])} HR"
            elif st.get("targetValueOne") and st.get("targetValueTwo"):
                lo = int(round(min(float(st["targetValueOne"]), float(st["targetValueTwo"]))))
                hi = int(round(max(float(st["targetValueOne"]), float(st["targetValueTwo"]))))
                target_str = f" {lo}-{hi}bpm HR"

        note = (st.get("description") or "").strip()
        prefix = f"{note} " if note else ""
        return f"- {prefix}{dur_str}{target_str}".strip()

    segments = garmin_payload.get("workoutSegments") or []
    raw_steps = list(segments[0].get("workoutSteps", [])) if segments else []
    for item in raw_steps:
        if item.get("type") == "RepeatGroupDTO":
            iters = int(item.get("numberOfIterations") or 1)
            lines.append("")
            lines.append(f"Main Set {iters}x")
            for ch in item.get("workoutSteps", []):
                lines.append(fmt_step(ch))
            lines.append("")
        elif item.get("type") == "ExecutableStepDTO":
            sk = ((item.get("stepType") or {}).get("stepTypeKey") or "").lower()
            if sk == "warmup":
                lines.append("Warmup")
            elif sk == "cooldown":
                lines.append("Cooldown")
            lines.append(fmt_step(item))

    return "\n".join(lines).strip() + "\n"


def _parse_apple_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(raw.strip(), fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _distance_to_km(value: float, unit: str | None) -> float:
    u = (unit or "km").strip().lower()
    if u in ("km", "kilometer", "kilometers"):
        return value
    if u in ("mi", "mile", "miles"):
        return value * 1.609344
    if u in ("m", "meter", "meters"):
        return value / 1000.0
    return value


def _duration_to_min(value: float, unit: str | None) -> float:
    u = (unit or "min").strip().lower()
    if u in ("min", "minute", "minutes"):
        return value
    if u in ("s", "sec", "second", "seconds"):
        return value / 60.0
    if u in ("hr", "h", "hour", "hours"):
        return value * 60.0
    return value


def parse_apple_health_export(
    source_path: str,
    days: int = 365,
) -> dict[str, Any]:
    """
    Stream-parse an Apple Health export.zip or export.xml file with minimal memory usage.
    Returns normalized workouts (runs, rides, strength, yoga, mindfulness) + biometric trends
    (resting HR, HRV SDNN, VO2max) + weekly running rhythm summary.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days) if days > 0 else None

    workouts: list[dict[str, Any]] = []
    mindful_sessions: list[dict[str, Any]] = []
    rhr_samples: list[dict[str, Any]] = []
    hrv_samples: list[dict[str, Any]] = []
    vo2_samples: list[dict[str, Any]] = []

    def process_stream(stream) -> None:
        for _event, elem in ET.iterparse(stream, events=("end",)):
            tag = elem.tag
            if tag == "Workout":
                start_dt = _parse_apple_dt(elem.attrib.get("startDate"))
                if cutoff and start_dt and start_dt < cutoff:
                    elem.clear()
                    continue
                wtype = (elem.attrib.get("workoutActivityType") or "").replace("HKWorkoutActivityType", "")
                dur_min = _duration_to_min(
                    float(elem.attrib.get("duration") or 0.0),
                    elem.attrib.get("durationUnit"),
                )
                dist_km = 0.0
                if elem.attrib.get("totalDistance"):
                    dist_km = _distance_to_km(
                        float(elem.attrib["totalDistance"]),
                        elem.attrib.get("totalDistanceUnit"),
                    )
                avg_hr: float | None = None
                max_hr: float | None = None
                elev_m: float | None = None
                indoor: bool | None = None

                for child in elem:
                    if child.tag == "WorkoutStatistics":
                        stype = child.attrib.get("type", "")
                        if stype == "HKQuantityTypeIdentifierDistanceWalkingRunning" and dist_km == 0.0:
                            if child.attrib.get("sum"):
                                dist_km = _distance_to_km(float(child.attrib["sum"]), child.attrib.get("unit"))
                        elif stype == "HKQuantityTypeIdentifierDistanceCycling" and dist_km == 0.0:
                            if child.attrib.get("sum"):
                                dist_km = _distance_to_km(float(child.attrib["sum"]), child.attrib.get("unit"))
                        elif stype == "HKQuantityTypeIdentifierHeartRate":
                            if child.attrib.get("average"):
                                avg_hr = round(float(child.attrib["average"]), 1)
                            if child.attrib.get("maximum"):
                                max_hr = round(float(child.attrib["maximum"]), 1)
                    elif child.tag == "MetadataEntry":
                        mkey = child.attrib.get("key", "")
                        mval = child.attrib.get("value", "")
                        if mkey == "HKElevationAscended" and mval:
                            try:
                                num_str = mval.split()[0]
                                val = float(num_str)
                                elev_m = round(val / 100.0 if "cm" in mval else val, 1)
                            except ValueError:
                                pass
                        elif mkey == "HKIndoorWorkout":
                            indoor = mval in ("1", "true", "True")

                pace_s_km = round((dur_min * 60.0) / dist_km, 1) if dist_km > 0.05 and dur_min > 0 else None
                workouts.append(
                    {
                        "startTimeLocal": elem.attrib.get("startDate"),
                        "activityType": wtype,
                        "sourceName": elem.attrib.get("sourceName"),
                        "distance_km": round(dist_km, 3),
                        "duration_min": round(dur_min, 2),
                        "pace_sec_per_km": pace_s_km,
                        "averageHR": avg_hr,
                        "maxHR": max_hr,
                        "elevationGain_m": elev_m,
                        "indoor": indoor,
                    }
                )
                elem.clear()
            elif tag == "Record":
                rtype = elem.attrib.get("type", "")
                if rtype in (
                    "HKQuantityTypeIdentifierRestingHeartRate",
                    "HKQuantityTypeIdentifierHeartRateVariabilitySDNN",
                    "HKQuantityTypeIdentifierVO2Max",
                    "HKCategoryTypeIdentifierMindfulSession",
                ):
                    start_dt = _parse_apple_dt(elem.attrib.get("startDate"))
                    if cutoff and start_dt and start_dt < cutoff:
                        elem.clear()
                        continue
                    if rtype == "HKCategoryTypeIdentifierMindfulSession":
                        end_dt = _parse_apple_dt(elem.attrib.get("endDate"))
                        dur_m = round((end_dt - start_dt).total_seconds() / 60.0, 2) if (start_dt and end_dt) else 0.0
                        mindful_sessions.append(
                            {
                                "startDate": elem.attrib.get("startDate"),
                                "duration_min": dur_m,
                                "sourceName": elem.attrib.get("sourceName"),
                            }
                        )
                    else:
                        try:
                            val = round(float(elem.attrib.get("value") or 0.0), 2)
                        except ValueError:
                            elem.clear()
                            continue
                        rec = {"date": (elem.attrib.get("startDate") or "")[:10], "value": val}
                        if rtype == "HKQuantityTypeIdentifierRestingHeartRate":
                            rhr_samples.append(rec)
                        elif rtype == "HKQuantityTypeIdentifierHeartRateVariabilitySDNN":
                            hrv_samples.append(rec)
                        elif rtype == "HKQuantityTypeIdentifierVO2Max":
                            vo2_samples.append(rec)
                elem.clear()

    if zipfile.is_zipfile(source_path):
        with zipfile.ZipFile(source_path, "r") as zf:
            xml_names = [n for n in zf.namelist() if n.endswith("export.xml") and not n.startswith("__MACOSX")]
            if not xml_names:
                raise FileNotFoundError("No export.xml found inside Apple Health zip archive.")
            with zf.open(xml_names[0]) as fh:
                process_stream(fh)
    else:
        with open(source_path, "rb") as fh:
            process_stream(fh)

    workouts.sort(key=lambda x: x.get("startTimeLocal") or "", reverse=True)
    runs = [w for w in workouts if w["activityType"] == "Running"]
    weekly_km: dict[str, float] = defaultdict(float)
    weekly_runs: dict[str, int] = defaultdict(int)
    for r in runs:
        dt = _parse_apple_dt(r.get("startTimeLocal"))
        if dt:
            iso = dt.isocalendar()
            wk = f"{iso.year}-W{iso.week:02d}"
            weekly_km[wk] += r["distance_km"]
            weekly_runs[wk] += 1

    active_weeks = sorted(weekly_km.keys())
    avg_wk_km = round(sum(weekly_km.values()) / len(active_weeks), 1) if active_weeks else 0.0
    avg_runs_wk = round(sum(weekly_runs.values()) / len(active_weeks), 1) if active_weeks else 0.0
    longest_run_km = max((r["distance_km"] for r in runs), default=0.0)

    return {
        "source": "apple_health",
        "window_days": days,
        "summary": {
            "total_workouts": len(workouts),
            "total_runs": len(runs),
            "active_running_weeks": len(active_weeks),
            "avg_weekly_km": avg_wk_km,
            "avg_runs_per_week": avg_runs_wk,
            "longest_run_km": round(longest_run_km, 2),
            "mindful_sessions": len(mindful_sessions),
            "latest_rhr_bpm": rhr_samples[-1]["value"] if rhr_samples else None,
            "latest_hrv_sdnn_ms": hrv_samples[-1]["value"] if hrv_samples else None,
            "latest_vo2max": vo2_samples[-1]["value"] if vo2_samples else None,
        },
        "workouts": workouts,
        "mindful_sessions": mindful_sessions[-60:],
        "biometrics": {
            "resting_hr_recent": rhr_samples[-60:],
            "hrv_sdnn_recent": hrv_samples[-60:],
            "vo2max_recent": vo2_samples[-30:],
        },
    }
