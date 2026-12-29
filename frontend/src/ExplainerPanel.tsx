import React, { useMemo, useState } from "react";
import * as stylex from "@stylexjs/stylex";
import { RubberBandScroll } from "@dontkwo/astryx-ui";
import { astryxTokens } from "@dontkwo/astryx-ui/tokens.stylex";
import type { ExplainResult } from "./types";

const styles = stylex.create({
  hidden: {
    display: "none",
  },
  stack: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp3,
    minWidth: 0,
  },
  rowFlex: {
    display: "flex",
    flexWrap: "wrap",
    alignItems: "center",
    justifyContent: "space-between",
    gap: astryxTokens.sp2,
    minWidth: 0,
  },
  cardsGrid: {
    display: "grid",
    gridTemplateColumns: {
      default: "repeat(2, minmax(0, 1fr))",
      "@media (max-width: 48rem)": "minmax(0, 1fr)",
    },
    gap: astryxTokens.sp3,
    minWidth: 0,
  },
  sectionBlock: {
    padding: astryxTokens.sp3,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    borderRadius: astryxTokens.radius,
    backgroundColor: astryxTokens.bg,
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp2,
    userSelect: "text",
    overflowWrap: "anywhere",
  },
  heading: {
    margin: 0,
    fontSize: astryxTokens.textMd,
    fontWeight: 600,
  },
  subtitle: {
    margin: 0,
    fontSize: astryxTokens.textSm,
    color: astryxTokens.muted,
    userSelect: "text",
    overflowWrap: "anywhere",
  },
  list: {
    margin: 0,
    paddingLeft: astryxTokens.sp4,
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp1,
    fontSize: astryxTokens.textSm,
  },
  assistantRow: {
    padding: astryxTokens.padRow,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    borderRadius: astryxTokens.radius,
    backgroundColor: astryxTokens.bg,
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp1,
    userSelect: "text",
    fontSize: astryxTokens.textSm,
  },
  scrollBox: {
    maxHeight: "18rem",
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp2,
  },
  fieldCol: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp1,
    flex: "1 1 16rem",
    minWidth: 0,
  },
});

export function ExplainerPanel({
  active,
  busy,
  explanation,
  standaloneMode,
  onRefresh,
  onInspectAssistant,
  onDeletePlan,
}: {
  active: boolean;
  busy: boolean;
  explanation: ExplainResult | null;
  standaloneMode: boolean;
  onRefresh: () => void;
  onInspectAssistant: (toolKey: string) => void;
  onDeletePlan: (planPath: string) => void;
}): React.ReactElement {
  const [selectedAssistant, setSelectedAssistant] = useState<string>("claude");
  const [selectedPlanPath, setSelectedPlanPath] = useState<string>("");

  const activePlan = useMemo(() => {
    const plans = explanation?.active_plans || [];
    return plans.find((p) => p.path === selectedPlanPath) || plans[0];
  }, [explanation, selectedPlanPath]);

  const panelSx = stylex.props(!active && styles.hidden);
  const panelClass = [active ? "ui-mask-reveal" : "hidden", panelSx.className].filter(Boolean).join(" ") || undefined;

  return (
    <section id="panel-explainer" role="tabpanel" aria-labelledby="tab-explainer" className={panelClass} style={panelSx.style}>
      {active ? (
        <div {...stylex.props(styles.stack)}>
        <div {...stylex.props(styles.rowFlex)}>
          <div>
            <h2 {...stylex.props(styles.heading)}>How Your AIs Work Right Now</h2>
            <p {...stylex.props(styles.subtitle)}>
              {explanation
                ? `Active safety level: ${explanation.profile} (${explanation.level}) | Workspace: ${explanation.workspace}`
                : standaloneMode
                ? "Connect a local desktop bridge or run adt gui locally to inspect your computer's live AI setup."
                : "Click Refresh Overview to scan active AI assistants, rules, and temporary plans."}
            </p>
          </div>
          <button
            type="button"
            data-testid="explainer.refresh_btn"
            disabled={busy}
            onClick={onRefresh}
          >
            Refresh Overview
          </button>
        </div>

        {explanation ? (
          <>
            <div {...stylex.props(styles.cardsGrid)}>
              {explanation.behavior_cards.map((card) => (
                <div key={card.topic} {...stylex.props(styles.sectionBlock)}>
                  <h3 {...stylex.props(styles.heading)}>{card.topic}</h3>
                  <ul {...stylex.props(styles.list)}>
                    {card.points.map((pt, ptIdx) => (
                      <li key={`${card.topic}-${ptIdx}`}>{pt}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>

            <div {...stylex.props(styles.rowFlex)}>
              <div {...stylex.props(styles.fieldCol)}>
                <label htmlFor="explainerAssistantSelect">Inspect Specific Assistant Instructions</label>
                <select
                  data-testid="explainer.assistant_select"
                  id="explainerAssistantSelect"
                  disabled={busy}
                  value={selectedAssistant}
                  onChange={(ev): void => setSelectedAssistant(ev.target.value)}
                >
                  {explanation.assistants.map((item) => (
                    <option key={item.tool_key} value={item.tool_key}>
                      {item.tool_name}: {item.status_plain}
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="button"
                data-testid="explainer.open_editor_btn"
                disabled={busy}
                onClick={(): void => onInspectAssistant(selectedAssistant)}
              >
                View &amp; Edit Its Files
              </button>
            </div>

            <RubberBandScroll>
              <div {...stylex.props(styles.scrollBox)}>
                {explanation.assistants.map((item) => (
                  <div key={item.tool_key} {...stylex.props(styles.assistantRow)}>
                    <strong>
                      {item.tool_name}: {item.status_plain}
                    </strong>
                    <span {...stylex.props(styles.subtitle)}>
                      {item.existing_count} of {item.total_locations} instruction files present
                      {item.has_customizations ? " (contains custom rules)" : ""}
                    </span>
                  </div>
                ))}
              </div>
            </RubberBandScroll>

            <div {...stylex.props(styles.sectionBlock)}>
              <h3 {...stylex.props(styles.heading)}>Active Temporary AI Plans ({explanation.active_plans.length})</h3>
              <div {...stylex.props(styles.rowFlex)}>
                <div {...stylex.props(styles.fieldCol)}>
                  <label htmlFor="explainerPlanSelect">Select Active Plan</label>
                  <select
                    data-testid="explainer.plan_select"
                    id="explainerPlanSelect"
                    disabled={busy || explanation.active_plans.length === 0}
                    value={activePlan?.path || ""}
                    onChange={(ev): void => setSelectedPlanPath(ev.target.value)}
                  >
                    {explanation.active_plans.length === 0 ? (
                      <option value="">No active temporary plans</option>
                    ) : (
                      explanation.active_plans.map((plan) => (
                        <option key={plan.path} value={plan.path}>
                          {plan.title} ({plan.completed_steps}/{plan.total_steps} complete)
                        </option>
                      ))
                    )}
                  </select>
                </div>
                <button
                  type="button"
                  data-testid="explainer.delete_plan_btn"
                  disabled={busy || !activePlan}
                  onClick={(): void => {
                    if (activePlan) {
                      onDeletePlan(activePlan.path);
                    }
                  }}
                >
                  Delete Selected Plan
                </button>
              </div>
              {activePlan ? (
                <ul {...stylex.props(styles.list)}>
                  <li>
                    <strong>File:</strong> <code>{activePlan.path}</code>
                  </li>
                  <li>
                    <strong>Next Step:</strong> {activePlan.next_step}
                  </li>
                  {activePlan.steps.map((step) => (
                    <li key={`step-${step.number}`}>
                      Step {step.number} [{step.status}]: {step.title}
                    </li>
                  ))}
                </ul>
              ) : (
                <p {...stylex.props(styles.subtitle)}>
                  No active temporary plans. When an AI works on a multi-step task, its sequential plan appears here and is deleted automatically when finished.
                </p>
              )}
            </div>
          </>
        ) : (
          <div {...stylex.props(styles.sectionBlock)}>
            <h3 {...stylex.props(styles.heading)}>Plain-English AI Guide</h3>
            <ul {...stylex.props(styles.list)}>
              <li>Plan-first workflow: Before making big changes, your AI writes a sequential plan outside the repo and checks off steps one by one.</li>
              <li>Sequential execution: Your AI works one step at a time without spawning parallel background agents unless you ask.</li>
              <li>Automatic verification: Linter checks, tests, and GitHub CI monitoring catch mistakes before code ships.</li>
            </ul>
          </div>
        )}
      </div>
      ) : null}
    </section>
  );
}
