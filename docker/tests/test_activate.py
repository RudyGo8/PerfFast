"""Exercise activation with fake Docker commands and disposable release files."""

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ACTIVATE = Path(__file__).resolve().parents[1] / "activate.sh"
OLD = "a" * 40
NEW = "b" * 40
INDEX = b"<!doctype html>PerfFast\n"

DOCKER = """#!/usr/bin/env python3
import os
from pathlib import Path
import sys

args = sys.argv[1:]
base = Path(os.environ["PERFFAST_REMOTE_BASE"])
scenario = os.environ["SCENARIO"]
tag = os.environ.get("BACKEND_IMAGE_TAG")
old, new = "a" * 40, "b" * 40
first, next_revision = "first_revision", "next_revision"

def record(message):
    with (base / "events").open("a") as events:
        print(message, file=events)

if args[0] == "compose":
    operation = args[5]
    if operation == "run":
        if "--dry-run" in args:
            assert args[6:] == ["--rm", "--no-deps", "-T", "-e", "ENVIRONMENT=prod", "backend", "python", "-m", "scripts.seed_workflows", "--dry-run", "--target-url", ""]
            record("preflight:" + tag)
            sys.exit(scenario == "missing_coo")
        check = sys.stdin.read()
        assert "READ ONLY" in check
        assert args[6:] == ["--rm", "--no-deps", "-T", "-e", "ENVIRONMENT=prod", "backend", "python", "-", "--database"]
        record("probe:" + tag)
        if scenario == "unknown" or (
            scenario in {"db_changed", "advanced"} and tag == old and (base / "attempted").exists()
        ):
            sys.exit(1)
        if scenario == "empty" and not (base / "attempted").exists():
            print(next_revision, "-")
        elif scenario == "empty":
            print(next_revision, next_revision)
        elif (tag == new and scenario in {"upgrade_failure", "success", "advanced"} and not (base / "attempted").exists()) or (
            tag == old and scenario == "old_head_mismatch"
        ):
            print(next_revision, first)
        elif tag == new and scenario == "success" and (base / "attempted").exists():
            print(next_revision, next_revision)
        else:
            print(first, first)
    elif operation == "down":
        record("down:" + Path.cwd().name)
        if (scenario == "stop_failure" and tag == old) or (scenario == "cleanup_failure" and tag == new):
            sys.exit(1)
    elif operation == "exec":
        assert args[6:] == ["-T", "-e", "ENVIRONMENT=prod", "backend", "python", "-m", "scripts.seed_workflows", "--apply", "--target-url", ""]
        record("bootstrap:" + tag)
        if scenario in {"bootstrap_failure", "advanced"}:
            sys.exit(1)
    elif operation == "up":
        record("up:" + tag + ":" + args[-1])
        (base / "attempted").touch()
        if args[-1] == "nginx":
            (base / "frontend").write_text(tag)
        if scenario in {"same_head_failure", "db_changed", "old_head_mismatch"} and tag == new:
            sys.exit(1)
    else:
        sys.exit(2)
elif args[0] == "inspect":
    print("restarting starting" if scenario in {"upgrade_failure", "cleanup_failure"} else "running healthy")
elif args[0] == "logs":
    record("logs:" + args[1])
    print("fake logs")
elif args[0:2] == ["image", "rm"]:
    tag = args[2].split(":", 1)[-1]
    record("image-rm:" + tag)
elif args[0:2] == ["image", "inspect"]:
    tag = args[2].split(":", 1)[-1]
    if scenario == "prune" and tag == "f" * 40:
        sys.exit(1)
elif args[0] == "exec":
    assert args[1:] == ["perffast-test-nginx", "busybox", "wget", "-q", "-T", "5", "-O", "-", "http://127.0.0.1/"]
    frontend = (base / "frontend").read_text()
    record("http:" + frontend)
    content = "<!doctype html>Wrong frontend" if scenario == "bad_http" and frontend == new else "<!doctype html>PerfFast"
    print(content)
elif args[0] == "rm":
    assert args[1:] == ["-f", "perffast-test-nginx", "perffast-test-backend"]
    record("force-remove-candidate")
    sys.exit(1)
elif args[0] == "ps":
    assert args[1:] == ["--format", "{{.Names}}"]
elif args[0:2] != ["image", "inspect"] and args[0] != "load":
    sys.exit(2)
"""


class ActivationTest(unittest.TestCase):
    def activate(self, scenario, *, with_previous=True, reuse=False, with_retired=False):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            commands = base / "bin"
            commands.mkdir()
            docker = commands / "docker"
            docker.write_text(DOCKER)
            docker.chmod(0o755)
            (base / "releases").mkdir()
            if with_previous:
                previous = base / "releases" / OLD
                (previous / "web" / "dist").mkdir(parents=True)
                (previous / "web" / "dist" / "index.html").write_bytes(INDEX)
                (previous / "docker-compose.yaml").touch()
                (base / "current").symlink_to(previous, target_is_directory=True)
            (base / "env.test").write_text("HTTP_PORT=5181\n")
            if with_retired:
                retired = "c" * 40
                (base / "releases" / retired).mkdir()
                (base / "incoming" / retired).mkdir(parents=True)
                (base / "incoming" / OLD).mkdir()
                (base / "releases" / "ACTIVATIONS").write_text(f"t {retired}\nt {OLD}\n")
            incoming = base / "incoming" / NEW
            incoming.mkdir(parents=True)
            (incoming / ".pending").touch()
            (incoming / "MANIFEST").write_text(f"commit={NEW}\nimage=perffast-backend:{NEW}\n")
            shutil.copyfile(ACTIVATE, incoming / "activate.sh")
            for filename in ("docker-compose.yaml", "nginx.test.conf", "backend-image.tar.gz"):
                (incoming / filename).touch()
            web = base / "fixture"
            web.mkdir()
            (web / "app.js").write_text("expected")
            if scenario != "missing_index":
                (web / "index.html").write_bytes(INDEX)
            with tarfile.open(incoming / "web.tar.gz", "w:gz") as archive:
                archive.add(web, arcname=".")
            files = ("docker-compose.yaml", "nginx.test.conf", "web.tar.gz", "backend-image.tar.gz", "MANIFEST", "activate.sh")
            with (incoming / "SHA256SUMS").open("w") as sums:
                for name in files:
                    print(hashlib.sha256((incoming / name).read_bytes()).hexdigest() + "  " + name, file=sums)
            if reuse:
                release = base / "releases" / NEW
                shutil.copytree(web, release / "web" / "dist")
                for name in ("MANIFEST", "docker-compose.yaml", "nginx.test.conf", "SHA256SUMS"):
                    shutil.copyfile(incoming / name, release / name)
                if scenario == "corrupt_asset":
                    (release / "web" / "dist" / "app.js").write_text("corrupt")
            script = incoming / "activate.sh"
            script.chmod(0o755)
            env = dict(os.environ, PERFFAST_REMOTE_BASE=root, PATH=f"{commands}:{os.environ['PATH']}", SCENARIO=scenario)
            result = subprocess.run(["bash", script, NEW], env=env, capture_output=True, text=True, timeout=15)
            events = (base / "events").read_text().splitlines() if (base / "events").exists() else []
            current = (base / "current").resolve().name if (base / "current").exists() else None
            history = base / "releases" / "ACTIVATIONS"
            if with_retired:
                self.assertFalse((base / "releases" / retired).exists())
                self.assertFalse((base / "incoming" / retired).exists())
                self.assertTrue((base / "incoming" / OLD).exists())
                self.assertTrue(incoming.exists())
                self.assertFalse((incoming / ".pending").exists())
            return result, events, current, history.exists()

    def test_missing_coo_keeps_previous_stack_running(self):
        result, events, current, recorded = self.activate("missing_coo")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [f"probe:{NEW}", f"preflight:{NEW}"])
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_unknown_revision_leaves_previous_stack_running(self):
        result, events, current, recorded = self.activate("unknown")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [f"probe:{NEW}"])
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_empty_database_is_rejected_when_a_previous_version_exists(self):
        result, events, current, recorded = self.activate("empty")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [f"probe:{NEW}"])
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_empty_database_can_bootstrap_on_first_activation(self):
        result, events, current, recorded = self.activate("empty", with_previous=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(events, [
            f"probe:{NEW}", f"up:{NEW}:backend", f"bootstrap:{NEW}", f"up:{NEW}:nginx", f"http:{NEW}", f"probe:{NEW}",
        ])
        self.assertEqual(current, NEW)
        self.assertTrue(recorded)

    def test_failed_upgrade_cleans_candidate_and_restores_previous_backend(self):
        result, events, current, recorded = self.activate("upgrade_failure")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}", f"up:{NEW}:backend",
            "logs:perffast-test-backend", "logs:perffast-test-nginx",
            f"down:{NEW}", f"probe:{OLD}", f"up:{OLD}:backend",
        ])
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_failed_same_head_deploy_recovers_previous_backend(self):
        result, events, current, recorded = self.activate("same_head_failure")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}", f"up:{NEW}:backend",
            "logs:perffast-test-backend", "logs:perffast-test-nginx",
            f"down:{NEW}", f"probe:{OLD}",
            f"up:{OLD}:backend", f"up:{OLD}:nginx", f"http:{OLD}",
        ])
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_failed_compose_cleanup_forces_candidate_removal(self):
        result, events, current, recorded = self.activate("cleanup_failure")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}", f"up:{NEW}:backend",
            "logs:perffast-test-backend", "logs:perffast-test-nginx",
            f"down:{NEW}", "force-remove-candidate", f"probe:{OLD}", f"up:{OLD}:backend",
        ])
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_unverifiable_database_does_not_start_previous_or_discard_candidate(self):
        result, events, current, recorded = self.activate("db_changed")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}", f"up:{NEW}:backend",
            "logs:perffast-test-backend", "logs:perffast-test-nginx", f"down:{NEW}", f"probe:{OLD}",
        ])
        self.assertIn("无法安全恢复上一版；保留制品", result.stdout)
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_workflow_failure_after_migration_does_not_start_previous(self):
        result, events, current, recorded = self.activate("advanced")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}", f"up:{NEW}:backend", f"bootstrap:{NEW}",
            "logs:perffast-test-backend", "logs:perffast-test-nginx", f"down:{NEW}",
        ])
        self.assertIn("业务流程写入已开始", result.stdout)
        self.assertIn("无法安全恢复上一版；保留制品", result.stdout)
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_database_behind_previous_head_does_not_trigger_an_upgrade_during_recovery(self):
        result, events, current, recorded = self.activate("old_head_mismatch")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events[-1], f"probe:{OLD}")
        self.assertNotIn(f"up:{OLD}:backend", events)
        self.assertIn("数据库版本不满足自动恢复条件", result.stdout)
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_failure_stopping_previous_stack_prevents_candidate_start(self):
        result, events, current, recorded = self.activate("stop_failure")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}",
            "logs:perffast-test-backend", "logs:perffast-test-nginx", f"down:{NEW}",
            f"probe:{OLD}", f"up:{OLD}:backend", f"up:{OLD}:nginx", f"http:{OLD}",
        ])
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_success_records_activation_after_health_check(self):
        result, events, current, recorded = self.activate("success", with_retired=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}", f"up:{NEW}:backend",
            f"bootstrap:{NEW}", f"up:{NEW}:nginx", f"http:{NEW}", f"probe:{NEW}",
            f"image-rm:{'c' * 40}",
        ])
        self.assertEqual(current, NEW)
        self.assertTrue(recorded)

    def test_existing_web_files_can_be_reused_when_they_match_the_archive(self):
        result, events, current, recorded = self.activate("success", reuse=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}", f"up:{NEW}:backend",
            f"bootstrap:{NEW}", f"up:{NEW}:nginx", f"http:{NEW}", f"probe:{NEW}",
        ])
        self.assertEqual(current, NEW)
        self.assertTrue(recorded)

    def test_bootstrap_failure_stops_candidate_and_does_not_restore_previous(self):
        result, events, current, recorded = self.activate("bootstrap_failure")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}", f"up:{NEW}:backend", f"bootstrap:{NEW}",
            "logs:perffast-test-backend", "logs:perffast-test-nginx",
            f"down:{NEW}",
        ])
        self.assertIn("业务流程写入已开始", result.stdout)
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_corrupt_reused_web_asset_fails_before_database_preflight(self):
        result, events, current, recorded = self.activate("corrupt_asset", reuse=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [])
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_missing_index_fails_before_database_preflight(self):
        result, events, current, recorded = self.activate("missing_index")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [])
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)

    def test_nginx_serving_wrong_index_cannot_switch_current(self):
        result, events, current, recorded = self.activate("bad_http")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(events, [
            f"probe:{NEW}", f"preflight:{NEW}", f"down:{OLD}", f"up:{NEW}:backend", f"bootstrap:{NEW}", f"up:{NEW}:nginx", f"http:{NEW}",
            "logs:perffast-test-backend", "logs:perffast-test-nginx",
            f"down:{NEW}",
        ])
        self.assertIn("业务流程写入已开始", result.stdout)
        self.assertEqual(current, OLD)
        self.assertFalse(recorded)


class PruneTest(unittest.TestCase):
    def run_prune(self, scenario):
        retired, pending_redeploy, previous, unactivated = ("c" * 40, "e" * 40, "d" * 40, "f" * 40)
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            docker = base / "docker"
            docker.write_text(DOCKER)
            docker.chmod(0o755)
            for directory, revisions in (
                ("releases", (OLD, previous, retired, pending_redeploy, "notes")),
                ("incoming", (OLD, previous, retired, pending_redeploy, unactivated, ".upload-in-progress")),
            ):
                for revision in revisions:
                    path = base / directory / revision
                    path.mkdir(parents=True)
                    (path / "docker-compose.yaml").touch()
            (base / "incoming" / pending_redeploy / ".pending").touch()
            (base / "current").symlink_to(base / "releases" / OLD)
            (base / "releases" / "ACTIVATIONS").write_text(
                f"t {retired}\nt {pending_redeploy}\nt {previous}\nt {OLD}\nt {OLD}\ninvalid record\n"
            )
            env = dict(os.environ, PERFFAST_REMOTE_BASE=root, PATH=f"{root}:{os.environ['PATH']}", SCENARIO=scenario)
            result = subprocess.run(["bash", ACTIVATE, "prune"], env=env, capture_output=True, text=True, timeout=15)
            events = (base / "events").read_text().splitlines() if (base / "events").exists() else []
            for name in ("releases", "incoming"):
                self.assertTrue((base / name / OLD).exists())
                self.assertTrue((base / name / previous).exists())
                self.assertTrue((base / name / pending_redeploy).exists())
            self.assertTrue((base / "incoming" / unactivated).exists())
            self.assertTrue((base / "releases" / "notes").exists())
            self.assertTrue((base / "incoming" / ".upload-in-progress").exists())
            self.assertEqual((base / "current").resolve().name, OLD)
            self.assertTrue((base / "releases" / "ACTIVATIONS").exists())
            if scenario == "prune":
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse((base / "releases" / retired).exists())
                self.assertFalse((base / "incoming" / retired).exists())
                self.assertCountEqual(events, [f"probe:{OLD}", f"image-rm:{retired}"])
            else:
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue((base / "releases" / retired).exists())
                self.assertEqual(events, [f"probe:{OLD}"])

    def test_keeps_current_and_previous_distinct_success_across_all_artifacts(self):
        self.run_prune("prune")

    def test_refuses_to_prune_when_database_version_cannot_be_verified(self):
        self.run_prune("unknown")


class MigrationGraphTest(unittest.TestCase):
    def check_graph(self, revisions):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            scripts = base / "migrations" / "versions"
            scripts.mkdir(parents=True)
            (base / "alembic.ini").write_text("[alembic]\nscript_location = migrations\n")
            for i, (revision, parent) in enumerate(revisions):
                (scripts / f"revision_{i}.py").write_text(f"revision = {revision!r}\ndown_revision = {parent!r}\n")
            env = dict(os.environ, PATH=f"{Path(sys.executable).parent}:{os.environ['PATH']}")
            return subprocess.run(
                ["bash", ACTIVATE, "--check-migrations"], cwd=base, env=env, capture_output=True, text=True, timeout=15
            )

    def test_valid_merge_has_one_head(self):
        result = self.check_graph([("start", None), ("a", "start"), ("b", "start"), ("merge", ("a", "b"))])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "merge")

    def test_duplicate_missing_or_multiple_heads_are_rejected(self):
        for revisions in (
            [("start", None), ("other", "missing")],
            [("start", None), ("a", "start"), ("b", "start")],
            [("start", None), ("duplicate", "start"), ("duplicate", "start")],
            [],
        ):
            with self.subTest(revisions=revisions):
                result = self.check_graph(revisions)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Alembic", result.stderr)


if __name__ == "__main__":
    unittest.main()
