---
name: doc-to-markdown
description: Convert PDF, DOCX, XLSX, PPTX, CSV, HTML, and IPYNB files to structured Markdown without external dependencies.
---

# Document to Markdown

Extract clean Markdown from diverse document formats using Python standard library parsers.

## Supported Formats

- PDF (`.pdf`) - stream and text extraction fallback
- Microsoft Word (`.docx`)
- Microsoft Excel (`.xlsx`)
- Microsoft PowerPoint (`.pptx`)
- Comma-Separated Values (`.csv`)
- Jupyter Notebooks (`.ipynb`)
- HTML (`.html`, `.htm`)

## Command

Convert an individual file or document:

```bash
aitools md <file> [--output <output_file>] [--max-pages <N>] [--max-lines <N>] [--meta]
```

Options:
- `--out <path>`: Write converted Markdown to a specific file instead of stdout.
- `--max-pages <N>`: Limit page count for large PDF documents.

## Output Characteristics

- Tables are converted into GitHub Flavored Markdown table format.
- Formatting clutter, proprietary binary tags, and XML metadata are stripped.

