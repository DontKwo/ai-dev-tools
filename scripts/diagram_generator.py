"""Self-contained SVG and HTML diagram generator for software architecture and workflows."""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
import sys
from typing import Any

DIAGRAM_TYPES = [
    "flow",
    "sequence",
    "quadrant",
    "timeline",
    "architecture",
]


def _svg_wrapper(width: int, height: int, content: str, title: str) -> str:
    """Wraps SVG body in a standard XML/SVG element with dark-mode styling."""
    escaped_title = html.escape(title)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" style="background:#0f172a; font-family:system-ui,-apple-system,sans-serif;">\n'
        f'  <defs>\n'
        f'    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">\n'
        f'      <path d="M 0 0 L 10 5 L 0 10 z" fill="#38bdf8" />\n'
        f'    </marker>\n'
        f'  </defs>\n'
        f'  <text x="{width // 2}" y="36" fill="#f8fafc" font-size="18" font-weight="600" text-anchor="middle">{escaped_title}</text>\n'
        f'{content}\n'
        f'</svg>'
    )


def generate_flowchart(nodes: list[tuple[str, str]], edges: list[tuple[str, str]], title: str = "Flowchart") -> str:
    """Generates an SVG flowchart with connected boxes."""
    box_width = 160
    box_height = 48
    spacing_x = 80
    start_x = 40
    start_y = 70

    svg_parts: list[str] = []
    node_positions: dict[str, tuple[int, int]] = {}

    for idx, item in enumerate(nodes):
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("Each flowchart node must be a 2-element [id, label] pair")
        node_id, label = str(item[0]), str(item[1])
        x = start_x + idx * (box_width + spacing_x)
        y = start_y + (idx % 2) * 30
        node_positions[node_id] = (x, y)

        escaped_id = html.escape(node_id, quote=True)
        escaped_label = html.escape(label)
        svg_parts.append(
            f'  <g id="node-{escaped_id}">\n'
            f'    <rect x="{x}" y="{y}" width="{box_width}" height="{box_height}" rx="8" fill="#1e293b" stroke="#38bdf8" stroke-width="2"/>\n'
            f'    <text x="{x + box_width // 2}" y="{y + box_height // 2 + 5}" fill="#f8fafc" font-size="13" font-weight="500" text-anchor="middle">{escaped_label}</text>\n'
            f'  </g>'
        )

    for edge in edges:
        if not isinstance(edge, (list, tuple)) or len(edge) != 2:
            raise ValueError("Each flowchart edge must be a 2-element [src, dst] pair")
        src, dst = str(edge[0]), str(edge[1])
        if src in node_positions and dst in node_positions:
            x1, y1 = node_positions[src]
            x2, y2 = node_positions[dst]
            start_point = (x1 + box_width, y1 + box_height // 2)
            end_point = (x2, y2 + box_height // 2)
            svg_parts.append(
                f'  <path d="M {start_point[0]} {start_point[1]} L {end_point[0]} {end_point[1]}" '
                f'stroke="#38bdf8" stroke-width="2" marker-end="url(#arrow)" fill="none" />'
            )

    total_width = max(600, start_x * 2 + len(nodes) * (box_width + spacing_x))
    total_height = 200
    return _svg_wrapper(total_width, total_height, "\n".join(svg_parts), title)


def generate_sequence(actors: list[str], messages: list[tuple[str, str, str]], title: str = "Sequence Diagram") -> str:
    """Generates an SVG sequence diagram with actor lifelines and messages."""
    actor_width = 120
    actor_spacing = 160
    start_x = 60
    top_y = 60
    step_y = 50

    svg_parts: list[str] = []
    actor_x_coords: dict[str, int] = {}

    for idx, actor in enumerate(actors):
        actor_name = str(actor)
        x = start_x + idx * actor_spacing
        actor_x_coords[actor_name] = x + actor_width // 2
        escaped_actor = html.escape(actor_name)
        svg_parts.append(
            f'  <rect x="{x}" y="{top_y}" width="{actor_width}" height="36" rx="6" fill="#334155" stroke="#94a3b8" stroke-width="1.5"/>\n'
            f'  <text x="{x + actor_width // 2}" y="{top_y + 22}" fill="#f8fafc" font-size="13" font-weight="600" text-anchor="middle">{escaped_actor}</text>'
        )

    bottom_y = top_y + 50 + len(messages) * step_y
    for x_center in actor_x_coords.values():
        svg_parts.append(
            f'  <line x1="{x_center}" y1="{top_y + 36}" x2="{x_center}" y2="{bottom_y}" stroke="#475569" stroke-width="1.5" stroke-dasharray="4 4"/>'
        )

    for idx, msg in enumerate(messages):
        if not isinstance(msg, (list, tuple)) or len(msg) != 3:
            raise ValueError("Each sequence message must be a 3-element [sender, receiver, label] tuple")
        sender, receiver, label = str(msg[0]), str(msg[1]), str(msg[2])
        if sender in actor_x_coords and receiver in actor_x_coords:
            y = top_y + 70 + idx * step_y
            x1 = actor_x_coords[sender]
            x2 = actor_x_coords[receiver]
            escaped_msg = html.escape(label)
            svg_parts.append(
                f'  <line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="#38bdf8" stroke-width="2" marker-end="url(#arrow)"/>\n'
                f'  <text x="{(x1 + x2) // 2}" y="{y - 8}" fill="#93c5fd" font-size="12" text-anchor="middle">{escaped_msg}</text>'
            )

    total_width = max(600, start_x * 2 + len(actors) * actor_spacing)
    total_height = bottom_y + 40
    return _svg_wrapper(total_width, total_height, "\n".join(svg_parts), title)


def generate_architecture(layers: list[tuple[str, list[str]]], title: str = "System Architecture") -> str:
    """Generates a layered architecture block diagram."""
    card_width = 140
    card_height = 42
    card_spacing = 20
    start_y = 70
    layer_spacing = 80
    svg_parts: list[str] = []

    for item in layers:
        if not isinstance(item, (list, tuple)) or len(item) != 2 or not isinstance(item[1], (list, tuple)):
            raise ValueError("Each architecture layer must be a [name, [components...]] pair")

    max_items = max((len(items) for _, items in layers), default=1)
    total_width = max(640, 100 + max_items * (card_width + card_spacing))

    for layer_idx, (layer_name, components) in enumerate(layers):
        y = start_y + layer_idx * layer_spacing
        escaped_layer = html.escape(str(layer_name))
        svg_parts.append(
            f'  <text x="40" y="{y + 26}" fill="#94a3b8" font-size="12" font-weight="700" text-anchor="start">{escaped_layer}</text>'
        )

        offset_x = 160
        for comp_idx, comp_name in enumerate(components):
            x = offset_x + comp_idx * (card_width + card_spacing)
            escaped_comp = html.escape(str(comp_name))
            svg_parts.append(
                f'  <rect x="{x}" y="{y}" width="{card_width}" height="{card_height}" rx="6" fill="#1e293b" stroke="#0ea5e9" stroke-width="1.5"/>\n'
                f'  <text x="{x + card_width // 2}" y="{y + card_height // 2 + 5}" fill="#f8fafc" font-size="12" text-anchor="middle">{escaped_comp}</text>'
            )

    total_height = max(200, start_y + len(layers) * layer_spacing + 30)
    return _svg_wrapper(total_width, total_height, "\n".join(svg_parts), title)


def generate_quadrant(
    quadrants: list[tuple[str, list[str]]],
    title: str = "Quadrant Chart",
    x_label: str = "Effort",
    y_label: str = "Impact",
) -> str:
    """Generates a 2x2 matrix quadrant diagram."""
    total_width = 680
    total_height = 540
    center_x = 340
    center_y = 290
    box_w = 260
    box_h = 190
    gap = 20

    positions = [
        (center_x - box_w - gap // 2, center_y - box_h - gap // 2),
        (center_x + gap // 2, center_y - box_h - gap // 2),
        (center_x - box_w - gap // 2, center_y + gap // 2),
        (center_x + gap // 2, center_y + gap // 2),
    ]
    colors = ["#1e293b", "#1e293b", "#1e293b", "#1e293b"]
    borders = ["#38bdf8", "#34d399", "#f59e0b", "#f43f5e"]

    svg_parts: list[str] = []
    for idx, (pos_x, pos_y) in enumerate(positions):
        if idx < len(quadrants):
            entry = quadrants[idx]
            if not isinstance(entry, (list, tuple)) or len(entry) != 2 or not isinstance(entry[1], (list, tuple)):
                raise ValueError("Each quadrant entry must be a [title, [items...]] pair")
            quad_title, items = str(entry[0]), entry[1]
        else:
            quad_title, items = f"Quadrant {idx + 1}", []
        escaped_title = html.escape(quad_title)
        border_color = borders[idx % len(borders)]
        svg_parts.append(
            f'  <rect x="{pos_x}" y="{pos_y}" width="{box_w}" height="{box_h}" rx="8" fill="{colors[idx % len(colors)]}" stroke="{border_color}" stroke-width="1.5"/>\n'
            f'  <text x="{pos_x + 16}" y="{pos_y + 26}" fill="{border_color}" font-size="13" font-weight="700">{escaped_title}</text>'
        )
        for item_idx, item in enumerate(items[:6]):
            escaped_item = html.escape(str(item))
            item_y = pos_y + 52 + item_idx * 22
            svg_parts.append(
                f'  <text x="{pos_x + 20}" y="{item_y}" fill="#cbd5e1" font-size="12">- {escaped_item}</text>'
            )

    escaped_x = html.escape(x_label)
    escaped_y = html.escape(y_label)
    svg_parts.append(
        f'  <text x="{center_x}" y="70" fill="#94a3b8" font-size="11" font-weight="600" text-anchor="middle">{escaped_y} &#8593;</text>\n'
        f'  <text x="{total_width - 50}" y="{center_y + 4}" fill="#94a3b8" font-size="11" font-weight="600" text-anchor="start">{escaped_x} &#8594;</text>'
    )
    return _svg_wrapper(total_width, total_height, "\n".join(svg_parts), title)


def generate_timeline(events: list[tuple[str, str]], title: str = "Timeline") -> str:
    """Generates an SVG milestone timeline with chronological milestones."""
    start_x = 60
    step_x = 180
    line_y = 130
    total_width = max(600, start_x * 2 + len(events) * step_x)
    total_height = 240
    end_x = start_x + (len(events) - 1) * step_x if events else start_x + step_x

    svg_parts: list[str] = [
        f'  <line x1="{start_x}" y1="{line_y}" x2="{end_x}" y2="{line_y}" stroke="#334155" stroke-width="3"/>'
    ]

    for idx, ev in enumerate(events):
        if not isinstance(ev, (list, tuple)) or len(ev) != 2:
            raise ValueError("Each timeline event must be a 2-element [period, description] pair")
        period, desc = str(ev[0]), str(ev[1])
        x = start_x + idx * step_x
        escaped_period = html.escape(period)
        escaped_desc = html.escape(desc)
        is_upper = idx % 2 == 0
        tag_y = line_y - 32 if is_upper else line_y + 42
        conn_y = line_y - 8 if is_upper else line_y + 8

        svg_parts.append(
            f'  <circle cx="{x}" cy="{line_y}" r="6" fill="#38bdf8" stroke="#0f172a" stroke-width="2"/>\n'
            f'  <line x1="{x}" y1="{conn_y}" x2="{x}" y2="{tag_y + (12 if is_upper else -4)}" stroke="#475569" stroke-width="1.5" stroke-dasharray="2 2"/>\n'
            f'  <text x="{x}" y="{tag_y}" fill="#38bdf8" font-size="12" font-weight="700" text-anchor="middle">{escaped_period}</text>\n'
            f'  <text x="{x}" y="{tag_y + 16}" fill="#f8fafc" font-size="11" text-anchor="middle">{escaped_desc}</text>'
        )

    return _svg_wrapper(total_width, total_height, "\n".join(svg_parts), title)


def generate_html_document(svg_content: str, title: str) -> str:
    """Wraps SVG in a self-contained responsive HTML viewer."""
    escaped_title = html.escape(title)
    return (
        f'<!DOCTYPE html>\n'
        f'<html lang="en">\n'
        f'<head>\n'
        f'  <meta charset="utf-8"/>\n'
        f'  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>\n'
        f'  <title>{escaped_title}</title>\n'
        f'  <style>\n'
        f'    body {{ margin: 0; padding: 24px; background: #020617; display: flex; justify-content: center; align-items: center; min-height: 100vh; }}\n'
        f'    .diagram-container {{ max-width: 100%; overflow: auto; border: 1px solid #1e293b; border-radius: 12px; box-shadow: 0 10px 25px -5px rgba(0,0,0,0.5); }}\n'
        f'  </style>\n'
        f'</head>\n'
        f'<body>\n'
        f'  <div class="diagram-container">\n'
        f'    {svg_content}\n'
        f'  </div>\n'
        f'</body>\n'
        f'</html>'
    )


def _load_payload(raw_data: str | None) -> dict[str, Any]:
    if not raw_data:
        return {}
    data_path = Path(raw_data)
    if data_path.exists():
        if not data_path.is_file():
            raise ValueError(f"Data path is not a file: {data_path}")
        parsed = json.loads(data_path.read_text(encoding="utf-8"))
    else:
        parsed = json.loads(raw_data)
    if not isinstance(parsed, dict):
        raise ValueError("Diagram --data payload must be a JSON object")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate self-contained SVG or HTML diagrams.")
    parser.add_argument("type", choices=DIAGRAM_TYPES, nargs="?", help="Diagram type")
    parser.add_argument("--title", default="Diagram", help="Diagram title")
    parser.add_argument("--data", help="JSON data string or path to JSON file specifying nodes/edges")
    parser.add_argument("-o", "--output", help="Destination file (.svg or .html)")
    parser.add_argument("--html", action="store_true", help="Wrap output in responsive HTML container")
    parser.add_argument("--list-types", action="store_true", help="List supported diagram types")
    args = parser.parse_args()

    if args.list_types:
        sys.stdout.write("Supported diagram types:\n")
        for t in DIAGRAM_TYPES:
            sys.stdout.write(f"  - {t}\n")
        return 0

    if not args.type:
        parser.print_help()
        return 1

    try:
        payload = _load_payload(args.data)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as err:
        sys.stderr.write(f"Error loading diagram data: {err}\n")
        return 1

    try:
        if args.type == "flow":
            nodes = payload.get("nodes", [("start", "Start"), ("process", "Process"), ("end", "Done")])
            edges = payload.get("edges", [("start", "process"), ("process", "end")])
            svg = generate_flowchart(nodes, edges, title=args.title)
        elif args.type == "sequence":
            actors = payload.get("actors", ["User", "Client", "Server", "DB"])
            messages = payload.get(
                "messages",
                [
                    ("User", "Client", "Click Submit"),
                    ("Client", "Server", "POST /api/save"),
                    ("Server", "DB", "INSERT record"),
                    ("DB", "Server", "OK (id=12)"),
                    ("Server", "Client", "201 Created"),
                ],
            )
            svg = generate_sequence(actors, messages, title=args.title)
        elif args.type == "architecture":
            layers = payload.get(
                "layers",
                [
                    ("Presentation", ["Web App", "CLI", "MCP Server"]),
                    ("Service Layer", ["Linter Engine", "Token Reducer", "Diagrams"]),
                    ("Data & Rules", ["Polyglot Rules", "Configs", "Memory Store"]),
                ],
            )
            svg = generate_architecture(layers, title=args.title)
        elif args.type == "quadrant":
            quadrants = payload.get(
                "quadrants",
                [
                    ("Quick Wins", ["Automate linter", "Add type annotations"]),
                    ("Major Projects", ["Polyglot rule engine", "AST framework overhaul"]),
                    ("Fill-ins", ["Fix typo warnings", "Doc comment polishing"]),
                    ("Reconsider", ["Unused experiments", "Dead code preservation"]),
                ],
            )
            svg = generate_quadrant(quadrants, title=args.title)
        elif args.type == "timeline":
            events = payload.get(
                "events",
                [
                    ("Phase 1", "Core Engine"),
                    ("Phase 2", "Polyglot AST Rules"),
                    ("Phase 3", "MCP & Tool Layer"),
                    ("Phase 4", "Production Ready"),
                ],
            )
            svg = generate_timeline(events, title=args.title)
        else:
            nodes = payload.get("nodes", [("step1", "Step 1"), ("step2", "Step 2")])
            edges = payload.get("edges", [("step1", "step2")])
            svg = generate_flowchart(nodes, edges, title=args.title)
    except (TypeError, ValueError) as err:
        sys.stderr.write(f"Error generating diagram: {err}\n")
        return 1

    final_content = generate_html_document(svg, args.title) if (args.html or (args.output and args.output.endswith(".html"))) else svg

    if args.output:
        out_path = Path(args.output)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(final_content, encoding="utf-8")
        except OSError as err:
            sys.stderr.write(f"Error writing diagram output: {err}\n")
            return 1
        sys.stdout.write(f"Diagram saved to {out_path}\n")
    else:
        sys.stdout.write(final_content + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
