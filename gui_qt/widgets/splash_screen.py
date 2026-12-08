"""Modern Fluent Dark Splash Screen with animated rotating camera lens for Vitrina."""

import math
from pathlib import Path
import time
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QSplashScreen, QVBoxLayout, QWidget
)

from core.version import __version__


class CameraLensWidget(QWidget):
    """Stylized vector camera with a smoothly rotating lens ring and aperture blades."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(160, 108)
        self._start_time: float = time.monotonic()
        self._angle: float = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self._advance)
        self._timer.start()

    def _compute_angle(self) -> float:
        elapsed_deg = (time.monotonic() - self._start_time) * 180.0
        return max(self._angle + 3.0, elapsed_deg)

    def _advance(self):
        self._angle = self._compute_angle()
        self.update()

    def pump_frame(self):
        """Immediately advances and repaints the rotating lens during synchronous init."""
        self._angle = self._compute_angle()
        self.repaint()

    def stop(self):
        if self._timer.isActive():
            self._timer.stop()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0 + 5.0

        # Camera top prism / viewfinder hump
        prism = QPainterPath()
        prism.moveTo(cx - 28, cy - 30)
        prism.lineTo(cx - 20, cy - 44)
        prism.lineTo(cx + 20, cy - 44)
        prism.lineTo(cx + 28, cy - 30)
        prism.closeSubpath()
        painter.fillPath(prism, QBrush(QColor("#2c2f35")))
        painter.setPen(QPen(QColor("#484c55"), 1.5))
        painter.drawPath(prism)

        # Shutter release button
        painter.fillRect(QRectF(cx + 36, cy - 35, 14, 5), QBrush(QColor("#38bdf8")))

        # Camera main body
        body_rect = QRectF(cx - 58, cy - 30, 116, 68)
        painter.setBrush(QBrush(QColor("#222428")))
        painter.setPen(QPen(QColor("#484c55"), 1.8))
        painter.drawRoundedRect(body_rect, 10.0, 10.0)

        # Subtle grip accent
        painter.setBrush(QBrush(QColor("#18191c")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(cx - 52, cy - 22, 14, 52), 4.0, 4.0)

        # Outer lens barrel
        painter.setBrush(QBrush(QColor("#141518")))
        painter.setPen(QPen(QColor("#38bdf8"), 2.2))
        painter.drawEllipse(QPointF(cx, cy + 4), 27.0, 27.0)

        # Rotating focus/aperture ring ticks
        painter.save()
        painter.translate(cx, cy + 4)
        painter.rotate(self._angle % 360.0)

        tick_pen = QPen(QColor("#9ca3af"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(tick_pen)
        for i in range(12):
            ang = i * (2.0 * math.pi / 12.0)
            r1, r2 = 20.5, 24.5
            painter.drawLine(
                QPointF(r1 * math.cos(ang), r1 * math.sin(ang)),
                QPointF(r2 * math.cos(ang), r2 * math.sin(ang)),
            )

        # Rotating inner aperture blades
        blade_pen = QPen(QColor("#38bdf8"), 1.4)
        painter.setPen(blade_pen)
        for i in range(6):
            ang = i * (math.pi / 3.0)
            p1 = QPointF(16.0 * math.cos(ang), 16.0 * math.sin(ang))
            p2 = QPointF(7.5 * math.cos(ang + 0.65), 7.5 * math.sin(ang + 0.65))
            painter.drawLine(p1, p2)

        painter.restore()

        # Inner glass reflection
        painter.setBrush(QBrush(QColor("#0f172a")))
        painter.setPen(QPen(QColor("#35383f"), 1.2))
        painter.drawEllipse(QPointF(cx, cy + 4), 9.0, 9.0)
        painter.setBrush(QBrush(QColor("#7dd3fc")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx - 3.0, cy + 1.0), 2.5, 2.5)


class VitrinaSplashScreen(QSplashScreen):
    def __init__(self):
        width, height = 520, 310
        pixmap = QPixmap(width, height)
        pixmap.fill(Qt.GlobalColor.transparent)

        super().__init__(pixmap, Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(width, height)

        self._setup_ui()

    def _setup_ui(self):
        container = QFrame(self)
        container.setObjectName("splashCard")
        container.setGeometry(0, 0, self.width(), self.height())
        container.setStyleSheet("""
            QFrame#splashCard {
                background-color: #18191c;
                border: 1px solid #35383f;
                border-radius: 12px;
            }
            QLabel {
                background: transparent;
                color: #f4f4f5;
                font-family: 'Segoe UI', Ubuntu, sans-serif;
            }
        """)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(10)

        # Header with Logo, Title & Version
        header = QHBoxLayout()
        header.setSpacing(14)

        lbl_icon = QLabel()
        assets_dir = Path(__file__).resolve().parents[2] / "assets"
        icon_path = assets_dir / "vitrina.png"
        if not icon_path.exists():
            icon_path = assets_dir / "icon_256.png"
        if not icon_path.exists():
            icon_path = assets_dir / "icon.png"
        if icon_path.exists():
            pix = QPixmap(str(icon_path)).scaled(
                52, 52, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            lbl_icon.setPixmap(pix)
        else:
            lbl_icon.setText("\U0001F4F8")
            lbl_icon.setStyleSheet("font-size: 38px;")
        header.addWidget(lbl_icon)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)

        lbl_title = QLabel("Vitrina")
        lbl_title.setStyleSheet("font-size: 24px; font-weight: 800; color: #38bdf8;")

        lbl_ver = QLabel(f"v{__version__}")
        lbl_ver.setStyleSheet(
            "background-color: #2c2f35; color: #e4e4e7; border: 1px solid #484c55; "
            "font-size: 11px; font-weight: bold; padding: 2px 8px; border-radius: 8px;"
        )

        title_row.addWidget(lbl_title)
        title_row.addWidget(lbl_ver)
        title_row.addStretch()
        title_box.addLayout(title_row)

        lbl_subtitle = QLabel("Foto-Importeur, Sichten & Projekt-Manager")
        lbl_subtitle.setStyleSheet("font-size: 12px; color: #a1a1aa;")
        title_box.addWidget(lbl_subtitle)

        header.addLayout(title_box)
        layout.addLayout(header)

        # Center animated stylized camera with rotating lens
        cam_row = QHBoxLayout()
        cam_row.addStretch()
        self.camera_widget = CameraLensWidget(self)
        cam_row.addWidget(self.camera_widget)
        cam_row.addStretch()
        layout.addLayout(cam_row, stretch=1)

        # Loading status info
        self.lbl_status = QLabel("Initialisiere Anwendung...")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_status.setStyleSheet("font-size: 12px; color: #d4d4d8;")
        layout.addWidget(self.lbl_status)

    def set_status(self, message: str, step: int, max_steps: int = 5):
        """Updates the splash status message and advances the lens animation."""
        self.lbl_status.setText(message)
        self.pump()

    def pump(self):
        """Pumps Qt events and repaints the rotating camera lens immediately."""
        if hasattr(self, "camera_widget"):
            self.camera_widget.pump_frame()
        QApplication.processEvents()

    def finish(self, main_win):
        if hasattr(self, "camera_widget"):
            self.camera_widget.stop()
        super().finish(main_win)

    def closeEvent(self, event):
        if hasattr(self, "camera_widget"):
            self.camera_widget.stop()
        super().closeEvent(event)


# Backwards compatibility alias
FotoDownSplashScreen = VitrinaSplashScreen
