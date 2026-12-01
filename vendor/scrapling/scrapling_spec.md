# Scrapling Adaptive Web Parsing Specification

Preserved from D4Vinci's Scrapling project.

## Purpose

Scrapling provides adaptive DOM extraction, structured text retrieval, and resilient CSS/XPath selection for web documentation and RAG context pipelines.

## Architectural Scope and Safety Policy

- **Preserved Core**: Fast DOM parsing, auto-repairing element selectors, and token-efficient markdown conversion.
- **Safety Boundary**: Anti-bot evasion, stealth browser fingerprint spoofing, and challenge bypass routines are excluded to comply with sandbox boundaries and automated access standards.

## Parsing Primitives

- **Adaptive Selectors**: Element location heuristics that survive minor DOM renames and class churn.
- **Clean Text Extraction**: Stripping navigation bars, cookie banners, tracking scripts, and stylesheets.
- **Table Normalization**: Converting HTML tables into clean Markdown tables with header alignment.

## Implementation in ai-dev-tools

- Skill: `skills/scrapling/` guides agents in resilient page inspection and token-efficient content extraction.
