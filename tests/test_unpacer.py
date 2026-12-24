#!/usr/bin/env python3
"""Zero-dependency unit tests for Unpacer CLI, Apple Watch .workout encoder, Meditation builder, and Security guardrails."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
sys.path.insert(0, SCRIPTS_DIR)

import apple_workout  # noqa: E402
import meditation_builder  # noqa: E402
import unpacer_cli  # noqa: E402


class TestMeditationBuilder(unittest.TestCase):
    def test_lobby_reset_structure(self):
        w = meditation_builder.build_lobby_reset_workout(duration_min=10)
        self.assertEqual(w["sportType"]["sportTypeId"], 7)
        self.assertEqual(w["sportType"]["sportTypeKey"], "yoga")
        steps = w["workoutSegments"][0]["workoutSteps"]
        self.assertEqual(len(steps), 5)
        self.assertEqual(sum(s["endConditionValue"] for s in steps), 600.0)
        for s in steps:
            self.assertIsNone(s["category"])
            self.assertIsNone(s["exerciseName"])
            self.assertTrue(len(s["description"]) > 10)

    def test_anchor_preset(self):
        w = meditation_builder.build_anchor_workout(duration_min=10, interval_sec=120)
        steps = w["workoutSegments"][0]["workoutSteps"]
        self.assertEqual(steps[0]["type"], "RepeatGroupDTO")
        self.assertEqual(steps[0]["numberOfIterations"], 5)
        self.assertEqual(steps[0]["workoutSteps"][0]["endConditionValue"], 120.0)
        self.assertEqual(steps[1]["stepType"]["stepTypeKey"], "cooldown")

    def test_waking_up_styles(self):
        for style in ("open-awareness", "breath", "headless", "body-scan", "race-calm"):
            w = meditation_builder.build_waking_up_style_workout(duration_min=15, style=style)
            steps = w["workoutSegments"][0]["workoutSteps"]
            self.assertEqual(sum(s["endConditionValue"] for s in steps), 900.0)

    def test_wim_hof_open_retention_lap_button(self):
        w = meditation_builder.build_wim_hof_workout(rounds=3, breaths_sec=90, recovery_sec=15)
        steps = w["workoutSegments"][0]["workoutSteps"]
        self.assertEqual(steps[0]["endCondition"]["conditionTypeKey"], "lap.button")
        rep = steps[1]
        self.assertEqual(rep["type"], "RepeatGroupDTO")
        self.assertEqual(rep["numberOfIterations"], 3)
        child = rep["workoutSteps"]
        self.assertEqual(child[0]["endCondition"]["conditionTypeKey"], "time")
        self.assertEqual(child[0]["endConditionValue"], 90.0)
        # Retention hold must be open-ended on LAP
        self.assertEqual(child[1]["endCondition"]["conditionTypeKey"], "lap.button")
        self.assertIsNone(child[1]["endConditionValue"])
        # Recovery inhale hold must be timed 15s
        self.assertEqual(child[2]["endConditionValue"], 15.0)

    def test_breath_cadence_and_custom_steps(self):
        box = meditation_builder.build_breath_cadence_workout("box", minutes=5)
        rep = box["workoutSegments"][0]["workoutSteps"][1]
        self.assertEqual(rep["type"], "RepeatGroupDTO")
        self.assertEqual(len(rep["workoutSteps"]), 4)
        self.assertGreaterEqual(rep["numberOfIterations"], 15)

        custom = meditation_builder.build_custom_meditation_workout(
            "Evening Wind-Down", "Settle:1m,Body Scan:3m,Open Hold:lap,Close:45s"
        )
        csteps = custom["workoutSegments"][0]["workoutSteps"]
        self.assertEqual(len(csteps), 4)
        self.assertEqual(csteps[0]["endConditionValue"], 60.0)
        self.assertEqual(csteps[1]["endConditionValue"], 180.0)
        self.assertEqual(csteps[2]["endCondition"]["conditionTypeKey"], "lap.button")
        self.assertEqual(csteps[3]["endConditionValue"], 45.0)


class TestAppleWatchSupport(unittest.TestCase):
    def test_garmin_interval_to_apple_binary(self):
        g = unpacer_cli.build_finalsurge_interval_workout(
            name="4x2km/2min",
            description="Threshold intervals",
            reps=4,
            rep_cond_key="distance",
            rep_cond_val=2000,
            pace_fast="3:55",
            pace_slow="4:00",
            rest_cond_key="time",
            rest_cond_val=120,
        )
        plan = apple_workout.garmin_workout_to_apple_plan(g)
        self.assertEqual(plan["custom"]["activity"], "running")
        self.assertEqual(plan["custom"]["warmup"]["goal"]["type"], "open")
        self.assertEqual(plan["custom"]["blocks"][0]["iterations"], 4)
        work_alert = plan["custom"]["blocks"][0]["steps"][0]["step"]["alert"]
        self.assertEqual(work_alert["type"], "speedRange")
        # Slower pace (4:00 = 240s/km) is speed min; faster pace (3:55 = 235s/km) is speed max
        self.assertAlmostEqual(work_alert["min"]["time"]["value"], 240.0, delta=0.1)
        self.assertAlmostEqual(work_alert["max"]["time"]["value"], 235.0, delta=0.1)

        raw = apple_workout.encode_workout_plan(plan)
        self.assertIsInstance(raw, bytes)
        self.assertGreater(len(raw), 50)

        icu_txt = apple_workout.format_intervals_icu_workout(g)
        self.assertIn("Main Set 4x", icu_txt)
        self.assertIn("2km 3:55-4:00/km Pace", icu_txt)

    def test_apple_health_streaming_parser_zip(self):
        sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
<HealthData locale="en_US">
  <Record type="HKQuantityTypeIdentifierRestingHeartRate" sourceName="Apple Watch" unit="count/min" startDate="2026-12-01 07:00:00 +0100" endDate="2026-12-01 07:00:00 +0100" value="49"/>
  <Record type="HKQuantityTypeIdentifierHeartRateVariabilitySDNN" sourceName="Apple Watch" unit="ms" startDate="2026-12-01 07:05:00 +0100" endDate="2026-12-01 07:05:00 +0100" value="64.5"/>
  <Record type="HKQuantityTypeIdentifierVO2Max" sourceName="Apple Watch" unit="mL/min·kg" startDate="2026-12-01 09:00:00 +0100" endDate="2026-12-01 09:00:00 +0100" value="55.2"/>
  <Record type="HKCategoryTypeIdentifierMindfulSession" sourceName="Apple Watch" startDate="2026-12-02 20:00:00 +0100" endDate="2026-12-02 20:10:00 +0100" value="0"/>
  <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="50.0" durationUnit="min" sourceName="Apple Watch" startDate="2026-12-03 08:00:00 +0100" endDate="2026-12-03 08:50:00 +0100">
    <MetadataEntry key="HKElevationAscended" value="8500 cm"/>
    <MetadataEntry key="HKIndoorWorkout" value="0"/>
    <WorkoutStatistics type="HKQuantityTypeIdentifierDistanceWalkingRunning" sum="10.0" unit="km"/>
    <WorkoutStatistics type="HKQuantityTypeIdentifierHeartRate" average="145.5" maximum="162"/>
  </Workout>
  <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="30.0" durationUnit="min" totalDistance="3.10686" totalDistanceUnit="mi" sourceName="Apple Watch" startDate="2026-12-05 08:00:00 +0100" endDate="2026-12-05 08:30:00 +0100"/>
</HealthData>
"""
        with tempfile.TemporaryDirectory() as tmp:
            zpath = os.path.join(tmp, "export.zip")
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("apple_health_export/export.xml", sample_xml)
            parsed = apple_workout.parse_apple_health_export(zpath, days=0)
            s = parsed["summary"]
            self.assertEqual(s["total_runs"], 2)
            self.assertEqual(s["mindful_sessions"], 1)
            self.assertEqual(s["latest_rhr_bpm"], 49.0)
            self.assertEqual(s["latest_hrv_sdnn_ms"], 64.5)
            self.assertEqual(s["latest_vo2max"], 55.2)
            self.assertAlmostEqual(s["longest_run_km"], 10.0, places=2)
            # Check mile-to-km conversion on the Dec 5 run
            self.assertAlmostEqual(parsed["workouts"][0]["distance_km"], 5.0, places=2)
            self.assertEqual(parsed["workouts"][1]["elevationGain_m"], 85.0)
            self.assertEqual(parsed["workouts"][1]["averageHR"], 145.5)


class TestMultiAthleteAndSecurity(unittest.TestCase):
    def test_slug_validation_blocks_path_traversal(self):
        self.assertEqual(unpacer_cli.validate_slug("Friend_01"), "friend_01")
        for bad in ("../etc", "a/b", "", ".hidden", "two words"):
            with self.assertRaises(ValueError):
                unpacer_cli.validate_slug(bad)

    def test_git_repo_credential_guard(self):
        # REPO_ROOT is a git repo; writing credentials inside it must raise RuntimeError
        inside_repo = os.path.join(REPO_ROOT, "stray_tokens.json")
        with self.assertRaises(RuntimeError):
            unpacer_cli.assert_outside_git_repo(inside_repo)

    def test_multi_athlete_cli_and_safe_token_ingest(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env["UNPACER_CRED_DIR"] = os.path.join(tmp, "creds")
            env["UNPACER_VAULT_DIR"] = os.path.join(tmp, "vault")
            env["UNPACER_ATHLETES_FILE"] = os.path.join(tmp, "athletes.json")

            cli = [sys.executable, os.path.join(SCRIPTS_DIR, "unpacer_cli.py")]

            # Register two athletes: Garmin + Apple Watch
            subprocess.run(
                cli + ["athlete", "add", "alex", "--watch", "garmin", "--year", "2027", "--default"],
                env=env,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                cli + ["athlete", "add", "sam", "--watch", "apple_watch", "--year", "2027"],
                env=env,
                check=True,
                capture_output=True,
            )

            # Ingest Strava token for Apple Watch athlete with an accidental password field
            staging = os.path.join(tmp, "friend_strava_tmp.json")
            with open(staging, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "client_id": "12345",
                        "client_secret": "sec",
                        "access_token": "acc",
                        "refresh_token": "ref",
                        "expires_at": 9999999999,
                        "password": "should-be-stripped",
                    },
                    fh,
                )
            res = subprocess.run(
                cli + ["ingest-token", "--athlete", "sam", "--provider", "strava", "--from-file", staging],
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("Stripped forbidden password key", res.stdout)
            # Staging file must be shredded & removed automatically
            self.assertFalse(os.path.exists(staging))

            dest = os.path.join(env["UNPACER_CRED_DIR"], "sam", "strava_tokens.json")
            self.assertTrue(os.path.exists(dest))
            self.assertEqual(stat.S_IMODE(os.stat(dest).st_mode), 0o600)
            with open(dest, "r", encoding="utf-8") as fh:
                stored = json.load(fh)
            self.assertNotIn("password", stored)
            self.assertEqual(stored["refresh_token"], "ref")

            # Export Apple Watch .workout for Sam cleanly
            out_wk = os.path.join(tmp, "sam_tempo.workout")
            subprocess.run(
                cli
                + [
                    "export-apple-workout",
                    "--athlete",
                    "sam",
                    "--name",
                    "4x1km Tempo",
                    "--reps",
                    "4",
                    "--rep-type",
                    "distance",
                    "--rep-val",
                    "1000",
                    "--pace-fast",
                    "4:10",
                    "--pace-slow",
                    "4:15",
                    "--out",
                    out_wk,
                ],
                env=env,
                check=True,
                capture_output=True,
            )
            self.assertTrue(os.path.exists(out_wk))
            self.assertGreater(os.path.getsize(out_wk), 50)

            # Doctor passes on clean repo + isolated creds
            doc = subprocess.run(
                cli + ["doctor", "--repo-dir", REPO_ROOT],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(doc.returncode, 0, msg=doc.stdout + doc.stderr)

    def test_vault_seal_and_unseal_split_custody(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ)
            env["UNPACER_CRED_DIR"] = os.path.join(tmp, "creds")
            env["UNPACER_VAULT_DIR"] = os.path.join(tmp, "vault")
            env["UNPACER_ATHLETES_FILE"] = os.path.join(tmp, "athletes.json")
            env["UNPACER_VAULT_KEY"] = "test-strong-passphrase-2027!"
            cli = [sys.executable, os.path.join(SCRIPTS_DIR, "unpacer_cli.py")]

            # Create athlete + token
            subprocess.run(
                cli + ["athlete", "add", "alex", "--watch", "garmin", "--default"],
                env=env,
                check=True,
                capture_output=True,
            )
            tok_in = os.path.join(tmp, "tok.json")
            with open(tok_in, "w", encoding="utf-8") as fh:
                json.dump({"di_token": "super-secret-oauth-token", "password": "must-strip"}, fh)
            subprocess.run(
                cli + ["ingest-token", "--athlete", "alex", "--provider", "garmin", "--from-file", tok_in],
                env=env,
                check=True,
                capture_output=True,
            )

            # Refuse sealing inside a git repo
            bad_out = os.path.join(REPO_ROOT, "should_fail.enc")
            bad = subprocess.run(cli + ["vault-seal", "--out", bad_out], env=env, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertFalse(os.path.exists(bad_out))

            # Seal outside git repo
            enc_path = os.path.join(tmp, "unpacer_tokens.enc")
            subprocess.run(cli + ["vault-seal", "--out", enc_path], env=env, check=True, capture_output=True)
            with open(enc_path, encoding="utf-8") as fh:
                enc_text = fh.read()
            self.assertNotIn("super-secret-oauth-token", enc_text)
            self.assertNotIn("must-strip", enc_text)

            # Wrong key must fail HMAC verification before decrypting
            bad_env = dict(env)
            bad_env["UNPACER_VAULT_KEY"] = "wrong-passphrase-000000!"
            bad_unseal = subprocess.run(
                cli + ["vault-unseal", "--from-file", enc_path], env=bad_env, capture_output=True, text=True
            )
            self.assertNotEqual(bad_unseal.returncode, 0)

            # Wipe local creds to simulate fresh ephemeral VM, then unseal + shred source
            dest_tok = os.path.join(env["UNPACER_CRED_DIR"], "alex", "garmin_tokens.json")
            os.unlink(dest_tok)
            self.assertFalse(os.path.exists(dest_tok))
            subprocess.run(
                cli + ["vault-unseal", "--from-file", enc_path, "--shred-source"],
                env=env,
                check=True,
                capture_output=True,
            )
            self.assertFalse(os.path.exists(enc_path))
            self.assertTrue(os.path.exists(dest_tok))
            self.assertEqual(stat.S_IMODE(os.stat(dest_tok).st_mode), 0o600)
            with open(dest_tok, encoding="utf-8") as fh:
                restored = json.load(fh)
            self.assertEqual(restored["di_token"], "super-secret-oauth-token")
            self.assertNotIn("password", restored)

    def test_easy_run_turnaround_and_open_buffer(self):
        # 16km Long Run with 50% halfway turnaround @ 8.0km, 2km Z3 finish, and open LAP safety buffer
        lr = unpacer_cli.build_easy_run_workout(
            name="16km LR (Halfway @8k)",
            total_km=16.0,
            warmup_km=2.0,
            turnaround=True,
            hr_low=125,
            hr_high=148,
            finish_km=2.0,
            finish_hr_low=138,
            finish_hr_high=155,
        )
        steps = lr["workoutSegments"][0]["workoutSteps"]
        self.assertEqual(len(steps), 5)
        # First half: 2.0km warmup + 6.0km out = exact 8.0km halfway hint
        self.assertEqual(steps[0]["endConditionValue"], 2000.0)
        self.assertEqual(steps[1]["endConditionValue"], 6000.0)
        self.assertIn("8.0km", steps[1]["description"])
        # Return leg: 6.0km Z2 + 2.0km finish
        self.assertEqual(steps[2]["endConditionValue"], 6000.0)
        self.assertIn("HALFWAY 8.0km", steps[2]["description"])
        self.assertEqual(steps[3]["endConditionValue"], 2000.0)
        self.assertEqual(steps[3]["targetValueTwo"], 155.0)
        # Trailing open buffer on lap.button so workout never ends early
        self.assertEqual(steps[4]["stepType"]["stepTypeKey"], "cooldown")
        self.assertEqual(steps[4]["endCondition"]["conditionTypeKey"], "lap.button")

        # 10km Easy + 6x30s/30s strides + turnaround @ 5.0km + auto-budgeted 2.0km open LAP cooldown
        easy = unpacer_cli.build_easy_run_workout(
            name="10km Z2 + 6x30s",
            total_km=10.0,
            warmup_km=1.5,
            turnaround=True,
            hr_low=125,
            hr_high=148,
            strides=6,
            stride_sec=30,
            stride_rest=30,
        )
        esteps = easy["workoutSegments"][0]["workoutSteps"]
        self.assertEqual(esteps[0]["endConditionValue"] + esteps[1]["endConditionValue"], 5000.0)
        # Return leg before strides: 5000 - 1278 (6x30s/30s) - 2000 (budgeted cooldown) = 1722m
        self.assertEqual(esteps[2]["endConditionValue"], 1722.0)
        rep = esteps[3]
        self.assertEqual(rep["type"], "RepeatGroupDTO")
        self.assertEqual(rep["numberOfIterations"], 6)
        self.assertEqual(rep["workoutSteps"][0]["endConditionValue"], 30.0)
        self.assertEqual(rep["workoutSteps"][1]["endConditionValue"], 30.0)
        self.assertEqual(esteps[-1]["stepType"]["stepTypeKey"], "cooldown")
        self.assertEqual(esteps[-1]["endCondition"]["conditionTypeKey"], "lap.button")
        self.assertIn("2.0km", esteps[-1]["description"])

        # Auto 1.5km cooldown on an 8km (<9km) run with 6x30s/30s strides
        short_easy = unpacer_cli.build_easy_run_workout(
            name="8km Z2 + 6x30s",
            total_km=8.0,
            warmup_km=1.5,
            turnaround=True,
            hr_low=118,
            hr_high=145,
            strides=6,
            stride_sec=30,
            stride_rest=30,
        )
        ssteps = short_easy["workoutSegments"][0]["workoutSteps"]
        self.assertEqual(ssteps[0]["endConditionValue"] + ssteps[1]["endConditionValue"], 4000.0)
        # Auto 1.5km cooldown on <9km run: 4000 - 1278 - 1500 = 1222m
        self.assertEqual(ssteps[2]["endConditionValue"], 1222.0)
        self.assertIn("1.5km", ssteps[-1]["description"])

        # Explicit cooldown_km override (2.5km on 10km run: 5000 - 1278 - 2500 = 1222m)
        custom_cd = unpacer_cli.build_easy_run_workout(
            name="10km Z2 + 6x30s (2.5k CD)",
            total_km=10.0,
            warmup_km=1.5,
            turnaround=True,
            hr_low=125,
            hr_high=148,
            strides=6,
            stride_sec=30,
            stride_rest=30,
            cooldown_km=2.5,
        )
        csteps = custom_cd["workoutSegments"][0]["workoutSteps"]
        self.assertEqual(csteps[2]["endConditionValue"], 1222.0)
        self.assertIn("2.5km", csteps[-1]["description"])

        plan = apple_workout.garmin_workout_to_apple_plan(easy)
        blob = apple_workout.encode_workout_plan(plan)
        self.assertGreater(len(blob), 100)


if __name__ == "__main__":
    unittest.main()
