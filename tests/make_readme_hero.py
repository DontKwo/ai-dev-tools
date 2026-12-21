"""Render real adt command output into assets/screenshots/hero.png."""

from __future__ import annotations

import html
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adt.tools.capture_screenshots import find_headless_browser

SAMPLE = "import os\n\ndef load(path, cache={}):\n    try:\n        return open(path).read()\n    except:\n        pass\n"
COMMANDS: list[list[str]] = [["lint", ".", "--full"]]
PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;width:1440px;height:900px;background:#0f172a;overflow:hidden}}
.win{{margin:40px;height:820px;background:#111c33;border:1px solid #334155;border-radius:14px;overflow:hidden}}
.bar{{height:38px;background:#273449;display:flex;align-items:center;gap:8px;padding-left:16px}}
.bar i{{width:12px;height:12px;border-radius:50%;display:block}}
pre{{margin:0;padding:22px 28px;color:#f8fafc;font:19px/1.5 Consolas,"Cascadia Mono",Menlo,monospace;white-space:pre-wrap}}
.p{{color:#38bdf8}}
</style></head><body><div class="win"><div class="bar"><i style="background:#f87171"></i><i style="background:#fbbf24"></i><i style="background:#34d399"></i></div><pre>{body}</pre></div></body></html>"""


def run_adt(args: list[str], cwd: Path) -> str:
    """Run one adt command and return its combined output."""
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "cli.py"), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return (result.stdout + result.stderr).strip()


def main() -> int:
    """Capture a clean screenshot of real `adt lint` output on sample Python code."""
    browser = find_headless_browser()
    if not browser:
        sys.stderr.write("No Chrome or Edge found.\n")
        return 1
    out_png = REPO_ROOT / "assets" / "screenshots" / "hero.png"
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="adt-hero-") as temp_dir:
        work = Path(temp_dir) / "my-app"
        work.mkdir()
        (work / "loader.py").write_text(SAMPLE, encoding="utf-8")
        blocks: list[str] = []
        for args in COMMANDS:
            output = "\n".join(run_adt(args, work).splitlines()[:16])
            prompt = html.escape("my-app> adt " + " ".join(args))
            blocks.append(f'<span class="p">{prompt}</span>\n{html.escape(output)}')
        page = Path(temp_dir) / "hero.html"
        page.write_text(PAGE.format(body="\n\n".join(blocks)), encoding="utf-8")
        subprocess.run(
            [
                browser,
                "--headless=new",
                "--hide-scrollbars",
                "--force-device-scale-factor=1",
                "--window-size=1440,900",
                f"--screenshot={out_png}",
                page.as_uri(),
            ],
            check=True,
        )
    sys.stdout.write(f"wrote {out_png}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
