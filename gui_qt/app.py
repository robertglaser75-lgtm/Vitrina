"""Application entry point for Vitrina PySide6 Qt GUI."""

from pathlib import Path
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from core.version import __version__
from .widgets.splash_screen import VitrinaSplashScreen, FotoDownSplashScreen


def _ensure_linux_desktop_integration():
    """Ensures hicolor icon and .desktop entry exist on Linux so Wayland/X11 taskbars show Vitrina's icon."""
    if not sys.platform.startswith("linux"):
        return
    try:
        import shutil
        from .styles.icons import get_assets_dir

        assets_dir = get_assets_dir()
        src_icon = assets_dir / "icon_256.png"
        if not src_icon.exists():
            src_icon = assets_dir / "icon.png"
        if src_icon.exists():
            icon_dir = Path.home() / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps"
            icon_dir.mkdir(parents=True, exist_ok=True)
            dst_icon = icon_dir / "vitrina.png"
            if not dst_icon.exists():
                shutil.copy2(src_icon, dst_icon)

        app_dir = Path.home() / ".local" / "share" / "applications"
        desktop_file = app_dir / "vitrina.desktop"
        project_root = assets_dir.parent
        exec_target = project_root / "vitrina.sh"
        exec_cmd = f'"{exec_target}"' if exec_target.exists() else f'"{sys.executable}" "{project_root / "vitrina.py"}"'
        if not desktop_file.exists() or "StartupWMClass=vitrina" not in desktop_file.read_text(encoding="utf-8", errors="ignore"):
            app_dir.mkdir(parents=True, exist_ok=True)
            desktop_file.write_text(
                "[Desktop Entry]\n"
                "Version=1.0\n"
                "Type=Application\n"
                "Name=Vitrina\n"
                "GenericName=Foto-Importeur & EXIF-Manager\n"
                f"Exec={exec_cmd}\n"
                "Icon=vitrina\n"
                "Terminal=false\n"
                "Categories=Graphics;Photography;Utility;\n"
                "StartupNotify=true\n"
                "StartupWMClass=vitrina\n",
                encoding="utf-8",
            )
    except Exception:
        pass


def run_gui():
    """Initializes and runs the Vitrina Qt Application."""
    # High-DPI handling
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )

    # Windows specific Taskbar Icon grouping
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RobertGlaser.Vitrina.App")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName("Vitrina")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("RobertGlaser")
    if hasattr(app, "setDesktopFileName"):
        app.setDesktopFileName("vitrina")
    _ensure_linux_desktop_integration()

    # Set Multi-Resolution Window / Taskbar Icon BEFORE showing splash/window
    from .styles.icons import load_vitrina_app_icon
    app_icon = load_vitrina_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    # Show Splash Screen IMMEDIATELY before heavy MainWindow & stylesheet imports
    splash = VitrinaSplashScreen()
    if not app_icon.isNull():
        splash.setWindowIcon(app_icon)
    splash.show()
    app.processEvents()

    splash.set_status("Lade Farbschema & Ressourcen...", 1, 5)
    from .styles.theme import theme_manager
    theme_manager.apply_theme("dark", app)

    splash.set_status("Lade Module...", 2, 5)
    from .main_window import MainWindow

    window = MainWindow(splash=splash)
    if not app_icon.isNull():
        window.setWindowIcon(app_icon)
    splash.set_status("Bereit!", 5, 5)

    window.show()
    splash.finish(window)

    return app.exec()
