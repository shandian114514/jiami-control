# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""设备关系：把「绑定控制目标」和「联动组」收进一个面板；重命名也用同一套样式"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout,
                               QLabel, QLineEdit, QRadioButton, QScrollArea,
                               QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, isDarkTheme


def _c():
    dark = isDarkTheme()
    return {"bg": "#23262C" if dark else "#FFFFFF",
            "card": "#2A2E35" if dark else "#F8FAFD",
            "line": "#363B44" if dark else "#E8ECF3",
            "text": "#F2F5FA" if dark else "#111827",
            "sub": "#9CA3AF" if dark else "#6B7280",
            "accent": "#60A5FA" if dark else "#1D4ED8"}


class _Sheet(QDialog):
    def __init__(self, title, subtitle, parent=None):
        super().__init__(parent)
        self._c = _c()
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        try:
            _av = QApplication.primaryScreen().availableGeometry()
            self.setMinimumSize(min(520, max(360, _av.width() - 40)),
                                min(620, max(360, _av.height() - 40)))
        except Exception:
            self.setMinimumSize(520, 620)
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(26, 22, 26, 20)
        self._root.setSpacing(10)
        top = QHBoxLayout()
        box = QVBoxLayout(); box.setSpacing(3)
        t = QLabel(title, self)
        t.setStyleSheet(f"background:transparent;color:{self._c['text']};font-size:19px;font-weight:700;")
        box.addWidget(t)
        st = QLabel(subtitle, self)
        st.setWordWrap(True)
        st.setStyleSheet(f"background:transparent;color:{self._c['sub']};font-size:11.5px;")
        box.addWidget(st)
        top.addLayout(box, 1)
        close = PushButton("×", self)
        close.setFixedSize(26, 26)
        close.setStyleSheet(f"QPushButton{{background:transparent;border:none;color:{self._c['sub']};font-size:16px;}}"
                            "QPushButton:hover{background:rgba(128,128,128,40);border-radius:7px;}")
        close.clicked.connect(self.reject)
        top.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        self._root.addLayout(top)

    def _section(self, text):
        lb = QLabel(text, self)
        lb.setStyleSheet(f"background:transparent;color:{self._c['text']};font-size:12px;font-weight:600;")
        self._root.addWidget(lb)

    def _area(self):
        area = QScrollArea(self)
        area.setWidgetResizable(True)
        area.setStyleSheet("QScrollArea{border:none;background:transparent;}")
        area.viewport().setStyleSheet("background:transparent;")
        holder = QWidget(); holder.setStyleSheet("background:transparent;")
        box = QVBoxLayout(holder); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(4)
        area.setWidget(holder)
        return area, box

    def _buttons(self, ok_text="保存"):
        row = QHBoxLayout(); row.addStretch(1)
        base = ("QPushButton{height:34px;min-width:86px;border-radius:9px;"
                "padding:0 18px;font-size:12px;}")
        cancel = PushButton("取消", self)
        cancel.setStyleSheet(
            base + f"QPushButton{{background:transparent;border:1px solid {self._c['line']};"
            f"color:{self._c['text']};}}"
            f"QPushButton:hover{{background:{self._c['card']};}}")
        cancel.clicked.connect(self.reject)
        ok = PushButton(ok_text, self)
        ok.setStyleSheet(
            base + f"QPushButton{{background:{self._c['accent']};color:#FFFFFF;border:none;"
            "font-weight:600;}"
            f"QPushButton:hover{{background:{QColor(self._c['accent']).lighter(112).name()};}}")
        ok.clicked.connect(self.accept)
        row.addWidget(cancel); row.addSpacing(8); row.addWidget(ok)
        self._root.addLayout(row)

    def showEvent(self, e):
        super().showEvent(e)
        try:
            p = self.parent()
            if p is not None:
                g = p.window().frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.center().y() - self.height() // 2)
        except Exception:
            pass

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath(); path.addRoundedRect(r, 16, 16)
        p.fillPath(path, QColor(self._c["bg"]))
        p.setPen(QPen(QColor(self._c["line"]), 1)); p.drawPath(path); p.end()


class RelationDialog(_Sheet):
    def __init__(self, parent, card_name, targets, members, current_target,
                 current_group, on_save):
        super().__init__("控制关系", "「%s」控制谁、和谁一起同步；两者可以只设一个" % card_name, parent)
        self._on_save = on_save
        help_btn = PushButton("举例说明 ›", self)
        help_btn.setStyleSheet(
            f"QPushButton{{background:transparent;border:none;color:{self._c['accent']};"
            "font-size:11.5px;padding:0 2px;}")
        help_btn.clicked.connect(lambda: RelationHelp(self).exec())
        self._root.addWidget(help_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self._targets = {}
        self._members = {}
        c = self._c
        self._section("它控制的目标设备")
        area, box = self._area(); area.setMaximumHeight(210)
        rb0 = QRadioButton("不绑定目标", self)
        rb0.setChecked(not current_target)
        rb0.setStyleSheet(f"QRadioButton{{background:{self._c['card']};border:1px solid {self._c['line']};border-radius:8px;padding:9px 12px;color:{self._c['text']};font-size:12px;}}")
        box.addWidget(rb0); self._targets[""] = rb0
        for d in targets:
            did = str(d.get("did")); name = str(d.get("name") or did)
            rb = QRadioButton(name, self)
            rb.setChecked(did == str(current_target or ""))
            rb.setStyleSheet(rb0.styleSheet())
            box.addWidget(rb); self._targets[did] = rb
        box.addStretch(1); self._root.addWidget(area, 0)

        self._section("和它联动同步的设备（可多选）")
        area2, box2 = self._area()
        cur = set(str(x) for x in (current_group or []))
        for d in members:
            did = str(d.get("did")); name = str(d.get("name") or did)
            cb = QCheckBox(name, self)
            cb.setChecked(did in cur)
            cb.setStyleSheet(f"QCheckBox{{background:{self._c['card']};border:1px solid {self._c['line']};border-radius:8px;padding:9px 12px;color:{self._c['text']};font-size:12px;}}")
            box2.addWidget(cb); self._members[did] = cb
        box2.addStretch(1); self._root.addWidget(area2, 1)
        self._buttons()

    def accept(self):
        tgt = ""
        for did, rb in self._targets.items():
            if rb.isChecked():
                tgt = did; break
        picks = [did for did, cb in self._members.items() if cb.isChecked()]
        try:
            self._on_save(tgt, picks)
        except Exception:
            pass
        super().accept()




def _example_pixmap():
    """用用户这三台设备画一张示意图"""
    pm = QPixmap(860, 250)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    f = QFont("Microsoft YaHei UI"); f.setPixelSize(13); f.setBold(True)

    def card(x, y, w, h, title, sub, color):
        path = QPainterPath(); path.addRoundedRect(x, y, w, h, 12, 12)
        p.fillPath(path, QColor(color)); p.setPen(QPen(QColor(color).darker(112), 1))
        p.drawPath(path)
        p.setFont(f); p.setPen(QColor("#111827"))
        p.drawText(x + 16, y + 28, title)
        f2 = QFont("Microsoft YaHei UI"); f2.setPixelSize(10.5); p.setFont(f2)
        p.setPen(QColor("#6B7280")); p.drawText(x + 16, y + 48, sub)

    card(30, 40, 230, 66, "开关进门", "实际控制灯的那一路", "#EAF2FF")
    card(30, 140, 230, 66, "床头柜开关", "和进门开关同一盏灯", "#EAF2FF")
    card(590, 88, 240, 66, "卧室大灯", "真正执行开/关的灯", "#EAFBF3")
    pen = QPen(QColor("#2F6BFF"), 2); pen.setStyle(Qt.PenStyle.DashLine)
    p.setPen(pen)
    p.drawLine(266, 78, 584, 108); p.drawLine(266, 172, 584, 136)
    p.setFont(f); p.setPen(QColor("#1D4ED8"))
    p.drawText(310, 78, "绑定目标 / 联动")
    p.drawText(310, 208, "三台属于同一盏灯，勾选「联动组」即可；不需要再单独绑定")
    p.end()
    return pm


class RelationHelp(_Sheet):
    def __init__(self, parent=None):
        super().__init__("用你的三台设备举例",
                         "卧室大灯、床头柜开关、开关进门，到底该选哪一个？", parent)
        try:
            _av = QApplication.primaryScreen().availableGeometry()
            self.setMinimumSize(min(820, max(460, _av.width() - 60)),
                                min(600, max(360, _av.height() - 60)))
            _iw = min(760, max(320, _av.width() - 140))
        except Exception:
            self.setMinimumSize(820, 600)
            _iw = 760
        _area, _box = self._area()
        img = QLabel(self); img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img.setPixmap(_example_pixmap().scaledToWidth(
            _iw, Qt.TransformationMode.SmoothTransformation))
        _box.addWidget(img)
        body = QLabel(self)
        body.setWordWrap(True); body.setTextFormat(Qt.TextFormat.RichText)
        body.setStyleSheet(f"background:transparent;color:{self._c['text']};font-size:12px;")
        body.setText(
            "<b>只有一盏灯，多个开关：用「联动组」</b><br>"
            "把 卧室大灯、床头柜开关、开关进门 一起勾上。三张卡状态同步，"
            "点任意一个开关，程序只向真正执行的那台设备下发一次，不会三台重复发。<br><br>"
            "<b>一个开关控制另一台设备：用「绑定目标」</b><br>"
            "比如某个开关并不直接接灯，而是通过米家控制它，就选目标「卧室大灯」。"
            "绑定后两张卡会合并成一张大卡。<br><br>"
            "<b>你这三台怎么填：</b>只勾联动组三项，目标留「不绑定」。"
            "不要再把「开关进门」绑定到「卧室大灯」，否则同一关系会被重复合并。<br><br>"
            "<b>两者都填会怎样：</b>目标设备会自动从联动成员里排除，避免同一台既当目标又当成员。")
        _box.addWidget(body)
        self._root.addWidget(_area, 1)
        self._buttons("知道了")


class RenameDialog(_Sheet):
    def __init__(self, parent, name, on_save):
        super().__init__("重命名设备", "只改本机显示名，不会改米家里的名字", parent)
        self._on_save = on_save
        self.setMinimumSize(420, 230)
        self.edit = QLineEdit(str(name), self)
        self.edit.setStyleSheet(
            f"QLineEdit{{background:{self._c['card']};border:1px solid {self._c['line']};"
            f"border-radius:9px;padding:10px 12px;color:{self._c['text']};font-size:14px;}}")
        self._root.addWidget(self.edit)
        self._buttons()

    def accept(self):
        try:
            self._on_save(self.edit.text().strip())
        except Exception:
            pass
        super().accept()
