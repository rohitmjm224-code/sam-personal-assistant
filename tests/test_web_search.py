"""
Tests for web-source classification and selection. No network calls.

Run from the project folder:
    python -m unittest discover -s tests -v
"""

import os
import unittest
from unittest import mock

from brain.web_search import WebSearch


def result(url, score=0.9, title="A long enough page title here"):
    return {"url": url, "score": score, "title": title}


class SourceSelectionTests(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"TAVILY_API_KEY": "fake"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.search = WebSearch()

    def classify(self, url):
        return self.search._classify_source(url)

    def test_question_sites_are_labelled(self):
        for url in (
            "https://brainly.in/question/40971760",
            "https://edurev.in/question/4766042/Who-is-it",
            "https://www.quora.com/Who-is-it",
        ):
            self.assertEqual(self.classify(url), "user-submitted Q&A", url)

    def test_question_pages_on_unlisted_sites_are_labelled(self):
        self.assertEqual(
            self.classify("https://testbook.com/question-answer/the-current-president-of-france-2025-is--6882c06c"),
            "user-submitted Q&A"
        )
        self.assertEqual(
            self.classify("https://example.org/question/12345"),
            "user-submitted Q&A"
        )
        self.assertEqual(
            self.classify("https://stackoverflow.com/questions/1/how-to"),
            "other"
        )

    def test_other_sites_keep_their_labels(self):
        self.assertEqual(self.classify("https://www.pmindia.gov.in/en/"), "government")
        self.assertEqual(self.classify("https://www.bbc.com/news/x"), "news/reporting")
        self.assertEqual(self.classify("https://en.wikipedia.org/wiki/X"), "other")

    def candidates(self):
        items = [
            result("https://brainly.in/question/1", 0.99),
            result("https://edurev.in/question/2", 0.98),
            result("https://example.org/article", 0.80),
        ]
        for item in items:
            item["source_type"] = self.classify(item["url"])
        return items

    def test_question_sites_are_skipped_when_better_sources_exist(self):
        chosen = self.search._select_sources_for_extraction(
            "who is the prime minister", self.candidates()
        )
        self.assertEqual([item["url"] for item in chosen],
                         ["https://example.org/article"])

    def test_question_sites_are_used_when_nothing_else_exists(self):
        only_qa = self.candidates()[:2]
        chosen = self.search._select_sources_for_extraction(
            "who is the prime minister", only_qa
        )
        self.assertEqual(len(chosen), 2)


if __name__ == "__main__":
    unittest.main()
