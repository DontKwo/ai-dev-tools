import React from "react";
import * as stylex from "@stylexjs/stylex";
import { astryxTokens } from "@dontkwo/astryx-ui/tokens.stylex";

const styles = stylex.create({
  doc: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp2,
    color: astryxTokens.text,
    fontSize: astryxTokens.textBase,
    lineHeight: 1.55,
    userSelect: "text",
    overflowWrap: "anywhere",
  },
  h1: {
    margin: 0,
    marginTop: astryxTokens.sp2,
    fontSize: astryxTokens.textLg,
    fontWeight: 700,
    borderBottomWidth: astryxTokens.borderW,
    borderBottomStyle: "solid",
    borderBottomColor: astryxTokens.border,
    paddingBottom: astryxTokens.sp1,
  },
  h2: {
    margin: 0,
    marginTop: astryxTokens.sp2,
    fontSize: astryxTokens.textMd,
    fontWeight: 600,
  },
  h3: {
    margin: 0,
    marginTop: astryxTokens.sp1,
    fontSize: astryxTokens.textBase,
    fontWeight: 600,
    color: astryxTokens.muted,
  },
  paragraph: {
    margin: 0,
  },
  list: {
    margin: 0,
    paddingLeft: astryxTokens.sp5,
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp1,
  },
  codeBlock: {
    margin: 0,
    padding: astryxTokens.sp2,
    borderRadius: astryxTokens.radius,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    backgroundColor: astryxTokens.surfaceAlt,
    fontFamily: '"JetBrains Mono", "Cascadia Mono", Consolas, monospace',
    fontSize: astryxTokens.textSm,
    whiteSpace: "pre-wrap",
    overflowWrap: "anywhere",
  },
  inlineCode: {
    padding: astryxTokens.sp1,
    borderRadius: astryxTokens.radius,
    backgroundColor: astryxTokens.surfaceAlt,
    fontFamily: '"JetBrains Mono", "Cascadia Mono", Consolas, monospace',
    fontSize: astryxTokens.textSm,
  },
  quote: {
    margin: 0,
    padding: astryxTokens.sp2,
    borderRadius: astryxTokens.radius,
    backgroundColor: astryxTokens.surfaceAlt,
    color: astryxTokens.muted,
  },
  empty: {
    margin: 0,
    color: astryxTokens.muted,
    fontSize: astryxTokens.textSm,
  },
});

function renderInline(text: string): React.ReactNode[] {
  const tokens = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return tokens.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return (
        <code key={`code-${idx}`} {...stylex.props(styles.inlineCode)}>
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
      return <strong key={`bold-${idx}`}>{part.slice(2, -2)}</strong>;
    }
    return <React.Fragment key={`txt-${idx}`}>{part}</React.Fragment>;
  });
}

export function MarkdownPreview({ content }: { content: string }): React.ReactElement {
  const trimmed = content.trim();
  if (!trimmed) {
    return (
      <p {...stylex.props(styles.empty)}>
        Nothing in this file yet. Type in the editor or load the default template to preview.
      </p>
    );
  }

  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let idx = 0;

  while (idx < lines.length) {
    const raw = lines[idx];
    const line = raw.trim();

    if (!line || line === "---" || line.startsWith("<!--")) {
      idx += 1;
      continue;
    }

    if (line.startsWith("```")) {
      const codeLines: string[] = [];
      idx += 1;
      while (idx < lines.length && !lines[idx].trim().startsWith("```")) {
        codeLines.push(lines[idx]);
        idx += 1;
      }
      idx += 1;
      blocks.push(
        <pre key={`blk-${blocks.length}`} {...stylex.props(styles.codeBlock)}>
          {codeLines.join("\n")}
        </pre>
      );
      continue;
    }

    if (line.startsWith("# ")) {
      blocks.push(
        <h2 key={`blk-${blocks.length}`} {...stylex.props(styles.h1)}>
          {renderInline(line.slice(2).trim())}
        </h2>
      );
      idx += 1;
      continue;
    }
    if (line.startsWith("## ")) {
      blocks.push(
        <h3 key={`blk-${blocks.length}`} {...stylex.props(styles.h2)}>
          {renderInline(line.slice(3).trim())}
        </h3>
      );
      idx += 1;
      continue;
    }
    if (line.startsWith("### ")) {
      blocks.push(
        <h4 key={`blk-${blocks.length}`} {...stylex.props(styles.h3)}>
          {renderInline(line.slice(4).trim())}
        </h4>
      );
      idx += 1;
      continue;
    }

    if (line.startsWith("> ")) {
      blocks.push(
        <blockquote key={`blk-${blocks.length}`} {...stylex.props(styles.quote)}>
          {renderInline(line.slice(2).trim())}
        </blockquote>
      );
      idx += 1;
      continue;
    }

    if (line.startsWith("- ") || line.startsWith("* ")) {
      const items: string[] = [];
      while (idx < lines.length && (lines[idx].trim().startsWith("- ") || lines[idx].trim().startsWith("* "))) {
        items.push(lines[idx].trim().slice(2).trim());
        idx += 1;
      }
      blocks.push(
        <ul key={`blk-${blocks.length}`} {...stylex.props(styles.list)}>
          {items.map((item, itemIdx) => (
            <li key={`li-${itemIdx}`}>{renderInline(item)}</li>
          ))}
        </ul>
      );
      continue;
    }

    if (/^\d+\.\s+/.test(line)) {
      const items: string[] = [];
      while (idx < lines.length && /^\d+\.\s+/.test(lines[idx].trim())) {
        items.push(lines[idx].trim().replace(/^\d+\.\s+/, ""));
        idx += 1;
      }
      blocks.push(
        <ol key={`blk-${blocks.length}`} {...stylex.props(styles.list)}>
          {items.map((item, itemIdx) => (
            <li key={`oli-${itemIdx}`}>{renderInline(item)}</li>
          ))}
        </ol>
      );
      continue;
    }

    blocks.push(
      <p key={`blk-${blocks.length}`} {...stylex.props(styles.paragraph)}>
        {renderInline(line)}
      </p>
    );
    idx += 1;
  }

  return <div {...stylex.props(styles.doc)}>{blocks}</div>;
}
