# Unpacer: Roadmap & Backlog

Built through real training blocks, travel weeks, and races (`2026 to 2027`).

---

## Live Now (`v0.2`)

- [x] **Plan `X` Weeks Ahead:** Builds your rolling plan from (1) Garmin/Strava/Apple Health history, (2) race + travel calendar, and (3) how recent races actually felt.
- [x] **One-Press Running Workouts (Garmin + Apple Watch):** Open `LAP` warmups + automatic Pace or Heart Rate Zone gauges on Garmin, plus zero-dependency native Apple Watch `.workout` binary export (`WorkoutKit`, no Apple Developer account needed) and optional Intervals.icu push.
- [x] **Multi-Gear Race Pacers:** Terrain-split race workouts (`5 to 7` gears) with `+2 to +3 sec/km` GPS drift built in.
- [x] **Phone-Free Gym on the Wrist:** Animated Garmin Strength workouts (`Free-Gym A`, `Free-Gym B`, `8m Soleus Finisher`) with reps, `kg`, and auto-rest timers.
- [x] **Phone-Free Guided Meditation & Breathwork (`upload-meditation`):** Silent haptic-guided watch sessions on Garmin (`sportTypeId: 7` Yoga mode) and Apple Watch (`mindAndBody`) with zero phone distraction: everyday `lobby-reset`, Waking Up inspired mindfulness (`open-awareness`, `breath`, `headless`, `body-scan`, `race-calm`), `nsdr`, `box`/`4-7-8`/`coherence` breath cadences, and open-retention `wim-hof` (`lap.button` hold timer).
- [x] **Multi-Athlete Single-Instance Coaching & Hardened Token Security:** Manage multiple runners (Garmin and Apple Watch) from one Unpacer agent using `--athlete <slug>` with isolated credentials (`~/.unpacer/credentials/<slug>/`) and vaults (`<slug>-running-<year>`), zero-secret Strava friend handoff (`auth-strava --auth-url-only`), safe `ingest-token` (strips password keys, atomic `0600`, auto-shreds staging file), git-repo refusal guards, and `doctor --install-git-hook`.
- [x] **Race-Photo & Shoe Forensics:** Chip-vs-watch split audits from Strava photos, `VDOT` vs. `VO2max` checks, shoe mileage tracking, and Apple Health `export.zip`/`export.xml` streaming analytics.
- [x] **Bring Your Own Private Vault & Zero-Password-in-Chat Auth:** Strict 3-tier privacy boundary (`<athlete>-running-<year>` vault via Local/iCloud/Obsidian, Google Drive, or private GitHub repo) + local masked `auth-garmin` and `auth-strava` OAuth setup.

---

## Next Up (`Backlog`)

### P0: Faster Weekly Flow
- [ ] **Rolling `X`-Week Watch Sync (`plan-weeks`):** Plan `X` weeks in your Master Plan, while auto-pushing only the next `1 to 2` weeks to your watch calendar so travel edits stay effortless.
- [ ] **Paste Coach Text -> Watch Workout (`parse-workout`):** Turn any Telegram, WhatsApp, or Final Surge text note (`"WU 20m, 3k-2k-1k-3k @ HMP, CD 15m"`) into a one-press Garmin or Apple Watch workout in one step.
- [ ] **Full Garmin 3D Exercise Catalog:** Auto-map any gym exercise to its exact Garmin 3D wrist animation.

### P1: Closed-Loop Coaching & Unpacer Web
- [ ] **Unpacer Web / Google AI Studio Build ("Unpacer Studio"):** Lightweight, zero-login web front door hosted on Google AI Studio Build / Cloud Run where any runner can drop a `.gpx` race course (or paste coach text) to generate a multi-gear course pacer, visual race-morning briefing card, and downloadable `.workout` (Apple Watch) / Garmin JSON file, with optional Strava OAuth sign-in later.
- [ ] **30-Second Post-Run Check-In (`debrief`):** Combine 3 quick feel notes (*legs*, *stomach/caffeine*, *breathing*) with your `1 km` splits to tune the next `X` weeks and update your *Race Playbook*.
- [ ] **Auto Weight Progression (`sync-strength`):** Read completed reps/`kg` from your watch and bump next week's gym targets automatically.
- [ ] **Any `.gpx` Course -> Race Pacer (`build-race-pacer`):** Drop in a race `.gpx` + goal time (*Half Marathon `1:24:00`*, *Marathon `2:59:00`*, *Hilly 15K `59:45`*) to get a multi-gear watch workout + morning race card.

### P2: Voice-Guided Watch Apps & Multi-Sport Ecosystem
- [ ] **AI Guided Meditation Audio + Private RSS (`build-meditation-audio`):** Generate custom spoken meditation scripts (Waking Up style, NSDR, pre-race calm) via LLM + TTS with real silence blocks and soft singing-bowl chimes, packaged as a private RSS feed so Garmin Fenix 8 / Forerunner watches auto-sync episodes for phone-free speaker/earbud playback paired with native Garmin `Meditation`.
- [ ] **Custom Connect IQ Watch App (`Unpacer Mind`, SDK `9.3.0` `Toybox.Audio`):** Native Garmin app using `Audio.Output` (speaker cues) + eyes-closed distinct haptic patterns + open Wim Hof retention timer with live HR/HRV/SpO2 biofeedback + `Audio.Capture` (10s wrist voice notes right after a run or meditation, synced to [`undiary`](https://github.com/dnovakovskiy/undiary)).
- [ ] **5-Minute Friend Setup (`unpacer init`):** Single guided command to register an athlete, connect Garmin/Strava/Apple Health, audit `1 to 3` years of runs, and generate a personal runner profile + first `X`-week plan.
- [ ] **`undiary` Connector:** Pull coach messages and post-race voice notes straight from [`undiary`](https://github.com/dnovakovskiy/undiary).
- [ ] **Multi-Sport Cycling + Tendon Guardrail:** Track big summer cycling/bikepacking weeks (`150 to 250+ km/wk`) alongside mandatory `2 to 3` short easy runs/week to protect Achilles stiffness.
