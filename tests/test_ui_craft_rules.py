"""Positive and negative coverage for Rules 116-145 (UI motion/UX laws and anti-AI-slop rules)."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from adt.linter.engine import scan_file
from adt.linter.ui_config import UiConfig
from adt.linter.ui_engine import evaluate_evidence_rules
from adt.linter.ui_models import A11yFindingRecord, ControlRecord, LatencySampleRecord, UiEvidence, UiManifest


class TestUiCraftAndSlopRules(unittest.TestCase):
    """Verify detection and clean pass behavior for Rules 116-145."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="test_ui_craft_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _scan(self, rel_path: str, content: str) -> set[int]:
        target = self.temp_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        violations: list[tuple[Path, int, int]] = []
        scan_file(target, violations)
        return {code for _, _, code in violations}

    def test_motion_and_ux_laws_flagged_and_clean(self) -> None:
        bad_tsx = (
            "async function saveForm() {\n"
            "  const res = await fetch('/api/save');\n"
            "  return res.ok;\n"
            "}\n"
            "export function Panel({ open, active }: { open: boolean; active: boolean }) {\n"
            "  return (\n"
            "    <div style={{ overflowY: 'auto' }}>\n"
            "      <nav>\n"
            "        <button type='button' className='h-8'>1</button>\n"
            "        <button type='button'>2</button><button type='button'>3</button>\n"
            "        <button type='button'>4</button><button type='button'>5</button>\n"
            "        <button type='button'>6</button><button type='button'>7</button>\n"
            "      </nav>\n"
            "      {open ? <section>A</section> : <section>B</section>}\n"
            "      {active ? <SunIcon /> : <MoonIcon />}\n"
            "      <div role='dialog'>Dialog</div>\n"
            "      <button type='submit' onClick={saveForm}>Save</button>\n"
            "    </div>\n"
            "  );\n"
            "}\n"
        )
        codes = self._scan("App.tsx", bad_tsx)
        for expected in (116, 117, 118, 119, 121, 123, 124, 125):
            self.assertIn(expected, codes, f"Missing expected rule {expected} in {codes}")

        bad_css = (
            "@keyframes modalFadeEnter { from { opacity: 0; } to { opacity: 1; } }\n"
            "button { transition: transform 450ms ease; min-height: 36px; }\n"
            ".anim-all { transition: all 120ms ease; }\n"
        )
        css_codes = self._scan("styles.css", bad_css)
        self.assertTrue({120, 122, 123, 125}.issubset(css_codes), f"Got CSS codes {css_codes}")

        placeholder_codes = self._scan("Placeholder.tsx", "export function Card() { return <p>Acme Inc $123,456</p>; }\n")
        self.assertIn(142, placeholder_codes)

        fast_css_codes = self._scan("fast.css", ".bar { transition: width 0.2s ease; }")
        self.assertNotIn(125, fast_css_codes)

        good_tsx = (
            "async function saveForm() {\n"
            "  setPending(true);\n"
            "  try { const res = await fetch('/api/save'); if (!res.ok) throw new Error('err'); }\n"
            "  finally { setPending(false); }\n"
            "}\n"
            "export function CleanPanel({ open, active }: { open: boolean; active: boolean }) {\n"
            "  return (\n"
            "    <div className='ui-rubber-scroll'>\n"
            "      <nav>\n"
            "        <button type='button' className='h-11'>Primary</button>\n"
            "        <button type='button' aria-expanded={open}>More options</button>\n"
            "      </nav>\n"
            "      <div className='ui-expand-morph'>{open ? <section>A</section> : <section>B</section>}</div>\n"
            "      <span className='ui-icon-morph'>{active ? <SunIcon /> : <MoonIcon />}</span>\n"
            "      <div role='dialog' className='ui-focus-scrim'>Dialog</div>\n"
            "      <button type='submit' className='ui-pulse-confirm h-11' onClick={saveForm}>Save</button>\n"
            "    </div>\n"
            "  );\n"
            "}\n"
        )
        clean_codes = self._scan("CleanApp.tsx", good_tsx)
        for rule in range(116, 126):
            self.assertNotIn(rule, clean_codes, f"False positive {rule} in clean component: {clean_codes}")

        good_css = (
            "@keyframes panelReveal { from { clip-path: inset(0 0 100% 0); opacity: 0; } "
            "to { clip-path: inset(0 0 0 0); opacity: 1; } }\n"
            ":root { --motion-frequent: 90ms; }\n"
            "button { min-height: 44px; transition: transform var(--motion-frequent); }\n"
            ".scroll { overflow-y: auto; overscroll-behavior: contain; }\n"
        )
        clean_css_codes = self._scan("clean.css", good_css)
        for rule in range(116, 126):
            self.assertNotIn(rule, clean_css_codes, f"False positive {rule} in clean CSS: {clean_css_codes}")

    def test_all_twenty_anti_slop_rules(self) -> None:
        slop_tsx = (
            "<section className='bg-amber-50' style={{ fontFamily: 'Instrument Serif' }}>\n"
            "  <div className='rounded-full'>v2</div>\n"
            "  <h1>Built for <em>italic</em> magic</h1>\n"
            "  <p className='eyebrow'>OVERVIEW</p>\n"
            "  <span className='animate-pulse bg-green-500 rounded-full' />\n"
            "  <div className='blur-3xl hero-glow' />\n"
            "  <div className='border-l-4'><Sparkles /></div>\n"
            "  <h2>01 Architecture</h2>\n"
            "  <p>Quiet speed. Pure speed.</p>\n"
            "  <p>This app delivers quiet, real performance. 99.9% uptime. Fast \u00b7 Local \u00b7 Open</p>\n"
            "  <button type='button'>Continue -></button>\n"
            "  <div className='grid-cols-3'><div className='card'><Icon /></div></div>\n"
            "  <div className='card'>1</div><div className='card'>2</div><div className='card'>3</div>\n"
            "  <div whileInView={{ opacity: 1 }} className='dither-overlay'>\n"
            "    <svg><filter><feTurbulence /></filter></svg>\n"
            "  </div>\n"
            "</section>\n"
        )
        codes = self._scan("Slop.tsx", slop_tsx)
        for expected in range(126, 146):
            self.assertIn(expected, codes, f"Missing anti-slop rule {expected}; got {codes}")

    def test_evidence_checks_for_fitts_and_doherty(self) -> None:
        manifest = UiManifest(
            controls=[
                ControlRecord(
                    id="main.save",
                    kind="button",
                    framework="web",
                    screen="main",
                    file=str(self.temp_dir / "App.tsx"),
                    line=10,
                    source_hash="abc",
                    can_disable=True,
                )
            ],
            screens=[],
        )
        evidence = UiEvidence(
            run_id="r1",
            framework="web",
            commit="abc123",
            a11y_findings=[A11yFindingRecord(type="target_size", element_id="main.save", message="32x32")],
            latency_samples=[LatencySampleRecord(control_id="main.save", latency_ms=520.0)],
        )
        codes = {code for _, _, code in evaluate_evidence_rules(self.temp_dir, manifest, evidence, UiConfig())}
        self.assertIn(123, codes)
        self.assertIn(125, codes)


if __name__ == "__main__":
    unittest.main()
