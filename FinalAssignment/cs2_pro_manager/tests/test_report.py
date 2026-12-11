import unittest

from cs2pm import analysis, report
from cs2pm.verify import verify_numbers
from tests.helpers import changes, long_rows
import pandas as pd


def sample_facts():
    parts = [long_rows("Alpha", "Zed", "2026-01-01", [1, 0] * 15 + [1] * 14 + [0] * 2)]
    df = pd.concat(parts, ignore_index=True)
    day = (pd.Timestamp("2026-01-01") + pd.Timedelta(days=30)).date().isoformat()
    return analysis.roster_impact(df, changes(("Alpha", day)), "Alpha", day)


class VerifyTests(unittest.TestCase):
    def test_numbers_from_facts_pass(self):
        facts = {"win_rate_pct": 55.0, "n": 20}
        self.assertTrue(verify_numbers("They won 55.0% of 20 maps.", facts).ok)

    def test_invented_number_is_caught(self):
        res = verify_numbers("They won 61.5% of 20 maps.", {"win_rate_pct": 55.0, "n": 20})
        self.assertEqual(res.unverified, ["61.5"])

    def test_rounding_to_the_texts_own_precision_is_allowed(self):
        facts = {"win_rate_pct": 55.4}
        self.assertTrue(verify_numbers("About 55 percent.", facts).ok)         # 55.4 rounds to 55
        self.assertFalse(verify_numbers("About 56 percent.", facts).ok)        # 56 is not a rounding of 55.4
        self.assertFalse(verify_numbers("Exactly 55.9 percent.", facts).ok)    # more precise than the data

    def test_negative_numbers_match_by_magnitude(self):
        self.assertTrue(verify_numbers("It fell by 4.5 points.", {"delta": -4.5}).ok)

    def test_dates_are_not_statistics(self):
        self.assertTrue(verify_numbers("On 2026-03-14 they changed.", {"x": 1}).ok)

    def test_digits_inside_names_are_ignored(self):
        facts = {"players_in": "s1mple7", "team": "Team 9"}
        self.assertTrue(verify_numbers("s1mple7 joined Team 9.", facts).ok)

    def test_list_markers_are_not_counted(self):
        self.assertTrue(verify_numbers("1. First point\n2) Second point", {"n": 1}).ok)

    def test_booleans_are_not_numbers(self):
        self.assertFalse(verify_numbers("There were 1 maps.", {"flag": True}).ok)


class TemplateReportTests(unittest.TestCase):
    def test_impact_template_always_verifies(self):
        facts = sample_facts()
        rep = report.generate_report(facts, use_llm=False)
        self.assertTrue(rep.verification.ok, rep.verification.unverified)
        self.assertEqual(rep.source, "Template writer")
        self.assertIn(facts["verdict"], rep.text)

    def test_scouting_template_verifies(self):
        parts = [long_rows("Us", "Them", "2026-01-01", [1] * 8), long_rows("Them", "Us", "2026-01-01", [0] * 8)]
        facts = analysis.scouting(pd.concat(parts, ignore_index=True), changes(), "Us", "Them")
        rep = report.generate_report(facts, use_llm=False)
        self.assertTrue(rep.verification.ok, rep.verification.unverified)

    def test_insufficient_data_report_hides_the_p_value(self):
        df = long_rows("Alpha", "Zed", "2026-01-01", [1, 0] * 15 + [1] * 5)
        day = (pd.Timestamp("2026-01-01") + pd.Timedelta(days=30)).date().isoformat()
        facts = analysis.roster_impact(df, changes(("Alpha", day)), "Alpha", day)
        text = report.generate_report(facts, use_llm=False).text
        self.assertEqual(facts["verdict"], "insufficient data")
        self.assertNotIn("p =", text)
        self.assertNotIn("p <", text)


class LlmGuardrailTests(unittest.TestCase):
    """The LLM is a fake function, so these run offline and deterministically."""

    def test_clean_llm_draft_is_accepted(self):
        facts = sample_facts()
        good = lambda f, fb: f"Alpha's verdict is {f['verdict']} on {f['before']['n']} maps before."
        rep = report.generate_report(facts, llm=good)
        self.assertEqual(rep.source, "AI writer")

    def test_invented_number_triggers_one_retry_with_feedback(self):
        facts, calls = sample_facts(), []

        def llm(f, feedback):
            calls.append(feedback)
            return "Alpha won 99.9% of maps." if feedback is None else f"Verdict: {f['verdict']}."

        rep = report.generate_report(facts, llm=llm)
        self.assertEqual(len(calls), 2)
        self.assertIn("99.9", calls[1])
        self.assertEqual(rep.source, "AI writer")

    def test_two_bad_drafts_fall_back_to_the_template(self):
        rep = report.generate_report(sample_facts(), llm=lambda f, fb: "They won 99.9% of maps.")
        self.assertIn("rejected", rep.source)
        self.assertEqual(rep.rejected_numbers, ("99.9",))
        self.assertTrue(rep.verification.ok)            # what is shown is the verified template

    def test_llm_outage_falls_back_without_crashing(self):
        def broken(f, fb):
            raise ConnectionError("network down")
        with self.assertLogs("cs2pm.report", level="WARNING"):
            rep = report.generate_report(sample_facts(), llm=broken)
        self.assertIn("unavailable", rep.source)
        self.assertTrue(rep.verification.ok)


if __name__ == "__main__":
    unittest.main()
