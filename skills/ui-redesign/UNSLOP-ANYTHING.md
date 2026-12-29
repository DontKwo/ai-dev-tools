# Unslop-Anything Audit Rubric

Distilled from `erkamyaman/unslop-anything` (MIT License) for cross-platform UI and UX audits.

## Priority Order (Check User Impact First)

1. **User Friction**: Controls moved or hidden, AI sparkles replacing primary toolbar slots, ads or rating prompts interrupting tasks, destructive actions beside common taps, clipped targets, and unreadable active/selected dark-mode states.
2. **Truthfulness**: Failed requests disguised as empty states instead of showing an error with Retry, single-page totals presented as global totals, placeholder names (`John Doe`, `Acme Inc`, `$123,456`, `Lorem ipsum`), and unverified vanity stats (`10,000+ users`, `10x faster`).
3. **Platform-Native Feel**:
   - Mobile apps: Never ship hamburger drawers in place of bottom/top tabs, browser breadcrumbs, hover-only controls, centered modals for pushed screens, or layouts ignoring safe-area insets and keyboard overlap.
   - Web apps: Preserve back/forward history, keyboard Tab order and visible focus rings, 200% zoom scrolling without clipping, and closed sheets removed from focus order.
4. **Interaction and States**: Cover loading, empty, error, and offline states alongside the happy path. Prefer skeletons or optimistic updates over full-screen spinners, virtualize long lists, and avoid `transition-all`, hover card scaling, or layout-property animations (`width`, `height`, `margin`).
5. **Visual Craft (2023 and 2026 Defaults)**: Audit both old purple-gradient templates and newer generic white-card templates (icon-in-tinted-square rows, colored left edge stripes, `01`/`02`/`03` badges, `bg-indigo-600`/default template accent, `mt-[13px]` off-grid spacing, `font-black` labels, and card-inside-card nesting).
6. **Copy and Performance**: Replace vague `Submit` buttons with action verbs, replace `"Oops! Something went wrong"` with cause and next step, cut `"Welcome back!"` filler, cut narrated UI (`"Click the button below"`), and avoid unrequested reassurance notes (`"No credit card required"`).

## Standing Brand Chart & Treatment Flow

- Respect intentional brand choices recorded in `DESIGN.md` or `.unslop-anything/chart.md` before flagging visual tells.
- Classify treatment scope as **Heavy** (structural friction, broken states, or pervasive slop), **Light** (targeted visual, copy, or focus fixes), or **Healthy** (minor refinements only), then verify before/after scores across all six categories above.
