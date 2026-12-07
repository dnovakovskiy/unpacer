# Unpacer: Architecture Decision Records (`ADR`) & Technical Reference

This document captures the technical discoveries, reverse-engineered Garmin Connect DTO schemas, and physiological/biomechanical heuristics behind `unpacer`. All athlete-specific coaching logs live separately in each runner's private `<athlete>-running-<year>` vault.

---

## ADR-001: Reverse-Engineering the Final Surge -> Garmin Connect Running Workout Schema
* **Context:** Human coaches using **Final Surge Workout Builder** push structured workouts to Garmin Connect that give on-wrist pace guidance during intervals while leaving warmup (easy jog + dynamic drills + strides) and cooldown open-ended on the `LAP` button.
* **Solution (`scripts/unpacer_cli.py`):**
  1. **Top-Level Metadata:**
     - `workoutName`: Compact shorthand string (e.g., `"4x2km/2min"`, `"3k-2k-1k-3k/1min&3min"`).
     - `description`: Multi-line pre-run coaching brief displayed on the phone/watch before pressing Start (warmup duration, drills link, strides, rep pacing notes, cooldown).
     - `sportType`: `{"sportTypeId": 1, "sportTypeKey": "running", "displayOrder": 1}`.
  2. **Step 1: Open Warmup (`ExecutableStepDTO`):**
     - `stepType`: `{"stepTypeId": 1, "stepTypeKey": "warmup", "displayOrder": 1}`.
     - `endCondition`: `{"conditionTypeId": 1, "conditionTypeKey": "lap.button", "displayOrder": 1, "displayable": True}`.
     - *Why:* Allows the athlete to finish easy warmup + drills + strides without the watch prematurely starting Rep 1; Rep 1 begins the instant the athlete presses **LAP**.
  3. **Step 2: Interval Repeat Block (`RepeatGroupDTO`):**
     - `stepType`: `{"stepTypeId": 6, "stepTypeKey": "repeat", "displayOrder": 6}`, `numberOfIterations: N`, `endCondition.conditionTypeKey: "iterations"` (`conditionTypeId: 7`).
     - **Active Step (`interval`, `stepTypeId: 3`):**
       - `endCondition`: `distance` (`conditionTypeId: 3`, meters) or `time` (`conditionTypeId: 2`, seconds).
       - `targetType`: `pace.zone` (`workoutTargetTypeId: 6`).
       - `targetValueOne`: **Faster pace bound in meters/second (`m/s`)** = `1000.0 / fast_seconds_per_km` (e.g., `3:55/km` = `235s` -> `4.2553193 m/s`).
       - `targetValueTwo`: **Slower pace bound in meters/second (`m/s`)** = `1000.0 / slow_seconds_per_km`.
     - **Recovery Step (`rest`, `stepTypeId: 5` or `recovery`, `stepTypeId: 4`):** `time` (`conditionTypeId: 2`) or `distance` (`conditionTypeId: 3`).
  4. **Final Step: Open Cooldown (`ExecutableStepDTO`):**
     - `stepType`: `cooldown` (`stepTypeId: 2`), `endCondition`: `lap.button` (`conditionTypeId: 1`).
  5. **Upload & Scheduling Endpoints (`garminconnect`):**
     - `POST /workout-service/workout` (`api.upload_workout(payload)`) -> returns `workoutId`.
     - `POST /workout-service/schedule/{workout_id}` (`api.schedule_workout(workout_id, "YYYY-MM-DD")`) -> places the workout on the Garmin Calendar so the watch automatically prompts `"Do Workout"` on that date.

---

## ADR-002: Dynamic Garmin Gauge Screen Injection (Without Overriding Default Watch Layouts)
* **Problem:** When a workout step has `targetType = no.target` (`workoutTargetTypeId: 1`), Garmin Fenix/Forerunner watches render a plain step-timer/distance screen with **no semicircular gauge and no live pace/HR field**.
* **Mechanism:** Structured workouts never overwrite the user's custom `Run` data pages; instead, Garmin OS dynamically inserts a dedicated **Workout Gauge Screen** at the top of the page loop **only for steps that define a `targetType`** (`pace.zone` or `heart.rate.zone`).
* **Solution:**
  1. **Always-On Pace Gauge (`pace.zone`, `workoutTargetTypeId: 6`):**
     - **Warmup Steps:** Attach a non-intrusive easy range (`4:45-5:25/km` = `3.509` to `3.077 m/s`) so the Red/Green/Red Pace Gauge + Live Pace (`min/km`) appears automatically during warmup.
     - **Stride Steps (`20-30s`):** Use `3:30-4:05/km` (`4.762` to `4.082 m/s`), wide enough to absorb 3-5s of initial GPS acceleration lag while keeping the live gauge active.
  2. **Native HR Zone Gauge (`heart.rate.zone`, `workoutTargetTypeId: 4`, `zoneNumber: 1..5`):**
     - Passing `"zoneNumber": 2` (with `targetValueOne: None, targetValueTwo: None`) switches the Garmin Workout Screen to the **Zone 2 Heart Rate Gauge** tethered to the athlete's configured Garmin Running HR Zones.

---

## ADR-003: Crisp `6-7 sec/km` Single-Regime Pace Bands & Multi-Gear Terrain Race Pacers
* **Discovery:**
  1. Programming `1.00 km` workout steps across a 15K/21.1K race creates 15-21 transition chimes and screen resets.
  2. Programming wide `12-18 sec/km` pace bands (e.g., `3:58-4:12/km`) crosses two completely different metabolic regimes when an athlete's lactate threshold sits around `3:52-4:00/km`.
  3. Across city road races, Garmin GPS measures **`+0.6% to +1.5%` extra distance** from start-corral weaving and course tangents.
* **Standard:**
  - Group race pacers into **5-8 natural terrain macro-blocks** (`2-4 km` where grade is uniform; `1 km` only on isolated steep drops/walls).
  - Keep every step's `pace.zone` band strictly **`6-7 sec/km` wide** so each step corresponds to **one unmistakable physiological gear**.
  - Offset watch target bands **`2-3 sec/km` faster** than target official chip pace (e.g., `3:56-3:57/km` watch GPS pace to hit `<3:58.9/km` / `Sub-1:24:00` chip in a Half Marathon).

---

## ADR-004: Phone-Free Animated Strength Workouts (`sportTypeId: 5`)
* **Problem:** Opening YouTube or phone apps between gym sets to check exercise names, target reps, or form cues breaks focus and demotivates solo open-gym strength sessions.
* **Solution:**
  - Use Garmin's native `strength_training` workout type (`sportTypeId: 5`, `sportTypeKey: "strength_training"`, `displayOrder: 5`).
  - Wrap each exercise in a `RepeatGroupDTO` (`numberOfIterations: sets`) containing an active `interval` step (`endCondition`: `reps` `conditionTypeId: 10`, `weightValue` in `kg` with `unitId: 8, factor: 1000.0`, coaching cue in `description`) and a timed `rest` step (`conditionTypeId: 2`, `45-75s`).
  - Map every exercise to **verified Garmin 3D muscle-animation `category` + `exerciseName` pairs** (note: Garmin's API silently strips unrecognized `exerciseName` strings to `""` while returning HTTP 200; always verify returned `workoutSteps` after upload!):
    - `("CALF_RAISE", "SEATED_DUMBBELL_TOE_RAISE")`
    - `("CALF_RAISE", "SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE")`
    - `("LUNGE", "DUMBBELL_BULGARIAN_SPLIT_SQUAT")`
    - `("DEADLIFT", "SINGLE_LEG_ROMANIAN_DEADLIFT_WITH_DUMBBELL")`
    - `("DEADLIFT", "STRAIGHT_LEG_DEADLIFT")` *(use instead of `DUMBBELL_ROMANIAN_DEADLIFT`, which Garmin strips)*
    - `("SQUAT", "GOBLET_SQUAT")`
    - `("ROW", "ONE_ARM_BENT_OVER_ROW")`
    - `("SHOULDER_PRESS", "DUMBBELL_SHOULDER_PRESS")`
    - `("PLANK", "SIDE_PLANK")`
    - `("HIP_STABILITY", "DEAD_BUG")` *(use `HIP_STABILITY` category rather than `CORE`, which Garmin strips for `DEAD_BUG`)*

---

## ADR-005: Optical HR Sensor Artifacts vs. Verified Official Chip `VDOT`
* **Finding:** Wrist-only optical HR sensors (`Elevate v4/v5`) exhibit two systematic distortions in runners:
  1. **Race Cadence-Lock Inflation (`+5 to +8 bpm`):** At `180-186 spm` in carbon racing shoes, wrist optical HR can lock onto step cadence (`172-175 avg / 184-187 max`), inflating auto-detected `HRmax`.
  2. **Cool-Weather Easy Run Under-Reading (`-6 to -8 bpm`):** In `<12°C` weather, peripheral wrist vasoconstriction causes optical HR to read `118-128 bpm` during true `135-138 bpm` Zone 2 runs, artificially inflating Firstbeat/Garmin `VO₂max` estimates by `+2 to +3.5 mL/kg/min`.
* **Rule:** Always pair an external optical bicep armband (`Polar Verity Sense / OH1`) or chest strap for HR-zone runs and races, and anchor training paces to **verified official chip `VDOT`** (extracted from official race mat splits / Strava race result screenshots) rather than raw watch `VO₂max`.

---

## ADR-006: Bring Your Own Private Vault & Ecosystem Reuse
* **Strict Separation of Engine vs. Athlete Coaching:**
  1. **Public Engine (`dnovakovskiy/unpacer`):** Holds generic skills, CLI, and engineering ADRs (`docs/ARCHITECTURE_AND_DECISIONS.md`). Zero personal athlete data.
  2. **Local-Only OAuth Credentials (`$UNPACER_CRED_DIR`, default `~/.unpacer/credentials/`, `chmod 700`):** Stores `garmin_tokens.json` and `strava_tokens.json` (auto-refreshing via `POST https://www.strava.com/oauth/token` when within 5 minutes of expiry). Never synced to Git, iCloud, or Google Drive.
  3. **Personal Athlete Vault (`$UNPACER_VAULT_DIR`, standard name `<athlete>-running-<year>`):** Holds the athlete's Master Plan, Race Playbook, Athlete Coaching Log, telemetry cache, GPX routes, and visuals in one private backend chosen during onboarding: (A) Local / iCloud / Obsidian folder, (B) Private Google Drive + Docs, or (C) Separate private GitHub repo.
* **Open-Source Ecosystem Reuse:** Build directly on `cyberjunky/python-garminconnect` (`v0.3.2` with `curl-cffi` TLS impersonation) instead of writing a custom Garmin HTTP client, keeping `scripts/unpacer_cli.py` a thin, portable adapter for Final Surge workout presets, HR/pace gauge injection, and vault-aware exports.

---

## ADR-007: Phone-Free Guided Meditation & Breathwork on Garmin (`sportTypeId: 7`) and Apple Watch (`mindAndBody`)
* **Problem:** Using phone apps (Waking Up, Wim Hof Method, Insight Timer) before bed, after a run, or while sitting in a hotel lobby drags the athlete back into phone notifications and screens. Meanwhile, Garmin Connect's workout API supports 11 sport types (`running=1` through `mobility=11`) and does **not** expose `meditation` or `breathwork` as uploadable workout types.
* **Solution (`scripts/meditation_builder.py` + `scripts/unpacer_cli.py upload-meditation`):**
  1. **Garmin Yoga Workout Channel (`sportTypeId: 7`):**
     - Upload structured silent haptic-guided sessions under `sportTypeKey: "yoga"` with `category: None`, `exerciseName: None`, and `targetType: "no.target"`.
     - Every step transition fires a gentle wrist vibration plus a concise 1-line cue (`description`) on screen, with zero audio or phone required.
     - Yoga workouts avoid the 50-step limit imposed on Running workouts and support `RepeatGroupDTO` blocks cleanly for multi-round cadences (`box` 4-4-4-4, `4-7-8`, `coherence` 5-6) and `wim-hof` rounds.
  2. **Open-Ended Retention Holds (`lap.button`):**
     - For `wim-hof`, the exhale retention hold uses `endCondition: "lap.button"` (`conditionTypeId: 1`) so the watch counts upward cleanly until the runner presses `LAP` on the first urge to breathe, automatically logging exact retention durations per round, followed by a timed `15s` full-inhale recovery hold.
  3. **Everyday Non-WHM Pathways (`lobby-reset`, `waking-up`, `nsdr`, `custom`):**
     - `lobby-reset` gives a simple 1-press `10m` seated reset (settle -> slow 4s/6s nasal exhale -> open awareness -> quiet stillness -> gentle return) comparable in simplicity to Garmin's native `Breathwork` / `Meditation` activities while allowing custom durations and cues.
     - `waking-up` offers original haptic-phase templates (`open-awareness`, `breath`, `headless`, `body-scan`, `race-calm`), and `nsdr` offers a `12m` Non-Sleep Deep Rest downshift for post-long-run or travel recovery.
  4. **Cross-Platform Mirror (`--apple-out` / `--apple-only`):**
     - Any meditation preset exports directly to an Apple Watch `mindAndBody` `.workout` file so Apple Watch athletes get the same phone-free wrist vibration flow.
  5. **Future Audio Path (Captured in `ROADMAP.md`):**
     - Tier 2 (`build-meditation-audio`): AI-generated voice guidance with real silence blocks and soft chimes delivered via private RSS to Fenix 8 built-in speaker.
     - Tier 3 (Connect IQ SDK `9.3.0`, `Toybox.Audio`): Native `Unpacer Mind` watch app combining `Audio.Output` speaker cues, eyes-closed haptics, open retention HR/HRV/SpO2 biofeedback, and `Audio.Capture` 10s post-session voice notes.

---

## ADR-008: Native Apple Watch Support (Pure-Python WorkoutKit `.workout` Binary + Telemetry Read)
* **Problem:** Apple Watch runners do not have a Garmin Connect account, yet want the exact same Unpacer experience: telemetry audits, adaptive `X`-week plans, and one-press structured pace/HR workouts on their wrist without requiring an Apple Developer account or paid third-party app.
* **Solution (`scripts/apple_workout.py` + `scripts/unpacer_cli.py`):**
  1. **Zero-Dependency Native `.workout` Binary Encoder (`export-apple-workout`):**
     - Implements Apple's `WorkoutKit` binary protobuf `.workout` share envelope (`iOS 17-26` / `watchOS 10-26`, field layout verified against MIT-licensed `@bibixx/workoutkit@0.2.0`) in pure Python (`encode_workout_plan`, `save_apple_workout`, `garmin_workout_to_apple_plan`).
     - Maps Unpacer's `pace.zone` to Apple `SpeedRangeAlert` (`min` = slower speed, `max` = faster speed), `heart.rate.zone` to `HeartRateZoneAlert` / `HeartRateRangeAlert`, open `lap.button` warmups/cooldowns to `OpenGoal`, and `RepeatGroupDTO` to `IntervalBlock` iterations.
     - **Delivery:** Share the generated `.workout` file via AirDrop, iMessage, Telegram, WhatsApp, or Email to the athlete's iPhone -> tap file -> **Add to Workout** -> automatically appears in the native Apple Watch Workout app.
  2. **Two Telemetry Read Paths (Zero-Friction + Deep Biometrics):**
     - **Strava OAuth (`recent --source strava`, `shoes`):** Reads runs, splits, HR, and shoe rotation mileage automatically whenever the Apple Watch syncs to Strava.
     - **Streaming Apple Health Parser (`import-apple-health`):** Streams `export.zip` or `export.xml` (often `1-3 GB` uncompressed) using `xml.etree.ElementTree.iterparse` with immediate `elem.clear()` so memory stays flat, extracting runs, weekly rhythm, mindful sessions, resting HR, HRV SDNN, and VO2max into a compact summary inside the athlete's private vault.
  3. **Optional Calendar Auto-Sync (`push-intervals`):**
     - Formats workouts into Intervals.icu syntax and pushes them via Intervals.icu Basic API auth (`API_KEY` + athlete key) for Apple Watch athletes who use Watchletic or Intervals Companion for automatic watch calendar sync.

---

## ADR-009: Multi-Athlete Single-Instance Coaching & Low-Exposure Token Ingestion
* **Problem:** Coaches or runners helping a friend want to manage multiple athletes (for example, one Garmin runner and one Apple Watch friend) from a single Unpacer agent instance, while minimizing the risk of credentials ever landing in a Git repository, chat transcript, or leftover staging file.
* **Solution (`scripts/unpacer_cli.py`):**
  1. **Isolated Per-Athlete Registry (`~/.unpacer/athletes.json`, `chmod 600`):**
     - `athlete add <slug> --platform garmin|apple_watch --vault-dir <path>` registers each athlete with strict slug validation (`^[a-z0-9][a-z0-9_-]{0,31}$`) to block path traversal.
     - Every CLI command accepts `--athlete <slug>` (before or after the subcommand), resolving isolated credentials at `~/.unpacer/credentials/<slug>/` (`chmod 700`, files `chmod 600`) and an isolated private vault at `<slug>-running-<year>`, while remaining backward-compatible with legacy single-athlete `~/.unpacer/credentials/` layouts.
  2. **Hardened Token Ingestion (`ingest-token` & `auth-strava --auth-url-only`):**
     - **Git-Repo Refusal Guard (`assert_outside_git_repo`):** CLI refuses to write credentials if `$UNPACER_CRED_DIR` or any credential path lies inside a `.git` repository.
     - **Atomic `0600` Writes & Password Stripping:** `ingest-token` validates JSON, strips any stray `password` / `passwd` / `pass` keys before saving, writes via temp file + `os.chmod(0o600)` + atomic `os.replace`, and optionally overwrites + unlinks (`shred_file`) temporary upload/staging files immediately.
     - **Zero-Secret Friend Strava Handoff:** One shared Strava API app (`~/.unpacer/credentials/_strava_app.json`) lets the coach run `auth-strava --athlete <friend> --auth-url-only`, send the friend a standard Strava OAuth authorize link (friend never sees client secret and never shares a password), and paste back the short-lived one-time redirect `code`.
  3. **Automated Security Audit (`doctor --repo-dir . --install-git-hook`):**
     - Checks directory (`0700`) and token (`0600`) permissions across all athletes, verifies no credential dir overlaps a Git repo, scans tracked/untracked workspace files for accidental token/export/`.enc` leaks, and can install a lightweight local `.git/hooks/pre-commit` blocker.
  4. **Split-Custody Encrypted Token Sync for Ephemeral Cloud VMs (`vault-seal` / `vault-unseal`):**
     - Encrypts all local OAuth token JSONs (strictly stripping any password keys) using OpenSSL `AES-256-CBC` (`PBKDF2`, `200,000` iterations, random salt) + `HMAC-SHA256` (Encrypt-then-MAC) keyed by `$UNPACER_VAULT_KEY`, outputting an opaque `unpacer_tokens.enc` blob outside any Git repo.
     - Storing the ciphertext in the runner's private Drive/iCloud vault and `$UNPACER_VAULT_KEY` exclusively in the AI agent's secret manager eliminates plaintext passwords everywhere, survives ephemeral VM resets cleanly, and prevents compromise from either storage system alone.

