"""Adaptive web documentation and HTML content extractor inspired by Scrapling."""

from __future__ import annotations

import argparse
import html
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception as reconf_err:
        _ = reconf_err

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
BOT_CHALLENGE_PATTERNS = [
    r"cf-turnstile",
    r"cf-challenge",
    r"challenges\.cloudflare\.com",
    r"hcaptcha\.com",
    r"google\.com/recaptcha",
    r"just a moment\.\.\.",
    r"attention required! \| cloudflare",
    r"verify you are human",
]


class CleanMarkdownParser(HTMLParser):
    """Converts structural HTML elements into clean Markdown text."""

    def __init__(self) -> None:
        super().__init__()
        self.output: list[str] = []
        self.ignored_tags = {"script", "style", "noscript", "nav", "header", "footer", "aside", "svg", "iframe"}
        self.ignore_depth = 0
        self.tag_stack: list[str] = []
        self.table_rows: list[list[str]] = []
        self.current_row: list[str] = []
        self.current_cell: list[str] = []
        self.in_table = False
        self.in_cell = 0
        self.in_pre = False
        self.code_lang = ""
        self.list_depth = 0
        self.ordered_counters: list[int] = []

    def _emit(self, chunk: str) -> None:
        if self.in_table and self.in_cell > 0:
            self.current_cell.append(chunk)
        else:
            self.output.append(chunk)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        if tag_lower not in VOID_HTML_TAGS:
            self.tag_stack.append(tag_lower)
        attr_dict = {k.lower(): v for k, v in attrs if v is not None}

        if tag_lower in self.ignored_tags:
            self.ignore_depth += 1
            return
        if self.ignore_depth > 0:
            return

        if tag_lower in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = int(tag_lower[1])
            self.output.append(f"\n\n{'#' * level} ")
        elif tag_lower == "p":
            if self.in_table and self.in_cell > 0:
                if self.current_cell:
                    self.current_cell.append(" ")
            else:
                self.output.append("\n\n")
        elif tag_lower == "br":
            self._emit(" " if (self.in_table and self.in_cell > 0) else "\n")
        elif tag_lower == "blockquote":
            self.output.append("\n\n> ")
        elif tag_lower == "hr":
            self.output.append("\n\n---\n\n")
        elif tag_lower == "ul":
            self.list_depth += 1
            self.output.append("\n")
        elif tag_lower == "ol":
            self.list_depth += 1
            self.ordered_counters.append(1)
            self.output.append("\n")
        elif tag_lower == "li":
            indent = "  " * (self.list_depth - 1)
            if self.ordered_counters:
                idx = self.ordered_counters[-1]
                self.output.append(f"\n{indent}{idx}. ")
                self.ordered_counters[-1] = idx + 1
            else:
                self.output.append(f"\n{indent}- ")
        elif tag_lower == "pre":
            self.in_pre = True
            lang = ""
            for attr_key, attr_value in attrs:
                if attr_key.lower() in ("class", "data-language") and attr_value:
                    match = re.search(r"(?:language-|lang-)(\w+)", attr_value)
                    if match:
                        lang = match.group(1)
            self.code_lang = lang
            self.output.append("\n\n```")
            if lang:
                self.output.append(f"{lang}\n")
            else:
                self.output.append("\n")
        elif tag_lower == "code":
            if self.in_pre:
                for attr_key, attr_value in attrs:
                    if attr_key.lower() in ("class", "data-language") and attr_value:
                        match = re.search(r"(?:language-|lang-)(\w+)", attr_value)
                        if match and not self.code_lang:
                            self.code_lang = match.group(1)
                            # Update the last emitted ``` line
                            if self.output and self.output[-1] == "\n" and len(self.output) >= 2 and self.output[-2] == "\n\n```":
                                self.output[-1] = f"{self.code_lang}\n"
            else:
                self._emit("`")
        elif tag_lower in ("strong", "b"):
            self._emit("**")
        elif tag_lower in ("em", "i"):
            self._emit("*")
        elif tag_lower == "table":
            self.in_table = True
            self.in_cell = 0
            self.table_rows = []
        elif tag_lower == "tr":
            self.in_cell = 0
            self.current_row = []
        elif tag_lower in ("th", "td"):
            self.in_cell += 1
            if self.in_cell == 1:
                self.current_cell = []

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower in VOID_HTML_TAGS:
            return
        if tag_lower in self.ignored_tags and self.ignore_depth > 0:
            self.ignore_depth -= 1
            if self.tag_stack:
                self.tag_stack.pop()
            return
        if self.ignore_depth > 0:
            if self.tag_stack:
                self.tag_stack.pop()
            return

        if tag_lower in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.output.append("\n")
        elif tag_lower == "p":
            if not (self.in_table and self.in_cell > 0):
                self.output.append("\n")
        elif tag_lower == "ul":
            self.list_depth = max(0, self.list_depth - 1)
            self.output.append("\n")
        elif tag_lower == "ol":
            self.list_depth = max(0, self.list_depth - 1)
            if self.ordered_counters:
                self.ordered_counters.pop()
            self.output.append("\n")
        elif tag_lower == "pre":
            self.in_pre = False
            self.output.append("\n```\n\n")
        elif tag_lower == "code" and not self.in_pre:
            self._emit("`")
        elif tag_lower in ("strong", "b"):
            self._emit("**")
        elif tag_lower in ("em", "i"):
            self._emit("*")
        elif tag_lower in ("th", "td") and self.in_table:
            if self.in_cell > 0:
                self.in_cell -= 1
            if self.in_cell == 0:
                cell_text = "".join(self.current_cell).strip().replace("\n", " ").replace("|", "\\|")
                self.current_row.append(cell_text)
        elif tag_lower == "tr" and self.in_table:
            self.in_cell = 0
            if self.current_row:
                self.table_rows.append(self.current_row)
        elif tag_lower == "table" and self.in_table:
            self.in_table = False
            self.in_cell = 0
            self._flush_table()

        if self.tag_stack:
            self.tag_stack.pop()

    def handle_data(self, data: str) -> None:
        if self.ignore_depth > 0:
            return
        if self.in_table and self.in_cell > 0:
            self.current_cell.append(re.sub(r"[ \t]+", " ", data))
            return
        if self.in_pre:
            self.output.append(data)
        else:
            cleaned = re.sub(r"[ \t]+", " ", data)
            self.output.append(cleaned)

    def _flush_table(self) -> None:
        if not self.table_rows:
            return
        column_count = max(len(row) for row in self.table_rows)
        normalized = [row + [""] * (column_count - len(row)) for row in self.table_rows]

        header = normalized[0]
        self.output.append("\n\n| " + " | ".join(header) + " |\n")
        self.output.append("| " + " | ".join(["---"] * column_count) + " |\n")
        for row in normalized[1:]:
            self.output.append("| " + " | ".join(row) + " |\n")
        self.output.append("\n")

    def get_markdown(self) -> str:
        text = "".join(self.output)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def check_anti_bot_challenge(content: str) -> bool:
    """Detect if content represents an anti-bot challenge page."""
    for pattern in BOT_CHALLENGE_PATTERNS:
        if re.search(pattern, content, re.IGNORECASE):
            return True
    return False


VOID_HTML_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


class _ContainerExtractor(HTMLParser):
    """Extract the full nested HTML subtree matching a selector or semantic container."""

    def __init__(self, selector: str | None = None) -> None:
        super().__init__(convert_charrefs=False)
        self.selector = selector
        self.capturing = False
        self.depth = 0
        self.target_tag = ""
        self.chunks: list[str] = []

    def _matches(self, tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if self.selector:
            if self.selector.startswith("#"):
                return attr_map.get("id", "").lower() == self.selector[1:].lower()
            if self.selector.startswith("."):
                classes = attr_map.get("class", "").split()
                return self.selector[1:].lower() in [c.lower() for c in classes]
            return tag == self.selector.lower()
        return tag in ("main", "article") or attr_map.get("role", "").lower() == "main"

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_low = tag.lower()
        if not self.capturing and self._matches(tag_low, attrs):
            self.capturing = True
            self.target_tag = tag_low
            self.depth = 1
            self.chunks.append(self.get_starttag_text() or f"<{tag}>")
            if tag_low in VOID_HTML_TAGS:
                self.capturing = False
                self.depth = 0
            return
        if self.capturing:
            self.chunks.append(self.get_starttag_text() or f"<{tag}>")
            if tag_low == self.target_tag and tag_low not in VOID_HTML_TAGS:
                self.depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        _ = attrs
        if self.capturing:
            self.chunks.append(self.get_starttag_text() or f"<{tag} />")

    def handle_endtag(self, tag: str) -> None:
        if not self.capturing:
            return
        self.chunks.append(f"</{tag}>")
        if tag.lower() == self.target_tag:
            self.depth -= 1
            if self.depth <= 0:
                self.capturing = False

    def handle_data(self, data: str) -> None:
        if self.capturing:
            self.chunks.append(data)

    def handle_entityref(self, name: str) -> None:
        if self.capturing:
            self.chunks.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self.capturing:
            self.chunks.append(f"&#{name};")


def isolate_target_container(html_source: str, selector: str | None = None) -> str:
    """Isolate main article content or match a targeted CSS class/id container."""
    candidates = [selector] if selector else ["main", "article", None]
    for cand in candidates:
        extractor = _ContainerExtractor(cand)
        extractor.feed(html_source)
        if extractor.chunks:
            return "".join(extractor.chunks)
    return html_source


def extract_from_html(html_content: str, selector: str | None = None, format_type: str = "markdown") -> str:
    """Extract clean text or markdown from raw HTML content."""
    if check_anti_bot_challenge(html_content):
        return "Access restricted: Target page contains a bot verification challenge. Automated extraction halted per policy."

    scoped_html = isolate_target_container(html_content, selector)

    if format_type == "html":
        return scoped_html

    parser = CleanMarkdownParser()
    parser.feed(scoped_html)
    result = parser.get_markdown()

    if format_type == "text":
        # Strip markdown syntax for pure text
        plain = re.sub(r"[*#`_~\[\]]", "", result)
        plain = re.sub(r"\|", " ", plain)
        return plain.strip()

    return result


def extract_from_url(url: str, selector: str | None = None, format_type: str = "markdown", timeout: int = 15) -> str:
    """Fetch URL and extract clean content."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            raw_data = response.read(5 * 1024 * 1024)
            try:
                html_text = raw_data.decode(charset, errors="replace")
            except (LookupError, UnicodeDecodeError):
                html_text = raw_data.decode("utf-8", errors="replace")
            return extract_from_html(html_text, selector=selector, format_type=format_type)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            return f"Access restricted: HTTP error {error.code} ({error.reason}). Site requires authentication or human access."
        return f"HTTP error {error.code}: {error.reason}"
    except urllib.error.URLError as error:
        return f"Network error connecting to {url}: {error.reason}"
    except Exception as error:
        return f"Extraction error: {error}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract clean documentation and tables from web pages or HTML files.")
    parser.add_argument("target", help="URL (http/https) or local HTML file path")
    parser.add_argument("-s", "--css", "--selector", dest="selector", default=None, help="Target CSS selector (#id, .class, tag)")
    parser.add_argument("-f", "--format", choices=["markdown", "text", "html"], default="markdown", help="Output format")
    parser.add_argument("-o", "--output", default=None, help="Output destination file")
    args = parser.parse_args()

    target = args.target.strip()
    if target.startswith("http://") or target.startswith("https://"):
        output_content = extract_from_url(target, selector=args.selector, format_type=args.format)
    else:
        path = Path(target)
        if not path.is_file():
            print(f"Error: Target file not found: {path}", file=sys.stderr)
            sys.exit(1)
        html_text = path.read_text(encoding="utf-8", errors="replace")
        output_content = extract_from_html(html_text, selector=args.selector, format_type=args.format)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output_content, encoding="utf-8")
        print(f"Extracted content saved to {out_path}")
    else:
        print(output_content)


if __name__ == "__main__":
    main()
