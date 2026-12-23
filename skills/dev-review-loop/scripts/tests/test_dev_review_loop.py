from __future__ import annotations

import builtins
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "dev-review-loop"
LOADER = importlib.machinery.SourceFileLoader("dev_review_loop_cli", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[LOADER.name] = MODULE
SPEC.loader.exec_module(MODULE)


def digest_tree(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


class DevReviewLoopTest(unittest.TestCase):
    def setUp(self) -> None:
        self.state_directory = tempfile.TemporaryDirectory()
        os.environ["DEV_REVIEW_LOOP_STATE_DIR"] = self.state_directory.name

    def tearDown(self) -> None:
        os.environ.pop("DEV_REVIEW_LOOP_STATE_DIR", None)
        self.state_directory.cleanup()

    def run_main(self, *args: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = MODULE.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def write_project(
        self,
        root: Path,
        *,
        unit: str = "example",
        state: str = "active",
        task_status: str = "pending",
        task_evidence: str = "none",
        task_disposition: str = "none",
        checklist_status: str = "pending",
        target: str = "implementation",
        checklist_evidence: str = "none",
        checklist_disposition: str = "none",
        review: str = "pending",
        round_number: int = 1,
        deployment_mode: str = "not-applicable",
    ) -> None:
        (root / "src").mkdir(exist_ok=True)
        (root / "src" / "app.py").write_text("value = 1\n", encoding="utf-8")
        (root / "requirements.md").write_text("# Requirements\n", encoding="utf-8")
        input_revision = MODULE.digest_specs(root, ["path:requirements.md"])
        scope_revision = MODULE.digest_specs(root, ["path:src"])
        final_revision = scope_revision if review == "clean" else "none"
        final_evidence = "review.log" if review == "clean" else "none"
        current = f"TODOs-{unit}.md" if round_number == 1 else f"TODOs-{unit}-round{round_number - 1}.md"
        registry = f"""# Review Loop Registry

{MODULE.REGISTRY_MARKER}

## Unit: `{unit}`

- State: `{state}`
- Phase: `{"plan" if state == "pending" else "verification" if state == "complete" else "execution"}`
- Deployment mode: `{deployment_mode}`
- Round: `{round_number}`
- Current input: `{current}`
- Authoritative inputs: `[\"path:requirements.md\"]`
- Input revision: `{input_revision}`
- Implementation scope: `[\"path:src\"]`
- Dependencies: `[]`
- Blocker type: `none`
- Blockers: `none`
- Resume condition: `none`
- Disposition: `none`
- Final review: `{review}`
- Final revision: `{final_revision}`
- Final evidence: `{final_evidence}`

## Human Decisions

{MODULE.DECISION_MARKER}
| ID | Unit | Checklist | Failures | Question | Evidence | Status |
| --- | --- | --- | --- | --- | --- | --- |
"""
        revision = "none"
        if checklist_status == "pass" and target == "implementation":
            revision = scope_revision
        elif checklist_status == "pass" and target == "input":
            revision = input_revision
        (root / "AGENTS.md").write_text(f"{MODULE.managed_rules()}\n", encoding="utf-8")
        (root / "TODOs.md").write_text(registry, encoding="utf-8")
        (root / f"TODOs-{unit}.md").write_text(
            f"""# Tasks: {unit}

<!-- dev-review-loop:input unit={unit} schema=6 -->

| ID | Task | Light check | Status | Evidence | Disposition |
| --- | --- | --- | --- | --- | --- |
| T001 | Required work | Run check | {task_status} | {task_evidence} | {task_disposition} |
""",
            encoding="utf-8",
        )
        (root / f"CHECKLIST-{unit}.md").write_text(
            f"""# Checklist: {unit}

<!-- dev-review-loop:checklist unit={unit} schema=6 -->

| ID | Source | Criterion | Check | Target | Status | Evidence | Revision | Failures | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C001 | T001 | Required behavior | Run check | {target} | {checklist_status} | {checklist_evidence} | {revision} | 0 | {checklist_disposition} |
""",
            encoding="utf-8",
        )

    def write_handoff(self, root: Path, *, handoff_id: str = "H-TEST-01", state: str = "issued", seal: bool = True) -> Path:
        if not (root / ".git").exists():
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "baseline"], cwd=root, check=True, capture_output=True)
        snapshot, errors = MODULE.review_handoff_snapshot(root, "example")
        self.assertEqual(errors, [])
        assert snapshot
        payload = {
            "handoff_schema": 3,
            "handoff_id": handoff_id,
            "framework": "dev-review-loop",
            **snapshot,
            "handoff_state": state,
            "issued_by": "main-session",
            "issued_at": "2026-10-28T00:00:00Z",
            "state_history": [{"state": "issued", "actor": "main-session", "at": "2026-10-28T00:00:00Z"}],
        }
        payload["issued_digest"] = MODULE.issued_digest(payload)
        directory = root / "handoffs"
        directory.mkdir(exist_ok=True)
        path = directory / f"{handoff_id}.json"
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        if seal:
            self.assertEqual(MODULE.seal_handoff(root, "example"), 0)
        return path

    def test_handoff_snapshot_deduplicates_repeated_authority_text(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            task_path = root / "TODOs-example.md"
            task_text = task_path.read_text(encoding="utf-8")
            task_path.write_text(
                task_text + "| T002 | More work | Run check | pending | none | none |\n",
                encoding="utf-8",
            )
            checklist_path = root / "CHECKLIST-example.md"
            checklist_text = checklist_path.read_text(encoding="utf-8")
            checklist_path.write_text(
                checklist_text
                + "| C002 | T002 | Required behavior | Run check | implementation | pending | none | none | 0 | none |\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "baseline"],
                cwd=root,
                check=True,
                capture_output=True,
            )

            snapshot, errors = MODULE.review_handoff_snapshot(root, "example")

            self.assertEqual(errors, [])
            assert snapshot
            self.assertEqual(snapshot["required_checks"], ["Run check"])
            self.assertEqual(snapshot["acceptance_criteria"], ["Required behavior"])
            self.assertEqual(snapshot["verification_checks"], ["Run check"])

    def test_empty_invocation_prints_help(self) -> None:
        code, output, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("--check", output)
        self.assertIn("--list-projects", output)
        self.assertIn("--resume", output)
        self.assertIn("--handoff-check", output)

    def test_valid_handoff_can_be_checked_and_exported_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            path = self.write_handoff(root)
            before = path.read_bytes()
            self.assertEqual(self.run_main("--handoff-check", str(root), "--unit", "example")[0], 0)
            code, output, _ = self.run_main("--handoff-export", str(root), "--unit", "example")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output)["handoff_id"], "H-TEST-01")
            self.assertEqual(before, path.read_bytes())

    def test_handoff_id_rejects_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root)
            path = self.write_handoff(root)
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["handoff_id"] = "../../../src/receipt"
            payload["issued_digest"] = MODULE.issued_digest(payload)
            errors = MODULE.validate_contract(payload, "dev-review-loop")
            self.assertTrue(any("safe identifier" in error for error in errors))
            for reserved in ("CON", "prn.txt", "COM1", "LPT9.log", "name."):
                payload["handoff_id"] = reserved
                self.assertTrue(any("safe identifier" in error for error in MODULE.validate_contract(payload, "dev-review-loop")))

    def test_handoff_rejects_state_directory_inside_project(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root); self.write_handoff(root)
            previous = os.environ["DEV_REVIEW_LOOP_STATE_DIR"]
            os.environ["DEV_REVIEW_LOOP_STATE_DIR"] = str(root / ".state")
            try:
                code, _, error = self.run_main("--handoff-check", str(root), "--unit", "example")
            finally:
                os.environ["DEV_REVIEW_LOOP_STATE_DIR"] = previous
            self.assertEqual(code, 2)
            self.assertIn("outside the managed project", error)

    def test_sealed_authority_rejects_recomputed_issued_envelope(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root)
            path = self.write_handoff(root)
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["issued_at"] = "2026-10-28T01:00:00Z"
            payload["state_history"][0]["at"] = payload["issued_at"]
            payload["issued_digest"] = MODULE.issued_digest(payload)
            path.write_text(json.dumps(payload), encoding="utf-8")
            anchor = MODULE.handoff_anchor_path(root, "H-TEST-01")
            before = anchor.read_bytes()
            self.assertEqual(MODULE.seal_handoff(root, "example"), 1)
            self.assertEqual(anchor.read_bytes(), before)
            code, _, error = self.run_main("--handoff-check", str(root), "--unit", "example")
            self.assertEqual(code, 1)
            self.assertIn("sealed handoff authority differs", error)

    def test_handoff_rejects_dirty_path_outside_infrastructure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root); self.write_handoff(root)
            (root / "outside.txt").write_text("unexpected\n", encoding="utf-8")
            code, _, error = self.run_main("--handoff-check", str(root), "--unit", "example")
            self.assertEqual(code, 1)
            self.assertIn("unsealed changes", error)

    def test_handoff_rejects_rename_into_infrastructure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root); self.write_handoff(root)
            destination = root / "handoffs/verifications/H-TEST-01.json"
            destination.parent.mkdir()
            subprocess.run(["git", "mv", "requirements.md", str(destination.relative_to(root))], cwd=root, check=True)
            code, _, error = self.run_main("--handoff-check", str(root), "--unit", "example")
            self.assertEqual(code, 1)
            self.assertIn("requirements.md", error)

    def test_seal_selects_new_active_handoff_over_history(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root)
            first = self.write_handoff(root)
            payload = json.loads(first.read_text(encoding="utf-8"))
            payload["handoff_state"] = "expired"
            payload["state_history"].append({"state": "expired", "actor": "main-session", "at": "2026-10-28T00:01:00Z"})
            first.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "handoffs/H-TEST-01.json"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "archive expired handoff"], cwd=root, check=True, capture_output=True)
            second = self.write_handoff(root, handoff_id="H-TEST-02")
            self.assertTrue(MODULE.handoff_anchor_path(root, "H-TEST-02").is_file())
            self.assertTrue(second.is_file())

    def test_open_task_rejects_heavy_execution_check(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            task = root / "TODOs-example.md"
            task.write_text(task.read_text(encoding="utf-8").replace("Run check", "npx playwright test"), encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL409", output)

    def test_resolved_task_rejects_heavy_execution_check(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, task_status="resolved", task_evidence="done")
            task = root / "TODOs-example.md"
            task.write_text(task.read_text(encoding="utf-8").replace("Run check", "npm test"), encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL409", output)

    def test_common_suite_commands_are_not_light_checks(self) -> None:
        for command in ("pnpm test", "yarn test", "cargo test", "go test ./...", "dotnet test"):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary); self.write_project(root)
                task = root / "TODOs-example.md"
                task.write_text(task.read_text(encoding="utf-8").replace("Run check", command), encoding="utf-8")
                code, output, _ = self.run_main("--check", str(root))
                self.assertEqual(code, 1)
                self.assertIn("DRL409", output)

    def test_round_handoff_uses_round_light_check(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, round_number=2)
            (root / "TODOs-example-round1.md").write_text(
                """# Round 1: example

<!-- dev-review-loop:round unit=example round=1 schema=6 -->

| ID | Expected | Actual | Scope | Evidence | Checklist | Light check | Status | Resolution evidence | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F001 | fixed | broken | src/app.py | review.log | C001 | python -m py_compile src/app.py | pending | none | none |
""",
                encoding="utf-8",
            )
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "baseline"], cwd=root, check=True, capture_output=True)
            snapshot, errors = MODULE.review_handoff_snapshot(root, "example")
            self.assertEqual(errors, [])
            self.assertEqual(snapshot["required_checks"], ["python -m py_compile src/app.py"])

    def test_deployment_mode_is_registry_authority(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root, deployment_mode="source-first")
            path = root / "TODOs.md"
            path.write_text(path.read_text(encoding="utf-8").replace('["path:src"]', '["path:src/components"]'), encoding="utf-8")
            (root / "src/components").mkdir(parents=True)
            (root / "src/components/view.tsx").write_text("export {}\n", encoding="utf-8")
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "baseline"], cwd=root, check=True, capture_output=True)
            snapshot, errors = MODULE.review_handoff_snapshot(root, "example")
            self.assertEqual(errors, [])
            self.assertEqual(snapshot["deployment_mode"], "source-first")

    def test_verification_phase_rejects_open_execution_task(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            registry = root / "TODOs.md"
            registry.write_text(registry.read_text(encoding="utf-8").replace("- Phase: `execution`", "- Phase: `verification`"), encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL135", output)

    def test_handoff_rejects_heavy_required_check(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            path = self.write_handoff(root)
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["required_checks"] = ["npm test"]
            payload["issued_digest"] = MODULE.issued_digest(payload)
            errors = MODULE.validate_contract(payload, "dev-review-loop")
            self.assertTrue(any("light execution checks only" in error for error in errors))

    def test_handoff_state_chain_and_required_checks_are_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root)
            path = self.write_handoff(root)
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["handoff_state"] = "verified"
            payload["state_history"].append({"state": "verified", "actor": "main-session", "at": "2026-10-28T00:01:00Z"})
            errors = MODULE.validate_contract(payload, "dev-review-loop")
            self.assertTrue(any("invalid handoff transition" in error for error in errors))
            payload["handoff_state"] = "returned"
            payload["state_history"] = [
                {"state": "issued", "actor": "main-session", "at": "2026-10-28T00:00:00Z"},
                {"state": "accepted", "actor": "implementation-session", "at": "2026-10-28T00:01:00Z"},
                {"state": "working", "actor": "implementation-session", "at": "2026-10-28T00:02:00Z"},
                {"state": "returned", "actor": "implementation-session", "at": "2026-10-28T00:03:00Z"},
            ]
            payload["return"] = {"handoff_id": payload["handoff_id"], "handoff_state": "returned", "issued_digest": payload["issued_digest"], "implementation_commit": payload["base_commit"], "implementation_scope_digest": f"sha256:{'0' * 64}", "changed_files": ["src/app.py"], "checks": [{"command": "different", "result": "passed", "exit_code": 0, "output_digest": f"sha256:{'0' * 64}", "revision": payload["base_commit"]}], "findings": [], "summary": "done"}
            errors = MODULE.validate_contract(payload, "dev-review-loop")
            self.assertTrue(any("match required_checks exactly" in error for error in errors))
            payload["state_history"][1]["at"] = payload["state_history"][0]["at"]
            errors = MODULE.validate_contract(payload, "dev-review-loop")
            self.assertTrue(any("strictly increasing" in error for error in errors))

    def test_handoff_rejects_timezone_naive_history_without_crashing(self) -> None:
        record = {
            "issued_at": "2026-10-28T00:00:00Z",
            "handoff_state": "accepted",
            "state_history": [
                {"state": "issued", "actor": "main-session", "at": "2026-10-28T00:00:00Z"},
                {"state": "accepted", "actor": "implementation-session", "at": "2026-10-28T00:01:00"},
            ],
        }

        errors = MODULE.validate_contract(record, "dev-review-loop")

        self.assertIn("state_history[1] at must be timezone-aware ISO-8601", errors)

    def test_verified_handoff_requires_all_verification_checks(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root)
            path = self.write_handoff(root)
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["handoff_state"] = "verified"
            payload["state_history"].extend([
                {"state": "accepted", "actor": "implementation-session", "at": "2026-10-28T00:01:00Z"},
                {"state": "working", "actor": "implementation-session", "at": "2026-10-28T00:02:00Z"},
                {"state": "returned", "actor": "implementation-session", "at": "2026-10-28T00:03:00Z"},
                {"state": "verified", "actor": "main-session", "at": "2026-10-28T00:04:00Z"},
            ])
            payload["return"] = {"handoff_id": payload["handoff_id"], "handoff_state": "returned", "issued_digest": payload["issued_digest"], "implementation_commit": payload["base_commit"], "implementation_scope_digest": f"sha256:{'0' * 64}", "changed_files": ["src/app.py"], "checks": [{"command": payload["required_checks"][0], "result": "passed", "exit_code": 0, "output_digest": f"sha256:{'0' * 64}", "revision": payload["base_commit"]}], "findings": [], "summary": "done"}
            receipt = {"handoff_id": payload["handoff_id"], "issued_digest": payload["issued_digest"], "project_path": payload["project_path"], "task_id": payload["task_id"], "verified_by": "main-session", "verified_at": "2026-10-28T00:04:00Z", "return_digest": MODULE.return_digest(payload), "evidence_digest": f"sha256:{'0' * 64}", "checks": []}
            errors = MODULE.validate_contract(payload, "dev-review-loop", receipt)
            self.assertTrue(any("verification checks" in error for error in errors))

    def test_verified_handoff_rejects_inline_self_attestation(self) -> None:
        record = {"handoff_state": "verified", "verification": {"verified_by": "main-session"}}
        errors = MODULE.validate_contract(record, "dev-review-loop")
        self.assertTrue(any("separate main-session receipt" in error for error in errors))

    def test_execution_handoff_rejects_verification_phase(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root)
            registry = root / "TODOs.md"
            registry.write_text(registry.read_text(encoding="utf-8").replace("- Phase: `execution`", "- Phase: `verification`"), encoding="utf-8")
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "baseline"], cwd=root, check=True, capture_output=True)
            snapshot, errors = MODULE.review_handoff_snapshot(root, "example")
            self.assertIsNone(snapshot)
            self.assertTrue(any("phase" in error.lower() for error in errors))

    def test_verified_handoff_allows_active_to_complete_transition(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            handoff = self.write_handoff(root)
            registry = root / "TODOs.md"
            registry.write_text(
                registry.read_text(encoding="utf-8")
                .replace("- State: `active`", "- State: `complete`")
                .replace("- Phase: `execution`", "- Phase: `verification`")
                .replace("- Final review: `pending`", "- Final review: `clean`")
                .replace("- Final revision: `none`", f"- Final revision: `{MODULE.digest_specs(root, ['path:src'])}`")
                .replace("- Final evidence: `none`", "- Final evidence: `review.log`"),
                encoding="utf-8",
            )
            task = root / "TODOs-example.md"
            task.write_text(task.read_text(encoding="utf-8").replace("| pending | none | none |", "| resolved | evidence | none |"), encoding="utf-8")
            checklist = root / "CHECKLIST-example.md"
            checklist.write_text(
                checklist.read_text(encoding="utf-8").replace(
                    "| pending | none | none | 0 | none |",
                    f"| pass | evidence | {MODULE.digest_specs(root, ['path:src'])} | 0 | none |",
                ),
                encoding="utf-8",
            )
            payload = json.loads(handoff.read_text(encoding="utf-8"))
            payload["handoff_state"] = "verified"
            snapshot, errors = MODULE.review_handoff_snapshot(root, "example", verification_phase=True)
            self.assertEqual(errors, [])
            self.assertEqual(snapshot["task_state"], "complete")
            authority_keys = ["project_path", "implementation_path", "task_id", "delivery_id", "stage_id", "phase", "test_tier", "deployment_mode", "priority", "input_revision", "implementation_scope", "dependencies", "blockers", "required_checks", "acceptance_criteria", "verification_checks"]
            self.assertTrue(all(payload[key] == snapshot[key] for key in authority_keys))
            self.assertEqual(payload["task_state"], "active")
            errors = MODULE.review_handoff_errors(root, payload, {})
            self.assertNotIn("expired: task_state differs from current authority", errors)

    def test_verified_handoff_full_sealed_success_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root)
            handoff = self.write_handoff(root)
            (root / "src/app.py").write_text("value = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "src/app.py"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "implementation"], cwd=root, check=True, capture_output=True)
            commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
            scope_digest = MODULE.digest_specs(root, ["path:src"])
            task = root / "TODOs-example.md"
            task.write_text(task.read_text(encoding="utf-8").replace("| pending | none | none |", "| resolved | evidence | none |"), encoding="utf-8")
            checklist = root / "CHECKLIST-example.md"
            checklist.write_text(checklist.read_text(encoding="utf-8").replace("| pending | none | none | 0 | none |", f"| pass | evidence | {scope_digest} | 0 | none |"), encoding="utf-8")
            registry = root / "TODOs.md"
            registry.write_text(
                registry.read_text(encoding="utf-8")
                .replace("- State: `active`", "- State: `complete`")
                .replace("- Phase: `execution`", "- Phase: `verification`")
                .replace("- Final review: `pending`", "- Final review: `clean`")
                .replace("- Final revision: `none`", f"- Final revision: `{scope_digest}`")
                .replace("- Final evidence: `none`", "- Final evidence: `review.log`"),
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "TODOs.md", "TODOs-example.md", "CHECKLIST-example.md"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "verification authority"], cwd=root, check=True, capture_output=True)
            payload = json.loads(handoff.read_text(encoding="utf-8"))
            payload["handoff_state"] = "verified"
            payload["state_history"].extend([
                {"state": "accepted", "actor": "implementation-session", "at": "2026-10-28T00:01:00Z"},
                {"state": "working", "actor": "implementation-session", "at": "2026-10-28T00:02:00Z"},
                {"state": "returned", "actor": "implementation-session", "at": "2026-10-28T00:03:00Z"},
                {"state": "verified", "actor": "main-session", "at": "2026-10-28T00:04:00Z"},
            ])
            payload["return"] = {"handoff_id": payload["handoff_id"], "handoff_state": "returned", "issued_digest": payload["issued_digest"], "implementation_commit": commit, "implementation_scope_digest": scope_digest, "changed_files": ["src/app.py"], "checks": [{"command": payload["required_checks"][0], "result": "passed", "exit_code": 0, "output_digest": f"sha256:{'0' * 64}", "revision": commit}], "findings": [], "summary": "done"}
            handoff.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            receipt = {"handoff_id": payload["handoff_id"], "issued_digest": payload["issued_digest"], "project_path": payload["project_path"], "task_id": payload["task_id"], "verified_by": "main-session", "verified_at": "2026-10-28T00:04:00Z", "return_digest": MODULE.return_digest(payload), "evidence_digest": f"sha256:{'1' * 64}", "checks": [{"command": payload["verification_checks"][0], "result": "passed", "exit_code": 0, "output_digest": f"sha256:{'2' * 64}", "revision": commit}]}
            verification = root / "handoffs/verifications/H-TEST-01.json"
            verification.parent.mkdir()
            verification.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(MODULE.seal_handoff(root, "example"), 0)
            self.assertEqual(self.run_main("--handoff-check", str(root), "--unit", "example")[0], 0)
            receipt["verified_at"] = "2000-01-01T00:00:00Z"
            verification.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
            code, _, error = self.run_main("--handoff-check", str(root), "--unit", "example")
            self.assertEqual(code, 1)
            self.assertIn("must equal the verified state event", error)
            receipt["verified_at"] = "2026-10-28T00:04:00Z"
            verification.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
            payload["state_history"][1]["at"] = "2026-10-28T00:01:30Z"
            handoff.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            code, _, error = self.run_main("--handoff-check", str(root), "--unit", "example")
            self.assertEqual(code, 1)
            self.assertIn("state history differs", error)

    def test_handoff_status_rejects_malformed_record(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root)
            directory = root / "handoffs"; directory.mkdir()
            (directory / "bad.json").write_text('{"handoff_id":"H-BAD","task_id":"example","handoff_state":"issued"}', encoding="utf-8")
            code, output, _ = self.run_main("--handoff-status", str(root))
            self.assertEqual(code, 1)
            self.assertIn("effective=invalid", output)

    def test_handoff_revision_drift_and_duplicate_conflict_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            self.write_handoff(root)
            self.write_handoff(root, handoff_id="H-TEST-02", seal=False)
            code, output, _ = self.run_main("--handoff-status", str(root))
            self.assertEqual(code, 1)
            self.assertIn("effective=conflict", output)
            (root / "requirements.md").write_text("# changed\n", encoding="utf-8")
            code, _, error = self.run_main("--handoff-check", str(root), "--unit", "example")
            self.assertEqual(code, 1)
            self.assertTrue("expected exactly one" in error or "expired" in error)

    def test_returned_handoff_binds_commit_range_scope_and_checks(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            handoff = self.write_handoff(root)
            (root / "src/app.py").write_text("value = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "src/app.py"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "implementation"], cwd=root, check=True, capture_output=True)
            commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
            task_path = root / "TODOs-example.md"
            task_lines = task_path.read_text(encoding="utf-8").splitlines()
            task_rows = MODULE.parse_table(task_path, task_lines, "<!-- dev-review-loop:input unit=example schema=6 -->", MODULE.INPUT_HEADER, [], "DRL401")
            task_cells = task_rows[0][0].copy(); task_cells[3:5] = ["resolved", "evidence"]
            task_lines[task_rows[0][1] - 1] = "| " + " | ".join(task_cells) + " |"
            task_path.write_text("\n".join(task_lines) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "TODOs-example.md"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "record execution evidence"], cwd=root, check=True, capture_output=True)
            payload = json.loads(handoff.read_text(encoding="utf-8"))
            payload["handoff_state"] = "returned"
            payload["state_history"].extend([
                {"state": "accepted", "actor": "implementation-session", "at": "2026-10-28T00:01:00Z"},
                {"state": "working", "actor": "implementation-session", "at": "2026-10-28T00:02:00Z"},
                {"state": "returned", "actor": "implementation-session", "at": "2026-10-28T00:03:00Z"},
            ])
            payload["return"] = {"handoff_id": payload["handoff_id"], "handoff_state": "returned", "issued_digest": payload["issued_digest"], "implementation_commit": commit, "implementation_scope_digest": MODULE.digest_specs(root, ["path:src"]), "changed_files": ["src/app.py"], "checks": [{"command": payload["required_checks"][0], "result": "passed", "exit_code": 0, "output_digest": f"sha256:{'0' * 64}", "revision": commit}], "findings": [], "summary": "done"}
            handoff.write_text(json.dumps(payload), encoding="utf-8")
            code, _, error = self.run_main("--handoff-check", str(root), "--unit", "example")
            self.assertEqual((code, error), (0, ""))

    def test_mvp_marker_reports_framework_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            agents = root / "AGENTS.md"
            agents.write_text(agents.read_text(encoding="utf-8") + "\n<!-- dev-mvp-spec:rules:start schema=2 -->\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("framework-conflict", output)

    def test_mvp_implementation_marker_reports_framework_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root)
            (root / "AGENTS.md").write_text("<!-- dev-mvp-spec:implementation:start schema=2 -->\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("framework-conflict", output)

    def test_windows_launcher_and_conditional_lock_are_packaged(self) -> None:
        self.assertTrue((SCRIPT.parent / "dev-review-loop.cmd").is_file())
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("except ImportError", source)
        self.assertIn("import msvcrt", source)

    def test_cli_imports_when_fcntl_is_unavailable(self) -> None:
        real_import = builtins.__import__
        fake_msvcrt = types.SimpleNamespace(LK_LOCK=1, LK_UNLCK=2, locking=lambda *_: None)
        def windows_import(name: str, *args: object, **kwargs: object) -> object:
            if name == "fcntl":
                raise ImportError("simulated Windows")
            if name == "msvcrt":
                return fake_msvcrt
            return real_import(name, *args, **kwargs)
        loader = importlib.machinery.SourceFileLoader("dev_review_loop_windows_probe", str(SCRIPT))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[loader.name] = module
        builtins.__import__ = windows_import
        try:
            spec.loader.exec_module(module)
            self.assertIsNone(module.fcntl)
            self.assertIsNotNone(module.parse_args([]))
        finally:
            builtins.__import__ = real_import
            sys.modules.pop(loader.name, None)

    def test_doctor_is_read_only_and_checks_registered_projects(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); self.write_project(root); self.write_handoff(root)
            MODULE.register_project(root)
            (root / "requirements.md").write_text("# drift\n", encoding="utf-8")
            skill_root = SCRIPT.parents[1]
            before = {path.relative_to(skill_root): path.read_bytes() for path in skill_root.rglob("*") if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts}
            os.environ["DEV_SKILL_DOCTOR_CHILD"] = "1"
            try:
                code, output, _ = self.run_main("--doctor")
            finally:
                os.environ.pop("DEV_SKILL_DOCTOR_CHILD", None)
            after = {path.relative_to(skill_root): path.read_bytes() for path in skill_root.rglob("*") if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts}
            self.assertEqual(code, 1)
            self.assertIn("handoff", output)
            self.assertEqual(before, after)

    def test_session_only_mode_is_not_a_cli_flag(self) -> None:
        with self.assertRaises(SystemExit):
            MODULE.parse_args(["--run", "/tmp/example"])
        readme = (SCRIPT.parents[1] / "README.md").read_text(encoding="utf-8")
        self.assertIn("session-only", readme)

    def test_valid_project_passes_without_writes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            before = digest_tree(root)
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 0)
            self.assertIn("1 units, 1 tasks, 1 criteria", output)
            self.assertEqual(before, digest_tree(root))

    def test_status_lists_digests_without_writes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            before = digest_tree(root)
            code, output, _ = self.run_main("--status", str(root))
            self.assertEqual(code, 0)
            self.assertIn("scope_revision=sha256:", output)
            self.assertIn("TODO: pending=1, in_progress=0, blocked=0, resolved=0, ignored=0", output)
            self.assertIn("CHECKLIST: pending=1, pass=0, fail=0, blocked=0, not_applicable=0, waived=0", output)
            self.assertEqual(before, digest_tree(root))

    def test_fifth_verification_failure_requires_decision_blocker(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            registry = root / "TODOs.md"
            text = registry.read_text(encoding="utf-8")
            text = text.replace("- State: `active`", "- State: `blocked`")
            text = text.replace("- Blocker type: `none`", "- Blocker type: `decision`")
            text = text.replace("- Blockers: `none`", "- Blockers: `Five failed verification batches`")
            text = text.replace("- Resume condition: `none`", "- Resume condition: `Human decision recorded`")
            text += "D001\n"
            registry.write_text(text.replace("D001\n", "| D001 | example | C001 | 5 | Choose expected behavior | verification.log | pending |\n"), encoding="utf-8")
            checklist = root / "CHECKLIST-example.md"
            text = checklist.read_text(encoding="utf-8").replace("| pending | none | none | 0 | none |", "| blocked | failure evidence | none | 5 | none |")
            checklist.write_text(text, encoding="utf-8")
            self.assertEqual(self.run_main("--check", str(root))[0], 0)
            registry.write_text(
                registry.read_text(encoding="utf-8").replace(
                    "| D001 | example | C001 | 5 | Choose expected behavior | verification.log | pending |",
                    "| D001 | example | C001 | 5 | Choose expected behavior | source=user; decision=retain current behavior; evidence=decision-note.md | resolved |",
                ).replace("- State: `blocked`", "- State: `active`")
                .replace("- Blocker type: `decision`", "- Blocker type: `none`")
                .replace("- Blockers: `Five failed verification batches`", "- Blockers: `none`")
                .replace("- Resume condition: `Human decision recorded`", "- Resume condition: `none`"),
                encoding="utf-8",
            )
            checklist.write_text(checklist.read_text(encoding="utf-8").replace("| blocked | failure evidence | none | 5 | none |", "| pending | none | none | 5 | none |"), encoding="utf-8")
            self.assertEqual(self.run_main("--check", str(root))[0], 0)
            registry.write_text(registry.read_text(encoding="utf-8").replace("| D001 | example | C001 | 5 | Choose expected behavior | verification.log | pending |\n", ""), encoding="utf-8")
            registry.write_text(registry.read_text(encoding="utf-8").replace("| D001 | example | C001 | 5 | Choose expected behavior | source=user; decision=retain current behavior; evidence=decision-note.md | resolved |\n", ""), encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL218", output)

    def test_four_pending_decisions_block_goal_and_status_remains_visible(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            checklist = root / "CHECKLIST-example.md"
            text = checklist.read_text(encoding="utf-8")
            text = text.replace("| pending | none | none | 0 | none |", "| blocked | failure evidence | none | 5 | none |")
            for number in range(2, 5):
                text += f"| C00{number} | T001 | Additional criterion {number} | Run check | implementation | blocked | failure evidence | none | 5 | none |\n"
            checklist.write_text(text, encoding="utf-8")
            registry = root / "TODOs.md"
            text = registry.read_text(encoding="utf-8")
            text = text.replace("- State: `active`", "- State: `blocked`")
            text = text.replace("- Blocker type: `none`", "- Blocker type: `decision`")
            text = text.replace("- Blockers: `none`", "- Blockers: `Four pending verification decisions`")
            text = text.replace("- Resume condition: `none`", "- Resume condition: `Record human decisions`")
            for number in range(1, 5):
                text += f"| D00{number} | example | C00{number} | 5 | Resolve criterion {number} | verification-{number}.log | pending |\n"
            registry.write_text(text, encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL146", output)
            code, output, _ = self.run_main("--status", str(root))
            self.assertEqual(code, 1)
            self.assertIn("Human decisions: pending=4", output)

    def test_status_filters_one_unit_and_reports_every_status(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, unit="alpha")
            code, output, _ = self.run_main("--status", str(root), "--unit", "alpha")
            self.assertEqual(code, 0)
            self.assertIn("- alpha:", output)
            self.assertIn("ignored=0", output)
            self.assertIn("waived=0", output)

    def test_pause_and_resume(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            self.assertEqual(self.run_main("--pause", str(root), "--unit", "example")[0], 0)
            self.assertEqual(self.run_main("--resume", str(root), "--unit", "example")[0], 0)

    def test_archive_complete_unit_preserves_check_and_status(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, state="complete", task_status="resolved", task_evidence="verified", checklist_status="pass", checklist_evidence="verified", review="clean")
            code, _, error = self.run_main("--archive", str(root), "--unit", "example")
            self.assertEqual((code, error), (0, ""))
            archive = root / "archive" / "example"
            self.assertTrue((archive / "TODOs-example.md").is_file())
            self.assertTrue((archive / "CHECKLIST-example.md").is_file())
            self.assertEqual(self.run_main("--check", str(root))[0], 0)
            status_code, status, _ = self.run_main("--status", str(root), "--unit", "example")
            self.assertEqual(status_code, 0)
            self.assertIn("resolved=1", status)

    def test_archived_complete_unit_keeps_historical_revision_when_scope_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, state="complete", task_status="resolved", task_evidence="verified", checklist_status="pass", checklist_evidence="verified", review="clean")
            archive = root / "archive" / "example"
            archive.mkdir(parents=True)
            for name in ("TODOs-example.md", "CHECKLIST-example.md"):
                (root / name).replace(archive / name)
            (archive / "ARCHIVE.md").write_text("Archived unit.\n", encoding="utf-8")
            (root / "src" / "app.py").write_text("value = 2\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 0, output)

    def test_check_rejects_archive_directory_without_registered_unit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            orphan = root / "archive" / "ghost"
            orphan.mkdir(parents=True)
            (orphan / "TODOs-ghost.md").write_text("orphan\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL504", output)

    def test_partial_archive_manifest_lists_missing_rounds(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, state="complete", task_status="resolved", task_evidence="verified", checklist_status="pass", checklist_evidence="verified", review="clean", round_number=3)
            code, _, error = self.run_main("--archive", str(root), "--unit", "example", "--partial")
            self.assertEqual((code, error), (0, ""))
            manifest = (root / "archive" / "example" / "ARCHIVE.md").read_text(encoding="utf-8")
            self.assertIn("TODOs-example-round1.md", manifest)
            self.assertIn("TODOs-example-round2.md", manifest)

    def test_partial_archive_rolls_back_when_manifest_write_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, state="complete", task_status="resolved", task_evidence="verified", checklist_status="pass", checklist_evidence="verified", review="clean")
            with patch.object(MODULE, "atomic_write", side_effect=OSError("write failed")):
                with self.assertRaisesRegex(OSError, "write failed"):
                    MODULE.archive_unit(root, "example", partial=True)
            self.assertTrue((root / "TODOs-example.md").is_file())
            self.assertTrue((root / "CHECKLIST-example.md").is_file())
            self.assertFalse((root / "archive" / "example" / "ARCHIVE.md").exists())

    def test_empty_init_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.assertEqual(self.run_main("--init", str(root))[0], 0)
            before = digest_tree(root)
            self.assertEqual(self.run_main("--init", str(root))[0], 0)
            self.assertEqual(before, digest_tree(root))

    def test_init_registers_project_and_list_projects_works_without_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.assertEqual(self.run_main("--init", str(root))[0], 0)
            registry = json.loads(MODULE.project_registry_path().read_text(encoding="utf-8"))
            self.assertEqual(registry["schema"], 1)
            self.assertEqual(registry["projects"], [{"path": str(root.resolve()), "schema": "6"}])
            code, output, _ = self.run_main("--list-projects")
            self.assertEqual(code, 0)
            self.assertIn(f"- {root.resolve()}: schema=6", output)

    def test_list_projects_reports_current_schema_and_missing_path(self) -> None:
        first = Path(self.state_directory.name) / "first"
        second = Path(self.state_directory.name) / "second"
        first.mkdir()
        second.mkdir()
        self.assertEqual(self.run_main("--init", str(first))[0], 0)
        self.assertEqual(self.run_main("--init", str(second))[0], 0)
        (first / "AGENTS.md").write_text((first / "AGENTS.md").read_text(encoding="utf-8").replace("schema=6", "schema=1"), encoding="utf-8")
        (first / "TODOs.md").write_text((first / "TODOs.md").read_text(encoding="utf-8").replace("schema=6", "schema=1"), encoding="utf-8")
        second.rename(Path(self.state_directory.name) / "moved")
        code, output, _ = self.run_main("--list-projects")
        self.assertEqual(code, 0)
        self.assertIn(f"- {first.resolve()}: schema=1", output)
        self.assertIn(f"- {second.resolve()}: schema=unavailable", output)

    def test_concurrent_init_preserves_every_project_registration(self) -> None:
        roots = [Path(self.state_directory.name) / f"project-{index}" for index in range(20)]
        for root in roots:
            root.mkdir()
        environment = os.environ.copy()
        with ThreadPoolExecutor(max_workers=len(roots)) as executor:
            results = list(
                executor.map(
                    lambda root: subprocess.run(
                        [sys.executable, str(SCRIPT), "--init", str(root)],
                        env=environment,
                        capture_output=True,
                        text=True,
                        check=False,
                    ),
                    roots,
                )
            )
        self.assertTrue(all(result.returncode == 0 for result in results))
        registry = json.loads(MODULE.project_registry_path().read_text(encoding="utf-8"))
        self.assertEqual({entry["path"] for entry in registry["projects"]}, {str(root.resolve()) for root in roots})

    def test_schema_one_requires_migration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "AGENTS.md").write_text("<!-- dev-review-loop:rules:start schema=1 -->\n", encoding="utf-8")
            (root / "TODOs.md").write_text("<!-- dev-review-loop:registry schema=1 -->\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL000", output)

    def test_schema_three_requires_migration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "AGENTS.md").write_text("<!-- dev-review-loop:rules:start schema=3 -->\n", encoding="utf-8")
            (root / "TODOs.md").write_text("<!-- dev-review-loop:registry schema=3 -->\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL000", output)

    def test_pending_unit_cannot_have_started_task(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, state="pending", task_status="in_progress")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL136", output)

    def test_ignored_task_requires_disposition(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, task_status="ignored")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL406", output)

    def test_ignored_task_with_decision_passes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, task_status="ignored", task_disposition="source=user; reason=scope excluded; evidence=request")
            self.assertEqual(self.run_main("--check", str(root))[0], 0)

    def test_ignored_task_rejects_unstructured_disposition(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, task_status="ignored", task_disposition="x")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL406", output)

    def test_input_rejects_legacy_checkbox_state(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            path = root / "TODOs-example.md"
            path.write_text(path.read_text(encoding="utf-8") + "\n- [ ] Legacy task\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL408", output)

    def test_input_rejects_second_canonical_task_table(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            path = root / "TODOs-example.md"
            path.write_text(
                path.read_text(encoding="utf-8")
                + "\n| ID | Task | Light check | Status | Evidence | Disposition |\n"
                + "| --- | --- | --- | --- | --- | --- |\n"
                + "| OLD | Legacy | Check | pending | none | none |\n",
                encoding="utf-8",
            )
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL408", output)

    def test_waived_checklist_requires_disposition(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, checklist_status="waived", checklist_evidence="request")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL213", output)

    def test_waived_checklist_rejects_unstructured_disposition(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(
                root,
                checklist_status="waived",
                checklist_evidence="request",
                checklist_disposition="x",
            )
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL213", output)

    def test_complete_unit_accepts_waived_checklist(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(
                root,
                state="complete",
                task_status="ignored",
                task_disposition="source=user; reason=scope excluded; evidence=request",
                checklist_status="waived",
                checklist_evidence="request",
                checklist_disposition="source=user; reason=scope excluded; evidence=request",
                review="clean",
            )
            self.assertEqual(self.run_main("--check", str(root))[0], 0)

    def test_complete_unit_requires_terminal_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(
                root,
                state="complete",
                checklist_status="pass",
                checklist_evidence="test.log",
                review="clean",
            )
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL132", output)

    def test_complete_unit_detects_stale_scope_revision(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(
                root,
                state="complete",
                task_status="resolved",
                task_evidence="commit",
                checklist_status="pass",
                checklist_evidence="test.log",
                review="clean",
            )
            (root / "src" / "app.py").write_text("value = 2\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL128", output)
            self.assertIn("DRL212", output)

    def test_input_revision_change_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            (root / "requirements.md").write_text("# Changed\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL127", output)

    def test_external_pass_uses_no_revision(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, target="external", checklist_status="pass", checklist_evidence="device observation")
            self.assertEqual(self.run_main("--check", str(root))[0], 0)

    def test_active_scope_overlap_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, unit="alpha")
            alpha_registry = (root / "TODOs.md").read_text(encoding="utf-8")
            self.write_project(root, unit="beta")
            beta_record = (root / "TODOs.md").read_text(encoding="utf-8").split("## Unit: `beta`", 1)[1]
            (root / "TODOs.md").write_text(alpha_registry + "\n## Unit: `beta`" + beta_record, encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL130", output)
            code, output, _ = self.run_main("--check", str(root), "--unit", "alpha")
            self.assertEqual(code, 1)
            self.assertIn("DRL130", output)

    def test_unit_check_is_diagnostic(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, unit="alpha")
            (root / "TODOs-orphan.md").write_text("# Orphan\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root), "--unit", "alpha")
            self.assertEqual(code, 0)
            self.assertIn("diagnostic passed", output)
            self.assertEqual(self.run_main("--check", str(root))[0], 1)

    def test_unit_status_ignores_unrelated_unit_errors(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, tempfile.TemporaryDirectory() as other_temporary:
            root = Path(temporary)
            other = Path(other_temporary)
            self.write_project(root, unit="alpha")
            alpha_registry = (root / "TODOs.md").read_text(encoding="utf-8")
            self.write_project(other, unit="beta", state="pending")
            beta_record = (other / "TODOs.md").read_text(encoding="utf-8").split("## Unit: `beta`", 1)[1]
            (root / "TODOs.md").write_text(alpha_registry + "\n## Unit: `beta`" + beta_record, encoding="utf-8")
            for name in ("TODOs-beta.md", "CHECKLIST-beta.md"):
                (root / name).write_text((other / name).read_text(encoding="utf-8"), encoding="utf-8")
            checklist = root / "CHECKLIST-beta.md"
            checklist.write_text(checklist.read_text(encoding="utf-8").replace("| C001 | T001 |", "| C001 | UNKNOWN |"), encoding="utf-8")
            code, output, _ = self.run_main("--status", str(root), "--unit", "alpha")
            self.assertEqual(code, 0)
            self.assertIn("- alpha:", output)
            self.assertNotIn("beta", output)

    def test_final_review_findings_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, review="findings")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL106", output)

    def test_round_finding_requires_resolution_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, round_number=2)
            checklist = (root / "CHECKLIST-example.md").read_text(encoding="utf-8")
            checklist = checklist.replace("| C001 | T001 |", "| C001 | F001 |")
            (root / "CHECKLIST-example.md").write_text(checklist, encoding="utf-8")
            (root / "TODOs-example-round1.md").write_text(
                """# Review Findings: example Round 1

<!-- dev-review-loop:round unit=example round=1 schema=6 -->

| ID | Expected | Actual | Scope | Evidence | Checklist | Light check | Status | Resolution evidence | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F001 | Expected | Actual | src/app.py | reproduction | C001 | Syntax check | resolved | none | none |
""",
                encoding="utf-8",
            )
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL308", output)

    def test_ignored_round_finding_rejects_unstructured_disposition(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, round_number=2)
            checklist = (root / "CHECKLIST-example.md").read_text(encoding="utf-8")
            (root / "CHECKLIST-example.md").write_text(checklist.replace("| C001 | T001 |", "| C001 | F001 |"), encoding="utf-8")
            (root / "TODOs-example-round1.md").write_text(
                """# Review Findings: example Round 1

<!-- dev-review-loop:round unit=example round=1 schema=6 -->

| ID | Expected | Actual | Scope | Evidence | Checklist | Light check | Status | Resolution evidence | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F001 | Expected | Actual | src/app.py | reproduction | C001 | Syntax check | ignored | none | x |
""",
                encoding="utf-8",
            )
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL309", output)

    def test_status_counts_initial_tasks_and_round_findings(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root, round_number=2)
            checklist = (root / "CHECKLIST-example.md").read_text(encoding="utf-8")
            checklist = checklist.replace("| C001 | T001 |", "| C001 | F001 |")
            (root / "CHECKLIST-example.md").write_text(checklist, encoding="utf-8")
            (root / "TODOs-example-round1.md").write_text(
                """# Review Findings: example Round 1

<!-- dev-review-loop:round unit=example round=1 schema=6 -->

| ID | Expected | Actual | Scope | Evidence | Checklist | Light check | Status | Resolution evidence | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F001 | Expected | Actual | src/app.py | reproduction | C001 | Syntax check | blocked | none | none |
""",
                encoding="utf-8",
            )
            code, output, _ = self.run_main("--status", str(root), "--unit", "example")
            self.assertEqual(code, 0)
            self.assertIn("TODO: pending=1, in_progress=0, blocked=1, resolved=0, ignored=0", output)

    def test_unknown_checklist_source_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write_project(root)
            path = root / "CHECKLIST-example.md"
            path.write_text(path.read_text(encoding="utf-8").replace("| C001 | T001 |", "| C001 | missing |"), encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL215", output)

    def test_missing_path_is_usage_error(self) -> None:
        code, _, error = self.run_main("--check", "/definitely/missing/dev-review-loop-project")
        self.assertEqual(code, 2)
        self.assertIn("does not exist", error)

    def test_schema_five_requires_migration_and_drl002_mentions_schema_six(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "AGENTS.md").write_text("<!-- dev-review-loop:rules:start schema=5 -->\n", encoding="utf-8")
            (root / "TODOs.md").write_text("<!-- dev-review-loop:registry schema=5 -->\n", encoding="utf-8")
            code, output, _ = self.run_main("--check", str(root))
            self.assertEqual(code, 1)
            self.assertIn("DRL000", output)

            (root / "AGENTS.md").write_text("# unmanaged\n", encoding="utf-8")
            (root / "TODOs.md").write_text("# unmanaged\n", encoding="utf-8")
            code2, output2, _ = self.run_main("--check", str(root))
            self.assertEqual(code2, 1)
            self.assertIn("DRL002", output2)
            self.assertIn("schema 6", output2)


if __name__ == "__main__":
    unittest.main()
