# Unpacer

![Unpacer: Believe in the Pace Gauge](assets/hero_pixel_art.jpg)

**Stop staring at a blank watch or chasing a pace balloon.**
**`unpacer` is your personal AI pacer, race strategist, and training planner on your wrist.**

Most runners either guess their splits on the fly, stare at a tiny note scribbled on their hand, or burn out chasing a crowded race pacer up a hill.

`unpacer` is a pack of pacing and training skills you plug into the AI assistant you already use (Antigravity, Claude, Gemini, Cursor). It turns your watch into a smart pacer that knows your fitness, knows every hill on the course, and guides you through every kilometer and gym set.

**How it works (in 10 seconds):**
1. **Knows your true pace:** Reads your Garmin, Strava, or Apple Health history + official race chip splits.
2. **Listens to you:** Takes your goal races, travel calendar, and how your last race actually felt.
3. **Plans `X` weeks ahead:** Builds (or adapts) your running, gym, and recovery plan around real life - for yourself or friends you coach from one Unpacer instance.
4. **Paces every workout on your wrist:** Pushes intervals, easy runs, 3D-animated gym sets, and silent haptic meditations to Garmin or exports native `.workout` files for Apple Watch.
5. **Paces race day:** Analyzes the course elevation, gives you a visual race-morning briefing in chat, and loads hill-by-hill pace gauges + text hints onto your watch.

---

## Two Ways to Use It

![Pick Your Mode: Full AI Coach & Pacer vs. Bring Your Own Coach](assets/pick_your_mode.svg)

---

## What It Looks Like in Action

### 1. Plans `X` Weeks Ahead Around Your Real Life
Builds your next `4`, `12`, or `28` weeks from your watch history *(Garmin, Strava, and Apple Watch / Apple Health)*, your race calendar, and how recent races felt. Taking a winter ski or cold-exposure trip, flying somewhere with `28°C` tropical heat, and fitting in a tune-up Half before your goal race? Your plan adapts in seconds:

![17-Week Adaptive Plan Example](assets/x_weeks_plan_preview.svg)

* **Keeps your natural weekly rhythm:** If your history shows you run best on `4 days a week` with Mondays off, it keeps that shape and upgrades your key workouts and every second Sunday long run.
* **Remembers how races felt:** Tell it *"my chest felt redlined on the Km 5 hill after two coffees + energy drink"* or *"I lost 90 seconds at crowded water stations"*. It saves the lesson in your **Race Playbook** and fixes your next block.

---

### 2. Paces Every Run on Your Wrist (Garmin & Apple Watch)
No more calculating splits in your head at `3:57/km`. Every workout step automatically opens Garmin's green/red pace or Heart Rate gauge on your watch, or exports as a native Apple Watch `.workout` binary (`WorkoutKit`, zero Apple Developer account required):

![Garmin Watch Pace and HR Zone Gauges](assets/garmin_run_gauges.svg)

* **Open Warmup on `LAP`:** Jog, do drills, and run strides at your own pace. Press `LAP` when you are ready to launch Rep 1.
* **Tight, Single-Gear Pace Windows:** Uses crisp `5 to 6 sec/km` bands, already adjusted `+2 to +3 sec/km` for city GPS corner drift so your watch pace actually hits your official chip goal.
* **Hot Weather Switch:** Automatically switches from pace targets to **Heart Rate Zone gauges (`Zone 1 to 5`)** when you travel somewhere hot (`28°C`) or high-altitude.
* **Native Apple Watch `.workout` Delivery:** Share the exported `.workout` file via AirDrop, iMessage, Telegram, WhatsApp, or Email to an iPhone -> tap file -> **Add to Workout** -> shows up directly in the Apple Watch Workout app (or push via Intervals.icu for automatic Watchletic / Intervals Companion calendar sync).

---

### 3. Pre-Race Briefing & Hill-by-Hill Course Pacer
Human race pacers run even effort or even splits poorly on hills. Before race day, `unpacer` analyzes the course elevation, wind, and start-corral logistics. You get **visual briefing cards in chat** plus a **multi-gear pacer on your watch** that shifts target pace automatically as the hills change:

![Hilly Race Course Pacer & Elevation Splits](assets/race_course_7gear_pacer.svg)

| Pacer Gear | Course Section | Watch Pace Band | Split Target | Text Hint on Your Watch & Race Briefing |
| :--- | :--- | :--- | :--- | :--- |
| **1. Start** | **Km 1 to 2** | **`4:01 - 4:07/km`** | `8:08` @ 2K | **Hold back (`+12m`):** Don't weave in the crowd; stay `4:01/km` or slower. |
| **2. Climb** | **Km 3 to 5** | **`4:04 - 4:10/km`** | `20:29` @ 5K | **Big Hill (`+50m`):** Shorten stride, cap Heart Rate at `167 bpm`. |
| **3. Rollers** | **Km 6 to 9** | **`3:57 - 4:03/km`** | `36:29` @ 9K | **Rolling Hills:** Settle smoothly into `4:00/km` rhythm. |
| **4. Drop** | **Km 10** | **`3:46 - 3:52/km`** | `40:18` @ 10K | **Steep Downhill (`-22m`):** Lean from ankles, let gravity give you free speed. |
| **5. Wall** | **Km 11** | **`4:06 - 4:13/km`** | `44:27` @ 11K | **Final Climb (`+21m`):** Stay patient for 4 minutes before the fast finish. |
| **6. Fast** | **Km 12 to 13** | **`3:50 - 3:56/km`** | `52:13` @ 13K | **Catch Tailwind (`-18m`):** Crest the hill and open up into the `3:50s`. |
| **7. Kick** | **Km 14 to Finish** | **`3:39 - 3:46/km`** | **`59:48` Chip** | **Flying Finish (`-35m`):** Empty the tank; hit `STOP` on the finish mat! |

---

### 4. Phone-Free Gym & Guided Meditation on Your Wrist
Opening your phone between gym sets or while winding down in a hotel lobby drags you right back into notifications. `unpacer` puts both on your watch:

![Phone-Free Gym Loop on Your Watch](assets/garmin_strength_wrist_loop.svg)

* **Animated Runner Strength (`Free-Gym A/B`, `Soleus Finisher`):** Native 3D Garmin animations, sets x reps, `kg` targets, and automatic rest countdowns.
* **Silent Haptic Meditation & Breathwork (`upload-meditation`):** Trigger 1-button wrist vibrations straight from Garmin (Yoga mode) or Apple Watch (`mindAndBody`) with zero phone or earbuds:
  * **Everyday Reset (`lobby-reset`):** Simple `10m` seated downshift (settle -> 4s/6s exhale -> open awareness -> quiet stillness -> gentle return).
  * **Mindfulness (`waking-up` & `nsdr`):** Non-dual / Vipassana haptic-phase sessions (`open-awareness`, `breath`, `headless`, `body-scan`, `race-calm`) and `12m` Non-Sleep Deep Rest.
  * **Breathwork (`wim-hof`, `box`, `4-7-8`, `coherence`):** Open `LAP`-button Wim Hof exhale retention holds (auto-logging exact hold times per round) plus timed cadence rounds.

---

## Privacy, Multi-Athlete Coaching & Data Safety

`unpacer` lets you coach **yourself and friends** (mixing Garmin and Apple Watch) from one agent instance while keeping credentials and personal data strictly isolated:

* **Public repo (`dnovakovskiy/unpacer`):** Engine, agent skills, and CLI only. Zero personal data.
* **Per-athlete local credentials (`~/.unpacer/credentials/<athlete>/`, `chmod 700`):** Isolated per runner, strictly outside any Git repo (the CLI refuses to write credentials inside a Git working tree). Includes `ingest-token` (strips stray password keys, atomic `0600` write, auto-shreds staging files), zero-secret Strava friend handoff (`auth-strava --auth-url-only`), and `doctor --install-git-hook` to scan for accidental leaks.
* **Personal athlete vaults (`<athlete>-running-<year>`):** Each runner's Master Plan, Race Playbook, telemetry cache, `.workout` exports, and visuals live in **one private backend** chosen during onboarding:
  * **(A) Local / iCloud / Obsidian folder:** `~/.unpacer/vault/<athlete>-running-<year>/` (or any custom path via `UNPACER_VAULT_DIR`).
  * **(B) Private Google Drive + Docs:** A private `<athlete>-running-<year>` folder in Drive.
  * **(C) Separate private GitHub repo:** A private `<athlete>-running-<year>` repository (with OAuth tokens kept strictly local outside the repo).

---

## How to Install & Start (No Coding Required)

You don't need to install software or edit config files yourself. Your AI assistant ([`AGENTS.md`](AGENTS.md)) sets everything up for you.

### 1. Copy-Paste This to Your AI Agent (Antigravity, Claude Code, Cursor, Codex)
```text
Read https://github.com/dnovakovskiy/unpacer (start with AGENTS.md), install the unpacer skill for me, help me pick my private vault backend, connect my Garmin / Apple Watch / Strava accounts safely without putting passwords in chat, and build my runner profile from my past workouts.
```

### 2. What Your Agent Will Do Automatically
1. **Sets up your private vault (and optional friend profiles):** Registers your athlete profile (`--athlete <slug>`) and private `<athlete>-running-<year>` backend.
2. **Connects watches safely:** Guides you through local `auth-garmin`, zero-secret Strava OAuth handoff (`auth-strava --auth-url-only`), or offline Apple Health `export.zip` import (`import-apple-health`) with `doctor` verification.
3. **Reads your running history:** Checks recent runs, race chip times, shoes, RHR/HRV trends, and natural weekly rhythm.
4. **Asks 3 quick questions:** Mode (`Full AI Coach` vs `Bring Your Own Coach`), upcoming races & trips, and how recent races felt.

### 3. Things You Can Just Say to Your Agent Afterward
* *"Plan my next 12 weeks for a Sub-1:25 Half Marathon in March. I have a 1-week ski trip in January and a 10K tune-up in February."*
* *"My friend uses an Apple Watch. Add him to my Unpacer setup, pull his runs via Strava or Apple Health, and export Tuesday's `4x2km` intervals as an Apple `.workout` file I can send him on Telegram."*
* *"Put a simple 10-minute silent hotel-lobby meditation reset and a 3-round Wim Hof breathwork timer on my Garmin watch."*
* *"Here is the course map for Sunday's 15K race. Give me a race-morning visual briefing and load a hill-by-hill pacer onto my watch."*
* *"Load two 40-minute phone-free runner strength workouts onto my Garmin watch."*

---

## What Else Is Inside

* **[AGENTS.md](AGENTS.md)** - Step-by-step setup, multi-athlete onboarding, and security rules for your AI agent.
* **[ROADMAP.md](ROADMAP.md)** - What is live in `v0.2` vs. what is next (Unpacer Web / AI Studio Build, AI meditation audio via private RSS, Connect IQ `Unpacer Mind` app).
* **[docs/ARCHITECTURE_AND_DECISIONS.md](docs/ARCHITECTURE_AND_DECISIONS.md)** - Engineering ADRs (`ADR-001` through `ADR-009`: Garmin gauges, WorkoutKit `.workout` binary spec, multi-athlete security, watch meditations).
* **[examples/](examples/)** - Interactive watch simulator and sample payloads ([Watch Gym Simulator](examples/fenix8_strength_simulator.html), [Strength JSON](examples/sample_strength_freegym_a.json), [Lobby Reset Meditation JSON](examples/sample_meditation_lobby_reset.json), [Wim Hof Meditation JSON](examples/sample_meditation_wim_hof.json)).
* **[skills/unpacer/SKILL.md](skills/unpacer/SKILL.md)** & **[scripts/](scripts/)** - The skill pack, CLI (`unpacer_cli.py`), pure-Python Apple Watch encoder & HealthKit parser (`apple_workout.py`), and meditation builder (`meditation_builder.py`).

---

## Part of the `"Un-"` Series
* **[`undiary`](https://github.com/dnovakovskiy/undiary):** Turns years of your Telegram chats and voice notes into personal memory for your AI.
* **[`uncounter`](https://github.com/dnovakovskiy/uncounter):** Car rental agent for people who hate rental counters.
