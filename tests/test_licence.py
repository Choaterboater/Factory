"""factory.licence: the licence classifier the scout uses before a repo becomes an idea or a skill (idea #32)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # lets `python -m unittest tests.test_licence` find _home
import _home  # noqa: E402,F401  (must precede factory imports: temp FACTORY_HOME)

import unittest
from pathlib import Path

from factory.licence import blocked_repo, entry_check, licence_verdict, repo_refs

FIX = Path(__file__).parent / "fixtures" / "licences"


def text(name):
    return (FIX / name).read_text(encoding="utf-8")


class FixtureVerdictTest(unittest.TestCase):
    """Criterion 3: each real-world excerpt gets the right verdict."""

    def check(self, name, verdict, category=None, spdx="NOASSERTION"):
        got = licence_verdict(spdx, text(name))
        self.assertEqual(got["verdict"], verdict, got)
        self.assertEqual(got["source"], "file")
        self.assertEqual(got["spdx"], spdx)
        if category:
            self.assertEqual(got["category"], category, got)
        return got

    def test_c3_mitnc_is_block(self):
        got = self.check("mitnc.txt", "block", "ai-excluded")
        self.assertIn("excludes AI", got["reason"])

    def test_c3_polyform_noncommercial_is_ideas_only(self):
        self.check("polyform-noncommercial.txt", "ideas-only", "non-commercial")

    def test_c3_bsl_is_ideas_only(self):
        self.check("bsl-1.1.txt", "ideas-only", "source-available")

    def test_c3_cc_by_nc_sa_is_ideas_only(self):
        self.check("cc-by-nc-sa.txt", "ideas-only", "non-commercial")

    def test_c3_mit_github_failed_to_match_is_ok(self):
        self.check("mit-unmatched.txt", "ok", "permissive")

    def test_c3_mit_code_cc_by_docs_split_is_ok(self):
        self.check("mit-code-cc-by-docs.txt", "ok", "permissive")

    def test_c3_mixed_per_directory_is_review(self):
        self.check("mixed-per-directory.txt", "review", "unknown")

    def test_c3_fixtures_are_short_excerpts(self):
        files = sorted(FIX.glob("*.txt"))
        self.assertGreaterEqual(len(files), 7)
        for f in files:
            self.assertLessEqual(len(f.read_text(encoding="utf-8").splitlines()), 40, f.name)


class BareMentionTest(unittest.TestCase):
    """Criteria 4 and 5: naming Claude is not an exclusion; block wins over the MIT grant."""

    def test_c4_copyright_claude_martin_mit_is_ok(self):
        self.assertEqual(licence_verdict("NOASSERTION", text("mit-claude-martin.txt"))["verdict"], "ok")

    def test_c4_awesome_list_mentioning_claude_code_under_cc_by_nc_is_ideas_only(self):
        got = licence_verdict("NOASSERTION", text("awesome-list-cc-by-nc.txt"))
        self.assertEqual(got["verdict"], "ideas-only", got)

    def test_c5_mitnc_blocks_despite_mit_grant(self):
        t = text("mitnc.txt")
        self.assertIn("Permission is hereby granted, free of charge", t)
        self.assertEqual(licence_verdict("NOASSERTION", t)["verdict"], "block")

    def test_c5_exclusion_near_ai_party_blocks_without_marker(self):
        t = ("Permission is hereby granted, free of charge, to any person. However, use of this software to "
             "train any machine learning model is prohibited.")
        self.assertEqual(licence_verdict("NOASSERTION", t)["verdict"], "block")

    def test_c5_exclusion_far_from_ai_party_does_not_block(self):
        t = ("This software was built with help from Claude. " + "Filler text that says nothing. " * 10
             + "Permission is hereby granted, free of charge, to any person; the warranty excluding nothing.")
        self.assertEqual(licence_verdict("NOASSERTION", t)["verdict"], "ok")

    def test_c5_unlicense_commercial_or_non_commercial_is_ok(self):
        t = ("This is free and unencumbered software released into the public domain. Anyone is free to copy, "
             "modify, publish, use, compile, sell, or distribute this software, for any purpose, commercial or "
             "non-commercial, and by any means.")
        self.assertEqual(licence_verdict("NOASSERTION", t)["verdict"], "ok")

    def test_c5_mit_with_nc_marker_is_not_ok(self):
        t = "Permission is hereby granted, free of charge, to any person. Assets are CC-BY-ND-4.0."
        self.assertNotEqual(licence_verdict("NOASSERTION", t)["verdict"], "ok")

    def test_c5_all_rights_reserved_without_grant_is_proprietary(self):
        got = licence_verdict("NOASSERTION", "Copyright (c) 2026 Acme. All rights reserved.")
        self.assertEqual((got["verdict"], got["category"]), ("ideas-only", "proprietary"))


class SpdxOnlyTest(unittest.TestCase):
    """Criterion 6: verdicts from the SPDX id alone."""

    def test_c6_mit_is_ok(self):
        got = licence_verdict("MIT")
        self.assertEqual((got["verdict"], got["category"], got["source"]), ("ok", "permissive", "spdx"))

    def test_c6_gpl_and_agpl_are_ideas_only_copyleft(self):
        for spdx in ("GPL-3.0", "AGPL-3.0", "LGPL-2.1", "MPL-2.0", "CC-BY-SA-4.0"):
            got = licence_verdict(spdx)
            self.assertEqual(got["verdict"], "ideas-only", spdx)
            self.assertIn("copyleft", got["reason"])

    def test_c6_empty_is_ideas_only_all_rights_reserved(self):
        got = licence_verdict("")
        self.assertEqual(got["verdict"], "ideas-only")
        self.assertIn("all rights reserved", got["reason"])
        self.assertEqual(licence_verdict(None)["verdict"], "ideas-only")

    def test_c6_noassertion_is_review_and_never_ok(self):
        self.assertEqual(licence_verdict("NOASSERTION")["verdict"], "review")
        for spdx in ("NOASSERTION", "noassertion", "WTFPL", "LicenseRef-x", "other"):
            self.assertNotEqual(licence_verdict(spdx)["verdict"], "ok", spdx)


class BlockedRepoTest(unittest.TestCase):
    REG = {"the-shop/mitnc": {"license": "NOASSERTION", "licence_check": {"verdict": "block"}},
           "wrong-nebula/sculta": {"license": "GPL-3.0"},
           "a/b": {"license": "MIT", "licence_check": {"verdict": "ok"}}}

    def test_blocked_repo_finds_block_case_insensitive(self):
        self.assertEqual(blocked_repo("SKILL: foo: technique from The-Shop/MITNC.", self.REG), "the-shop/mitnc")
        self.assertEqual(blocked_repo("see a/b and the-shop/mitnc", self.REG), "the-shop/mitnc")

    def test_blocked_repo_none_for_other_verdicts_and_unknown_repos(self):
        self.assertIsNone(blocked_repo("from wrong-nebula/sculta and a/b", self.REG))
        self.assertIsNone(blocked_repo("nothing here, x/y is not in the registry", self.REG))
        self.assertIsNone(blocked_repo("", self.REG))

    def test_repo_refs_and_entry_check(self):
        self.assertEqual(repo_refs("a/b then wrong-nebula/sculta then a/b", self.REG), ["a/b", "wrong-nebula/sculta"])
        self.assertEqual(entry_check(self.REG["wrong-nebula/sculta"])["verdict"], "ideas-only")
        self.assertEqual(entry_check(self.REG["the-shop/mitnc"])["verdict"], "block")

    def test_blocked_repo_finds_github_urls(self):
        """REVIEW 3: agents cite repos by URL; the bare-token scan only saw github.com/the-shop."""
        for text in ("technique from https://github.com/the-shop/mitnc", "see github.com/the-shop/mitnc.",
                     "[x](https://github.com/the-shop/mitnc)", "https://github.com/The-Shop/MITNC.git",
                     "https://github.com/the-shop/mitnc/blob/main/LICENSE"):
            self.assertEqual(blocked_repo(text, self.REG), "the-shop/mitnc", text)
        self.assertEqual(repo_refs("https://github.com/a/b and the-shop/mitnc", self.REG), ["a/b", "the-shop/mitnc"])
        self.assertIsNone(blocked_repo("https://github.com/the-shop/mitnc-fork", self.REG))


class CopyleftAndCc0TextTest(unittest.TestCase):
    """REVIEW 2: CC0 needs its own grant, not a mention; ShareAlike/GPL texts are copyleft ideas-only."""
    CC0 = ("CC0 1.0 Universal ... the Affirmer hereby overtly, fully, permanently, irrevocably and unconditionally "
           "waives, abandons, and surrenders all of Affirmer's Copyright and Related Rights")

    def test_cc0_legal_code_is_ok(self):
        self.assertEqual(licence_verdict("NOASSERTION", self.CC0)["verdict"], "ok")

    def test_bare_cc0_mention_is_not_a_grant(self):
        r = licence_verdict("NOASSERTION", "Some licences, such as the CC0 Public Domain Dedication, exist.")
        self.assertEqual(r["verdict"], "review")

    def test_cc_by_sa_text_is_ideas_only_copyleft(self):
        t = ("Attribution-ShareAlike 4.0 International. Creative Commons may apply the CC0 Public Domain Dedication. "
             "b. ShareAlike. You must apply a BY-SA Compatible License.")
        r = licence_verdict("NOASSERTION", t)
        self.assertEqual((r["verdict"], r["category"]), ("ideas-only", "copyleft"))

    def test_gpl_text_is_copyleft_not_proprietary(self):
        t = ("GNU GENERAL PUBLIC LICENSE Version 3 ... This General Public License does not permit incorporating "
             "your program into proprietary programs.")
        r = licence_verdict("NOASSERTION", t)
        self.assertEqual((r["verdict"], r["category"]), ("ideas-only", "copyleft"))


if __name__ == "__main__":
    unittest.main()
