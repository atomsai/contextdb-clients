from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any

import yaml


ROOT = Path(__file__).resolve().parents[2]
ACTION_DIR = ROOT / "memory-ci" / "action"
ACTION_METADATA = ROOT / "action.yml"
RUN_SCRIPT = ACTION_DIR / "run.sh"
FINISH_SCRIPT = ACTION_DIR / "finish.sh"
EXAMPLE_WORKFLOW = ACTION_DIR / "examples" / "github-actions.yml"
ACTION_README = ACTION_DIR / "README.md"

EXPECTED_INPUTS = {
    "token",
    "project-id",
    "suite-id",
    "baseline-run-id",
    "idempotency-key",
    "timeout-seconds",
    "poll-interval",
    "allow-no-baseline",
    "upload-artifacts",
}
EXPECTED_OUTPUTS = {"exit-code", "json-path", "junit-path"}
SECRET = "cbe_action secret;$(printf should-not-run)"


def load_yaml(path: Path) -> dict[str, Any]:
    loaded = yaml.safe_load(path.read_text())
    if not isinstance(loaded, dict):
        raise AssertionError(f"{path.relative_to(ROOT)} must contain a mapping")
    return loaded


def parse_github_outputs(path: Path) -> dict[str, str]:
    outputs: dict[str, str] = {}
    for line in path.read_text().splitlines():
        key, separator, value = line.partition("=")
        if not separator or not key:
            raise AssertionError(f"malformed GitHub output line: {line!r}")
        if key in outputs:
            raise AssertionError(f"duplicate GitHub output: {key}")
        outputs[key] = value
    return outputs


def public_boundary_terms() -> set[str]:
    tree = ast.parse((ROOT / "scripts" / "check_public_boundary.py").read_text())
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(
            isinstance(target, ast.Name) and target.id == "FORBIDDEN"
            for target in node.targets
        ):
            value = ast.literal_eval(node.value)
            if isinstance(value, set) and all(
                isinstance(item, str) for item in value
            ):
                return value
    raise AssertionError("could not load the public boundary terms")


class ActionMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.metadata = load_yaml(ACTION_METADATA)

    def test_composite_action_has_exact_inputs_and_outputs(self) -> None:
        inputs = self.metadata["inputs"]
        outputs = self.metadata["outputs"]
        self.assertEqual(set(inputs), EXPECTED_INPUTS)
        self.assertEqual(set(outputs), EXPECTED_OUTPUTS)
        self.assertEqual(self.metadata["runs"]["using"], "composite")
        self.assertNotIn("main", self.metadata["runs"])
        self.assertNotIn("post", self.metadata["runs"])

        for required_input in ("token", "project-id", "suite-id"):
            self.assertIs(inputs[required_input]["required"], True)
            self.assertNotIn("default", inputs[required_input])

        for optional_input in EXPECTED_INPUTS - {
            "token",
            "project-id",
            "suite-id",
        }:
            self.assertIs(inputs[optional_input]["required"], False)

        self.assertNotIn("default", inputs["baseline-run-id"])
        self.assertNotIn("default", inputs["idempotency-key"])
        self.assertEqual(inputs["timeout-seconds"]["default"], "1800")
        self.assertEqual(inputs["poll-interval"]["default"], "2")
        self.assertEqual(inputs["allow-no-baseline"]["default"], "false")
        self.assertEqual(inputs["upload-artifacts"]["default"], "true")

        self.assertEqual(
            outputs["exit-code"]["value"],
            "${{ steps.run-memory-ci.outputs.exit-code }}",
        )
        self.assertEqual(
            outputs["json-path"]["value"],
            "${{ steps.run-memory-ci.outputs.json-path }}",
        )
        self.assertEqual(
            outputs["junit-path"]["value"],
            "${{ steps.run-memory-ci.outputs.junit-path }}",
        )

    def test_action_sets_up_python_and_installs_only_the_pinned_cli(self) -> None:
        steps = self.metadata["runs"]["steps"]
        setup = steps[0]
        install = steps[1]

        self.assertEqual(setup["uses"], "actions/setup-python@v5")
        self.assertEqual(setup["with"]["python-version"], "3.12")
        self.assertEqual(
            install["run"],
            "python -m pip install contextdb-memory-ci==0.1.0a1",
        )
        self.assertEqual(install["shell"], "bash")
        self.assertEqual(
            ACTION_METADATA.read_text().count(
                "contextdb-memory-ci==0.1.0a1"
            ),
            1,
        )

    def test_token_is_only_mapped_to_the_cli_environment(self) -> None:
        metadata_text = ACTION_METADATA.read_text()
        steps = self.metadata["runs"]["steps"]
        run_step = next(step for step in steps if step.get("id") == "run-memory-ci")
        token_expression = "${{ inputs.token }}"

        self.assertEqual(metadata_text.count(token_expression), 1)
        self.assertEqual(
            run_step["env"]["CONTEXTDB_EVAL_TOKEN"],
            token_expression,
        )
        for step in steps:
            command = step.get("run", "")
            self.assertNotIn(token_expression, command)
            self.assertNotRegex(command, r"\$\{\{\s*secrets[.\[]")

        self.assertNotIn("--token", RUN_SCRIPT.read_text())
        self.assertNotIn("CONTEXTDB_EVAL_TOKEN", RUN_SCRIPT.read_text())

    def test_non_secret_inputs_reach_the_argument_script_through_env(self) -> None:
        steps = self.metadata["runs"]["steps"]
        run_step = next(step for step in steps if step.get("id") == "run-memory-ci")
        expected = {
            "CONTEXTDB_ACTION_PROJECT_ID": "${{ inputs.project-id }}",
            "CONTEXTDB_ACTION_SUITE_ID": "${{ inputs.suite-id }}",
            "CONTEXTDB_ACTION_BASELINE_RUN_ID": (
                "${{ inputs.baseline-run-id }}"
            ),
            "CONTEXTDB_ACTION_IDEMPOTENCY_KEY": (
                "${{ inputs.idempotency-key }}"
            ),
            "CONTEXTDB_ACTION_TIMEOUT_SECONDS": (
                "${{ inputs.timeout-seconds }}"
            ),
            "CONTEXTDB_ACTION_POLL_INTERVAL": "${{ inputs.poll-interval }}",
            "CONTEXTDB_ACTION_ALLOW_NO_BASELINE": (
                "${{ inputs.allow-no-baseline }}"
            ),
        }
        for name, expression in expected.items():
            self.assertEqual(run_step["env"][name], expression)

        self.assertNotRegex(
            run_step["run"],
            r"\$\{\{\s*inputs\.",
        )
        self.assertIn('"$CONTEXTDB_ACTION_PATH/', run_step["run"])

    def test_upload_runs_before_an_always_finish_step(self) -> None:
        steps = self.metadata["runs"]["steps"]
        upload = steps[-2]
        finish = steps[-1]

        self.assertEqual(upload["uses"], "actions/upload-artifact@v4")
        self.assertEqual(
            upload["if"],
            "always() && inputs.upload-artifacts == 'true'",
        )
        self.assertEqual(upload["with"]["if-no-files-found"], "ignore")
        self.assertEqual(
            upload["with"]["name"],
            "contextdb-memory-ci-${{ github.run_id }}-${{ github.run_attempt }}",
        )
        self.assertEqual(
            set(re.findall(r"\$\{\{\s*([^}]+?)\s*\}\}", upload["with"]["name"])),
            {"github.run_id", "github.run_attempt"},
        )
        self.assertIn(
            "${{ steps.run-memory-ci.outputs.json-path }}",
            upload["with"]["path"],
        )
        self.assertIn(
            "${{ steps.run-memory-ci.outputs.junit-path }}",
            upload["with"]["path"],
        )

        self.assertEqual(finish["if"], "always()")
        self.assertEqual(finish["shell"], "bash")
        self.assertEqual(
            finish["env"]["CONTEXTDB_ACTION_EXIT_CODE"],
            "${{ steps.run-memory-ci.outputs.exit-code }}",
        )
        self.assertTrue(finish["run"].endswith("/memory-ci/action/finish.sh\""))

    def test_action_surface_contains_no_hosted_implementation_or_js(self) -> None:
        production_files = [
            ACTION_METADATA,
            RUN_SCRIPT,
            FINISH_SCRIPT,
            ACTION_README,
            EXAMPLE_WORKFLOW,
        ]
        for path in production_files:
            self.assertTrue(path.is_file(), path)

        for path in production_files:
            text = path.read_text()
            lowered = text.lower()
            for term in public_boundary_terms():
                self.assertNotIn(term, text, path)
            self.assertNotRegex(lowered, r"\bcurl\b")
            self.assertNotRegex(
                lowered,
                r"\blocalstorage\b|\bsessionstorage\b|"
                r"\blocal storage\b|\bsession storage\b",
            )

        javascript_suffixes = {".js", ".cjs", ".mjs", ".map"}
        javascript_files = [
            path
            for path in ACTION_DIR.rglob("*")
            if path.is_file() and path.suffix.lower() in javascript_suffixes
        ]
        self.assertEqual(javascript_files, [])

    def test_example_and_workflows_parse_as_yaml(self) -> None:
        self.assertIsInstance(load_yaml(EXAMPLE_WORKFLOW), dict)
        self.assertIsInstance(load_yaml(ROOT / ".github" / "workflows" / "ci.yml"), dict)


class ShellScriptTests(unittest.TestCase):
    def make_fake_cli(self, root: Path) -> Path:
        bin_dir = root / "bin"
        bin_dir.mkdir()
        fake_cli = bin_dir / "contextdb-memory-ci"
        fake_cli.write_text(
            textwrap.dedent(
                f"""\
                #!{sys.executable}
                import json
                import os
                import sys
                from pathlib import Path

                arguments = sys.argv[1:]
                capture = {{
                    "arguments": arguments,
                    "token_present": bool(os.environ.get("CONTEXTDB_EVAL_TOKEN")),
                }}
                Path(os.environ["FAKE_CAPTURE"]).write_text(json.dumps(capture))

                for option, payload in (
                    ("--json-output", '{{"status":"fake"}}'),
                    ("--junit-output", '<testsuite name="fake"/>'),
                ):
                    index = arguments.index(option)
                    Path(arguments[index + 1]).write_text(payload)

                print("fake Memory CI output")
                print("fake Memory CI diagnostic", file=sys.stderr)
                raise SystemExit(int(os.environ["FAKE_EXIT_CODE"]))
                """
            )
        )
        fake_cli.chmod(0o755)
        return bin_dir

    def run_script(
        self,
        root: Path,
        *,
        fake_exit_code: int,
        overrides: dict[str, str] | None = None,
    ) -> tuple[subprocess.CompletedProcess[str], dict[str, str], dict[str, Any]]:
        runner_temp = root / "runner temp"
        runner_temp.mkdir()
        github_output = root / "github-output.txt"
        github_output.touch()
        summary = root / "summary.md"
        capture = root / "capture.json"
        bin_dir = self.make_fake_cli(root)

        env = os.environ.copy()
        env.update(
            {
                "PATH": f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
                "RUNNER_TEMP": str(runner_temp),
                "GITHUB_OUTPUT": str(github_output),
                "GITHUB_STEP_SUMMARY": str(summary),
                "CONTEXTDB_EVAL_TOKEN": SECRET,
                "CONTEXTDB_ACTION_PROJECT_ID": "project_123",
                "CONTEXTDB_ACTION_SUITE_ID": "suite_123",
                "CONTEXTDB_ACTION_BASELINE_RUN_ID": "",
                "CONTEXTDB_ACTION_IDEMPOTENCY_KEY": "",
                "CONTEXTDB_ACTION_TIMEOUT_SECONDS": "1800",
                "CONTEXTDB_ACTION_POLL_INTERVAL": "2",
                "CONTEXTDB_ACTION_ALLOW_NO_BASELINE": "false",
                "FAKE_EXIT_CODE": str(fake_exit_code),
                "FAKE_CAPTURE": str(capture),
            }
        )
        if overrides:
            env.update(overrides)

        completed = subprocess.run(
            ["bash", str(RUN_SCRIPT)],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        return (
            completed,
            parse_github_outputs(github_output),
            json.loads(capture.read_text()),
        )

    def assert_safe_run(
        self,
        root: Path,
        completed: subprocess.CompletedProcess[str],
        outputs: dict[str, str],
        capture: dict[str, Any],
        expected_exit_code: str,
    ) -> None:
        self.assertEqual(completed.returncode, 0)
        self.assertEqual(set(outputs), EXPECTED_OUTPUTS)
        self.assertEqual(outputs["exit-code"], expected_exit_code)
        self.assertTrue(capture["token_present"])
        self.assertNotIn(SECRET, completed.stdout)
        self.assertNotIn(SECRET, completed.stderr)
        self.assertNotIn(SECRET, "\n".join(outputs.values()))
        self.assertNotIn(SECRET, "\n".join(capture["arguments"]))

        runner_temp = (root / "runner temp").resolve()
        json_path = Path(outputs["json-path"]).resolve()
        junit_path = Path(outputs["junit-path"]).resolve()
        json_path.relative_to(runner_temp)
        junit_path.relative_to(runner_temp)
        self.assertEqual(json.loads(json_path.read_text()), {"status": "fake"})
        self.assertEqual(junit_path.read_text(), '<testsuite name="fake"/>')

        arguments = capture["arguments"]
        self.assertIn("--github-summary", arguments)
        self.assertEqual(
            arguments[arguments.index("--json-output") + 1],
            outputs["json-path"],
        )
        self.assertEqual(
            arguments[arguments.index("--junit-output") + 1],
            outputs["junit-path"],
        )

    def test_run_captures_zero_one_and_two_but_returns_zero(self) -> None:
        for cli_exit_code in (0, 1, 2):
            with self.subTest(cli_exit_code=cli_exit_code):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    completed, outputs, capture = self.run_script(
                        root,
                        fake_exit_code=cli_exit_code,
                    )
                    self.assert_safe_run(
                        root,
                        completed,
                        outputs,
                        capture,
                        str(cli_exit_code),
                    )
                    arguments = capture["arguments"]
                    self.assertNotIn("--baseline-run-id", arguments)
                    self.assertNotIn("--idempotency-key", arguments)
                    self.assertNotIn("--allow-no-baseline", arguments)

    def test_run_normalizes_any_other_cli_exit_to_two(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            completed, outputs, capture = self.run_script(
                root,
                fake_exit_code=17,
            )
            self.assert_safe_run(root, completed, outputs, capture, "2")

    def test_optional_values_and_metacharacters_remain_single_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "should-not-exist"
            values = {
                "CONTEXTDB_ACTION_PROJECT_ID": (
                    f"project with spaces;$(touch {marker}) * [abc]"
                ),
                "CONTEXTDB_ACTION_SUITE_ID": "suite with spaces & punctuation",
                "CONTEXTDB_ACTION_BASELINE_RUN_ID": (
                    "baseline with spaces; echo not-a-command"
                ),
                "CONTEXTDB_ACTION_IDEMPOTENCY_KEY": (
                    "retry key $(printf not-a-command)"
                ),
                "CONTEXTDB_ACTION_TIMEOUT_SECONDS": "12.5",
                "CONTEXTDB_ACTION_POLL_INTERVAL": "0.25",
                "CONTEXTDB_ACTION_ALLOW_NO_BASELINE": "true",
            }
            completed, outputs, capture = self.run_script(
                root,
                fake_exit_code=0,
                overrides=values,
            )
            self.assert_safe_run(root, completed, outputs, capture, "0")
            self.assertFalse(marker.exists())

            arguments = capture["arguments"]
            expected_options = {
                "--project-id": values["CONTEXTDB_ACTION_PROJECT_ID"],
                "--suite-id": values["CONTEXTDB_ACTION_SUITE_ID"],
                "--baseline-run-id": values[
                    "CONTEXTDB_ACTION_BASELINE_RUN_ID"
                ],
                "--idempotency-key": values[
                    "CONTEXTDB_ACTION_IDEMPOTENCY_KEY"
                ],
                "--timeout-seconds": values[
                    "CONTEXTDB_ACTION_TIMEOUT_SECONDS"
                ],
                "--poll-interval": values[
                    "CONTEXTDB_ACTION_POLL_INTERVAL"
                ],
            }
            for option, expected_value in expected_options.items():
                self.assertEqual(arguments.count(option), 1)
                self.assertEqual(
                    arguments[arguments.index(option) + 1],
                    expected_value,
                )
            self.assertEqual(arguments.count("--allow-no-baseline"), 1)

    def test_run_script_uses_array_without_xtrace_or_environment_echo(self) -> None:
        script = RUN_SCRIPT.read_text()
        self.assertIn("arguments=(", script)
        self.assertIn('contextdb-memory-ci "${arguments[@]}"', script)
        self.assertIn("set +e", script)
        self.assertNotRegex(script, r"(?m)^\s*set\s+[-+][^\n]*x")
        self.assertNotRegex(script, r"(^|\s)(env|printenv)(\s|$)")
        self.assertNotIn("eval ", script)

    def test_finish_returns_only_valid_captured_codes(self) -> None:
        for value, expected in (
            ("0", 0),
            ("1", 1),
            ("2", 2),
            ("", 2),
            ("00", 2),
            ("01", 2),
            ("3", 2),
            (" 1", 2),
            ("1 ", 2),
            ("1\n", 2),
            ("not-a-code", 2),
        ):
            with self.subTest(value=value):
                env = os.environ.copy()
                env["CONTEXTDB_ACTION_EXIT_CODE"] = value
                completed = subprocess.run(
                    ["bash", str(FINISH_SCRIPT)],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(completed.returncode, expected)

        missing_env = os.environ.copy()
        missing_env.pop("CONTEXTDB_ACTION_EXIT_CODE", None)
        completed = subprocess.run(
            ["bash", str(FINISH_SCRIPT)],
            cwd=ROOT,
            env=missing_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
