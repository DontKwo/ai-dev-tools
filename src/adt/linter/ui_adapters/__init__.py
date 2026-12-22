"""UI toolkit adapter registry and discovery."""

import os
from pathlib import Path
from adt.linter.ui_adapters.android import AndroidAdapter
from adt.linter.ui_adapters.base import DETECT_SKIP_DIRS, UiAdapter
from adt.linter.ui_adapters.cpp_gui import CppGuiAdapter
from adt.linter.ui_adapters.dotnet import DotNetAdapter
from adt.linter.ui_adapters.electron import ElectronAdapter
from adt.linter.ui_adapters.flutter import FlutterAdapter
from adt.linter.ui_adapters.ios import IosAdapter
from adt.linter.ui_adapters.kivy import KivyAdapter
from adt.linter.ui_adapters.pyqt import PyQtAdapter
from adt.linter.ui_adapters.pywebview import PywebviewAdapter
from adt.linter.ui_adapters.rust_gui import RustGuiAdapter
from adt.linter.ui_adapters.tauri import TauriAdapter
from adt.linter.ui_adapters.textual import TextualAdapter
from adt.linter.ui_adapters.tkinter_adapter import TkinterAdapter
from adt.linter.ui_adapters.web import WebAdapter
from adt.linter.ui_adapters.wxpython import WxPythonAdapter

ADAPTERS: list[UiAdapter] = [
    PyQtAdapter(),
    WebAdapter(),
    PywebviewAdapter(),
    ElectronAdapter(),
    TauriAdapter(),
    AndroidAdapter(),
    FlutterAdapter(),
    IosAdapter(),
    TkinterAdapter(),
    WxPythonAdapter(),
    KivyAdapter(),
    TextualAdapter(),
    DotNetAdapter(),
    CppGuiAdapter(),
    RustGuiAdapter(),
]


def get_all_adapters() -> list[UiAdapter]:
    return list(ADAPTERS)


def get_adapter(name: str) -> UiAdapter | None:
    for ad in ADAPTERS:
        if ad.name == name:
            return ad
    return None


def _deduplicate_web_wrappers(adapters: list[UiAdapter]) -> list[UiAdapter]:
    names = {ad.name for ad in adapters}
    if any(wrapper in names for wrapper in ("tauri", "electron", "pywebview")):
        return [ad for ad in adapters if ad.name != "web"]
    return adapters


def detect_adapters(root: Path) -> list[UiAdapter]:
    if not root.is_dir():
        return []
    exts_present: set[str] = set()
    names_present: set[str] = set()
    dir_exts: set[str] = set()
    for cur_root, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in DETECT_SKIP_DIRS]
        for d in dirs:
            if "." in d:
                dir_exts.add("." + d.rsplit(".", 1)[-1].lower())
        for fname in files:
            names_present.add(fname)
            if "." in fname:
                exts_present.add("." + fname.rsplit(".", 1)[-1].lower())

    def _may_exist(ad: UiAdapter) -> bool:
        if ad.name == "android":
            return "AndroidManifest.xml" in names_present or any(n.startswith("build.gradle") for n in names_present)
        if ad.name == "dotnet":
            return ".csproj" in exts_present
        if ad.name == "ios":
            return "Package.swift" in names_present or ".xcodeproj" in dir_exts or ".xcworkspace" in dir_exts
        if ad.name == "flutter":
            return "pubspec.yaml" in names_present
        if ad.name == "cpp_gui":
            return bool(exts_present & {".cpp", ".cc", ".cxx", ".h", ".hpp", ".glade", ".blp"})
        if ad.name == "rust_gui":
            return bool(exts_present & {".rs", ".slint"})
        if ad.name == "web":
            return "package.json" in names_present or bool(exts_present & {".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte"})
        if ad.name == "electron":
            return "package.json" in names_present
        if ad.name == "tauri":
            return "Cargo.toml" in names_present or "tauri.conf.json" in names_present
        return bool(exts_present & set(ad.extensions))

    detected = [ad for ad in ADAPTERS if _may_exist(ad) and ad.detect(root)]
    return _deduplicate_web_wrappers(detected)
