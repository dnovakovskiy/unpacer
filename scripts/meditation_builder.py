#!/usr/bin/env python3
"""
Unpacer Phone-Free Meditation & Breathwork Workout Builder.

Builds structured Garmin Yoga workouts (sportTypeId: 7) and matching Apple Watch
mindAndBody / yoga .workout files so runners can trigger silent haptic-guided
meditation or breathwork straight from the wrist with zero phone distraction.

Key mechanics on Garmin watches (Fenix 8 / Forerunner / Epix):
- Every step transition triggers a gentle wrist vibration + brief cue text on screen.
- Open 'lap.button' steps (e.g., Wim Hof exhale retention holds) count upward until
  the user presses LAP, automatically logging exact retention durations per round.
- Compact RepeatGroupDTO blocks support multi-round breath cadences cleanly.
"""
from __future__ import annotations

from typing import Any

YOGA_SPORT = {
    "sportTypeId": 7,
    "sportTypeKey": "yoga",
    "displayOrder": 7,
}

_STEP_TYPES = {
    "warmup": (1, "warmup", 1),
    "cooldown": (2, "cooldown", 2),
    "interval": (3, "interval", 3),
    "recovery": (4, "recovery", 4),
    "rest": (5, "rest", 5),
}

_COND_TYPES = {
    "lap.button": (1, "lap.button", 1),
    "time": (2, "time", 2),
}


def _make_yoga_step(
    step_order: int,
    step_type_key: str,
    cond_key: str,
    cond_val: float | None,
    description: str,
    child_step_id: int | None = None,
) -> dict[str, Any]:
    st_id, st_key, st_order = _STEP_TYPES[step_type_key]
    c_id, c_key, c_order = _COND_TYPES[cond_key]
    return {
        "type": "ExecutableStepDTO",
        "stepId": None,
        "stepOrder": step_order,
        "stepType": {
            "stepTypeId": st_id,
            "stepTypeKey": st_key,
            "displayOrder": st_order,
        },
        "childStepId": child_step_id,
        "description": description,
        "endCondition": {
            "conditionTypeId": c_id,
            "conditionTypeKey": c_key,
            "displayOrder": c_order,
            "displayable": True,
        },
        "endConditionValue": float(cond_val) if cond_val is not None else None,
        "preferredEndConditionUnit": None,
        "endConditionCompare": None,
        "targetType": {
            "workoutTargetTypeId": 1,
            "workoutTargetTypeKey": "no.target",
            "displayOrder": 1,
        },
        "targetValueOne": None,
        "targetValueTwo": None,
        "targetValueUnit": None,
        "zoneNumber": None,
        "secondaryTargetType": None,
        "secondaryTargetValueOne": None,
        "secondaryTargetValueTwo": None,
        "secondaryTargetValueUnit": None,
        "secondaryZoneNumber": None,
        "endConditionZone": None,
        "strokeType": {"strokeTypeId": 0, "strokeTypeKey": None, "displayOrder": 0},
        "equipmentType": {"equipmentTypeId": 0, "equipmentTypeKey": None, "displayOrder": 0},
        "category": None,
        "exerciseName": None,
        "workoutProvider": None,
        "providerExerciseSourceId": None,
        "weightValue": None,
        "weightUnit": None,
    }


def _make_yoga_repeat(
    step_order: int,
    iterations: int,
    child_steps: list[dict[str, Any]],
    child_step_id: int = 1,
) -> dict[str, Any]:
    return {
        "type": "RepeatGroupDTO",
        "stepId": None,
        "stepOrder": step_order,
        "stepType": {
            "stepTypeId": 6,
            "stepTypeKey": "repeat",
            "displayOrder": 6,
        },
        "childStepId": child_step_id,
        "numberOfIterations": int(iterations),
        "workoutSteps": child_steps,
        "endConditionValue": float(iterations),
        "preferredEndConditionUnit": None,
        "endConditionCompare": None,
        "endCondition": {
            "conditionTypeId": 7,
            "conditionTypeKey": "iterations",
            "displayOrder": 7,
            "displayable": False,
        },
        "skipLastRestStep": False,
        "smartRepeat": False,
    }


def _wrap_yoga_workout(name: str, description: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "workoutName": name,
        "description": description,
        "sportType": dict(YOGA_SPORT),
        "workoutSegments": [
            {
                "segmentOrder": 1,
                "sportType": dict(YOGA_SPORT),
                "workoutSteps": steps,
            }
        ],
    }


def build_lobby_reset_workout(duration_min: int = 10, name: str | None = None) -> dict[str, Any]:
    """
    Simple, phone-free 1-button reset for sitting in a hotel lobby or quiet chair.
    Gentle buzz transitions with calm attention cues and zero audio/earbuds needed.
    """
    total_sec = max(5, int(duration_min)) * 60
    s1 = round(total_sec * 0.10)
    s2 = round(total_sec * 0.20)
    s3 = round(total_sec * 0.30)
    s4 = round(total_sec * 0.30)
    s5 = max(30, total_sec - (s1 + s2 + s3 + s4))

    wname = name or f"Lobby Reset ({duration_min}m)"
    desc = (
        f"Phone-free {duration_min}m hotel-lobby / chair downshift. "
        "Press START, close eyes, and follow gentle wrist vibrations: "
        "Settle -> Slow Exhale -> Open Awareness -> Quiet Stillness -> Gentle Return."
    )
    steps = [
        _make_yoga_step(1, "warmup", "time", s1, "Settle in chair. Drop shoulders & jaw. Soften gaze or close eyes."),
        _make_yoga_step(2, "interval", "time", s2, "Slow nasal breath: 4s easy inhale, 6s long exhale. Let body soften."),
        _make_yoga_step(3, "interval", "time", s3, "Open awareness: notice room sounds, chair weight, natural breath."),
        _make_yoga_step(4, "interval", "time", s4, "Quiet stillness. When thoughts appear, simply notice and let go."),
        _make_yoga_step(5, "cooldown", "time", s5, "Three easy breaths. Open eyes calmly before standing up."),
    ]
    return _wrap_yoga_workout(wname, desc, steps)


def build_anchor_workout(
    duration_min: int = 10,
    interval_sec: int = 120,
    name: str | None = None,
) -> dict[str, Any]:
    """
    Minimal periodic vibration grounding anchor (e.g., 10m total, 1 gentle buzz every 2m).
    Zero text clutter: sit quietly, close eyes, and return to breath/body on each pulse.
    """
    total_sec = max(2, int(duration_min)) * 60
    step_sec = max(30, int(interval_sec))
    iters = max(1, round(total_sec / step_sec))
    actual_min = round((iters * step_sec) / 60, 1)
    min_label = int(actual_min) if actual_min == int(actual_min) else actual_min

    wname = name or f"Grounding Anchor ({min_label}m / {step_sec}s)"
    desc = (
        f"Minimal phone-free {min_label}m grounding anchor: one quiet wrist vibration every {step_sec}s "
        f"({iters} intervals). Close eyes; each buzz simply invites attention back to breath and posture."
    )
    pulse_step = _make_yoga_step(
        2, "interval", "time", float(step_sec), "Quiet anchor: notice breath & body.", child_step_id=1
    )
    rep = _make_yoga_repeat(1, iters, [pulse_step], child_step_id=1)
    cd = _make_yoga_step(3, "cooldown", "time", 30, "Three slow breaths. Open eyes calmly.")
    return _wrap_yoga_workout(wname, desc, [rep, cd])


def build_waking_up_style_workout(
    duration_min: int = 15,
    style: str = "open-awareness",
    name: str | None = None,
) -> dict[str, Any]:
    """
    Waking Up inspired non-dual / Vipassana haptic phase meditation (original prompts).
    Styles: open-awareness | breath | headless | body-scan | race-calm
    """
    total_sec = max(5, int(duration_min)) * 60

    templates: dict[str, list[tuple[str, float, str]]] = {
        "open-awareness": [
            ("warmup", 0.10, "Posture upright, eyes open or closed. Feel body weight & contact."),
            ("interval", 0.20, "Anchor on natural breath sensations. No need to control rhythm."),
            ("interval", 0.25, "Widen attention: sounds, sensations, and thoughts appearing in space."),
            ("interval", 0.20, "Look for the one who is looking. Notice there is no center."),
            ("interval", 0.18, "Rest in open silent awareness. Begin again whenever distracted."),
            ("cooldown", 0.07, "Open eyes gently. Carry clear unhurried attention forward."),
        ],
        "breath": [
            ("warmup", 0.10, "Sit upright and relaxed. Notice the contact of feet and seat."),
            ("interval", 0.35, "Follow every inhale and exhale clearly at the nose or belly."),
            ("interval", 0.35, "Notice the brief pause after each exhale. Label thoughts lightly."),
            ("interval", 0.13, "Release effort; let breath happen on its own in awareness."),
            ("cooldown", 0.07, "Widen awareness to the room. Open eyes calmly."),
        ],
        "headless": [
            ("warmup", 0.10, "Eyes softly open. Rest gaze ahead without straining."),
            ("interval", 0.25, "Notice the visual field appearing effortlessly right where you are."),
            ("interval", 0.25, "Look back at what you are looking from: open, clear, headless space."),
            ("interval", 0.30, "Close or soften eyes. Let sounds and sensations appear in that space."),
            ("cooldown", 0.10, "Return gently to normal focus without losing openness."),
        ],
        "body-scan": [
            ("warmup", 0.10, "Sit or lie comfortably. Release tension in jaw, brow, and hands."),
            ("interval", 0.25, "Scan feet, calves, knees, and quads as raw tingling sensations."),
            ("interval", 0.25, "Scan hips, belly, chest, and shoulders. Notice breath expanding."),
            ("interval", 0.25, "Feel the whole body at once as a single cloud of sensation."),
            ("cooldown", 0.15, "Rest quietly, take three full breaths, and close calmly."),
        ],
        "race-calm": [
            ("warmup", 0.12, "Pre-race calm: sit tall, drop shoulders, unclench jaw and hands."),
            ("interval", 0.25, "Slow physiological sighs: double nasal inhale, long slow exhale."),
            ("interval", 0.28, "Feel steady relaxed rhythm in legs. Trust your training and pace."),
            ("interval", 0.25, "Quiet open awareness. Let pre-race adrenaline be fuel, not noise."),
            ("cooldown", 0.10, "Clear mind, loose stride. Ready for the start line."),
        ],
    }

    if style not in templates:
        raise ValueError(f"Unknown waking-up style '{style}'. Choose from: {', '.join(templates)}")

    plan = templates[style]
    steps: list[dict[str, Any]] = []
    allocated = 0
    for idx, (st_type, frac, cue) in enumerate(plan, start=1):
        if idx == len(plan):
            dur = max(30, total_sec - allocated)
        else:
            dur = max(30, round(total_sec * frac))
            allocated += dur
        steps.append(_make_yoga_step(idx, st_type, "time", dur, cue))

    label = style.replace("-", " ").title()
    wname = name or f"Mindfulness: {label} ({duration_min}m)"
    desc = (
        f"Phone-free {duration_min}m {label} meditation (Waking Up inspired haptic phases). "
        "Each wrist buzz marks a gentle shift in attention with zero phone or audio."
    )
    return _wrap_yoga_workout(wname, desc, steps)


def build_nsdr_workout(duration_min: int = 12, name: str | None = None) -> dict[str, Any]:
    """Non-Sleep Deep Rest (NSDR) downshift for post-long-run or travel recovery."""
    total_sec = max(8, int(duration_min)) * 60
    s1 = round(total_sec * 0.10)
    s2 = round(total_sec * 0.20)
    s3 = round(total_sec * 0.25)
    s4 = round(total_sec * 0.25)
    s5 = max(45, total_sec - (s1 + s2 + s3 + s4))

    wname = name or f"NSDR Recovery ({duration_min}m)"
    desc = (
        f"Phone-free {duration_min}m Non-Sleep Deep Rest downshift for post-run or travel recovery. "
        "Lie flat or recline; follow gentle wrist buzz transitions."
    )
    steps = [
        _make_yoga_step(1, "warmup", "time", s1, "Lie down or recline. Close eyes and release jaw & forehead."),
        _make_yoga_step(2, "interval", "time", s2, "Physiological sighs: 2x nasal inhale, slow soft exhale (let HR drop)."),
        _make_yoga_step(3, "interval", "time", s3, "Heavy body scan: sink feet, calves, legs, and hips into floor."),
        _make_yoga_step(4, "interval", "time", s4, "Sink back, shoulders, arms, face. Rest between waking and sleep."),
        _make_yoga_step(5, "cooldown", "time", s5, "Wiggle fingers & toes. Slow deep inhale before sitting up."),
    ]
    return _wrap_yoga_workout(wname, desc, steps)


def build_wim_hof_workout(
    rounds: int = 3,
    breaths_sec: int = 90,
    open_breaths: bool = False,
    recovery_sec: int = 15,
    name: str | None = None,
) -> dict[str, Any]:
    """
    Wim Hof Method style breathing workout with open-ended retention holds on LAP.
    Each round logs the exact retention hold duration as its own watch lap!
    """
    wname = name or f"Wim Hof Breathwork ({rounds} Rounds)"
    desc = (
        f"Phone-free {rounds}-round Wim Hof style breathing with LAP-button retention timing. "
        "SAFETY: Always practice seated or lying down, NEVER in water or driving. "
        "Press LAP when retention hold ends to launch the 15s recovery inhale hold."
    )

    wup = _make_yoga_step(
        1,
        "warmup",
        "lap.button",
        None,
        "Lie down safely (never in water). Relax jaw/shoulders. Press LAP to start.",
    )

    breath_cond = "lap.button" if open_breaths else "time"
    breath_val = None if open_breaths else float(breaths_sec)
    breath_cue = (
        "30-40 full rhythmic breaths (belly->chest->let go). Press LAP on final exhale."
        if open_breaths
        else f"30-40 deep rhythmic breaths (~{breaths_sec}s): belly -> chest -> let go."
    )

    step_breath = _make_yoga_step(3, "interval", breath_cond, breath_val, breath_cue, child_step_id=1)
    step_hold = _make_yoga_step(
        4,
        "rest",
        "lap.button",
        None,
        "EXHALE & HOLD. Relax completely. Press LAP on first urge to inhale.",
        child_step_id=1,
    )
    step_rec = _make_yoga_step(
        5,
        "interval",
        "time",
        float(recovery_sec),
        f"FULL INHALE & HOLD {recovery_sec}s (gentle squeeze). Release on buzz.",
        child_step_id=1,
    )

    rep = _make_yoga_repeat(2, rounds, [step_breath, step_hold, step_rec], child_step_id=1)
    cd = _make_yoga_step(
        6,
        "cooldown",
        "lap.button",
        None,
        "Feel stillness & calm integration. Press STOP when ready.",
    )
    return _wrap_yoga_workout(wname, desc, [wup, rep, cd])


def build_breath_cadence_workout(
    pattern: str = "box",
    minutes: int = 5,
    name: str | None = None,
) -> dict[str, Any]:
    """
    Compact haptic breath-cadence timer using RepeatGroupDTO:
    - 'box': 4s inhale / 4s hold / 4s exhale / 4s hold
    - '4-7-8': 4s inhale / 7s hold / 8s exhale
    - 'coherence': 5s inhale / 6s exhale (parasympathetic resonance ~5.5 breaths/min)
    """
    specs: dict[str, tuple[str, list[tuple[str, int, str]]]] = {
        "box": (
            "Box Breathing 4-4-4-4",
            [
                ("interval", 4, "INHALE smoothly (4s)"),
                ("rest", 4, "HOLD gently (4s)"),
                ("interval", 4, "EXHALE smoothly (4s)"),
                ("rest", 4, "HOLD empty (4s)"),
            ],
        ),
        "4-7-8": (
            "4-7-8 Downshift Breath",
            [
                ("interval", 4, "INHALE nasal (4s)"),
                ("rest", 7, "HOLD calm (7s)"),
                ("interval", 8, "EXHALE slow sigh (8s)"),
            ],
        ),
        "coherence": (
            "Coherence 5-6 Resonance",
            [
                ("interval", 5, "INHALE slow nasal (5s)"),
                ("rest", 6, "EXHALE long & soft (6s)"),
            ],
        ),
    }
    if pattern not in specs:
        raise ValueError(f"Unknown breath cadence pattern '{pattern}'. Choose from: {', '.join(specs)}")

    label, phases = specs[pattern]
    cycle_sec = sum(dur for _, dur, _ in phases)
    cycles = max(3, round((max(1, int(minutes)) * 60) / cycle_sec))

    wup = _make_yoga_step(1, "warmup", "time", 20, "Sit upright, relax shoulders. Starting cadence on buzz.")
    child_steps = [
        _make_yoga_step(2 + idx, st_type, "time", float(dur), cue, child_step_id=1)
        for idx, (st_type, dur, cue) in enumerate(phases, start=1)
    ]
    rep = _make_yoga_repeat(2, cycles, child_steps, child_step_id=1)
    cd = _make_yoga_step(3 + len(phases), "cooldown", "time", 30, "Return to natural effortless breath. Open eyes calmly.")

    wname = name or f"{label} ({minutes}m)"
    desc = f"Phone-free {minutes}m {label} ({cycles} cycles) via wrist vibrations."
    return _wrap_yoga_workout(wname, desc, [wup, rep, cd])


def build_custom_meditation_workout(
    name: str,
    steps_spec: str,
    description: str | None = None,
) -> dict[str, Any]:
    """
    Build a custom wrist-vibe meditation from a comma-separated spec:
    e.g. "Settle:60,Slow Breath:180,Open Awareness:300,Hold:lap,Close:60"
    """
    raw_items = [s.strip() for s in steps_spec.split(",") if s.strip()]
    if not raw_items:
        raise ValueError("Custom meditation requires at least one 'Label:seconds|lap' step.")

    steps: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_items, start=1):
        if ":" not in item:
            raise ValueError(f"Invalid step '{item}'. Expected 'Label:seconds' or 'Label:lap'.")
        label, dur_raw = item.rsplit(":", 1)
        label = label.strip()
        dur_raw = dur_raw.strip().lower()
        if idx == 1:
            st_type = "warmup"
        elif idx == len(raw_items) and len(raw_items) > 1:
            st_type = "cooldown"
        else:
            st_type = "interval"

        if dur_raw in ("lap", "open", "button"):
            steps.append(_make_yoga_step(idx, st_type, "lap.button", None, label))
        else:
            if dur_raw.endswith("m"):
                secs = float(dur_raw[:-1]) * 60.0
            elif dur_raw.endswith("s"):
                secs = float(dur_raw[:-1])
            else:
                secs = float(dur_raw)
            steps.append(_make_yoga_step(idx, st_type, "time", secs, label))

    desc = description or f"Custom phone-free guided meditation ({len(steps)} haptic phases)."
    return _wrap_yoga_workout(name, desc, steps)
