"""Read-only handoff contract shared by workflow CLIs."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA = 3
ACTIVE_STATES = {"issued", "accepted", "working"}
HANDOFF_STATES = ACTIVE_STATES | {"returned", "verified", "expired", "conflict", "blocked"}
TRANSITIONS = {"issued": {"accepted", "expired"}, "accepted": {"working", "conflict"}, "working": {"returned", "blocked"}, "returned": {"verified"}}
ACTORS = {"issued": "main-session", "accepted": "implementation-session", "working": "implementation-session", "returned": "implementation-session", "verified": "main-session", "expired": "main-session", "conflict": "implementation-session", "blocked": "implementation-session"}
ISSUED_FIELDS = (
    "handoff_schema", "handoff_id", "framework", "project_path", "implementation_path",
    "task_id", "delivery_id", "stage_id", "task_state", "phase", "test_tier",
    "deployment_mode", "priority", "input_revision",
    "implementation_scope", "dependencies", "blockers", "required_checks",
    "acceptance_criteria", "verification_checks", "base_commit", "issued_by", "issued_at",
)
REQUIRED_FIELDS = set(ISSUED_FIELDS) | {"issued_digest", "handoff_state", "state_history"}
RETURN_FIELDS = {"handoff_id", "handoff_state", "issued_digest", "implementation_commit", "implementation_scope_digest", "changed_files", "checks", "findings", "summary"}
DIGEST_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{7,40}$")
HANDOFF_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
WINDOWS_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{index}" for index in range(1, 10)), *(f"LPT{index}" for index in range(1, 10))}
HEAVY_CHECK_PATTERN = re.compile(
    r"(?:\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b|\bcargo\s+test\b|\bgo\s+test\s+\.\/\.\.\.(?:\s|$)|\bdotnet\s+test\b|\bmvn(?:w)?\s+test\b|\bgradle(?:w)?\s+test\b|\bplaywright\b|\be2e\b|\bcypress\b|\bintegration(?:[-_ ]?test)?\b|\bfull[-_ ]?regression\b)",
    re.IGNORECASE,
)


def canonical_digest(payload: Any) -> str:
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def valid_handoff_id(value: Any) -> bool:
    return isinstance(value, str) and bool(HANDOFF_ID_PATTERN.fullmatch(value)) and not value.endswith(".") and value.split(".", 1)[0].upper() not in WINDOWS_RESERVED_NAMES


def issued_digest(record: dict[str, Any]) -> str:
    return canonical_digest({key: record.get(key) for key in ISSUED_FIELDS})


def return_digest(record: dict[str, Any]) -> str:
    return canonical_digest(record.get("return") if isinstance(record.get("return"), dict) else {})


def parse_time(value: object) -> datetime | None:
    try:
        timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if timestamp.utcoffset() is None:
        return None
    return timestamp.astimezone(timezone.utc)


def load_handoffs(root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    records: list[dict[str, Any]] = []
    errors: list[str] = []
    directory = root / "handoffs"
    if not directory.exists():
        return records, errors
    for path in sorted(directory.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            errors.append(f"{path}: invalid handoff JSON: {error}")
            continue
        if not isinstance(payload, dict):
            errors.append(f"{path}: handoff must be a JSON object")
            continue
        payload["_path"] = str(path)
        records.append(payload)
    return records, errors


def load_verification(root: Path, record: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    handoff_id = record.get("handoff_id")
    if not valid_handoff_id(handoff_id):
        return None, []
    path = root / "handoffs" / "verifications" / f"{handoff_id}.json"
    if not path.exists():
        return None, []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        return None, [f"{path}: invalid verification receipt: {error}"]
    if not isinstance(payload, dict):
        return None, [f"{path}: verification receipt must be an object"]
    return payload, []


def validate_history(record: dict[str, Any]) -> list[str]:
    history = record.get("state_history")
    if not isinstance(history, list) or not history:
        return ["state_history must be a non-empty event array"]
    errors: list[str] = []
    previous: str | None = None
    previous_time: datetime | None = None
    for index, event in enumerate(history):
        if not isinstance(event, dict):
            errors.append(f"state_history[{index}] must be an object")
            continue
        state, actor, timestamp = event.get("state"), event.get("actor"), parse_time(event.get("at"))
        if state not in HANDOFF_STATES:
            errors.append(f"state_history[{index}] has invalid state")
        if actor != ACTORS.get(state):
            errors.append(f"state_history[{index}] actor is invalid for {state}")
        if timestamp is None:
            errors.append(f"state_history[{index}] at must be timezone-aware ISO-8601")
        elif previous_time and timestamp <= previous_time:
            errors.append("state_history timestamps must be strictly increasing")
        if index == 0 and state != "issued":
            errors.append("state_history must begin with issued")
        if previous and state not in TRANSITIONS.get(previous, set()):
            errors.append(f"invalid handoff transition: {previous} -> {state}")
        previous = state if isinstance(state, str) else previous
        previous_time = timestamp or previous_time
    if previous != record.get("handoff_state"):
        errors.append("handoff_state must equal the final state_history event")
    first = history[0] if isinstance(history[0], dict) else {}
    if parse_time(first.get("at")) != parse_time(record.get("issued_at")):
        errors.append("issued_at must equal the first state_history timestamp")
    return errors


def validate_return(record: dict[str, Any]) -> list[str]:
    state, returned = record.get("handoff_state"), record.get("return")
    if state not in {"returned", "verified"}:
        return ["return is only allowed after returned"] if returned is not None else []
    if not isinstance(returned, dict):
        return ["returned or verified handoff requires return evidence"]
    errors: list[str] = []
    missing = sorted(RETURN_FIELDS - returned.keys())
    if missing:
        errors.append("return missing fields: " + ", ".join(missing))
    if returned.get("handoff_id") != record.get("handoff_id"):
        errors.append("return handoff_id differs")
    if returned.get("handoff_state") != "returned":
        errors.append("return handoff_state must be returned")
    if returned.get("issued_digest") != record.get("issued_digest"):
        errors.append("return issued_digest differs")
    if not COMMIT_PATTERN.fullmatch(str(returned.get("implementation_commit", ""))):
        errors.append("return implementation_commit is invalid")
    if not DIGEST_PATTERN.fullmatch(str(returned.get("implementation_scope_digest", ""))):
        errors.append("return implementation_scope_digest is invalid")
    changed = returned.get("changed_files")
    if not isinstance(changed, list) or not changed or len(changed) != len(set(changed)) or any(not isinstance(item, str) or not item for item in changed):
        errors.append("return changed_files must be a non-empty unique string array")
    checks, required = returned.get("checks"), record.get("required_checks")
    if not isinstance(checks, list) or not checks:
        errors.append("return checks must be a non-empty array")
    else:
        commands = [item.get("command") for item in checks if isinstance(item, dict)]
        if len(commands) != len(checks) or len(commands) != len(set(commands)) or set(commands) != set(required if isinstance(required, list) else []):
            errors.append("return checks must match required_checks exactly")
        for item in checks:
            if not isinstance(item, dict):
                continue
            command = item.get("command", "unknown")
            if item.get("result") != "passed" or item.get("exit_code") != 0:
                errors.append(f"return check did not pass: {command}")
            if not DIGEST_PATTERN.fullmatch(str(item.get("output_digest", ""))):
                errors.append(f"return check output_digest is invalid: {command}")
            if item.get("revision") != returned.get("implementation_commit"):
                errors.append(f"return check revision differs: {command}")
    if not isinstance(returned.get("findings"), list):
        errors.append("return findings must be an array")
    if not isinstance(returned.get("summary"), str) or not returned.get("summary"):
        errors.append("return summary must be a non-empty string")
    return errors


def validate_verification(record: dict[str, Any], verification: dict[str, Any] | None) -> list[str]:
    if record.get("verification") is not None:
        return ["verification evidence must be stored in the separate main-session receipt"]
    if record.get("handoff_state") != "verified":
        return ["verification receipt is only allowed for verified"] if verification is not None else []
    if not isinstance(verification, dict):
        return ["verified handoff requires an external main-session verification receipt"]
    errors: list[str] = []
    if verification.get("handoff_id") != record.get("handoff_id"):
        errors.append("verification handoff_id differs")
    if verification.get("issued_digest") != record.get("issued_digest"):
        errors.append("verification issued_digest differs")
    if verification.get("project_path") != record.get("project_path") or verification.get("task_id") != record.get("task_id"):
        errors.append("verification authority identity differs")
    if verification.get("verified_by") != "main-session":
        errors.append("verification verified_by must be main-session")
    if parse_time(verification.get("verified_at")) is None:
        errors.append("verification verified_at must be ISO-8601")
    history = record.get("state_history")
    final_event = history[-1] if isinstance(history, list) and history and isinstance(history[-1], dict) else {}
    if parse_time(verification.get("verified_at")) != parse_time(final_event.get("at")):
        errors.append("verification verified_at must equal the verified state event timestamp")
    if verification.get("return_digest") != return_digest(record):
        errors.append("verification return_digest differs")
    if not DIGEST_PATTERN.fullmatch(str(verification.get("evidence_digest", ""))):
        errors.append("verification evidence_digest is invalid")
    expected = record.get("verification_checks")
    checks = verification.get("checks")
    if isinstance(expected, list):
        if not isinstance(checks, list) or not checks:
            errors.append("verification checks must be a non-empty array")
        else:
            commands = [item.get("command") for item in checks if isinstance(item, dict)]
            if len(commands) != len(checks) or len(commands) != len(set(commands)) or set(commands) != set(expected):
                errors.append("verification checks must match verification_checks exactly")
            returned = record.get("return")
            revision = returned.get("implementation_commit") if isinstance(returned, dict) else None
            for item in checks:
                if not isinstance(item, dict):
                    continue
                command = item.get("command", "unknown")
                if item.get("result") != "passed" or item.get("exit_code") != 0:
                    errors.append(f"verification check did not pass: {command}")
                if not DIGEST_PATTERN.fullmatch(str(item.get("output_digest", ""))):
                    errors.append(f"verification check output_digest is invalid: {command}")
                if item.get("revision") != revision:
                    errors.append(f"verification check revision differs: {command}")
    return errors


def validate_contract(record: dict[str, Any], framework: str, verification: dict[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    missing = sorted(REQUIRED_FIELDS - record.keys())
    if missing:
        errors.append("missing fields: " + ", ".join(missing))
    if record.get("handoff_schema") != SCHEMA:
        errors.append(f"handoff_schema must be {SCHEMA}; reissue older handoffs")
    if record.get("framework") != framework:
        errors.append(f"framework must be {framework}")
    if record.get("issued_by") != "main-session":
        errors.append("issued_by must be main-session")
    if parse_time(record.get("issued_at")) is None:
        errors.append("issued_at must be ISO-8601")
    for key in ("project_path", "implementation_path"):
        value = record.get(key)
        if not isinstance(value, str) or not Path(value).is_absolute():
            errors.append(f"{key} must be an absolute path")
    for key in ("handoff_id", "task_id", "delivery_id", "stage_id", "task_state", "priority"):
        if not isinstance(record.get(key), str) or not record[key]:
            errors.append(f"{key} must be a non-empty string")
    if not valid_handoff_id(record.get("handoff_id")):
        errors.append("handoff_id must contain only safe identifier characters")
    if not COMMIT_PATTERN.fullmatch(str(record.get("base_commit", ""))):
        errors.append("base_commit must be a Git commit")
    revisions = record.get("input_revision")
    if not isinstance(revisions, dict) or not revisions or any(not isinstance(key, str) or not key or not isinstance(value, str) or not value for key, value in revisions.items()):
        errors.append("input_revision must be a non-empty string map")
    if record.get("phase") != "execution":
        errors.append("phase must be execution")
    if framework == "dev-review-loop" and record.get("task_state") != "active":
        errors.append("task_state must be active at issuance")
    if record.get("test_tier") != "light":
        errors.append("test_tier must be light")
    if record.get("deployment_mode") not in {"source-first", "not-applicable"}:
        errors.append("deployment_mode must be source-first or not-applicable")
    for key in ("implementation_scope", "required_checks", "acceptance_criteria", "verification_checks"):
        value = record.get(key)
        if not isinstance(value, list) or not value or len(value) != len(set(value)) or any(not isinstance(item, str) or not item for item in value):
            errors.append(f"{key} must be a non-empty unique string array")
    required_checks = record.get("required_checks")
    if isinstance(required_checks, list) and any(HEAVY_CHECK_PATTERN.search(item) for item in required_checks if isinstance(item, str)):
        errors.append("required_checks must contain light execution checks only; move medium/heavy suites to verification_checks")
    for key in ("dependencies", "blockers"):
        value = record.get(key)
        if not isinstance(value, list) or len(value) != len(set(value)) or any(not isinstance(item, str) or not item for item in value):
            errors.append(f"{key} must be a unique string array")
    if record.get("issued_digest") != issued_digest(record):
        errors.append("issued_digest differs from immutable issued envelope")
    errors.extend(validate_history(record))
    errors.extend(validate_return(record))
    errors.extend(validate_verification(record, verification))
    return errors


def duplicate_active(records: list[dict[str, Any]]) -> dict[str, list[str]]:
    active: dict[str, list[str]] = {}
    for record in records:
        if record.get("handoff_state") in ACTIVE_STATES and isinstance(record.get("task_id"), str):
            active.setdefault(record["task_id"], []).append(str(record.get("handoff_id", "unknown")))
    return {task: identifiers for task, identifiers in active.items() if len(identifiers) > 1}


def select_task(records: list[dict[str, Any]], task_id: str) -> list[dict[str, Any]]:
    return [record for record in records if record.get("task_id") == task_id]


def public_record(record: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in record.items() if not key.startswith("_")}
