"""Tests verifying release download links and CI/CD artifact parity."""
from __future__ import annotations

import sys

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))


class TestReleaseLinks(unittest.TestCase):
    """Ensures README and unified CI workflow contain matching release artifacts."""

    def test_readme_contains_all_platform_downloads(self) -> None:
        readme_path = REPO_ROOT / "README.md"
        self.assertTrue(readme_path.is_file(), "README.md must exist")
        content = readme_path.read_text(encoding="utf-8")

        expected_snippets = [
            "https://github.com/DontKwo/ai-dev-tools/releases/latest",
            "uv tool install git+https://github.com/DontKwo/ai-dev-tools",
            "pipx install git+https://github.com/DontKwo/ai-dev-tools",
            "adt --help",
        ]
        for snippet in expected_snippets:
            self.assertIn(
                snippet,
                content,
                f"README.md is missing expected install or release link: {snippet}",
            )

    def test_workflow_defines_all_release_artifacts(self) -> None:
        workflow_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
        self.assertTrue(workflow_path.is_file(), "ci.yml must exist")
        wf_content = workflow_path.read_text(encoding="utf-8")

        expected_entries = [
            "release-dist/*.whl",
            "release-dist/*.tar.gz",
            "release-dist/SHA256SUMS.txt",
            "release-dist/ai-dev-tools-sbom.spdx.json",
            "--self-test",
            "attest-build-provenance",
            "prerelease: false",
            "make_latest: true",
        ]
        for entry in expected_entries:
            self.assertIn(entry, wf_content)


if __name__ == "__main__":
    unittest.main()
