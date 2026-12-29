---
name: scrapling
description: Extract clean structured text, tables, and article content from web documentation using adaptive element selectors for token-efficient RAG ingestion.
---

# Scrapling: Adaptive Web Content Extractor

Extract documentation, technical articles, and tabular data from web pages into token-efficient Markdown without fetching noisy scripts, stylesheets, or navigation wrappers.

## Core Directives

1. **Clean Content Extraction**:
   - Strip navigation headers, cookie banners, tracking scripts, ads, and footers.
   - Extract the primary article container and code examples.

2. **Adaptive Element Selection**:
   - Use resilient CSS and XPath selectors targeting structural tags (`<main>`, `<article>`, `<h1>`-`<h6>`, `<pre>`, `<code>`, `<table>`).
   - Tolerate class churn and dynamic bundle hashes in target HTML.

3. **Table & Code Normalization**:
   - Convert HTML tables into aligned Markdown tables.
   - Retain language annotations on `<pre><code class="language-*">` blocks.

4. **Safety & Policy Boundary**:
   - This skill applies strictly to legitimate documentation and public data extraction.
   - Do not attempt to bypass access controls, solve CAPTCHAs, or spoof bot-detection headers.
   - An HTTP 200 response can contain a custom JS or click-to-enter access gate. Inspect the extracted text or screenshot for the gate and stop when you find it.

## Invocation Patterns

### CLI Usage
```bash
# Extract URL to clean markdown directly
adt scrape "https://docs.example.com/api" -o docs/api.md

# Extract targeted container using CSS selector
adt scrape "https://blog.example.com/post" -s "article.post-body"

# Parse local HTML file
adt scrape dump.html -f markdown -o clean.md
```

### Script Execution
```bash
uv run --no-project python scripts/scrapling_tool.py "https://example.com" -s main
```

### Native MCP Tool
Use the `extract_web_content` MCP tool with arguments `{"target": "https://docs.example.com", "selector": "main"}`.
