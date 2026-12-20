"""
Tests for sketches: spotting requests, making SVG safe, drawing and saving.
No real API is used.

Run from the project folder:
    python -m unittest discover -s tests -v
"""

import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import test_verification
from brain import drawing
from brain.assistant import Assistant
from brain.drawing import clean_svg, drawing_subject, save_sketch
from test_verification import FakeGroq

NS = "http://www.w3.org/2000/svg"
CIRCLE = '<circle cx="200" cy="200" r="50" fill="none" stroke="#222" stroke-width="3"/>'
GOOD = f'<svg xmlns="{NS}" viewBox="0 0 400 400">{CIRCLE}</svg>'


def svg(inner, root_attrs=f'xmlns="{NS}" viewBox="0 0 400 400"'):
    return f"<svg {root_attrs}>{inner}</svg>"


class DrawingRequestTests(unittest.TestCase):

    def test_requests_are_recognised(self):
        for said, subject in (
            ("Draw a cat", "a cat"),
            ("Hey Sam, please draw me a house.", "a house"),
            ("Can you sketch a mountain?", "a mountain"),
            ("could you please doodle a robot for me", "a robot"),
            ("/draw tree", "tree"),
            ("make a diagram of how rain forms", "how rain forms"),
            ("Could you give me a sketch of a dog", "a dog"),
            ("create an illustration showing the water cycle",
             "the water cycle"),
        ):
            self.assertEqual(drawing_subject(said), subject, said)

    def test_drawing_without_a_subject_asks_what_to_draw(self):
        for said in ("draw", "Can you draw?", "/draw", "Hey Sam, sketch"):
            self.assertEqual(drawing_subject(said), "", said)

    def test_other_uses_of_the_word_are_not_requests(self):
        for said in (
            "Draw conclusions from this data", "draw attention to the issue",
            "How do I draw a circle in Python?", "What is a sketch?",
            "Sketch comedy is fun", "Do you draw?", "Please remember to draw",
            "Tell me about drawing a card", "Draw a card", "Draw the curtains", "",
        ):
            self.assertIsNone(drawing_subject(said), said)


class CleanSvgSafetyTests(unittest.TestCase):

    def assertSafe(self, raw, *forbidden):
        cleaned = clean_svg(raw)
        for text in forbidden:
            self.assertNotIn(text, cleaned, text)
        self.assertNotIn("http", cleaned.replace(NS, ""))
        ET.fromstring(cleaned)  # the result is well-formed XML
        return cleaned

    def test_a_normal_sketch_passes_with_paper_behind_it(self):
        cleaned = self.assertSafe(GOOD)
        self.assertTrue(cleaned.startswith(f'<svg xmlns="{NS}" viewBox="0 0 400 400"'))
        self.assertLess(cleaned.index("<rect"), cleaned.index("<circle"))
        self.assertIn('fill="#fafafa"', cleaned)
        self.assertIn('stroke-width="3"', cleaned)

    def test_scripts_and_event_handlers_are_removed(self):
        self.assertSafe(
            svg(f'<script>alert(1)</script>{CIRCLE}'), "script", "alert")
        self.assertSafe(
            svg(CIRCLE, f'xmlns="{NS}" onload="evil()"'), "onload", "evil")
        self.assertSafe(
            svg('<circle cx="1" cy="1" r="1" onclick="evil()" onmouseover="x()"/>'),
            "onclick", "onmouseover", "evil")

    def test_images_links_embeds_and_styles_are_removed(self):
        for part in (
            '<image href="https://evil.example/x.png"/>',
            '<use href="#a"/>',
            '<foreignObject><div>hi</div></foreignObject>',
            '<a href="javascript:alert(1)"><circle r="1"/></a>',
            '<style>circle{fill:url(https://evil.example)}</style>',
            '<animate attributeName="x" from="0" to="1"/>',
            '<set attributeName="href" to="javascript:alert(1)"/>',
            '<iframe src="https://evil.example"/>',
        ):
            cleaned = self.assertSafe(svg(part + CIRCLE), "evil", "javascript",
                                      "<image", "<use", "<style", "<a ",
                                      "foreignObject", "animate", "<set", "iframe")
            self.assertIn("<circle", cleaned)

    def test_risky_attributes_are_dropped_but_the_shape_is_kept(self):
        raw = svg(
            '<circle cx="5" cy="5" r="5" style="fill:red" class="x" '
            'href="https://evil.example" xmlns:xlink="http://www.w3.org/1999/xlink" '
            'xlink:href="javascript:alert(1)" fill="url(https://evil.example/a)"/>'
        )
        cleaned = self.assertSafe(raw, "style", "class", "href", "evil", "javascript")
        self.assertIn('cx="5"', cleaned)

    def test_gradient_references_inside_the_drawing_are_allowed(self):
        raw = svg(
            '<defs><linearGradient id="g1"><stop offset="0" stop-color="#fff"/>'
            '<stop offset="1" stop-color="#ccc"/></linearGradient></defs>'
            '<circle cx="9" cy="9" r="9" fill="url(#g1)"/>'
            '<circle cx="9" cy="9" r="3" fill="url(#g1) javascript:x"/>'
        )
        cleaned = clean_svg(raw)
        self.assertIn('fill="url(#g1)"', cleaned)
        self.assertEqual(cleaned.count("url("), 1)
        self.assertIn("<linearGradient", cleaned)

    def test_path_and_point_values_must_look_like_numbers_and_commands(self):
        cleaned = self.assertSafe(
            svg('<path d="M0 0 javascript:alert(1)"/><polygon points="1,2 &lt;b&gt;"/>'
                '<path d="M10 10 L 20 20 Z" stroke="#000"/>'),
            "javascript", "<b>")
        self.assertIn('d="M10 10 L 20 20 Z"', cleaned)

    def test_text_is_kept_but_always_escaped(self):
        cleaned = self.assertSafe(
            svg('<text x="1" y="2">a &lt;b&gt; &amp; c<tspan>d</tspan></text>'),
            "<b>")
        self.assertIn("a &lt;b&gt; &amp; c", cleaned)
        self.assertIn("<tspan>d</tspan>", cleaned)

    def test_markdown_fences_and_chatter_around_the_svg_are_ignored(self):
        cleaned = clean_svg(f"Sure! Here you go:\n```svg\n{GOOD}\n```\nEnjoy.")
        self.assertIn("<circle", cleaned)

    def test_unusable_drawings_are_refused(self):
        too_deep = svg("<g>" * 20 + CIRCLE + "</g>" * 20)
        too_many = svg(CIRCLE * (drawing.MAX_ELEMENTS + 1))
        too_big = svg(f'<text x="0" y="0">{"a" * 1000}</text>' * 80)
        for bad in (
            "", None, "hello", "<svg>", "<svg><circle></svg>", svg(""),
            svg("<g></g>"), svg("<defs/>"),
            svg('<text x="1" y="2">&undefined;</text>'),
            f'<svg xmlns="{NS}"><!ENTITY x "y">{CIRCLE}</svg>',
            f'<svg xmlns="{NS}"><![CDATA[x]]>{CIRCLE}</svg>',
            svg(CIRCLE, 'xmlns="http://evil.example/ns"'),
            "<html><body>no drawing</body></html>",
            too_deep, too_many, too_big,
        ):
            with self.assertRaises(ValueError, msg=str(bad)[:60]):
                clean_svg(bad)

    def test_a_doctype_before_the_svg_is_discarded(self):
        cleaned = self.assertSafe(
            f'<!DOCTYPE svg [<!ENTITY a "b">]>{GOOD}', "DOCTYPE", "ENTITY")
        self.assertIn("<circle", cleaned)

    def test_odd_view_boxes_fall_back_to_a_normal_one(self):
        for box in ("0 0 99999 99999", "garbage", "0 0 0 0", "0 0 400"):
            cleaned = clean_svg(svg(CIRCLE, f'xmlns="{NS}" viewBox="{box}"'))
            self.assertIn('viewBox="0 0 400 400"', cleaned, box)

    def test_cleaning_twice_changes_nothing_important(self):
        once = clean_svg(GOOD)
        twice = clean_svg(once)
        self.assertEqual(twice.count("<circle"), 1)
        ET.fromstring(twice)


class SketchEngineTests(unittest.TestCase):

    def setUp(self):
        test_verification.EvidenceTests.setUp(self)
        self.engine.model = "openai/gpt-oss-20b"

    def draw(self, *replies, subject="a cat"):
        self.engine.client = FakeGroq(None, replies)
        return self.engine.draw_sketch(subject)

    @property
    def calls(self):
        return len(self.engine.client.calls)

    def test_a_good_drawing_comes_back_cleaned(self):
        reply = self.draw(GOOD)
        self.assertEqual(str(reply), "Here's my sketch of a cat.")
        self.assertIn("<circle", reply.svg)
        self.assertIn('fill="#fafafa"', reply.svg)
        self.assertEqual(reply.title, "a cat")
        self.assertEqual(reply.spoken, "I've drawn a sketch of a cat.")
        self.assertEqual(self.calls, 1)

    def test_the_model_is_told_what_to_draw_and_how(self):
        self.draw(GOOD)
        call = self.engine.client.calls[0]
        self.assertEqual(call["messages"][1]["content"], "Draw: a cat")
        self.assertIn("pencil-sketch", call["messages"][0]["content"])
        self.assertEqual(call["max_tokens"], 4000)

    def test_dangerous_model_output_never_reaches_the_reply(self):
        reply = self.draw(svg(f'<script>alert(1)</script>{CIRCLE}'))
        self.assertNotIn("script", reply.svg)

    def test_an_unusable_first_try_is_retried_once(self):
        reply = self.draw("sorry, I can't", GOOD)
        self.assertIn("<circle", reply.svg)
        self.assertEqual(self.calls, 2)

    def test_two_bad_tries_give_a_plain_apology(self):
        reply = self.draw("no", "still no")
        self.assertIsNone(getattr(reply, "svg", None))
        self.assertIn("couldn't make a valid sketch", reply)
        self.assertEqual(self.calls, 2)

    def test_a_service_error_is_reported_without_retrying_the_drawing(self):
        self.engine.client = FakeGroq(RuntimeError("500"))
        reply = self.engine.draw_sketch("a cat")
        self.assertIn("couldn't reach my AI service", reply)
        self.assertEqual(self.calls, 1)

    def test_the_drawing_is_remembered_briefly_for_follow_ups(self):
        self.draw(GOOD)
        history = self.engine.conversation_history
        self.assertEqual(history[-2]["content"], "Draw a cat")
        self.assertEqual(history[-1]["content"], "(I drew a sketch of a cat.)")

    def test_very_long_subjects_are_cut(self):
        self.draw(GOOD, subject="cat " * 200)
        sent = self.engine.client.calls[0]["messages"][1]["content"]
        self.assertLessEqual(len(sent), len("Draw: ") + 300)


class SketchRoutingTests(unittest.TestCase):

    def setUp(self):
        test_verification.EvidenceTests.setUp(self)
        self.engine.model = "openai/gpt-oss-20b"
        self.sam = Assistant(self.engine, mock.Mock())

    def test_drawing_requests_go_to_the_sketch_artist(self):
        self.engine.client = FakeGroq(None, [GOOD])
        reply = self.sam.handle("Hey Sam, draw a cat")
        self.assertIn("<circle", reply.svg)

    def test_drawing_with_no_subject_asks_and_calls_no_model(self):
        self.engine.client = FakeGroq("x")
        self.assertEqual(self.sam.handle("draw"),
                         "What would you like me to draw?")
        self.assertEqual(self.engine.client.calls, [])

    def test_ordinary_use_of_the_word_is_a_normal_question(self):
        self.engine.client = FakeGroq("DIRECT")
        reply = self.sam.handle("Draw conclusions from my notes")
        self.assertIsNone(getattr(reply, "svg", None))

    def test_memory_commands_win_over_drawing(self):
        self.engine.client = FakeGroq("x")
        reply = self.sam.handle("Remember that I like to draw cats")
        self.assertIn("I'll remember", reply)
        self.assertEqual(self.engine.client.calls, [])

    def test_screen_flag_reaches_the_model(self):
        self.engine.client = FakeGroq("DIRECT")
        self.sam.handle("Explain recursion", screen=True)
        self.assertEqual(self.engine.client.calls[-1]["max_tokens"], 4000)


class SaveSketchTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "sketches"
        patch = mock.patch.dict(os.environ, {"SAM_SKETCH_DIR": str(self.folder)})
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_file_is_saved_with_a_readable_name(self):
        path = save_sketch(GOOD, "A cat on a roof!", open_file=False)
        self.assertEqual(path.parent, self.folder)
        self.assertTrue(path.name.endswith("-a-cat-on-a-roof.svg"))
        self.assertEqual(path.read_text(encoding="utf-8"), GOOD)

    def test_odd_titles_cannot_escape_the_folder_or_break_the_name(self):
        for title in ("../../etc/passwd", "", None, "x" * 500, "\u732b"):
            path = save_sketch(GOOD, title, open_file=False)
            self.assertEqual(path.parent, self.folder)
            self.assertLess(len(path.name), 80)

    def test_the_file_opens_on_a_mac_only(self):
        with mock.patch("brain.drawing.subprocess.run") as run:
            with mock.patch("brain.drawing.sys.platform", "darwin"):
                path = save_sketch(GOOD, "cat")
            run.assert_called_once_with(["open", str(path)], check=False)
        with mock.patch("brain.drawing.subprocess.run") as run:
            with mock.patch("brain.drawing.sys.platform", "linux"):
                save_sketch(GOOD, "cat")
            save_sketch(GOOD, "cat", open_file=False)
            run.assert_not_called()

    def test_default_folder_is_outside_the_project(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("SAM_SKETCH_DIR")
            self.assertEqual(drawing.sketch_folder(),
                             Path.home() / "Pictures" / "Sam sketches")


if __name__ == "__main__":
    unittest.main()
