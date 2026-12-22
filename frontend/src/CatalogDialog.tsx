import React, { useMemo, useState } from "react";
import * as stylex from "@stylexjs/stylex";
import { MaskRevealDialog, RubberBandScroll } from "@dontkwo/astryx-ui";
import { astryxTokens } from "@dontkwo/astryx-ui/tokens.stylex";
import { ACTIVE_SKILLS, RULE_HIGHLIGHTS } from "./ruleCatalog";

const styles = stylex.create({
  stack: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp3,
  },
  list: {
    maxHeight: astryxTokens.listMax,
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp2,
  },
  row: {
    padding: astryxTokens.padRow,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    borderRadius: astryxTokens.radius,
    backgroundColor: astryxTokens.bg,
    userSelect: "text",
  },
});

export function CatalogDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}): React.ReactElement | null {
  const [ruleFilter, setRuleFilter] = useState<string>("");

  const filteredRules = useMemo((): typeof RULE_HIGHLIGHTS => {
    const query = ruleFilter.trim().toLowerCase();
    if (!query) {
      return RULE_HIGHLIGHTS;
    }
    return RULE_HIGHLIGHTS.filter(
      (item) =>
        String(item.code).includes(query) ||
        item.category.toLowerCase().includes(query) ||
        item.summary.toLowerCase().includes(query)
    );
  }, [ruleFilter]);

  return (
    <MaskRevealDialog open={open} title="155-Rule Linter & 29-Skill Reference" onClose={onClose}>
      <div {...stylex.props(styles.stack)}>
        <input
          data-testid="catalog.filter_input"
          type="text"
          aria-label="Filter rules by code or keyword"
          placeholder="Filter rule code, motion law, or anti-slop ban"
          value={ruleFilter}
          onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => setRuleFilter(ev.target.value)}
        />
        <RubberBandScroll>
          <div {...stylex.props(styles.list)}>
            {filteredRules.map((item) => (
              <div key={item.code} {...stylex.props(styles.row)}>
                <strong>
                  Rule {item.code} ({item.category}):
                </strong>{" "}
                <span>{item.summary}</span>
              </div>
            ))}
            {ACTIVE_SKILLS.map((skill) => (
              <div key={skill.name} {...stylex.props(styles.row)}>
                <strong>Skill {skill.name}:</strong> <span>{skill.purpose}</span>
              </div>
            ))}
          </div>
        </RubberBandScroll>
      </div>
    </MaskRevealDialog>
  );
}
