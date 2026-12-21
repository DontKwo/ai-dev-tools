"""Safety tests for Setup GUI fresh-preview gating and overwrite confirmation."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adt.sync import configure
from adt.sync import configure_plan
from adt.sync import configure_registry
from adt.tools.capture_screenshots import find_headless_browser
from adt.tools.setup_gui import SetupGuiModel, SetupGuiServer
from tests.cdp_browser import CdpBrowser


class TestSetupGuiSafety(unittest.TestCase):
    """Verify Apply requires a fresh matching preview and overwrite asks for confirmation."""

    @classmethod
    def setUpClass(cls) -> None:
        if not find_headless_browser():
            raise unittest.SkipTest("Chromium/Edge executable is required for Setup GUI safety tests")

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="adt-gui-safety-")
        self.base = Path(self.tmp.name).resolve()
        self.ws_dir = self.base / "workspace"
        self.home_dir = self.base / "home"
        self.ws_dir.mkdir(parents=True)
        self.home_dir.mkdir(parents=True)
        (self.ws_dir / "CLAUDE.md").write_text("# Existing rules\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=str(self.ws_dir), check=True)

        def fake_home() -> Path:
            return self.home_dir

        self._orig_cfg_home = configure.get_user_home
        self._orig_plan_home = configure_plan.get_user_home
        self._orig_reg_home = configure_registry.get_user_home
        configure.get_user_home = fake_home
        configure_plan.get_user_home = fake_home
        configure_registry.get_user_home = fake_home
        self.server = SetupGuiServer(SetupGuiModel(workspace=str(self.ws_dir)))
        self.server.start()

    def tearDown(self) -> None:
        self.server.stop()
        configure.get_user_home = self._orig_cfg_home
        configure_plan.get_user_home = self._orig_plan_home
        configure_registry.get_user_home = self._orig_reg_home
        self.tmp.cleanup()

    def _wait_idle(self, browser: CdpBrowser) -> None:
        browser.wait_until(
            lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
            timeout=15.0,
        )

    def test_apply_requires_fresh_preview_and_overwrite_confirmation(self) -> None:
        with CdpBrowser(width=1280, height=800) as browser:
            browser.navigate(self.server.url)
            browser.wait_until(
                lambda: browser.eval_js("document.getElementById('toolsList')?.children.length > 0"),
                timeout=15.0,
            )

            # 1. Apply before any Preview must be blocked client-side
            browser.mouse_click('[data-testid="main.apply_btn"]')
            self._wait_idle(browser)
            status = browser.eval_js("document.getElementById('statusBanner').textContent")
            self.assertIn("Preview", status)
            self.assertEqual((self.ws_dir / "CLAUDE.md").read_text(encoding="utf-8"), "# Existing rules\n")

            # 2. Switch to overwrite, click Preview, then cancel confirm -> file untouched
            browser.mouse_click('[data-testid="main.tab_profile"]')
            browser.select_value('[data-testid="profile.write_mode_select"]', "overwrite")
            self.assertEqual(browser.eval_js("document.getElementById('writeModeSelect').value"), "overwrite")
            browser.mouse_click('[data-testid="main.preview_btn"]')
            self._wait_idle(browser)
            self.assertEqual(browser.eval_js("document.getElementById('previewPanel').dataset.fresh"), "true")

            browser.dialog_auto_accept = False
            browser.mouse_click('[data-testid="main.apply_btn"]')
            self._wait_idle(browser)
            self.assertEqual(browser.eval_js("document.getElementById('statusBanner').textContent"), "Apply cancelled")
            self.assertEqual((self.ws_dir / "CLAUDE.md").read_text(encoding="utf-8"), "# Existing rules\n")

            # 3. Edit an input -> preview turns stale even on keystroke/input and blocks Apply
            browser.type_text('[data-testid="profile.skip_input"]', "38")
            self.assertEqual(browser.eval_js("document.getElementById('previewPanel').dataset.fresh"), "false")
            browser.dialog_auto_accept = True
            browser.mouse_click('[data-testid="main.apply_btn"]')
            self._wait_idle(browser)
            self.assertIn("Preview", browser.eval_js("document.getElementById('statusBanner').textContent"))


if __name__ == "__main__":
    unittest.main()
