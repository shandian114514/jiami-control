# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""卡片交互扩展：拖拽排序（幽灵卡片）+ 右键菜单（重命名/置顶/隐藏）

设计：
- 业务排版仍走 FlowLayout，绝不 move() 业务控件
- 拖拽视觉交给 QDrag 的 pixmap（Qt 原生半透明跟随），放大 1.05
- 落点按鼠标位置找最近卡片索引，不改绝对坐标
"""
import logging

from PySide6.QtCore import QMimeData, QPoint, QTimer, Qt
from PySide6.QtGui import QDrag

log = logging.getLogger("drag")

DRAG_MIME = "application/x-jiami-did"


def enable_card_interactions(card, page, on_rename, on_pin, on_hide, is_pinned,
                             on_link=None, on_bind=None, bind_label=None,
                             on_unprotect=None):
    """给 DeviceCard 装上拖拽 + 右键菜单（不改卡片内部布局）

    必须幂等：之前每次刷新都重复包一层鼠标事件，包裹层越叠越深，
    点一下卡片就 RecursionError（实测 995 层）。
    """
    if getattr(card, "_interact_ready", False):
        return
    card._interact_ready = True
    card._drag_start = None
    card._dragged = False

    def press(ev):
        log.debug("拖拽调试 press %r", card.name[:10])
        if ev.button() == Qt.MouseButton.LeftButton:
            card._drag_start = ev.position().toPoint()
            card._dragged = False
        super(type(card), card).mousePressEvent(ev)

    def move(ev):
        # 拖动中：只移动预览窗
        prev = getattr(card, "_drag_preview", None)
        if prev is not None:
            try:
                from PySide6.QtGui import QCursor
                pos = QCursor.pos()
                pm = prev.pixmap()
                prev.move(pos.x() - pm.width() // 2, pos.y() - pm.height() // 2)
            except Exception:
                pass
            return
        if card._drag_start is None or not (ev.buttons() & Qt.MouseButton.LeftButton):
            return
        # 换位动画进行中：禁止发起新的拖拽
        if getattr(page, "is_swapping", lambda: False)() or getattr(card, "_busy", False) or getattr(card, "_no_click", False):
            card._drag_start = None
            return
        if (ev.position().toPoint() - card._drag_start).manhattanLength() < 18:
            return
        # 自制拖拽预览：不用 QDrag（真实鼠标下不可靠，会丢 drop）
        try:
            from PySide6.QtWidgets import QLabel
            from PySide6.QtCore import Qt as _Qt
            from PySide6.QtGui import QCursor
            pm = card.grab()
            ghost = pm.scaled(int(pm.width() * 1.04), int(pm.height() * 1.04),
                              _Qt.AspectRatioMode.KeepAspectRatio,
                              _Qt.TransformationMode.SmoothTransformation)
            prev = QLabel(None, _Qt.WindowType.ToolTip
                          | _Qt.WindowType.FramelessWindowHint
                          | _Qt.WindowType.WindowTransparentForInput)
            prev.setAttribute(_Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            prev.setPixmap(ghost)
            prev.setWindowOpacity(0.88)
            pos = QCursor.pos()
            prev.move(pos.x() - ghost.width() // 2, pos.y() - ghost.height() // 2)
            prev.show()
            card._drag_preview = prev
            card._dragged = True
            card._drag_start = None
            page.begin_drag()
            log.debug("拖拽调试 start %r", card.name[:10])
        except Exception:
            log.exception("拖拽预览失败")
            card._dragged = False
            card._drag_start = None

    orig_release = card.mouseReleaseEvent
    card._orig_release = orig_release

    def release(ev):
        # 右键直接兜底：不依赖平台是否生成 ContextMenu，保证一定弹菜单
        if ev.button() == Qt.MouseButton.RightButton:
            try:
                _pos = card.mapToGlobal(ev.position().toPoint())
                QTimer.singleShot(0, lambda p=_pos: ctx(None, p))
            except Exception:
                log.exception("右键兜底失败")
            return
        prev = getattr(card, "_drag_preview", None)
        if prev is not None:
            card._drag_preview = None
            try:
                prev.hide()
                prev.deleteLater()
            except Exception:
                pass
            card._dragged = False
            card._drag_start = None
            try:
                # 用"松手事件发生的位置"换算全局坐标（比 QCursor.pos 可靠，
                # 合成/PostMessage 事件下光标位置可能没更新）
                gpos = card.mapToGlobal(ev.position().toPoint())
                target = page.card_at_global(gpos)
                log.debug("拖拽调试 release target=%r", target.name[:10] if target else None)
                if target is not None and target is not card:
                    page.dragDropped.emit(str(card.did), str(target.did))
            except Exception:
                log.debug("拖拽落位失败")
            try:
                page.end_drag()
            except Exception:
                pass
            return
        if getattr(card, "_dragged", False):
            card._dragged = False
            card._drag_start = None
            return                      # 拖拽结束，不触发点击弹窗

        # 没拖动 → 就是一次点击：这里直接发信号，绕开卡片自身的点击判定
        # （卡片自己的 _press_pos 判定在自定义 press 下不可靠，曾导致整片点不开）
        try:
            if ev.button() == Qt.MouseButton.LeftButton and not getattr(card, "_busy", False):
                card.clicked.emit(card.did)
        except Exception:
            log.exception("卡片点击发射失败")
        try:
            super(type(card), card).mouseReleaseEvent(ev)
        except Exception:
            pass

    card.mousePressEvent = press
    card.mouseMoveEvent = move
    card.mouseReleaseEvent = release

    # ---- 关键：卡片自己也要接受 drop ----
    # Qt 把 drop 事件发给光标下的控件（卡片），卡片不接受就整场作废；
    # 这里让卡片接住，并直接以「被投放的这张卡」为目标发起换位。
    try:
        card.setAcceptDrops(True)
        card.setAttribute(Qt.WidgetAttribute.WA_AcceptDrops, True)
    except Exception:
        pass

    def _drag_enter(ev):
        if ev.mimeData().hasFormat(DRAG_MIME):
            ev.acceptProposedAction()
        else:
            ev.ignore()

    def _drag_move(ev):
        if ev.mimeData().hasFormat(DRAG_MIME):
            ev.acceptProposedAction()
        else:
            ev.ignore()

    def _drop(ev):
        try:
            md = ev.mimeData()
            if not md.hasFormat(DRAG_MIME):
                ev.ignore()
                return
            src = bytes(md.data(DRAG_MIME)).decode()
            if src and src != str(card.did):
                page.dragDropped.emit(src, str(card.did))
            ev.acceptProposedAction()
        except Exception:
            log.exception("卡片 drop 处理失败")

    card.dragEnterEvent = _drag_enter
    card.dragMoveEvent = _drag_move
    card.dropEvent = _drop

    # 右键菜单
    def ctx(ev=None, gpos=None):
        if getattr(card, "_ctx_open", False):
            try:
                if ev is not None:
                    ev.accept()
            except Exception:
                pass
            return
        card._ctx_open = True
        try:
            import app_menu
            menu = app_menu.menu(card)
            app_menu.add(menu, "重命名", "EDIT", lambda: on_rename(card))
            pinned = is_pinned(card.did)
            app_menu.add(menu, "取消置顶" if pinned else "置顶",
                         "PIN" if pinned else "UP", lambda: on_pin(card))
            if on_unprotect is not None and getattr(card, "_protected", False):
                app_menu.add(menu, "解除保护（允许控制）", "UNPIN",
                             lambda: on_unprotect(card))
            if on_link is not None:
                app_menu.add(menu, "控制关系…", "LINK", lambda: on_link(card))
            try:
                import api as _A
                _cfg = _A.load_cfg()
                _arr = [str(x) for x in (_cfg.get("confirm_toggle") or [])]
                _on = str(card.did) in _arr
                def _toggle_confirm(_=False, did=str(card.did), on_now=_on):
                    c = _A.load_cfg()
                    arr = [str(x) for x in (c.get("confirm_toggle") or [])]
                    if on_now:
                        arr = [x for x in arr if x != did]
                    elif did not in arr:
                        arr.append(did)
                    c["confirm_toggle"] = arr
                    _A.save_cfg(c)
                app_menu.add(menu, "开关二次确认：开" if _on else "开关二次确认：关",
                             "CHECKBOX", _toggle_confirm)
            except Exception:
                pass
            app_menu.add(menu, "隐藏该设备", "HIDE", lambda: on_hide(card))
            pos = gpos if gpos is not None else ev.globalPos()
            menu.exec(pos)
        except Exception:
            log.exception("右键菜单失败")
        finally:
            card._ctx_open = False
        try:
            if ev is not None:
                ev.accept()
        except Exception:
            pass

    card.contextMenuEvent = ctx
    # 卡片空白区也走 CustomContextMenu，双通道兜底；子控件仍由过滤器转发
    try:
        card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        card.customContextMenuRequested.connect(
            lambda pos, c=card: ctx(None, c.mapToGlobal(pos)))
    except Exception:
        pass
    # 子控件（滑块/开关/文字）右键也转发到卡片，解决“有时右键失效”
    from PySide6.QtCore import QObject, QEvent
    class _CtxFilter(QObject):
        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Type.ContextMenu:
                try:
                    ctx(ev)
                except Exception:
                    log.debug("子控件右键转发失败", exc_info=True)
                return True
            return False
    _f = _CtxFilter(card)
    card._ctx_filter = _f
    for _ch in card.findChildren(__import__("PySide6.QtWidgets", fromlist=["QWidget"]).QWidget):
        try:
            _ch.installEventFilter(_f)
        except Exception:
            pass


def _icon(FluentIcon, name):
    """安全取图标，缺了就用 HOME 兜底"""
    return getattr(FluentIcon, name, FluentIcon.HOME)
