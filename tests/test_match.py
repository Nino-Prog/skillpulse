"""Unit tests for the matcher's tricky cases (run: python -m unittest discover tests)."""
import unittest

from skillpulse.match import load_taxonomy, match, requirements_start

RULES = load_taxonomy()


def skills(text):
    return {m["skill"] for m in match(text, RULES)}


class TestAmbiguousNames(unittest.TestCase):
    def test_go_language_vs_verb(self):
        self.assertIn("Go", skills("Experience with Python, Go, or Rust."))
        self.assertIn("Go", skills("We write services in Golang."))
        self.assertNotIn("Go", skills("You will go to market with the sales team. Let's go!"))

    def test_r_language_vs_rnd(self):
        self.assertIn("R", skills("Proficiency in SQL, R, or Python"))
        self.assertNotIn("R", skills("Partner with R&D and Product. R. Smith, recruiter"))

    def test_java_vs_javascript(self):
        self.assertEqual(skills("Strong JavaScript skills") & {"Java", "JavaScript"}, {"JavaScript"})
        self.assertIn("Java", skills("Backend in Java and Kotlin"))

    def test_sap_case(self):
        self.assertIn("SAP", skills("Experience with SAP S/4HANA"))
        self.assertNotIn("SAP", skills("respond asap to customers"))

    def test_react_verb(self):
        self.assertNotIn("React", skills("You react quickly to incidents"))
        self.assertIn("React", skills("Frontend in React and TypeScript"))

    def test_cpp_and_csharp(self):
        self.assertTrue({"C++", "C#"} <= skills("C++ and C# (.NET) experience"))


class TestRequirementsSection(unittest.TestCase):
    TEXT = ("About us\nOur customers load data into Snowflake every day.\n"
            "What you'll bring\n- 3+ years of Python and dbt\n")

    def test_finds_heading(self):
        self.assertIsNotNone(requirements_start(self.TEXT))

    def test_blurb_vs_requirement(self):
        found = {m["skill"]: m["in_requirements"] for m in match(self.TEXT, RULES)}
        self.assertFalse(found["Snowflake"])
        self.assertTrue(found["Python"])
        self.assertTrue(found["dbt"])


if __name__ == "__main__":
    unittest.main()
