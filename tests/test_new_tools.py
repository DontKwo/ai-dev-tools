"""Tests for diagram_generator, humanizer_tool, memory_tool, and ui_ux_search."""

from __future__ import annotations

import unittest
from pathlib import Path

from adt.tools.diagram_generator import (
    generate_architecture,
    generate_flowchart,
    generate_html_document,
    generate_quadrant,
    generate_sequence,
    generate_timeline,
)
from adt.tools.humanizer_tool import audit_ai_tells, clean_ai_tells
from adt.context.memory_tool import get_memory_summary, record_memory, search_memory
from adt.context.token_compressor import compress_caveman
from adt.tools.ui_ux_search import (
    build_design_md,
    search_all_design_knowledge,
    search_csv_data,
    search_impeccable_verbs,
)


class TestNewTools(unittest.TestCase):
    """Test suite for integrated 3rd-party tools."""

    def test_diagram_flowchart(self) -> None:
        nodes = [("step1", "Alpha"), ("step2", "Beta")]
        edges = [("step1", "step2")]
        svg = generate_flowchart(nodes, edges, title="Test Flow")
        self.assertIn("<svg", svg)
        self.assertIn("Alpha", svg)
        self.assertIn("Beta", svg)
        self.assertIn("Test Flow", svg)

    def test_diagram_sequence(self) -> None:
        actors = ["Client", "Server"]
        messages = [("Client", "Server", "GET /data")]
        svg = generate_sequence(actors, messages, title="API Call")
        self.assertIn("<svg", svg)
        self.assertIn("Client", svg)
        self.assertIn("Server", svg)
        self.assertIn("GET /data", svg)

    def test_diagram_architecture(self) -> None:
        layers = [("UI", ["Web", "Mobile"]), ("Backend", ["API", "DB"])]
        svg = generate_architecture(layers, title="System Arch")
        self.assertIn("<svg", svg)
        self.assertIn("UI", svg)
        self.assertIn("Backend", svg)

    def test_diagram_quadrant(self) -> None:
        quads = [
            ("Quick Wins", ["Task A", "Task B"]),
            ("Major Projects", ["Task C"]),
            ("Fill-ins", ["Task D"]),
            ("Reconsider", ["Task E"]),
        ]
        svg = generate_quadrant(quads, title="Priority Matrix", x_label="Effort", y_label="Value")
        self.assertIn("<svg", svg)
        self.assertIn("Quick Wins", svg)
        self.assertIn("Task A", svg)
        self.assertIn("Priority Matrix", svg)

    def test_diagram_timeline(self) -> None:
        events = [("Q1", "Kickoff"), ("Q2", "Milestone 1"), ("Q3", "Launch")]
        svg = generate_timeline(events, title="Project Roadmap")
        self.assertIn("<svg", svg)
        self.assertIn("Kickoff", svg)
        self.assertIn("Launch", svg)
        self.assertIn("Project Roadmap", svg)

    def test_diagram_html_wrapper(self) -> None:
        svg = generate_flowchart([("n1", "Start")], [], title="Flow")
        html_doc = generate_html_document(svg, "Flow Viewer")
        self.assertIn("<!DOCTYPE html>", html_doc)
        self.assertIn("<svg", html_doc)
        self.assertIn("Flow Viewer", html_doc)

    def test_humanizer_audit_and_clean(self) -> None:
        sample = "In today's fast-paced world, this tool serves as a crucial bridge—connecting systems."
        tells = audit_ai_tells(sample)
        self.assertTrue(len(tells) >= 3)
        codes = [t[0] for t in tells]
        self.assertIn("EM_DASH", codes)
        self.assertIn("STAGED_OPENER", codes)
        self.assertIn("COPULATIVE_AVOIDANCE", codes)

        cleaned = clean_ai_tells(sample)
        self.assertNotIn("—", cleaned)
        self.assertNotIn("serves as", cleaned)

    def test_humanizer_negative_parallelism_and_fluff(self) -> None:
        sample = "This is not only fast but also robust and pivotal."
        tells = audit_ai_tells(sample)
        codes = [t[0] for t in tells]
        self.assertIn("NEGATIVE_PARALLELISMS" if "NEGATIVE_PARALLELISMS" in codes else "NEGATIVE_PARALLELISM", codes)
        self.assertIn("FLUFF_VOCABULARY", codes)

    def test_caveman_compress(self) -> None:
        sample = "Certainly! Hope this helps. The tests are passing."
        res = compress_caveman(sample)
        self.assertEqual(res, "The tests are passing.")

    def test_ui_ux_search(self) -> None:
        results = search_all_design_knowledge("dark")
        self.assertIn("colors", results)
        self.assertIn("styles", results)
        self.assertIn("typography", results)
        self.assertIn("ux_guidelines", results)
        self.assertIn("design_systems", results)
        self.assertIn("impeccable_verbs", results)

        linear_md = build_design_md("linear.app")
        self.assertIn("#5e6ad2", linear_md)
        self.assertIn("DESIGN.md", linear_md)
        with self.assertRaises(ValueError):
            build_design_md("../bad/slug")

    def test_ui_ux_search_components(self) -> None:
        style_matches = search_csv_data("minimal", "styles.csv")
        self.assertIsInstance(style_matches, list)
        verbs = search_impeccable_verbs("bolder")
        self.assertIsInstance(verbs, list)

    def test_component_registry_search(self) -> None:
        for query, name, repository in (
            ("magnetic dock", "Componentry", "harshjdhv/componentry"),
            ("base ui dialog", "Space UI", "usespaceui/ui"),
        ):
            with self.subTest(query=query):
                matches = search_all_design_knowledge(query)["components"]
                self.assertEqual([match["Name"] for match in matches], [name])
                self.assertEqual(matches[0]["Repository"], f"https://github.com/{repository}")
                self.assertEqual(matches[0]["License"], "MIT")
        self.assertEqual(search_all_design_knowledge("OpenCASCADE")["components"], [])

    def test_memory_record_and_search(self) -> None:
        target = Path("memory/projects/test-repo.md")
        try:
            record_memory("test-pref", "Use tab width 2 for json", project_name="test-repo")
            matches = search_memory("json tab width")
            self.assertTrue(len(matches) > 0)
            self.assertEqual(matches[0][0], "test-repo.md")
        finally:
            if target.is_file():
                target.unlink()

    def test_memory_two_tier_and_ranking(self) -> None:
        global_target = Path("memory/preferences.md")
        proj_target = Path("memory/projects/ranking-repo.md")
        existing_global = global_target.read_text(encoding="utf-8") if global_target.is_file() else None
        try:
            record_memory("style", "Prefer static types everywhere")
            record_memory("style", "Prefer static types in python tests", project_name="ranking-repo")
            summary = get_memory_summary()
            self.assertIn("preferences.md", summary)
            hits = search_memory("static types python tests")
            self.assertTrue(len(hits) >= 2)
            # The entry with more matching keywords ranks higher
            self.assertGreaterEqual(hits[0][2], hits[1][2])
        finally:
            if proj_target.is_file():
                proj_target.unlink()
            if existing_global is not None:
                global_target.write_text(existing_global, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
