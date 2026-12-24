#!/usr/bin/env python3
"""
Unpacer CLI: Multi-Athlete Telemetry (Garmin + Strava + Apple Health) &
Dual-Watch Structured Workout Builder (Garmin Fenix/Forerunner + Apple Watch WorkoutKit +
Phone-Free Guided Meditation / Wim Hof Breathwork).
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import json
import os
import re
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

# Ensure sibling modules in scripts/ are importable regardless of current working directory
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from apple_workout import (  # noqa: E402
    format_intervals_icu_workout,
    garmin_workout_to_apple_plan,
    parse_apple_health_export,
    save_apple_workout,
)
from meditation_builder import (  # noqa: E402
    build_anchor_workout,
    build_breath_cadence_workout,
    build_custom_meditation_workout,
    build_lobby_reset_workout,
    build_nsdr_workout,
    build_waking_up_style_workout,
    build_wim_hof_workout,
)

DEFAULT_UNPACER_HOME = os.path.expanduser("~/.unpacer")
DEFAULT_CRED = os.path.join(DEFAULT_UNPACER_HOME, "credentials")
FALLBACK_CRED = "/home/antigravity/.gemini/jetski/credentials"
_AUTO_CRED = DEFAULT_CRED if os.path.exists(DEFAULT_CRED) or not os.path.exists(FALLBACK_CRED) else FALLBACK_CRED
CRED_ROOT = os.path.expanduser(os.environ.get("UNPACER_CRED_DIR", _AUTO_CRED))

DEFAULT_VAULT_ROOT = os.path.join(DEFAULT_UNPACER_HOME, "vault")
VAULT_ROOT_ENV = os.environ.get("UNPACER_VAULT_DIR")

ATHLETES_REGISTRY = os.path.expanduser(
    os.environ.get("UNPACER_ATHLETES_FILE", os.path.join(DEFAULT_UNPACER_HOME, "athletes.json"))
)
STRAVA_APP_CREDS = os.path.join(CRED_ROOT, "_strava_app.json")

DRILLS_URL = "https://youtube.com/shorts/HFVc139J8ME?si=debH58mKx8ewQUh4"
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_FORBIDDEN_SECRET_KEYS = {"password", "passwd", "pwd", "garmin_password", "strava_password"}


def _require_requests():
    try:
        import requests  # type: ignore

        return requests
    except ImportError:
        sys.exit("Missing dependency 'requests'. Install with: uv pip install requests")


def _require_garmin():
    try:
        from garminconnect import Garmin  # type: ignore

        return Garmin
    except ImportError:
        sys.exit(
            'Missing dependency \'garminconnect\'. Install with: '
            'uv pip install "garminconnect==0.3.2" curl-cffi requests'
        )


def validate_slug(slug: str) -> str:
    s = slug.strip().lower()
    if not _SLUG_RE.match(s):
        raise ValueError(
            f"Invalid athlete slug '{slug}'. Use lowercase letters, digits, '-' or '_' (max 32 chars)."
        )
    return s


def find_enclosing_git_dir(path: str) -> str | None:
    """Return the enclosing git repo root if path sits inside a git working tree, else None."""
    cur = os.path.abspath(os.path.expanduser(path))
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def assert_outside_git_repo(path: str, label: str = "Credentials") -> None:
    repo = find_enclosing_git_dir(path)
    if repo is not None:
        raise RuntimeError(
            f"SECURITY REFUSAL: {label} path '{os.path.abspath(path)}' is inside git repo '{repo}'. "
            "Store credentials strictly outside any repository (default: ~/.unpacer/credentials/)."
        )


def ensure_private_dir(path: str) -> None:
    assert_outside_git_repo(path, "Private directory")
    os.makedirs(path, mode=0o700, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def write_secret_json(path: str, data: object) -> None:
    """Atomically write sensitive JSON with 0600 permissions outside any git repository."""
    abs_path = os.path.abspath(os.path.expanduser(path))
    assert_outside_git_repo(abs_path, "Token file")
    ensure_private_dir(os.path.dirname(abs_path))
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(abs_path, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    finally:
        try:
            os.chmod(abs_path, 0o600)
        except OSError:
            pass


def shred_file(path: str) -> bool:
    """Best-effort overwrite with zeros and unlink a temporary token staging file."""
    abs_path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(abs_path):
        return False
    try:
        size = os.path.getsize(abs_path)
        with open(abs_path, "r+b") as fh:
            if size > 0:
                fh.write(b"\x00" * size)
                fh.flush()
                os.fsync(fh.fileno())
    except OSError:
        pass
    os.unlink(abs_path)
    return True


def load_athletes_registry() -> dict:
    if not os.path.exists(ATHLETES_REGISTRY):
        return {"default": None, "athletes": {}}
    with open(ATHLETES_REGISTRY, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    data.setdefault("default", None)
    data.setdefault("athletes", {})
    return data


def save_athletes_registry(data: dict) -> None:
    write_secret_json(ATHLETES_REGISTRY, data)


def resolve_athlete_context(athlete_arg: str | None) -> dict:
    """
    Resolve isolated credentials & vault paths for a named athlete, with clean
    backward compatibility for legacy single-athlete setups (~/.unpacer/credentials/*_tokens.json).
    """
    reg = load_athletes_registry()
    raw_slug = athlete_arg or os.environ.get("UNPACER_ATHLETE") or reg.get("default")
    if raw_slug:
        slug = validate_slug(raw_slug)
        profile = reg.get("athletes", {}).get(slug, {})
        cred_dir = os.path.join(CRED_ROOT, slug)
        season_year = int(profile.get("season_year") or datetime.now().year)
        if profile.get("vault_dir"):
            vault_dir = os.path.expanduser(profile["vault_dir"])
        elif VAULT_ROOT_ENV and not athlete_arg:
            vault_dir = os.path.expanduser(VAULT_ROOT_ENV)
        else:
            base_vault = os.path.expanduser(VAULT_ROOT_ENV) if VAULT_ROOT_ENV else DEFAULT_VAULT_ROOT
            vault_dir = os.path.join(base_vault, f"{slug}-running-{season_year}")
        return {
            "slug": slug,
            "display_name": profile.get("display_name") or slug,
            "watch": profile.get("watch") or "garmin",
            "season_year": season_year,
            "cred_dir": cred_dir,
            "garmin_tokens": os.path.join(cred_dir, "garmin_tokens.json"),
            "strava_tokens": os.path.join(cred_dir, "strava_tokens.json"),
            "intervals_tokens": os.path.join(cred_dir, "intervals_tokens.json"),
            "vault_dir": vault_dir,
            "legacy": False,
        }

    # Legacy single-athlete root paths
    vault_dir = os.path.expanduser(VAULT_ROOT_ENV) if VAULT_ROOT_ENV else DEFAULT_VAULT_ROOT
    return {
        "slug": "default",
        "display_name": "Default Athlete",
        "watch": "garmin",
        "season_year": datetime.now().year,
        "cred_dir": CRED_ROOT,
        "garmin_tokens": os.path.join(CRED_ROOT, "garmin_tokens.json"),
        "strava_tokens": os.path.join(CRED_ROOT, "strava_tokens.json"),
        "intervals_tokens": os.path.join(CRED_ROOT, "intervals_tokens.json"),
        "vault_dir": vault_dir,
        "legacy": True,
    }


def _strip_forbidden_keys(obj: object) -> tuple[object, list[str]]:
    removed: list[str] = []
    if isinstance(obj, dict):
        cleaned = {}
        for k, v in obj.items():
            if str(k).lower() in _FORBIDDEN_SECRET_KEYS:
                removed.append(str(k))
            else:
                cv, sub = _strip_forbidden_keys(v)
                cleaned[k] = cv
                removed.extend(sub)
        return cleaned, removed
    if isinstance(obj, list):
        out = []
        for item in obj:
            ci, sub = _strip_forbidden_keys(item)
            out.append(ci)
            removed.extend(sub)
        return out, removed
    return obj, removed


def auth_garmin(ctx: dict) -> None:
    """Interactive local Garmin Connect OAuth login. Password is hidden and never saved."""
    Garmin = _require_garmin()
    print(f"Garmin Connect local login for [{ctx['slug']}] (password is hidden and never saved).")
    email = input("Garmin Connect email: ").strip()
    pwd = getpass.getpass("Garmin Connect password: ")
    api = Garmin(email, pwd, return_on_mfa=True)
    result = api.login()
    if isinstance(result, tuple) and len(result) == 2 and result[0] == "needs_mfa":
        mfa_code = input("Garmin MFA / 2FA code: ").strip()
        api.resume_login(result[1], mfa_code)
    ensure_private_dir(ctx["cred_dir"])
    assert_outside_git_repo(ctx["garmin_tokens"], "Garmin token")
    api.client.dump(ctx["garmin_tokens"])
    try:
        os.chmod(ctx["garmin_tokens"], 0o600)
    except OSError:
        pass
    name = ctx["display_name"]
    try:
        name = api.get_full_name() or name
    except Exception:
        pass
    print(f"Connected [{ctx['slug']}] as {name}! Saved OAuth session token to {ctx['garmin_tokens']} (chmod 600).")
    print("Your password was NOT saved.")


def extract_oauth_code(raw_input: str) -> str:
    """Extract Strava OAuth 'code' from either a full redirect URL or a raw code string."""
    s = raw_input.strip()
    if "code=" in s:
        parsed = urlparse(s)
        qs = parse_qs(parsed.query)
        if "code" in qs and qs["code"]:
            return qs["code"][0].strip()
    return s


def _load_or_prompt_strava_app(need_secret: bool = True) -> tuple[str, str]:
    saved_id = None
    saved_secret = None
    if os.path.exists(STRAVA_APP_CREDS):
        try:
            with open(STRAVA_APP_CREDS, "r", encoding="utf-8") as fh:
                app = json.load(fh)
            saved_id = app.get("client_id")
            saved_secret = app.get("client_secret")
        except Exception:
            pass

    if saved_id and (not need_secret or saved_secret):
        return str(saved_id), str(saved_secret or "")

    print("Get your Strava API Client ID & Client Secret once at https://www.strava.com/settings/api")
    client_id = saved_id or input("Strava Client ID: ").strip()
    client_secret = saved_secret or (getpass.getpass("Strava Client Secret (hidden): ").strip() if need_secret else "")
    if client_id and client_secret:
        write_secret_json(STRAVA_APP_CREDS, {"client_id": client_id, "client_secret": client_secret})
    return client_id, client_secret


def auth_strava(ctx: dict, auth_url_only: bool = False, redirect_uri: str = "http://localhost/exchange_token") -> None:
    """
    Interactive local Strava OAuth setup (zero passwords).
    Supports --auth-url-only so a coach can send a zero-secret authorization link to a friend;
    the friend clicks Authorize and returns only the single-use ?code=... redirect URL.
    """
    client_id, client_secret = _load_or_prompt_strava_app(need_secret=not auth_url_only)
    auth_url = (
        "https://www.strava.com/oauth/authorize"
        f"?client_id={client_id}"
        "&response_type=code"
        f"&redirect_uri={redirect_uri}"
        "&approval_prompt=force"
        "&scope=read,activity:read_all,profile:read_all"
    )
    if auth_url_only:
        print(f"Send this zero-secret Strava authorization URL to [{ctx['slug']}]:\n")
        print(f"  {auth_url}\n")
        print(
            "Ask them to click Authorize in their own browser (their password never leaves Strava),\n"
            "then copy the redirected localhost URL (or '?code=...' value) and share only that code.\n"
            f"Finish with: python3 scripts/unpacer_cli.py auth-strava --athlete {ctx['slug']}"
        )
        return

    requests = _require_requests()
    print(f"\n1. Open (or send to [{ctx['slug']}]) this URL in a browser and click Authorize:\n")
    print(f"   {auth_url}\n")
    print("2. The browser will redirect to localhost (an error page is normal).")
    raw = getpass.getpass("3. Paste the full redirect URL or '?code=...' (hidden): ")
    code = extract_oauth_code(raw)
    resp = requests.post(
        "https://www.strava.com/oauth/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    resp.raise_for_status()
    tok = resp.json()
    saved = {
        "client_id": client_id,
        "client_secret": client_secret,
        "access_token": tok["access_token"],
        "refresh_token": tok["refresh_token"],
        "expires_at": tok["expires_at"],
    }
    write_secret_json(ctx["strava_tokens"], saved)
    athlete = tok.get("athlete") or {}
    full_name = f"{athlete.get('firstname', '')} {athlete.get('lastname', '')}".strip() or ctx["display_name"]
    print(
        f"Connected [{ctx['slug']}] as {full_name}! Saved auto-refreshing OAuth tokens to "
        f"{ctx['strava_tokens']} (chmod 600)."
    )


def auth_intervals(ctx: dict) -> None:
    """Save Intervals.icu API key locally (chmod 600) for Apple Watch / calendar workout push."""
    print(f"Intervals.icu API setup for [{ctx['slug']}] (from https://intervals.icu/settings -> Developer Settings).")
    athlete_id = input("Intervals.icu Athlete ID (or press Enter for '0' = self): ").strip() or "0"
    api_key = getpass.getpass("Intervals.icu API Key (hidden): ").strip()
    if not api_key:
        sys.exit("Aborted: API key cannot be empty.")
    write_secret_json(ctx["intervals_tokens"], {"athlete_id": athlete_id, "api_key": api_key})
    print(f"Saved Intervals.icu API credentials for [{ctx['slug']}] to {ctx['intervals_tokens']} (chmod 600).")


def ingest_token(ctx: dict, provider: str, from_file: str | None, from_stdin: bool, keep_source: bool) -> None:
    """
    Low-exposure token ingestion:
    - Accepts token JSON via stdin (never touches a temp file) OR a staging file.
    - Strips any accidental password keys and validates basic provider structure.
    - Writes strictly outside any git repo with chmod 0600.
    - Shreds (zero-overwrites + unlinks) the staging file by default so tokens never linger.
    """
    if bool(from_file) == bool(from_stdin):
        sys.exit("Specify exactly one of --from-file PATH or --stdin.")

    if from_stdin:
        raw_text = sys.stdin.read()
    else:
        assert from_file is not None
        with open(os.path.expanduser(from_file), "r", encoding="utf-8") as fh:
            raw_text = fh.read()

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        sys.exit(f"Invalid JSON in token input: {exc}")

    cleaned, stripped = _strip_forbidden_keys(payload)
    if stripped:
        print(f"WARNING: Stripped forbidden password key(s) from token payload: {', '.join(sorted(set(stripped)))}")

    if provider == "strava":
        if not isinstance(cleaned, dict) or not (cleaned.get("refresh_token") or cleaned.get("access_token")):
            sys.exit("Invalid Strava token JSON: expected 'refresh_token' or 'access_token'.")
        dest = ctx["strava_tokens"]
    elif provider == "intervals":
        if not isinstance(cleaned, dict) or not cleaned.get("api_key"):
            sys.exit("Invalid Intervals.icu token JSON: expected 'api_key'.")
        cleaned.setdefault("athlete_id", "0")
        dest = ctx["intervals_tokens"]
    elif provider == "garmin":
        if not isinstance(cleaned, (dict, list)) or not cleaned:
            sys.exit("Invalid Garmin token JSON: expected non-empty OAuth token payload.")
        dest = ctx["garmin_tokens"]
    else:
        sys.exit(f"Unsupported provider: {provider}")

    write_secret_json(dest, cleaned)
    print(f"Ingested {provider} token for [{ctx['slug']}] -> {dest} (chmod 600).")

    if from_file and not keep_source:
        if shred_file(from_file):
            print(f"Shredded & deleted staging file: {from_file}")


def _require_vault_key() -> str:
    key = (os.environ.get("UNPACER_VAULT_KEY") or "").strip()
    if len(key) < 12:
        sys.exit(
            "UNPACER_VAULT_KEY env var must be set (at least 12 characters). "
            "Store it only in your agent's secret manager / environment, never in Git or Drive."
        )
    return key


def _safe_bundle_relpath(rel_path: str) -> str:
    norm = os.path.normpath(rel_path).replace("\\", "/")
    if norm.startswith("/") or norm.startswith("..") or "/../" in f"/{norm}/" or not norm.endswith(".json"):
        sys.exit(f"Refusing unsafe path inside token bundle: {rel_path!r}")
    parts = [p for p in norm.split("/") if p]
    if len(parts) == 2:
        validate_slug(parts[0])
    elif len(parts) != 1:
        sys.exit(f"Refusing unexpected nested path inside token bundle: {rel_path!r}")
    return norm


def vault_seal(out_file: str) -> str:
    """
    Encrypt all local OAuth tokens (strictly stripping any password keys) using OpenSSL
    AES-256-CBC (PBKDF2 200k) + HMAC-SHA256 (Encrypt-then-MAC) keyed by UNPACER_VAULT_KEY.
    Designed for split-custody persistence across ephemeral cloud VMs: ciphertext goes in
    your private Drive/iCloud vault, key lives only in your agent's secret store.
    """
    key = _require_vault_key()
    out_abs = os.path.abspath(os.path.expanduser(out_file))
    assert_outside_git_repo(out_abs)

    files_map: dict[str, Any] = {}
    if os.path.isdir(CRED_ROOT):
        for root, _, files in os.walk(CRED_ROOT):
            for fname in sorted(files):
                if not fname.endswith(".json"):
                    continue
                fpath = os.path.join(root, fname)
                rel = os.path.relpath(fpath, CRED_ROOT).replace("\\", "/")
                _safe_bundle_relpath(rel)
                with open(fpath, "r", encoding="utf-8") as fh:
                    raw_obj = json.load(fh)
                cleaned, stripped = _strip_forbidden_keys(raw_obj)
                if stripped:
                    print(f"WARNING: Stripped password key(s) from {rel}: {', '.join(sorted(set(stripped)))}")
                files_map[rel] = cleaned

    athletes_obj = None
    if os.path.exists(ATHLETES_REGISTRY):
        with open(ATHLETES_REGISTRY, "r", encoding="utf-8") as fh:
            athletes_obj, _ = _strip_forbidden_keys(json.load(fh))

    if not files_map and not athletes_obj:
        sys.exit(f"No token JSON files found under {CRED_ROOT} to seal.")

    bundle = {
        "schema": "unpacer-token-bundle-v1",
        "sealed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "credentials": files_map,
        "athletes_registry": athletes_obj,
    }
    plaintext = json.dumps(bundle, separators=(",", ":")).encode("utf-8")

    env = dict(os.environ)
    env["UNPACER_VAULT_KEY"] = key
    proc = subprocess.run(
        ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt", "-a", "-pass", "env:UNPACER_VAULT_KEY"],
        input=plaintext,
        capture_output=True,
        env=env,
        check=False,
    )
    if proc.returncode != 0:
        sys.exit(f"OpenSSL encryption failed: {proc.stderr.decode('utf-8', errors='replace').strip()}")

    ct = proc.stdout.decode("ascii").strip()
    mac = hmac.new(key.encode("utf-8"), ct.encode("ascii"), hashlib.sha256).hexdigest()
    envelope = {
        "v": 1,
        "alg": "aes-256-cbc-pbkdf2-200k+hmac-sha256",
        "hmac": mac,
        "ct": ct,
    }
    write_secret_json(out_abs, envelope)
    print(f"Sealed {len(files_map)} OAuth token file(s) -> {out_abs} (AES-256 + HMAC-SHA256, chmod 600).")
    return out_abs


def vault_unseal(from_file: str, shred_source: bool = False) -> int:
    """
    Verify HMAC-SHA256 and decrypt an unpacer_tokens.enc bundle using UNPACER_VAULT_KEY,
    restoring OAuth tokens into local CRED_ROOT (chmod 700 / 600) outside any git repo.
    """
    key = _require_vault_key()
    src = os.path.expanduser(from_file)
    with open(src, "r", encoding="utf-8") as fh:
        envelope = json.load(fh)

    if not isinstance(envelope, dict) or envelope.get("v") != 1 or not envelope.get("ct") or not envelope.get("hmac"):
        sys.exit("Invalid encrypted token bundle format.")

    ct = str(envelope["ct"]).strip()
    expected_mac = hmac.new(key.encode("utf-8"), ct.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_mac, str(envelope["hmac"])):
        sys.exit("Integrity check failed: wrong UNPACER_VAULT_KEY or corrupted token bundle.")

    env = dict(os.environ)
    env["UNPACER_VAULT_KEY"] = key
    proc = subprocess.run(
        ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt", "-a", "-pass", "env:UNPACER_VAULT_KEY"],
        input=(ct + "\n").encode("ascii"),
        capture_output=True,
        env=env,
        check=False,
    )
    if proc.returncode != 0:
        sys.exit("OpenSSL decryption failed (wrong UNPACER_VAULT_KEY or corrupted bundle).")

    bundle = json.loads(proc.stdout.decode("utf-8"))
    if bundle.get("schema") != "unpacer-token-bundle-v1":
        sys.exit(f"Unsupported token bundle schema: {bundle.get('schema')}")

    ensure_private_dir(CRED_ROOT)
    restored = 0
    for rel, obj in (bundle.get("credentials") or {}).items():
        safe_rel = _safe_bundle_relpath(rel)
        cleaned, _ = _strip_forbidden_keys(obj)
        dest = os.path.join(CRED_ROOT, safe_rel)
        write_secret_json(dest, cleaned)
        restored += 1

    if bundle.get("athletes_registry"):
        cleaned_reg, _ = _strip_forbidden_keys(bundle["athletes_registry"])
        write_secret_json(ATHLETES_REGISTRY, cleaned_reg)

    print(f"Unsealed {restored} OAuth token file(s) -> {CRED_ROOT} (chmod 600).")
    if shred_source and shred_file(src):
        print(f"Shredded temporary encrypted bundle: {src}")
    return restored


def run_doctor(repo_dir: str, install_git_hook: bool) -> int:
    """Audit credential isolation, file permissions, and scan repo for stray secret/telemetry files."""
    issues = 0
    print("=== Unpacer Security & Isolation Doctor ===")
    for label, path in [("CRED_ROOT", CRED_ROOT), ("ATHLETES_REGISTRY", ATHLETES_REGISTRY)]:
        git_root = find_enclosing_git_dir(path)
        if git_root:
            print(f"[FAIL] {label} ({path}) is inside git repo {git_root}!")
            issues += 1
        else:
            print(f"[OK]   {label} ({path}) is outside any git repo.")

    if os.path.exists(CRED_ROOT):
        for root, dirs, files in os.walk(CRED_ROOT):
            dmode = stat.S_IMODE(os.stat(root).st_mode)
            if dmode & 0o077:
                print(f"[WARN] Tightening dir permissions on {root} ({oct(dmode)} -> 0o700)")
                try:
                    os.chmod(root, 0o700)
                except OSError:
                    issues += 1
            for fname in files:
                fpath = os.path.join(root, fname)
                fmode = stat.S_IMODE(os.stat(fpath).st_mode)
                if fmode & 0o077:
                    print(f"[WARN] Tightening file permissions on {fpath} ({oct(fmode)} -> 0o600)")
                    try:
                        os.chmod(fpath, 0o600)
                    except OSError:
                        issues += 1
                else:
                    print(f"[OK]   Secret file mode 0600 verified: {fpath}")

    abs_repo = os.path.abspath(repo_dir)
    suspect_patterns = (
        re.compile(r".*tokens.*\.json$", re.I),
        re.compile(r".*\.enc$", re.I),
        re.compile(r"^athletes\.json$", re.I),
        re.compile(r"^export\.xml$", re.I),
        re.compile(r".*\.workout$", re.I),
        re.compile(r".*SOURCE_.*\.json$", re.I),
        re.compile(r".*\.fit$", re.I),
    )
    if os.path.isdir(abs_repo):
        for root, dirs, files in os.walk(abs_repo):
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__", ".venv", "venv")]
            for fname in files:
                if any(p.match(fname) for p in suspect_patterns):
                    rel = os.path.relpath(os.path.join(root, fname), abs_repo)
                    print(f"[FAIL] Stray sensitive/personal file inside repo: {rel}")
                    issues += 1
        if issues == 0:
            print(f"[OK]   No stray token/export files detected inside {abs_repo}.")

    if install_git_hook:
        git_dir = os.path.join(abs_repo, ".git")
        if not os.path.isdir(git_dir):
            print(f"[FAIL] Cannot install pre-commit hook: {abs_repo} is not a git repo root.")
            issues += 1
        else:
            hook_path = os.path.join(git_dir, "hooks", "pre-commit")
            hook_body = """#!/usr/bin/env bash
set -euo pipefail
STAGED=$(git diff --cached --name-only)
BLOCKED_RE='(tokens.*\\.json$|\\.enc$|credentials|athletes\\.json$|export\\.xml$|\\.workout$|\\.fit$|SOURCE_.*\\.json$)'
if echo "$STAGED" | grep -Eiq "$BLOCKED_RE"; then
  echo "UNPACER PRE-COMMIT BLOCK: Refusing to commit credential or personal athlete file:"
  echo "$STAGED" | grep -Ei "$BLOCKED_RE"
  exit 1
fi
if git diff --cached -U0 | grep -Eq '"(refresh_token|client_secret|oauth_token_secret|garmin_password)"\\s*:'; then
  echo "UNPACER PRE-COMMIT BLOCK: OAuth secret key detected in staged diff!"
  exit 1
fi
"""
            with open(hook_path, "w", encoding="utf-8") as fh:
                fh.write(hook_body)
            os.chmod(hook_path, 0o755)
            print(f"[OK]   Installed anti-leak pre-commit hook at {hook_path}")

    print(f"Doctor finished with {issues} issue(s).")
    return 1 if issues else 0


def get_garmin_client(ctx: dict):
    Garmin = _require_garmin()
    if os.path.exists(ctx["garmin_tokens"]):
        api = Garmin()
        api.login(ctx["garmin_tokens"])
        return api
    env_tok = (os.environ.get("GARMIN_TOKENS_JSON") or os.environ.get("GARMINTOKENS") or "").strip()
    if env_tok:
        if env_tok.startswith("{") and len(env_tok) <= 512:
            env_tok = env_tok + (" " * (513 - len(env_tok)))
        api = Garmin()
        api.login(env_tok)
        return api
    sys.exit(
        f"Garmin token not found at {ctx['garmin_tokens']} (and GARMIN_TOKENS_JSON not set). "
        f"Run: python3 scripts/unpacer_cli.py auth-garmin --athlete {ctx['slug']}"
    )


def get_strava_token(ctx: dict) -> str:
    requests = _require_requests()
    if not os.path.exists(ctx["strava_tokens"]):
        sys.exit(
            f"Strava token not found at {ctx['strava_tokens']}. "
            f"Run: python3 scripts/unpacer_cli.py auth-strava --athlete {ctx['slug']}"
        )
    with open(ctx["strava_tokens"], "r", encoding="utf-8") as fh:
        t = json.load(fh)
    if t.get("expires_at", 0) < time.time() + 300:
        resp = requests.post(
            "https://www.strava.com/oauth/token",
            data={
                "client_id": t["client_id"],
                "client_secret": t["client_secret"],
                "grant_type": "refresh_token",
                "refresh_token": t["refresh_token"],
            },
            timeout=15,
        )
        resp.raise_for_status()
        t.update(resp.json())
        write_secret_json(ctx["strava_tokens"], t)
    return t["access_token"]


def pace_str_to_mps(pace_str: str) -> float:
    """Convert 'M:SS' per km string (e.g. '3:55') to meters per second (m/s)."""
    parts = pace_str.strip().split(":")
    sec = int(parts[0]) * 60 + float(parts[1])
    return round(1000.0 / sec, 7)


def make_exec_step(
    step_order: int,
    step_type_key: str,
    cond_key: str = "lap.button",
    cond_val: float | None = None,
    pace_fast: str | None = None,
    pace_slow: str | None = None,
    hr_low: int | None = None,
    hr_high: int | None = None,
    hr_zone: int | None = None,
    child_step_id: int | None = None,
    description: str | None = None,
) -> dict:
    """
    Create a Garmin ExecutableStepDTO.
    - Setting pace_fast & pace_slow triggers the Pace Gauge screen (Red/Green/Red arc + live pace).
    - Setting hr_zone (1..5) or hr_low/hr_high triggers the HR Zone Gauge screen.
    """
    step_types = {
        "warmup": (1, "warmup", 1),
        "cooldown": (2, "cooldown", 2),
        "interval": (3, "interval", 3),
        "recovery": (4, "recovery", 4),
        "rest": (5, "rest", 5),
        "other": (7, "other", 7),
    }
    st_id, st_key, st_order = step_types[step_type_key]

    cond_types = {
        "lap.button": (1, "lap.button", 1),
        "time": (2, "time", 2),
        "distance": (3, "distance", 3),
    }
    c_id, c_key, c_order = cond_types[cond_key]

    zone_num = None
    if pace_fast and pace_slow:
        target_type = {
            "workoutTargetTypeId": 6,
            "workoutTargetTypeKey": "pace.zone",
            "displayOrder": 6,
        }
        t_one = pace_str_to_mps(pace_fast)
        t_two = pace_str_to_mps(pace_slow)
    elif hr_zone is not None:
        target_type = {
            "workoutTargetTypeId": 4,
            "workoutTargetTypeKey": "heart.rate.zone",
            "displayOrder": 4,
        }
        t_one = None
        t_two = None
        zone_num = int(hr_zone)
    elif hr_low and hr_high:
        target_type = {
            "workoutTargetTypeId": 4,
            "workoutTargetTypeKey": "heart.rate.zone",
            "displayOrder": 4,
        }
        t_one = float(hr_low)
        t_two = float(hr_high)
    else:
        target_type = {
            "workoutTargetTypeId": 1,
            "workoutTargetTypeKey": "no.target",
            "displayOrder": 1,
        }
        t_one = None
        t_two = None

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
        "targetType": target_type,
        "targetValueOne": t_one,
        "targetValueTwo": t_two,
        "targetValueUnit": None,
        "zoneNumber": zone_num,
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


def make_repeat_group(
    step_order: int,
    iterations: int,
    child_steps: list[dict],
    child_step_id: int = 1,
) -> dict:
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
        "numberOfIterations": iterations,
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


def build_finalsurge_interval_workout(
    name: str,
    description: str,
    reps: int,
    rep_cond_key: str,
    rep_cond_val: float,
    pace_fast: str | None = None,
    pace_slow: str | None = None,
    hr_zone: int | None = None,
    rest_cond_key: str = "time",
    rest_cond_val: float = 120.0,
    wup_pace_fast: str | None = "4:45",
    wup_pace_slow: str | None = "5:25",
    wup_hr_zone: int | None = None,
    cd_pace_fast: str | None = "4:55",
    cd_pace_slow: str | None = "5:45",
    cd_hr_zone: int | None = None,
) -> dict:
    """
    Build a Final Surge style interval workout with Pace or HR Zone Gauge enabled on Warmup,
    Intervals, and Cooldown so the watch automatically displays live target gauges on every step.
    """
    wup = make_exec_step(
        1,
        "warmup",
        "lap.button",
        pace_fast=None if wup_hr_zone else wup_pace_fast,
        pace_slow=None if wup_hr_zone else wup_pace_slow,
        hr_zone=wup_hr_zone,
        description="Easy Warmup + Drills + Strides (Press LAP when ready for Rep 1)",
    )
    active = make_exec_step(
        3,
        "interval",
        rep_cond_key,
        rep_cond_val,
        pace_fast=None if hr_zone else pace_fast,
        pace_slow=None if hr_zone else pace_slow,
        hr_zone=hr_zone,
        child_step_id=1,
    )
    rest = make_exec_step(
        4,
        "rest",
        rest_cond_key,
        rest_cond_val,
        child_step_id=1,
    )
    repeat_group = make_repeat_group(2, reps, [active, rest], child_step_id=1)
    cd = make_exec_step(
        5,
        "cooldown",
        "lap.button",
        pace_fast=None if cd_hr_zone else cd_pace_fast,
        pace_slow=None if cd_hr_zone else cd_pace_slow,
        hr_zone=cd_hr_zone,
        description="Easy Cooldown Jog",
    )

    return {
        "workoutName": name,
        "description": description,
        "sportType": {
            "sportTypeId": 1,
            "sportTypeKey": "running",
            "displayOrder": 1,
        },
        "workoutSegments": [
            {
                "segmentOrder": 1,
                "sportType": {
                    "sportTypeId": 1,
                    "sportTypeKey": "running",
                    "displayOrder": 1,
                },
                "workoutSteps": [wup, repeat_group, cd],
            }
        ],
    }


def build_easy_run_workout(
    name: str,
    total_km: float,
    description: str | None = None,
    warmup_km: float = 1.5,
    turnaround: bool = False,
    hr_low: int | None = None,
    hr_high: int | None = None,
    hr_zone: int | None = None,
    pace_fast: str | None = None,
    pace_slow: str | None = None,
    warmup_hr_high: int | None = None,
    finish_km: float = 0.0,
    finish_hr_low: int | None = None,
    finish_hr_high: int | None = None,
    strides: int = 0,
    stride_sec: int = 30,
    stride_rest: int = 30,
    stride_pace_fast: str = "3:35",
    stride_pace_slow: str = "4:05",
    cooldown_km: float | None = None,
    open_buffer: bool = True,
) -> dict:
    """
    Build an aerobic Z2 / Long Run workout with:
    - Optional exact 50% halfway turnaround buzz (--turnaround) for out-and-back routes.
    - Optional 30s/30s (configurable) strides on the return leg.
    - Optional steady finish block (e.g. final 2-3 km on long runs).
    - Budgeted open lap.button cooldown (auto-budgeted to 2.0km for >=9km or 1.5km for <9km
      whenever strides > 0, or custom via cooldown_km) so strides never land at the front door
      and the workout never terminates early before you press STOP.
    """
    if total_km <= 0:
        raise ValueError("total_km must be positive.")

    total_m = int(round(total_km * 1000))
    wup_m = min(int(round(max(0.0, warmup_km) * 1000)), int(total_m * 0.4))
    finish_m = int(round(max(0.0, finish_km) * 1000))
    # Approximate distance covered by strides + rests (~213m per 30s/30s pair) so turnaround stays accurate
    stride_est_m = int(round(strides * ((stride_sec * 4.3) + (stride_rest * 2.8)))) if strides > 0 else 0
    if cooldown_km is None:
        resolved_cd_km = (2.0 if total_km >= 9.0 else 1.5) if strides > 0 else 0.0
    else:
        resolved_cd_km = max(0.0, cooldown_km)
    cooldown_m = int(round(resolved_cd_km * 1000))

    if not (hr_zone or (hr_low and hr_high) or (pace_fast and pace_slow)):
        hr_zone = 2

    wup_h_lo = max(95, (hr_low - 12)) if (hr_low and hr_high) else None
    wup_h_hi = (warmup_hr_high or max(110, hr_high - 6)) if (hr_low and hr_high) else None
    wup_hz = hr_zone if (hr_zone and not (hr_low and hr_high)) else None

    def main_target_kwargs() -> dict:
        if hr_low and hr_high:
            return {"hr_low": hr_low, "hr_high": hr_high}
        if hr_zone is not None:
            return {"hr_zone": hr_zone}
        return {"pace_fast": pace_fast, "pace_slow": pace_slow}

    def easy_target_kwargs() -> dict:
        if wup_h_lo and wup_h_hi:
            return {"hr_low": wup_h_lo, "hr_high": wup_h_hi}
        if wup_hz is not None:
            return {"hr_zone": wup_hz}
        return {"pace_fast": pace_fast or "4:55", "pace_slow": pace_slow or "5:35"}

    steps: list[dict] = []
    order = 1

    if wup_m > 0:
        steps.append(
            make_exec_step(
                order,
                "warmup",
                "distance",
                float(wup_m),
                description=f"Gentle start {wup_m/1000:.1f}km.",
                **easy_target_kwargs(),
            )
        )
        order += 1

    half_m = total_m // 2
    if turnaround and half_m > wup_m:
        out_m = half_m - wup_m
        steps.append(
            make_exec_step(
                order,
                "interval",
                "distance",
                float(out_m),
                description=f"First half {out_m/1000:.1f}km. Buzz at end = {half_m/1000:.1f}km halfway hint.",
                **main_target_kwargs(),
            )
        )
        order += 1

        back_budget_m = max(0, (total_m - half_m) - finish_m - stride_est_m - cooldown_m)
        if back_budget_m >= 500:
            steps.append(
                make_exec_step(
                    order,
                    "interval",
                    "distance",
                    float(back_budget_m),
                    description=(
                        f"HALFWAY {half_m/1000:.1f}km (turn around if out-and-back) | "
                        f"{(total_m - half_m)/1000:.1f}km left."
                    ),
                    **main_target_kwargs(),
                )
            )
            order += 1
    else:
        body_m = max(500, total_m - wup_m - finish_m - stride_est_m - cooldown_m)
        steps.append(
            make_exec_step(
                order,
                "interval",
                "distance",
                float(body_m),
                description=f"Steady aerobic {body_m/1000:.1f}km.",
                **main_target_kwargs(),
            )
        )
        order += 1

    if strides > 0:
        rest_target = {"hr_low": wup_h_lo, "hr_high": (hr_high + 2)} if (wup_h_lo and hr_high) else easy_target_kwargs()
        s_active = make_exec_step(
            order + 1,
            "interval",
            "time",
            float(stride_sec),
            pace_fast=stride_pace_fast,
            pace_slow=stride_pace_slow,
            child_step_id=1,
            description=f"{stride_sec}s smooth relaxed stride.",
        )
        s_rest = make_exec_step(
            order + 2,
            "rest",
            "time",
            float(stride_rest),
            child_step_id=1,
            description=f"{stride_rest}s easy jog recovery.",
            **rest_target,
        )
        steps.append(make_repeat_group(order, strides, [s_active, s_rest], child_step_id=1))
        order += 3

    if finish_m > 0:
        if finish_hr_low and finish_hr_high:
            fin_kwargs = {"hr_low": finish_hr_low, "hr_high": finish_hr_high}
        elif hr_zone is not None:
            fin_kwargs = {"hr_zone": min(5, hr_zone + 1)}
        else:
            fin_kwargs = main_target_kwargs()
        steps.append(
            make_exec_step(
                order,
                "interval",
                "distance",
                float(finish_m),
                description=f"Controlled finish {finish_m/1000:.1f}km (stay inside target!).",
                **fin_kwargs,
            )
        )
        order += 1

    if open_buffer or cooldown_m > 0:
        cd_desc = (
            f"Open cooldown ~{cooldown_m/1000:.1f}km budgeted (stays open until you press STOP)."
            if cooldown_m > 0
            else "Open buffer to door (workout keeps recording until you press STOP)."
        )
        steps.append(
            make_exec_step(
                order,
                "cooldown",
                "lap.button",
                None,
                description=cd_desc,
                **easy_target_kwargs(),
            )
        )

    turn_note = f" Halfway TURN AROUND buzz at {half_m/1000:.1f}km." if turnaround else ""
    if cooldown_m > 0:
        buf_note = f" Open LAP cooldown (~{cooldown_m/1000:.1f}km budgeted) until STOP."
    elif open_buffer:
        buf_note = " Open LAP buffer at end so workout never stops early."
    else:
        buf_note = ""
    final_desc = description or f"Unpacer {total_km:.1f}km easy/aerobic run.{turn_note}{buf_note}"

    return {
        "workoutName": name,
        "description": final_desc,
        "sportType": {
            "sportTypeId": 1,
            "sportTypeKey": "running",
            "displayOrder": 1,
        },
        "workoutSegments": [
            {
                "segmentOrder": 1,
                "sportType": {
                    "sportTypeId": 1,
                    "sportTypeKey": "running",
                    "displayOrder": 1,
                },
                "workoutSteps": steps,
            }
        ],
    }


def _slugify_filename(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip()).strip("_").lower()
    return clean or "unpacer_workout"


def _fetch_recent_strava(ctx: dict, limit: int, save: bool) -> None:
    requests = _require_requests()
    token = get_strava_token(ctx)
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.get(
        f"https://www.strava.com/api/v3/athlete/activities?per_page={limit}",
        headers=headers,
        timeout=15,
    )
    resp.raise_for_status()
    acts = resp.json()
    print(f"=== Recent Strava Activities [{ctx['slug']}] ({len(acts)}) ===")
    for a in acts:
        dist_km = (a.get("distance") or 0) / 1000.0
        dur_s = a.get("moving_time") or a.get("elapsed_time") or 0
        hr = a.get("average_heartrate")
        print(
            f"{a.get('start_date_local')} | ID {a.get('id')} | {a.get('sport_type') or a.get('type')} | "
            f"{a.get('name')} | {dist_km:.2f} km | {dur_s/60:.1f} min | HR {hr}"
        )
    if save:
        os.makedirs(ctx["vault_dir"], exist_ok=True)
        out_path = os.path.join(ctx["vault_dir"], "recent_strava_activities.json")
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(acts, fh, indent=2)
        print(f"Saved {len(acts)} Strava activities to {out_path}")


def _fetch_recent_apple_health(ctx: dict, limit: int) -> None:
    summary_path = os.path.join(ctx["vault_dir"], "apple_health_summary.json")
    if not os.path.exists(summary_path):
        sys.exit(
            f"No Apple Health summary found at {summary_path}. "
            f"Run: python3 scripts/unpacer_cli.py import-apple-health --athlete {ctx['slug']} --file /path/to/export.zip"
        )
    with open(summary_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    s = data.get("summary") or {}
    print(
        f"=== Apple Health Summary [{ctx['slug']}] "
        f"(Runs: {s.get('total_runs')}, Avg: {s.get('avg_weekly_km')} km/wk, "
        f"{s.get('avg_runs_per_week')} runs/wk, Longest: {s.get('longest_run_km')} km, "
        f"RHR: {s.get('latest_rhr_bpm')} bpm, HRV: {s.get('latest_hrv_sdnn_ms')} ms) ==="
    )
    for w in (data.get("workouts") or [])[:limit]:
        print(
            f"{w.get('startTimeLocal')} | {w.get('activityType')} | "
            f"{w.get('distance_km', 0):.2f} km | {w.get('duration_min', 0):.1f} min | HR {w.get('averageHR')}"
        )


def _push_to_intervals(ctx: dict, garmin_payload: dict, schedule_date: str) -> None:
    requests = _require_requests()
    if not os.path.exists(ctx["intervals_tokens"]):
        sys.exit(
            f"Intervals.icu credentials not found at {ctx['intervals_tokens']}. "
            f"Run: python3 scripts/unpacer_cli.py auth-intervals --athlete {ctx['slug']}"
        )
    with open(ctx["intervals_tokens"], "r", encoding="utf-8") as fh:
        creds = json.load(fh)
    athlete_id = creds.get("athlete_id") or "0"
    api_key = creds["api_key"]
    workout_text = format_intervals_icu_workout(garmin_payload)
    body = {
        "category": "WORKOUT",
        "start_date_local": f"{schedule_date}T00:00:00",
        "type": "Run",
        "name": garmin_payload.get("workoutName") or "Unpacer Workout",
        "description": workout_text,
    }
    url = f"https://intervals.icu/api/v1/athlete/{athlete_id}/events"
    resp = requests.post(url, auth=("API_KEY", api_key), json=body, timeout=15)
    resp.raise_for_status()
    res = resp.json()
    print(
        f"Scheduled on Intervals.icu for [{ctx['slug']}] on {schedule_date}: "
        f"Event ID {res.get('id')} ({res.get('name')})"
    )


def build_parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--athlete",
        default=argparse.SUPPRESS,
        help="Athlete profile slug (enables multi-athlete single-instance coaching)",
    )

    parser = argparse.ArgumentParser(
        description="Unpacer CLI (Multi-Athlete Garmin + Apple Watch + Strava + Guided Meditation Builder)",
    )
    parser.add_argument(
        "--athlete",
        default=None,
        help="Athlete profile slug (defaults to UNPACER_ATHLETE or registered default athlete)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # Athlete registry commands
    p_ath = sub.add_parser("athlete", help="Manage multiple athlete profiles in one Unpacer instance")
    ath_sub = p_ath.add_subparsers(dest="athlete_cmd", required=True)
    p_ath_add = ath_sub.add_parser("add", help="Register a new athlete profile (Garmin or Apple Watch)")
    p_ath_add.add_argument("slug", help="Short lowercase athlete slug, e.g. 'alex' or 'sam'")
    p_ath_add.add_argument("--name", default="", help="Display name")
    p_ath_add.add_argument("--watch", choices=["garmin", "apple_watch"], default="garmin")
    p_ath_add.add_argument("--year", type=int, default=datetime.now().year)
    p_ath_add.add_argument("--vault-dir", default=None, help="Optional custom private vault directory")
    p_ath_add.add_argument("--default", action="store_true", help="Set as default athlete")
    ath_sub.add_parser("list", help="List registered athlete profiles and connected tokens")
    p_ath_def = ath_sub.add_parser("default", help="Switch the default active athlete")
    p_ath_def.add_argument("slug", help="Athlete slug")

    # Paths, auth & security commands
    sub.add_parser("paths", parents=[shared], help="Print resolved credentials and private vault paths")
    sub.add_parser("auth-garmin", parents=[shared], help="Interactive local Garmin Connect login (password hidden)")

    p_strava = sub.add_parser("auth-strava", parents=[shared], help="Interactive Strava OAuth (supports friend handoff)")
    p_strava.add_argument(
        "--auth-url-only",
        action="store_true",
        help="Print a zero-secret Strava authorization URL to send to a coached friend",
    )
    p_strava.add_argument("--redirect-uri", default="http://localhost/exchange_token")

    sub.add_parser(
        "auth-intervals",
        parents=[shared],
        help="Store Intervals.icu API key locally (enables auto-sync to Apple Watch via Watchletic / Companion)",
    )

    p_ing = sub.add_parser(
        "ingest-token",
        parents=[shared],
        help="Safely ingest an OAuth token JSON into isolated chmod-600 storage and shred the source file",
    )
    p_ing.add_argument("--provider", choices=["garmin", "strava", "intervals"], required=True)
    p_ing.add_argument("--from-file", default=None, help="Path to temporary token JSON file")
    p_ing.add_argument("--stdin", action="store_true", help="Read token JSON from stdin (never touches temp file)")
    p_ing.add_argument("--keep-source", action="store_true", help="Do not shred/delete --from-file after ingestion")

    p_doc = sub.add_parser("doctor", help="Audit credential isolation, permissions, and scan repo for stray secrets")
    p_doc.add_argument("--repo-dir", default=".", help="Repository path to scan (default: current directory)")
    p_doc.add_argument(
        "--install-git-hook",
        action="store_true",
        help="Install local .git/hooks/pre-commit guard blocking tokens & personal exports",
    )

    p_seal = sub.add_parser(
        "vault-seal",
        help="Encrypt local OAuth tokens (zero passwords) with UNPACER_VAULT_KEY into an authenticated .enc bundle",
    )
    p_seal.add_argument("--out", required=True, help="Output path outside any git repo (e.g. /tmp/unpacer_tokens.enc)")

    p_unseal = sub.add_parser(
        "vault-unseal",
        help="Decrypt an authenticated .enc token bundle using UNPACER_VAULT_KEY into local chmod-600 credentials",
    )
    p_unseal.add_argument("--from-file", required=True, help="Path to encrypted unpacer_tokens.enc file")
    p_unseal.add_argument("--shred-source", action="store_true", help="Zero-overwrite and delete --from-file after unsealing")

    # Telemetry commands
    p_sync = sub.add_parser("recent", parents=[shared], help="Fetch recent runs (Garmin, Strava, or Apple Health)")
    p_sync.add_argument("--limit", type=int, default=10)
    p_sync.add_argument("--source", choices=["auto", "garmin", "strava", "apple_health"], default="auto")
    p_sync.add_argument("--save", action="store_true", help="Save recent activities JSON into the athlete's vault")

    sub.add_parser("shoes", parents=[shared], help="List Strava shoe rotation mileage for Garmin or Apple Watch athletes")

    p_ah = sub.add_parser(
        "import-apple-health",
        parents=[shared],
        help="Stream-parse Apple Health export.zip or export.xml into the athlete's private vault",
    )
    p_ah.add_argument("--file", required=True, help="Path to Apple Health export.zip or export.xml")
    p_ah.add_argument("--days", type=int, default=365, help="Lookback window in days (0 = all history)")

    # Running workout commands (Garmin + Apple Watch + Intervals.icu)
    p_up = sub.add_parser(
        "upload-interval",
        parents=[shared],
        help="Build & upload Final Surge interval workout (Garmin Connect and/or Apple Watch .workout)",
    )
    p_up.add_argument("--name", required=True, help="Workout name, e.g. '4x2km/2min'")
    p_up.add_argument("--desc", required=True, help="Full multi-line workout description")
    p_up.add_argument("--reps", type=int, required=True)
    p_up.add_argument("--rep-type", choices=["distance", "time"], default="distance")
    p_up.add_argument("--rep-val", type=float, required=True, help="Meters (if distance) or seconds (if time)")
    p_up.add_argument("--pace-fast", default=None, help="Fastest target pace M:SS, e.g. 3:55")
    p_up.add_argument("--pace-slow", default=None, help="Slowest target pace M:SS, e.g. 4:00")
    p_up.add_argument("--hr-zone", type=int, default=None, help="Optional HR Zone (1..5) instead of pace")
    p_up.add_argument("--rest-type", choices=["time", "distance"], default="time")
    p_up.add_argument("--rest-val", type=float, default=120.0, help="Seconds (if time) or meters (if distance)")
    p_up.add_argument("--warmup-hr-zone", type=int, default=None)
    p_up.add_argument("--cooldown-hr-zone", type=int, default=None)
    p_up.add_argument("--schedule-date", help="Optional YYYY-MM-DD date to schedule on Garmin Calendar")
    p_up.add_argument("--apple-out", default=None, help="Also export binary Apple Watch .workout file to this path")
    p_up.add_argument("--out", default=None, help="Optional path to save Garmin JSON payload")
    p_up.add_argument("--dry-run", action="store_true", help="Build locally without uploading to Garmin Connect")

    p_easy = sub.add_parser(
        "upload-easy",
        parents=[shared],
        help="Build & upload Z2 / Long Run workout with optional --turnaround 50%% midpoint hint, 30s/30s strides & open buffer",
    )
    p_easy.add_argument("--name", required=True, help="Workout name, e.g. '12km Z2 (Halfway @6k)'")
    p_easy.add_argument("--total-km", type=float, required=True, help="Target total distance in km")
    p_easy.add_argument("--desc", default=None, help="Optional workout description")
    p_easy.add_argument("--warmup-km", type=float, default=1.5, help="Gentle warmup distance in km (default 1.5)")
    p_easy.add_argument(
        "--turnaround",
        action="store_true",
        help="Insert a 50%% midpoint buzz/hint (helpful turnaround cue for out-and-back runs)",
    )
    p_easy.add_argument("--hr-low", type=int, default=None, help="Custom HR lower bound (bpm)")
    p_easy.add_argument("--hr-high", type=int, default=None, help="Custom HR ceiling (bpm; buzzes when exceeded)")
    p_easy.add_argument("--warmup-hr-high", type=int, default=None, help="Optional warmup HR ceiling (bpm)")
    p_easy.add_argument("--hr-zone", type=int, default=None, help="Native Garmin HR Zone (1..5)")
    p_easy.add_argument("--pace-fast", default=None, help="Optional fast pace bound M:SS (if using pace instead of HR)")
    p_easy.add_argument("--pace-slow", default=None, help="Optional slow pace bound M:SS")
    p_easy.add_argument("--finish-km", type=float, default=0.0, help="Optional steady finish distance in km (e.g. 2 or 3)")
    p_easy.add_argument("--finish-hr-low", type=int, default=None, help="Finish step HR lower bound (bpm)")
    p_easy.add_argument("--finish-hr-high", type=int, default=None, help="Finish step HR ceiling (bpm)")
    p_easy.add_argument("--strides", type=int, default=0, help="Number of strides on return leg (e.g. 6)")
    p_easy.add_argument("--stride-sec", type=int, default=30, help="Stride duration in seconds (default 30)")
    p_easy.add_argument("--stride-rest", type=int, default=30, help="Easy jog recovery between strides in seconds (default 30)")
    p_easy.add_argument(
        "--cooldown-km",
        type=float,
        default=None,
        help="Distance in km budgeted out of --total-km for the trailing open LAP cooldown (auto 2.0km for >=9km or 1.5km for <9km when --strides > 0)",
    )
    p_easy.add_argument(
        "--no-open-buffer",
        action="store_true",
        help="Omit the trailing open LAP buffer step (by default kept so workout never ends before you reach your door)",
    )
    p_easy.add_argument("--schedule-date", default=None, help="Optional YYYY-MM-DD date to schedule on Garmin Calendar")
    p_easy.add_argument("--apple-out", default=None, help="Also export binary Apple Watch .workout file")
    p_easy.add_argument("--out", default=None, help="Optional path to save Garmin JSON payload")
    p_easy.add_argument("--dry-run", action="store_true", help="Build locally without uploading to Garmin Connect")

    p_aw = sub.add_parser(
        "export-apple-workout",
        parents=[shared],
        help="Export a native Apple Watch .workout binary (from CLI interval flags or a Garmin workout JSON)",
    )
    p_aw.add_argument("--from-garmin-json", default=None, help="Convert an existing Unpacer Garmin workout JSON")
    p_aw.add_argument("--name", default=None, help="Workout display name (when building from flags)")
    p_aw.add_argument("--desc", default="Structured Unpacer running workout")
    p_aw.add_argument("--reps", type=int, default=4)
    p_aw.add_argument("--rep-type", choices=["distance", "time"], default="distance")
    p_aw.add_argument("--rep-val", type=float, default=1000.0)
    p_aw.add_argument("--pace-fast", default=None)
    p_aw.add_argument("--pace-slow", default=None)
    p_aw.add_argument("--hr-zone", type=int, default=None)
    p_aw.add_argument("--rest-type", choices=["time", "distance"], default="time")
    p_aw.add_argument("--rest-val", type=float, default=120.0)
    p_aw.add_argument("--warmup-hr-zone", type=int, default=None)
    p_aw.add_argument("--cooldown-hr-zone", type=int, default=None)
    p_aw.add_argument("--activity", default=None, help="Optional Apple ActivityType override (e.g. running, mindAndBody)")
    p_aw.add_argument("--location", choices=["outdoor", "indoor"], default=None)
    p_aw.add_argument("--out", default=None, help="Output .workout path (defaults to athlete vault/workouts/)")
    p_aw.add_argument("--write-json", action="store_true", help="Also write sidecar .workout.json")

    p_int = sub.add_parser(
        "push-intervals",
        parents=[shared],
        help="Schedule a structured running workout on Intervals.icu (auto-syncs to Apple Watch via Watchletic/Companion)",
    )
    p_int.add_argument("--from-garmin-json", required=True, help="Unpacer Garmin workout JSON file")
    p_int.add_argument("--schedule-date", required=True, help="YYYY-MM-DD calendar date")
    p_int.add_argument("--dry-run", action="store_true", help="Print formatted Intervals.icu text without uploading")

    # Phone-free Meditation & Breathwork command (Garmin Yoga mode + Apple Watch .workout)
    p_med = sub.add_parser(
        "upload-meditation",
        parents=[shared],
        help="Build & push phone-free haptic meditation or Wim Hof breathwork to Garmin (sportTypeId: 7) and/or Apple Watch",
    )
    p_med.add_argument(
        "--preset",
        choices=["lobby-reset", "anchor", "waking-up", "nsdr", "wim-hof", "box", "4-7-8", "coherence", "custom"],
        default="lobby-reset",
        help="Meditation or breathwork protocol preset",
    )
    p_med.add_argument("--name", default=None, help="Optional custom workout title")
    p_med.add_argument("--duration-min", type=int, default=10, help="Duration in minutes (for timed presets)")
    p_med.add_argument("--interval-sec", type=int, default=120, help="Seconds between grounding buzzes (for --preset anchor)")
    p_med.add_argument(
        "--style",
        choices=["open-awareness", "breath", "headless", "body-scan", "race-calm"],
        default="open-awareness",
        help="Sub-style for --preset waking-up",
    )
    p_med.add_argument("--rounds", type=int, default=3, help="Number of rounds for --preset wim-hof")
    p_med.add_argument("--breaths-sec", type=int, default=90, help="Seconds for ~30-40 breaths in --preset wim-hof")
    p_med.add_argument(
        "--open-breaths",
        action="store_true",
        help="Use LAP button instead of timer for Wim Hof breathing phase too",
    )
    p_med.add_argument("--recovery-sec", type=int, default=15, help="Recovery inhale hold seconds for --preset wim-hof")
    p_med.add_argument(
        "--custom-steps",
        default=None,
        help="For --preset custom: comma-separated 'Label:seconds|lap', e.g. 'Settle:60,Open Awareness:300,Close:60'",
    )
    p_med.add_argument("--schedule-date", default=None, help="Optional YYYY-MM-DD date to schedule on Garmin Calendar")
    p_med.add_argument("--out", default=None, help="Optional path to save Garmin Yoga JSON payload")
    p_med.add_argument("--apple-out", default=None, help="Optional path to export Apple Watch .workout file")
    p_med.add_argument("--apple-only", action="store_true", help="Export Apple Watch .workout only (skip Garmin upload)")
    p_med.add_argument("--dry-run", action="store_true", help="Build & inspect locally without uploading to Garmin")

    # Existing Garmin utility commands
    p_json = sub.add_parser("upload-json", parents=[shared], help="Upload custom Run/Strength/Yoga JSON to Garmin")
    p_json.add_argument("--file", required=True)
    p_json.add_argument("--schedule-date", help="Optional YYYY-MM-DD date to schedule on Garmin Calendar")

    p_sched = sub.add_parser("schedule-id", parents=[shared], help="Schedule existing Garmin workout ID onto YYYY-MM-DD")
    p_sched.add_argument("--workout-id", type=int, required=True)
    p_sched.add_argument("--date", required=True, help="YYYY-MM-DD")

    p_routes = sub.add_parser("routes", parents=[shared], help="List Strava saved routes + Garmin synced courses")
    p_routes.add_argument("--export-gpx-id", help="Optional Strava route ID to download GPX into athlete vault")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    # Handle athlete registry management commands first
    if args.cmd == "athlete":
        reg = load_athletes_registry()
        if args.athlete_cmd == "add":
            slug = validate_slug(args.slug)
            reg["athletes"][slug] = {
                "display_name": args.name or slug.title(),
                "watch": args.watch,
                "season_year": args.year,
                "vault_dir": args.vault_dir,
            }
            if args.default or not reg.get("default"):
                reg["default"] = slug
            save_athletes_registry(reg)
            ctx = resolve_athlete_context(slug)
            ensure_private_dir(ctx["cred_dir"])
            print(
                f"Registered athlete [{slug}] (watch={args.watch}, default={reg['default'] == slug})\n"
                f"  Isolated creds: {ctx['cred_dir']}\n"
                f"  Private vault:  {ctx['vault_dir']}"
            )
            return
        if args.athlete_cmd == "default":
            slug = validate_slug(args.slug)
            if slug not in reg["athletes"]:
                sys.exit(f"Athlete '{slug}' is not registered. Run: athlete add {slug}")
            reg["default"] = slug
            save_athletes_registry(reg)
            print(f"Default athlete set to [{slug}].")
            return
        if args.athlete_cmd == "list":
            if not reg["athletes"]:
                print("No multi-athlete profiles registered yet (using legacy default credentials).")
                print("Add one with: python3 scripts/unpacer_cli.py athlete add <slug> --watch garmin|apple_watch")
                return
            print(f"Registry: {ATHLETES_REGISTRY}")
            for slug, info in reg["athletes"].items():
                ctx = resolve_athlete_context(slug)
                star = "*" if reg.get("default") == slug else " "
                g = "garmin" if os.path.exists(ctx["garmin_tokens"]) else "-"
                s = "strava" if os.path.exists(ctx["strava_tokens"]) else "-"
                i = "intervals" if os.path.exists(ctx["intervals_tokens"]) else "-"
                ah = "apple_health" if os.path.exists(os.path.join(ctx["vault_dir"], "apple_health_summary.json")) else "-"
                print(
                    f" {star} {slug:<14} | watch={info.get('watch', 'garmin'):<11} | "
                    f"tokens=[{g},{s},{i},{ah}] | vault={ctx['vault_dir']}"
                )
            return

    if args.cmd == "doctor":
        sys.exit(run_doctor(args.repo_dir, args.install_git_hook))

    if args.cmd == "vault-seal":
        vault_seal(args.out)
        return

    if args.cmd == "vault-unseal":
        vault_unseal(args.from_file, shred_source=args.shred_source)
        return

    ctx = resolve_athlete_context(getattr(args, "athlete", None))

    if args.cmd == "paths":
        print(f"ATHLETE:          {ctx['slug']} (watch={ctx['watch']}, legacy={ctx['legacy']})")
        print(f"CRED_DIR:         {ctx['cred_dir']} (exists={os.path.exists(ctx['cred_dir'])})")
        print(f"GARMIN_TOKENS:    {ctx['garmin_tokens']} (exists={os.path.exists(ctx['garmin_tokens'])})")
        print(f"STRAVA_TOKENS:    {ctx['strava_tokens']} (exists={os.path.exists(ctx['strava_tokens'])})")
        print(f"INTERVALS_TOKENS: {ctx['intervals_tokens']} (exists={os.path.exists(ctx['intervals_tokens'])})")
        print(f"VAULT_DIR:        {ctx['vault_dir']} (exists={os.path.exists(ctx['vault_dir'])})")
        return

    if args.cmd == "auth-garmin":
        auth_garmin(ctx)
        return

    if args.cmd == "auth-strava":
        auth_strava(ctx, auth_url_only=args.auth_url_only, redirect_uri=args.redirect_uri)
        return

    if args.cmd == "auth-intervals":
        auth_intervals(ctx)
        return

    if args.cmd == "ingest-token":
        ingest_token(ctx, args.provider, args.from_file, args.stdin, args.keep_source)
        return

    if args.cmd == "import-apple-health":
        summary = parse_apple_health_export(os.path.expanduser(args.file), days=args.days)
        os.makedirs(ctx["vault_dir"], exist_ok=True)
        out_path = os.path.join(ctx["vault_dir"], "apple_health_summary.json")
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
        s = summary["summary"]
        print(f"Imported Apple Health for [{ctx['slug']}] -> {out_path}")
        print(
            f"  Workouts: {s['total_workouts']} | Runs: {s['total_runs']} | "
            f"Avg: {s['avg_weekly_km']} km/wk ({s['avg_runs_per_week']} runs/wk) | "
            f"Longest: {s['longest_run_km']} km | Mindful sessions: {s['mindful_sessions']}"
        )
        print(
            f"  Latest vitals: RHR={s['latest_rhr_bpm']} bpm | "
            f"HRV(SDNN)={s['latest_hrv_sdnn_ms']} ms | VO2max={s['latest_vo2max']}"
        )
        return

    if args.cmd == "shoes":
        requests = _require_requests()
        token = get_strava_token(ctx)
        resp = requests.get(
            "https://www.strava.com/api/v3/athlete",
            headers={"Authorization": f"Bearer {token}"},
            timeout=15,
        )
        resp.raise_for_status()
        shoes = resp.json().get("shoes") or []
        print(f"=== Strava Shoe Rotation [{ctx['slug']}] ({len(shoes)}) ===")
        for sh in sorted(shoes, key=lambda x: x.get("distance", 0), reverse=True):
            km = (sh.get("distance") or 0) / 1000.0
            flag = " [PRIMARY]" if sh.get("primary") else ""
            retired = " [RETIRED]" if sh.get("retired") else ""
            print(f"  {sh.get('name'):<36} | {km:6.1f} km{flag}{retired}")
        return

    if args.cmd == "recent":
        source = args.source
        if source == "auto":
            if ctx["watch"] == "garmin" and os.path.exists(ctx["garmin_tokens"]):
                source = "garmin"
            elif os.path.exists(ctx["strava_tokens"]):
                source = "strava"
            elif os.path.exists(os.path.join(ctx["vault_dir"], "apple_health_summary.json")):
                source = "apple_health"
            elif os.path.exists(ctx["garmin_tokens"]):
                source = "garmin"
            else:
                sys.exit(
                    f"No telemetry source connected for [{ctx['slug']}]. "
                    "Connect Garmin (auth-garmin), Strava (auth-strava), or import Apple Health (import-apple-health)."
                )
        if source == "strava":
            _fetch_recent_strava(ctx, args.limit, args.save)
            return
        if source == "apple_health":
            _fetch_recent_apple_health(ctx, args.limit)
            return
        api = get_garmin_client(ctx)
        acts = api.get_activities(0, args.limit)
        print(f"=== Recent Garmin Activities [{ctx['slug']}] ({len(acts)}) ===")
        for a in acts:
            dist_km = (a.get("distance") or 0) / 1000.0
            dur_s = a.get("duration") or 0
            print(
                f"{a.get('startTimeLocal')} | ID {a.get('activityId')} | {a.get('activityName')} | "
                f"{dist_km:.2f} km | {dur_s/60:.1f} min | HR {a.get('averageHR')}"
            )
        if args.save:
            os.makedirs(ctx["vault_dir"], exist_ok=True)
            out_path = os.path.join(ctx["vault_dir"], "recent_garmin_activities.json")
            with open(out_path, "w", encoding="utf-8") as fh:
                json.dump(acts, fh, indent=2)
            print(f"Saved {len(acts)} Garmin activities to {out_path}")
        return

    if args.cmd == "export-apple-workout":
        if args.from_garmin_json:
            with open(args.from_garmin_json, "r", encoding="utf-8") as fh:
                gpayload = json.load(fh)
        else:
            if not args.name:
                sys.exit("Provide either --from-garmin-json FILE or --name + interval flags.")
            if not (args.hr_zone or (args.pace_fast and args.pace_slow)):
                sys.exit("Provide either --pace-fast & --pace-slow or --hr-zone.")
            gpayload = build_finalsurge_interval_workout(
                name=args.name,
                description=args.desc,
                reps=args.reps,
                rep_cond_key=args.rep_type,
                rep_cond_val=args.rep_val,
                pace_fast=args.pace_fast,
                pace_slow=args.pace_slow,
                hr_zone=args.hr_zone,
                rest_cond_key=args.rest_type,
                rest_cond_val=args.rest_val,
                wup_hr_zone=args.warmup_hr_zone,
                cd_hr_zone=args.cooldown_hr_zone,
            )
        plan = garmin_workout_to_apple_plan(
            gpayload,
            activity_override=args.activity,
            location_override=args.location,
        )
        out_path = args.out
        if not out_path:
            wslug = _slugify_filename(gpayload.get("workoutName") or "workout")
            out_path = os.path.join(ctx["vault_dir"], "apple_workouts", f"{wslug}.workout")
        saved = save_apple_workout(plan, out_path, also_write_json=args.write_json)
        print(f"Exported Apple Watch .workout for [{ctx['slug']}] -> {saved} ({os.path.getsize(saved)} bytes)")
        print("Share via AirDrop / iMessage / Telegram / Email to iPhone -> tap file -> Add to Workout.")
        return

    if args.cmd == "push-intervals":
        with open(args.from_garmin_json, "r", encoding="utf-8") as fh:
            gpayload = json.load(fh)
        if args.dry_run:
            print(format_intervals_icu_workout(gpayload))
            return
        _push_to_intervals(ctx, gpayload, args.schedule_date)
        return

    if args.cmd == "upload-meditation":
        if args.preset == "lobby-reset":
            payload = build_lobby_reset_workout(duration_min=args.duration_min, name=args.name)
        elif args.preset == "anchor":
            payload = build_anchor_workout(
                duration_min=args.duration_min, interval_sec=args.interval_sec, name=args.name
            )
        elif args.preset == "waking-up":
            payload = build_waking_up_style_workout(
                duration_min=args.duration_min, style=args.style, name=args.name
            )
        elif args.preset == "nsdr":
            payload = build_nsdr_workout(duration_min=args.duration_min, name=args.name)
        elif args.preset == "wim-hof":
            payload = build_wim_hof_workout(
                rounds=args.rounds,
                breaths_sec=args.breaths_sec,
                open_breaths=args.open_breaths,
                recovery_sec=args.recovery_sec,
                name=args.name,
            )
        elif args.preset in ("box", "4-7-8", "coherence"):
            payload = build_breath_cadence_workout(
                pattern=args.preset, minutes=args.duration_min, name=args.name
            )
        elif args.preset == "custom":
            if not args.custom_steps:
                sys.exit("--custom-steps is required when --preset custom is selected.")
            payload = build_custom_meditation_workout(
                name=args.name or "Custom Guided Meditation",
                steps_spec=args.custom_steps,
            )
        else:
            sys.exit(f"Unsupported meditation preset: {args.preset}")

        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            print(f"Saved Garmin Yoga/Meditation JSON -> {args.out}")

        if args.apple_out or args.apple_only:
            apple_path = args.apple_out or os.path.join(
                ctx["vault_dir"], "apple_workouts", f"{_slugify_filename(payload['workoutName'])}.workout"
            )
            plan = garmin_workout_to_apple_plan(payload, activity_override="mindAndBody", location_override="indoor")
            save_apple_workout(plan, apple_path)
            print(f"Exported Apple Watch Mind & Body .workout -> {apple_path} ({os.path.getsize(apple_path)} bytes)")

        if args.dry_run or args.apple_only:
            if args.dry_run and not args.out:
                print(json.dumps(payload, indent=2))
            return

        api = get_garmin_client(ctx)
        res = api.upload_workout(payload)
        wid = res.get("workoutId")
        print(f"Uploaded Meditation/Breathwork Workout ID: {wid} ({res.get('workoutName')}) [sportType=yoga]")
        if args.schedule_date and wid:
            sres = api.schedule_workout(wid, args.schedule_date)
            print(f"Scheduled Workout {wid} on {args.schedule_date}: {sres}")
        return

    if args.cmd == "upload-interval":
        if not (args.hr_zone or (args.pace_fast and args.pace_slow)):
            sys.exit("Provide either --pace-fast & --pace-slow or --hr-zone.")
        payload = build_finalsurge_interval_workout(
            name=args.name,
            description=args.desc,
            reps=args.reps,
            rep_cond_key=args.rep_type,
            rep_cond_val=args.rep_val,
            pace_fast=args.pace_fast,
            pace_slow=args.pace_slow,
            hr_zone=args.hr_zone,
            rest_cond_key=args.rest_type,
            rest_cond_val=args.rest_val,
            wup_hr_zone=args.warmup_hr_zone,
            cd_hr_zone=args.cooldown_hr_zone,
        )
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            print(f"Saved Garmin JSON -> {args.out}")
        if args.apple_out:
            plan = garmin_workout_to_apple_plan(payload)
            save_apple_workout(plan, args.apple_out)
            print(f"Exported Apple Watch .workout -> {args.apple_out} ({os.path.getsize(args.apple_out)} bytes)")
        if args.dry_run:
            return
        api = get_garmin_client(ctx)
        res = api.upload_workout(payload)
        wid = res.get("workoutId")
        print(f"Uploaded Workout ID: {wid} ({res.get('workoutName')})")
        if args.schedule_date and wid:
            sres = api.schedule_workout(wid, args.schedule_date)
            print(f"Scheduled Workout {wid} on {args.schedule_date}: {sres}")
        return

    if args.cmd == "upload-easy":
        payload = build_easy_run_workout(
            name=args.name,
            total_km=args.total_km,
            description=args.desc,
            warmup_km=args.warmup_km,
            turnaround=args.turnaround,
            hr_low=args.hr_low,
            hr_high=args.hr_high,
            hr_zone=args.hr_zone,
            pace_fast=args.pace_fast,
            pace_slow=args.pace_slow,
            warmup_hr_high=args.warmup_hr_high,
            finish_km=args.finish_km,
            finish_hr_low=args.finish_hr_low,
            finish_hr_high=args.finish_hr_high,
            strides=args.strides,
            stride_sec=args.stride_sec,
            stride_rest=args.stride_rest,
            cooldown_km=args.cooldown_km,
            open_buffer=not args.no_open_buffer,
        )
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            print(f"Saved Garmin JSON -> {args.out}")
        if args.apple_out:
            plan = garmin_workout_to_apple_plan(payload)
            save_apple_workout(plan, args.apple_out)
            print(f"Exported Apple Watch .workout -> {args.apple_out} ({os.path.getsize(args.apple_out)} bytes)")
        if args.dry_run:
            if not args.out:
                print(json.dumps(payload, indent=2))
            return
        api = get_garmin_client(ctx)
        res = api.upload_workout(payload)
        wid = res.get("workoutId")
        print(f"Uploaded Easy/Long Run ID: {wid} ({res.get('workoutName')})")
        if args.schedule_date and wid:
            sres = api.schedule_workout(wid, args.schedule_date)
            print(f"Scheduled Workout {wid} on {args.schedule_date}: {sres}")
        return

    if args.cmd == "routes":
        requests = _require_requests()
        if os.path.exists(ctx["strava_tokens"]):
            token = get_strava_token(ctx)
            headers = {"Authorization": f"Bearer {token}"}
            r = requests.get("https://www.strava.com/api/v3/athlete/routes?per_page=30", headers=headers, timeout=15)
            r.raise_for_status()
            print(f"=== Strava Saved Routes [{ctx['slug']}] ===")
            for rt in r.json():
                print(
                    f"Strava Route {rt.get('id_str')} | {rt.get('name')} | "
                    f"{rt.get('distance', 0)/1000.0:.2f} km | +{rt.get('elevation_gain', 0):.0f}m | "
                    f"Starred: {rt.get('starred')}"
                )
            if args.export_gpx_id:
                rg = requests.get(
                    f"https://www.strava.com/api/v3/routes/{args.export_gpx_id}/export_gpx",
                    headers=headers,
                    timeout=15,
                )
                rg.raise_for_status()
                os.makedirs(ctx["vault_dir"], exist_ok=True)
                out_path = os.path.join(ctx["vault_dir"], f"strava_route_{args.export_gpx_id}.gpx")
                with open(out_path, "w", encoding="utf-8") as fh:
                    fh.write(rg.text)
                print(f"Saved GPX ({len(rg.text)} bytes) to {out_path}")
        if os.path.exists(ctx["garmin_tokens"]):
            api = get_garmin_client(ctx)
            courses = api.connectapi("/course-service/course")
            if isinstance(courses, list):
                print(f"=== Garmin Synced Courses [{ctx['slug']}] ({len(courses)} total, top 10) ===")
                for c in courses[:10]:
                    print(f"Garmin Course {c.get('courseId')} | {c.get('courseName')}")
        return

    if args.cmd == "upload-json":
        with open(args.file, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
        api = get_garmin_client(ctx)
        res = api.upload_workout(payload)
        wid = res.get("workoutId")
        print(f"Uploaded Workout ID: {wid} ({res.get('workoutName')})")
        if args.schedule_date and wid:
            sres = api.schedule_workout(wid, args.schedule_date)
            print(f"Scheduled Workout {wid} on {args.schedule_date}: {sres}")
        return

    if args.cmd == "schedule-id":
        api = get_garmin_client(ctx)
        sres = api.schedule_workout(args.workout_id, args.date)
        print(f"Scheduled Workout {args.workout_id} on {args.date}: {sres}")
        return


if __name__ == "__main__":
    main()
