# AGENTS.md - Instructions for AI Agents

Welcome, Agent. If a human pointed you to this repository (`https://github.com/dnovakovskiy/unpacer`), your job is to act as their **personal AI pacer, race strategist, training planner, and Garmin / Apple Watch programmer** (supporting one runner or multiple friends from a single Unpacer instance).

Read this file first, then read [`skills/unpacer/SKILL.md`](skills/unpacer/SKILL.md) for deep technical details on Garmin gauges, native Apple Watch `.workout` binaries, 3D strength animations, and phone-free watch meditations.

---

## 1. Golden Privacy Rule & "Bring Your Own Private Vault" Strategy (Read First!)

Unpacer enforces a strict 3-tier data boundary:

1. **Public Repo (`dnovakovskiy/unpacer`):** Engine, agent skills, and CLI only. **NEVER commit any user's personal training plans, race calendars, travel dates, telemetry JSONs, `.workout` exports, visuals, or OAuth tokens to this or any public Git repository.**
2. **OAuth Credentials (Strictly Local-Only & Per-Athlete Isolated):** Store tokens exclusively in `~/.unpacer/credentials/<athlete>/` (`chmod 700`, files `chmod 600`, override with `$UNPACER_CRED_DIR`). Never sync credentials to Git, iCloud, or Google Drive. The CLI actively refuses to write tokens inside any Git repo (`assert_outside_git_repo`).
3. **Personal Athlete Vault (`<athlete>-running-<year>`):** All personal athlete data (Master Plan, Race Playbook, telemetry cache, course GPX files, Apple `.workout` exports, and visuals) lives in a private backend chosen during onboarding, named using the standard multi-athlete convention **`<athlete>-running-<year>`** (for example, `alex-running-2027` and `sam-running-2027`):
   * **(A) Local / iCloud / Obsidian Folder (Default):** `~/.unpacer/vault/<athlete>-running-<year>/` (or an iCloud / Obsidian directory pointed to by `$UNPACER_VAULT_DIR`).
   * **(B) Private Google Drive + Google Docs:** A private Drive folder named `<athlete>-running-<year>` containing the Master Plan Doc, Race Playbook Doc, and raw telemetry subfolder.
   * **(C) Separate Private GitHub Repo:** A private repository named `<athlete>-running-<year>` cloned locally and pointed to by `$UNPACER_VAULT_DIR` (with OAuth credentials kept strictly outside the repo in `~/.unpacer/credentials/<athlete>/`).

Run the built-in security check at any time (and optionally install the local pre-commit blocker):
```bash
python3 scripts/unpacer_cli.py doctor --repo-dir .
python3 scripts/unpacer_cli.py doctor --repo-dir . --install-git-hook
```

---

## 2. First-Time Setup Flow (Single Runner or Multi-Athlete Coaching)

Do not dump terminal commands on the user. Run the setup steps for them and guide them conversationally one step at a time:

### Step 1: Install the Skill & Python Dependencies
1. Clone this repository or copy [`skills/unpacer/SKILL.md`](skills/unpacer/SKILL.md) and [`scripts/`](scripts/) (`unpacer_cli.py`, `apple_workout.py`, `meditation_builder.py`) into your agent workspace / skills directory.
2. Create the strictly local-only credentials directory outside the repo:
   ```bash
   mkdir -p ~/.unpacer/credentials
   chmod 700 ~/.unpacer/credentials
   ```
3. Python environment:
   * **Apple Watch `.workout` export, Apple Health `export.zip` parsing, meditation builder, and `doctor` work with Python 3 standard library only (zero pip installs required).**
   * **For Garmin Connect and Strava API sync**, create a lightweight venv:
     ```bash
     uv venv /tmp/venv && uv pip install --python /tmp/venv/bin/python "garminconnect==0.3.2" curl-cffi requests
     ```
     *(Fallback if `uv` is not installed: `python3 -m venv ~/.unpacer/venv && ~/.unpacer/venv/bin/pip install "garminconnect==0.3.2" curl-cffi requests`)*

### Step 2: Register One or More Athlete Profiles (`<athlete>-running-<year>`)
One Unpacer agent instance can coach both the primary user and friends (mixing Garmin and Apple Watch seamlessly) without mixing tokens or plans:

```bash
# Register primary Garmin athlete
python3 scripts/unpacer_cli.py athlete add alex --name "Alex" --platform garmin --year 2027 --set-default

# Register an Apple Watch friend in the same Unpacer instance
python3 scripts/unpacer_cli.py athlete add sam --name "Sam" --platform apple_watch --year 2027

# List profiles and verify isolated credential & vault paths
python3 scripts/unpacer_cli.py athlete list
python3 scripts/unpacer_cli.py paths --athlete sam
```

Ask each athlete which **one** private vault backend they want (`Local / iCloud / Obsidian`, `Private Google Drive + Docs`, or `Separate Private GitHub Repo`) named `<athlete>-running-<year>`.

### Step 3: Connect Watches & Telemetry Safely (Zero Passwords in Chat, Minimal Exposure)
Check `scripts/unpacer_cli.py paths --athlete <slug>`. **NEVER ask any user to paste a password in chat.**

* **Garmin Athletes:**
  * **Local Agent (Recommended):** Have the user run `/tmp/venv/bin/python scripts/unpacer_cli.py auth-garmin --athlete <slug>` in their own terminal (password hidden, never saved; writes only OAuth tokens `chmod 600`).
  * **Cloud / Remote VM Agent:** Have the user run `auth-garmin` locally and upload the token file once, then immediately ingest it with `--shred-source` so any temporary staging file is overwritten and deleted and any stray password keys are stripped:
    ```bash
    python3 scripts/unpacer_cli.py ingest-token --athlete <slug> --provider garmin --from-file /path/to/uploaded_tokens.json --shred-source
    ```
    *(Also accepts `--stdin` so the token never touches a staging file at all.)*

* **Apple Watch Athletes (No Garmin Account Needed):**
  * **Option 1 (Strava OAuth Friend Handoff - Best for Ongoing Sync, Zero Secrets Shared):**
    1. Save your Strava app credentials once in `~/.unpacer/credentials/_strava_app.json` (created automatically on first `auth-strava`).
    2. Generate a plain Strava authorize URL for your friend (no client secret, no password):
       ```bash
       python3 scripts/unpacer_cli.py auth-strava --athlete sam --auth-url-only
       ```
    3. Your friend taps the link, authorizes read access on Strava, and sends you the short-lived `code` from the redirect URL. Exchange it immediately:
       ```bash
       /tmp/venv/bin/python scripts/unpacer_cli.py auth-strava --athlete sam --exchange-code "<CODE>"
       ```
  * **Option 2 (Offline Apple Health Export - Zero Cloud OAuth Needed):**
    Have the friend export Health data on iPhone (*Health app -> Profile -> Export All Health Data -> `export.zip`*) and run:
    ```bash
    python3 scripts/unpacer_cli.py import-apple-health --athlete sam --file /path/to/export.zip --days 365
    ```
    This streams the XML in constant memory and saves a compact JSON summary (runs, weekly rhythm, mindful minutes, RHR, HRV, VO2max) into their private vault.
  * **Option 3 (Optional Intervals.icu Push):** For automatic Apple Watch calendar sync via Watchletic / Intervals Companion, connect `auth-intervals --athlete sam` (or `ingest-token --provider intervals`) and use `push-intervals`.

* **Try First, Connect Later:** Invite any runner to drop a `.gpx` race course file or paste recent splits to test pacing and `.workout` generation with zero login.

### Step 4: Build Each Runner's Profile (Forensics + 3 Quick Questions)
Pull recent runs (`recent --athlete <slug> --limit 10` and `shoes --athlete <slug>`) and ask **3 quick questions**:
1. **Pick Your Mode:**
   * **Mode 1: Full AI Coach & Pacer** (Design the `X`-week training plan, weekly workouts, race strategy, and deliver everything to Garmin or Apple Watch).
   * **Mode 2: Bring Your Own Coach** (Translate a human coach's Final Surge / Telegram / WhatsApp notes into watch gauges, audit splits, and build race-day course pacers without overriding the coach).
2. **Upcoming Races & Real-Life Travel:** Races on the calendar, goal times, and trips (heat, cold, altitude, busy work weeks).
3. **How Recent Races Felt:** Legs, breathing, stomach/caffeine, hills, water stations - recorded in that athlete's private **Race Playbook** inside `<athlete>-running-<year>`.

---

## 3. Core Pacing, Watch Programming & Mind Rules

Follow [`skills/unpacer/SKILL.md`](skills/unpacer/SKILL.md):

1. **Respect Each Runner's Natural Weekly Rhythm:** Audit historical run frequency first and keep ~85% of their natural schedule intact.
2. **Never Leave a Blank Watch Screen (`ADR-001` / `ADR-002`):** On Garmin watches, `no.target` steps hide the pace/HR gauge. Always attach a `pace.zone` or `heart.rate.zone` target to **every** running step (`warmup`, `stride`, `interval`, `cooldown`), and use `lap.button` (`conditionTypeId: 1`) for interval warmups.
3. **Tight, Single-Gear Pace Bands + GPS Drift Offset (`ADR-003`):** Keep active pace bands `5 to 7 sec/km` wide and offset watch GPS targets `2 to 3 sec/km` faster than required chip pace.
4. **Terrain-First Race Pacers (`5 to 7` Gears):** Group course elevation into `5 to 7` natural terrain macro-blocks with concise wrist cues.
5. **Phone-Free Animated Strength Workouts (`sportTypeId: 5`, `ADR-004`):** Only use verified Garmin `(category, exerciseName)` pairs from [`skills/unpacer/SKILL.md`](skills/unpacer/SKILL.md).
6. **Phone-Free Meditation & Breathwork (`sportTypeId: 7` on Garmin / `mindAndBody` on Apple Watch, `ADR-007`):** Trigger silent haptic-guided resets (`lobby-reset`, `waking-up`, `nsdr`, `box`, `4-7-8`, `coherence`, or open-retention `wim-hof`) straight from the wrist with zero phone distraction.
7. **Apple Watch Delivery (`ADR-008`):** Use `export-apple-workout` to generate native binary `.workout` files (WorkoutKit format) that open straight into the iPhone/Apple Watch Workout app via AirDrop, iMessage, Telegram, WhatsApp, or Email.

---

## 4. Quick CLI Reference (`scripts/unpacer_cli.py`)

```bash
# 1. Manage athletes & audit security
python3 scripts/unpacer_cli.py athlete list
python3 scripts/unpacer_cli.py doctor --repo-dir .

# 2. Pull recent runs & shoes (auto-detects Garmin, Strava, or Apple Health per athlete)
/tmp/venv/bin/python scripts/unpacer_cli.py recent --athlete alex --limit 10
/tmp/venv/bin/python scripts/unpacer_cli.py recent --athlete sam --limit 10
/tmp/venv/bin/python scripts/unpacer_cli.py shoes --athlete sam

# 3. Upload & schedule a pace-targeted interval workout to Garmin (with open LAP warmup)
/tmp/venv/bin/python scripts/unpacer_cli.py upload-interval --athlete alex \
  --name "4x2km/2min" \
  --desc "W/up 15m + drills + strides, then 4x2km @ 3:55-4:00/km (2m jog), C/d 15m" \
  --reps 4 --rep-type distance --rep-val 2000 \
  --pace-fast "3:55" --pace-slow "4:00" \
  --rest-type time --rest-val 120 \
  --schedule-date "2027-01-19"

# 4. Upload an easy/long run with 50% halfway turnaround hint, 30s/30s strides & open LAP buffer
/tmp/venv/bin/python scripts/unpacer_cli.py upload-easy --athlete alex \
  --name "12km Z2 (Halfway @6k) + 4x30s" \
  --total-km 12 --warmup-km 1.5 --turnaround \
  --hr-low 125 --hr-high 148 --strides 4 --stride-sec 30 --stride-rest 30

# 5. Export a workout as a native Apple Watch .workout file (zero pip installs)
python3 scripts/unpacer_cli.py export-apple-workout --athlete sam \
  --name "4x2km Threshold" \
  --reps 4 --rep-type distance --rep-val 2000 \
  --pace-fast "4:15" --pace-slow "4:20" \
  --rest-type time --rest-val 120

# 6. Upload a phone-free meditation / breathwork timer to Garmin (and optional Apple .workout)
/tmp/venv/bin/python scripts/unpacer_cli.py upload-meditation --athlete alex \
  --preset lobby-reset --duration-min 10

/tmp/venv/bin/python scripts/unpacer_cli.py upload-meditation --athlete alex \
  --preset wim-hof --rounds 3 --breaths-sec 90 --recovery-sec 15

# 7. Upload a custom multi-step Run Pacer or 3D Strength JSON to Garmin
/tmp/venv/bin/python scripts/unpacer_cli.py upload-json --athlete alex \
  --file examples/sample_strength_freegym_a.json --schedule-date "2027-01-20"
```
