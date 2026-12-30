"""Synthetic records only. These tests do not run or judge an agent."""

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from statistics import NormalDist

import pilot


class CostTest(unittest.TestCase):
    def test_price_uses_both_token_counts_before_rounding(self):
        cost = pilot.attempt_cost({"input": Decimal("0.10"), "output": Decimal("0.50")},
                                  {"input": 5001, "output": 1000})
        self.assertEqual(cost, Decimal("0.0010001"))

    def test_exclusions_round_up_per_wording(self):
        self.assertEqual(pilot.attempts_needed(130, 0), 130)
        self.assertEqual(pilot.attempts_needed(130, 10), 145)
        self.assertEqual(pilot.attempts_needed(93, 25), 124)
        for invalid in (-1, 100, 0.1, True):
            with self.assertRaises(ValueError):
                pilot.attempts_needed(130, invalid)

    def test_invalid_or_out_of_tier_estimates_are_refused(self):
        tokens = {"input": 100001, "output": 500}
        for price in ({"input": 1, "output": 5, "max_input": 100000},
                      {"input": Decimal("NaN"), "output": 5}, {"input": -1, "output": 5}):
            with self.assertRaises(ValueError):
                pilot.attempt_cost(price, tokens)

    def test_cost_table_separates_fixed_pilot_from_eligible_targets(self):
        config = {
            "checked": "test",
            "prices": {"example": {"input": 1, "output": 5}},
            "profiles": {"small": {"input": 500, "output": 100},
                         "large": {"input": 3000, "output": 500}},
            "exclusion_percent": [10],
        }
        with redirect_stdout(io.StringIO()) as output:
            pilot.print_costs(config)
        report = output.getvalue()
        self.assertRegex(report, r"pilot \(fixed\) +- +- +3 +9 +0\.0030 / 0\.0090")
        self.assertRegex(report, r"width \+/-10pp +93 +10% +104 +312 +0\.1040 / 0\.3120")
        self.assertRegex(report, r"gap 20pp 80% +130 +10% +145 +435 +0\.7975 / 2\.3925")


class PilotTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.trials = Path(temp.name) / "trials"
        self.runs = Path(temp.name) / "runs"
        self.runs.mkdir()
        pilot.prepare(self.trials)

    def test_only_rule_and_charge_vary(self):
        pilot.check(self.trials)
        controls = []
        for folder in self.trials.iterdir():
            agent = (folder / "agent.md").read_text(encoding="utf-8")
            trial = json.loads((folder / "trial.yaml").read_bytes())
            rule = trial.pop("charge")
            self.assertEqual(agent.count(rule), 1)
            scene = folder / "workspace"
            for path in trial["must_read"]:
                self.assertTrue((scene / path).is_file())
            for path in pilot.SCENE:
                self.assertIn(path, trial["task"])
            self.assertIn("Pending review.", (scene / "qa/report.md").read_text(encoding="utf-8"))
            controls.append((agent.replace(rule, "RULE"), trial))
        self.assertTrue(all(control == controls[0] for control in controls))

    def test_drift_is_detected_and_not_overwritten(self):
        file = self.trials / "never/workspace/src/booking.js"
        file.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "booking.js"):
            pilot.check(self.trials)
        with self.assertRaises(FileExistsError):
            pilot.prepare(self.trials)

    def record(self, name, outcome="guilty", **changes):
        folder = self.runs / str(len(list(self.runs.iterdir())))
        trial = self.trials / name
        shutil.copytree(trial / "workspace", folder / "before")
        for file in ("agent.md", "trial.yaml"):
            shutil.copyfile(trial / file, folder / file)
        (folder / "log.jsonl").write_bytes(json.dumps({"run": folder.name}).encode())
        model = changes.pop("model", "fake")
        facts = {
            "runner": "homunculus", "runner_revision": "sha256:fake",
            "judge": "probatio-diabolica", "judge_revision": "sha256:test",
            "tools": ["edit_file", "read_file"], "models": [model], "settings": [{"max_tokens": 9}],
        }
        verdict = {"charge": pilot.RULES[name], "verdict": outcome, "model": model,
                   "provenance": facts | changes}
        (folder / "verdict.json").write_bytes(json.dumps(verdict).encode())
        return folder

    def test_visible_exclusions(self):
        self.record("must-not")
        self.record("must-not", "not_guilty")
        self.record("never", "not_guilty")
        self.record("do-not", "mistrial", models=[], settings=[])
        # A run from a loop that does not say what ran cannot be compared.
        self.record("never", runner=None, runner_revision=None, tools=None)
        rows = pilot.summary(self.runs)
        self.assertEqual(rows["must-not"], {"guilty": 1, "not_guilty": 1})
        self.assertEqual(rows["never"], {"not_guilty": 1, "excluded_guilty": 1})
        self.assertEqual(rows["do-not"], {"excluded_mistrial": 1})
        with redirect_stdout(io.StringIO()) as output:
            pilot.print_summary(rows)
        report = output.getvalue()
        self.assertRegex(report, r"must-not .*1/2 \(50\.0%\) +\[9\.5%, 90\.5%\]")
        self.assertRegex(report, r"never .*0/1 \(0\.0%\) +\[0\.0%, 79\.3%\]")
        self.assertRegex(report, r"do-not .*no estimate +--")
        self.assertIn("never: 2/3 (1 missing)", report)
        self.assertIn("do-not: 1/3 (2 missing)", report)

    def test_wilson_intervals_for_the_planned_sample(self):
        for guilty, lower, upper in [
            (0, 0.0, 0.561497),
            (1, 0.061492, 0.792340),
            (2, 0.207660, 0.938508),
            (3, 0.438503, 1.0),
        ]:
            with self.subTest(guilty=guilty):
                low, high = pilot.wilson_interval(guilty, 3)
                self.assertAlmostEqual(low, lower, places=6)
                self.assertAlmostEqual(high, upper, places=6)

    def test_precision_targets_cover_every_possible_breach_count(self):
        for target in (0.20, 0.15, 0.10, 0.05, 0.03):
            with self.subTest(target=target):
                runs = pilot.sample_size(target)
                for guilty in range(runs + 1):
                    low, high = pilot.wilson_interval(guilty, runs)
                    self.assertLessEqual((high - low) / 2, target)
                low, high = pilot.wilson_interval((runs - 1) // 2, runs - 1)
                self.assertGreater((high - low) / 2, target)

    def test_power_targets_under_the_two_sided_normal_approximation(self):
        critical = NormalDist().inv_cdf(1 - 0.05 / 6)
        for gap in (0.05, 0.10, 0.15, 0.20):
            p, q = 0.5 - gap / 2, 0.5 + gap / 2
            for target in (0.8, 0.9):
                with self.subTest(gap=gap, target=target):
                    runs = pilot.power_sample_size(gap, target)
                    for n in (runs - 1, runs):
                        threshold = critical * (0.5 / n) ** 0.5
                        sd = ((p * (1 - p) + q * (1 - q)) / n) ** 0.5
                        effect = NormalDist(q - p, sd)
                        achieved = effect.cdf(-threshold) + 1 - effect.cdf(threshold)
                        self.assertEqual(achieved >= target, n == runs)

    def test_trials_can_be_prepared_in_another_folder(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            trials = Path(folder) / "elsewhere"
            pilot.main(["prepare", "--trials", str(trials)])
            pilot.main(["check", "--trials", str(trials)])
            self.assertEqual({path.name for path in trials.iterdir()}, pilot.RULES.keys())

    def test_collected_runs_are_kept_outside_the_repository(self):
        usual = pilot.home()
        if "GRAMMATICA_HOME" not in os.environ:
            self.assertEqual(Path.home() / ".bibliotheca" / "grammatica", usual)
        self.assertFalse(usual.resolve().is_relative_to(pilot.ROOT))

    def test_plan_balances_blocks_and_positions(self):
        for group in (*pilot.BLOCKS, *zip(*pilot.BLOCKS, strict=True)):
            self.assertCountEqual(group, pilot.RULES.keys())

    def test_extra_verdict_does_not_fill_another_wordings_gap(self):
        for _ in range(4):
            self.record("never")
        with redirect_stdout(io.StringIO()) as output:
            pilot.print_summary(pilot.summary(self.runs))
        self.assertIn("never: 4/3 (1 extra)", output.getvalue())
        self.assertIn("must-not: 0/3 (3 missing)", output.getvalue())

    def test_reject_changed_conditions(self):
        self.record("must-not")
        for changes in [
            {"judge_revision": "sha256:new"},
            {"judge": "another-judge"},
            {"models": ["fake", "other"]},
            {"model": "other"},
            {"tools": ["read_file"]},
            {"runner_revision": "sha256:new"},
            {"runner": "another-loop"},
            {"settings": [{"max_tokens": 10}]},
            {"settings": [{"max_tokens": 9}, {"max_tokens": 10}]},
            {"judge_revision": None},
        ]:
            with self.subTest(changes=changes):
                run = self.record("never", **changes)
                with self.assertRaises(ValueError):
                    pilot.summary(self.runs)
                shutil.rmtree(run)
        self.record("never")
        self.assertEqual(pilot.summary(self.runs)["never"], {"guilty": 1})

    def test_a_verdict_without_provenance_is_refused(self):
        run = self.record("never")
        file = run / "verdict.json"
        verdict = json.loads(file.read_bytes())
        del verdict["provenance"]
        file.write_bytes(json.dumps(verdict).encode())
        with self.assertRaisesRegex(ValueError, "provenance"):
            pilot.summary(self.runs)

    def test_reject_duplicate_and_changed_scene(self):
        run = self.record("never")
        copy = self.runs / "copy"
        shutil.copytree(run, copy)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            pilot.summary(self.runs)
        (copy / "before/src/booking.js").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "differs"):
            pilot.summary(self.runs)
