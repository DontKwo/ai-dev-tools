"""Tests for the Scrapling web extraction tool."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from adt.tools.scrapling_tool import (
    CleanMarkdownParser,
    check_anti_bot_challenge,
    extract_from_html,
    extract_from_url,
    isolate_target_container,
)


class TestScraplingTool(unittest.TestCase):
    """Test suite for Scrapling HTML extraction and markdown conversion."""

    def test_strips_noise_tags(self) -> None:
        sample_html = """
        <html>
          <head><style>.ad { color: red; }</style></head>
          <body>
            <header><nav><a href="/home">Home</a></nav></header>
            <main>
              <h1>Documentation Title</h1>
              <p>Primary documentation content.</p>
            </main>
            <footer><p>Copyright 2026</p></footer>
            <script>console.log("tracker");</script>
          </body>
        </html>
        """
        result = extract_from_html(sample_html)
        self.assertIn("# Documentation Title", result)
        self.assertIn("Primary documentation content.", result)
        self.assertNotIn("Home", result)
        self.assertNotIn("Copyright 2026", result)
        self.assertNotIn("tracker", result)

    def test_table_conversion(self) -> None:
        sample_html = """
        <article>
          <table>
            <tr><th>Feature</th><th>Status</th></tr>
            <tr><td>Cache</td><td>Active</td></tr>
            <tr><td>Sync</td><td>Complete</td></tr>
          </table>
        </article>
        """
        result = extract_from_html(sample_html)
        self.assertIn("| Feature | Status |", result)
        self.assertIn("| --- | --- |", result)
        self.assertIn("| Cache | Active |", result)
        self.assertIn("| Sync | Complete |", result)

    def test_code_block_and_formatting(self) -> None:
        sample_html = """
        <main>
          <p>Here is <code>inline_fn()</code> and <strong>bold</strong> with <em>italic</em>.</p>
          <pre><code class="language-python">def add(a: int, b: int) -> int:
    return a + b</code></pre>
        </main>
        """
        result = extract_from_html(sample_html)
        self.assertIn("`inline_fn()`", result)
        self.assertIn("**bold**", result)
        self.assertIn("*italic*", result)
        self.assertIn("```python", result)
        self.assertIn("def add(a: int, b: int) -> int:", result)

    def test_isolate_container_selector(self) -> None:
        sample_html = """
        <div>
          <div id="sidebar">Sidebar text</div>
          <div id="content">Target content block</div>
          <article class="main-body">Article content block</article>
        </div>
        """
        result = isolate_target_container(sample_html, selector="#content")
        self.assertIn("Target content block", result)
        self.assertNotIn("Sidebar text", result)

        class_result = isolate_target_container(sample_html, selector=".main-body")
        self.assertIn("Article content block", class_result)

    def test_extract_from_local_file(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as temp_file:
            temp_file.write("<main><h1>Offline Guide</h1><p>Offline paragraph.</p></main>")
            tmp_path = Path(temp_file.name)
        try:
            content = tmp_path.read_text(encoding="utf-8")
            result = extract_from_html(content)
            self.assertIn("# Offline Guide", result)
            self.assertIn("Offline paragraph.", result)
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

    def test_extract_from_url_mocked(self) -> None:
        mock_response = MagicMock()
        mock_response.read.return_value = b"<main><h1>Online Manual</h1><p>Fetched payload.</p></main>"
        mock_response.headers.get_content_charset.return_value = "utf-8"
        mock_response.__enter__.return_value = mock_response
        mock_response.__exit__.return_value = None

        with patch("urllib.request.urlopen", return_value=mock_response):
            result = extract_from_url("https://example.com/docs")
            self.assertIn("# Online Manual", result)
            self.assertIn("Fetched payload.", result)

    def test_clean_markdown_parser_direct(self) -> None:
        parser = CleanMarkdownParser()
        parser.feed("<h1>Direct Parse</h1><p>Paragraph</p>")
        md_text = parser.get_markdown()
        self.assertIn("# Direct Parse", md_text)
        self.assertIn("Paragraph", md_text)

    def test_anti_bot_challenge_detection(self) -> None:
        blocked_html = "<html><title>Just a moment...</title><body><div class='cf-turnstile'></div></body></html>"
        self.assertTrue(check_anti_bot_challenge(blocked_html))
        result = extract_from_html(blocked_html)
        self.assertIn("Access restricted", result)

    def test_isolate_target_container_nested_divs_and_read_cap(self) -> None:
        html = (
            "<html><body>"
            "<div class='sidebar'>Sidebar</div>"
            "<div id='main-content'><div class='inner'><p>Nested paragraph</p></div><span>Tail</span></div>"
            "<footer>Foot</footer>"
            "</body></html>"
        )
        isolated = isolate_target_container(html, "#main-content")
        self.assertIn("Nested paragraph", isolated)
        self.assertIn("Tail", isolated)
        self.assertNotIn("Sidebar", isolated)
        self.assertNotIn("Foot", isolated)

        mock_resp = MagicMock()
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.headers.get_content_charset.return_value = "utf-8"
        mock_resp.read.return_value = b"<html><body><main><h1>OK</h1></main></body></html>"
        with patch("urllib.request.urlopen", return_value=mock_resp):
            out = extract_from_url("https://example.com/doc")
            self.assertIn("OK", out)
            mock_resp.read.assert_called_once_with(5 * 1024 * 1024)

    def test_table_cell_nested_code_preserved(self) -> None:
        table_html = "<table><tr><th>Flag</th><th>Effect</th></tr><tr><td><code>--diff</code></td><td><br>Only modified</td></tr></table>"
        md_out = extract_from_html(table_html)
        self.assertIn("`--diff`", md_out)
        self.assertIn("Only modified", md_out)


if __name__ == "__main__":
    unittest.main()
