# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""统一的右键菜单外观：所有卡片/空白处都用这一套"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu
from qfluentwidgets import FluentIcon, isDarkTheme


def qss():
    if isDarkTheme():
        return ("QMenu{background:#22262D;border:1px solid #363B44;border-radius:12px;"
                "padding:6px;color:#E5E7EB;}"
                "QMenu::item{padding:9px 20px 9px 16px;border-radius:7px;margin:1px 2px;}"
                "QMenu::item:selected{background:#2F3A50;color:#BFD4FF;}"
                "QMenu::separator{height:1px;background:#343A43;margin:6px 10px;}")
    return ("QMenu{background:#FFFFFF;border:1px solid #E6EAF2;border-radius:12px;"
            "padding:6px;color:#111827;}"
            "QMenu::item{padding:9px 20px 9px 16px;border-radius:7px;margin:1px 2px;}"
            "QMenu::item:selected{background:#EEF3FF;color:#1D4ED8;}"
            "QMenu::separator{height:1px;background:#EEF0F4;margin:6px 10px;}")


def menu(parent=None):
    m = QMenu(parent)
    m.setStyleSheet(qss())
    return m


def add(m, text, icon=None, callback=None, checked=None):
    a = QAction(text, m)
    if icon:
        try:
            ic = getattr(FluentIcon, str(icon), None)
            if ic is not None:
                a.setIcon(ic.icon())
        except Exception:
            pass
    if checked is not None:
        a.setCheckable(True)
        a.setChecked(bool(checked))
    if callback is not None:
        a.triggered.connect(callback)
    m.addAction(a)
    return a
