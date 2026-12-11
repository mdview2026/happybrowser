# -*- coding: utf-8 -*-
"""状态单元（移植精简自 DrissionPage © g1879 _units/states.py，https://DrissionPage.cn
—— 遵循其许可：仅限个人学习与合法非盈利用途，商用需上游授权）。
改造点：M5 增补 FrameStates（随 Frame 对象收录）。"""
from .._functions.web import location_in_viewport_js
from ..errors import (CDPError, ContextLostError, ElementLostError, JavaScriptError,
                      NoRectError, PageDisconnectedError)

# A1：统一的 visible 语义（wait/expect 与 is_visible 共用）。
# 只用标准 DOM/CSSOM，不含任何站点知识：
# - 必须仍连接在文档上；
# - display:none / opacity:0 / content-visibility:hidden 影响整棵子树，逐层向上检查；
# - visibility 可继承、也可被子元素覆盖，因此只看元素自身的计算值；
# - getClientRects() 非空，且实际布局宽、高都 > 0；
# - 同源 iframe：宿主被隐藏时 frame 内的元素同样不算可见（跨域拿不到 frameElement，按可见处理）；
# - 屏幕外（不在 viewport 内）**不算**隐藏：visible 不是 clickable。
_VISIBLE_JS = r'''
var el = this;                              // 包在 function(){} 里，this 就是元素
// display / opacity / content-visibility 会作用于整棵子树 → 逐层向上检查
function hbAncestorsShown(node, win) {
  var depth = 0;
  while (node && depth++ < 64) {
    if (node.nodeType === 11) {            // ShadowRoot / DocumentFragment
      node = node.host || null;
      continue;
    }
    if (node.nodeType !== 1) break;
    var cs = win.getComputedStyle(node);
    if (!cs) break;
    if (cs.display === 'none') return false;
    if (cs.opacity === '0') return false;
    if (cs.contentVisibility === 'hidden') return false;
    node = node.parentNode;
  }
  return true;
}
function hbVisible(node, depth) {
  if (!node || node.nodeType !== 1) return false;
  if (!node.isConnected) return false;
  var doc = node.ownerDocument;
  var win = doc && doc.defaultView;
  if (!win || typeof win.getComputedStyle !== 'function') return false;
  // visibility 可继承、也可被子元素覆盖 → 只看这一层自己的计算值
  var own = win.getComputedStyle(node);
  if (!own) return false;
  if (own.visibility === 'hidden' || own.visibility === 'collapse') return false;
  if (!hbAncestorsShown(node, win)) return false;
  var rects = node.getClientRects();
  if (!rects || rects.length === 0) return false;
  var w = 0;
  var h = 0;
  for (var i = 0; i < rects.length; i++) {
    w = Math.max(w, rects[i].width);
    h = Math.max(h, rects[i].height);
  }
  if (!(w > 0) || !(h > 0)) return false;
  if (depth <= 0) return true;
  var frame = null;
  try { frame = win.frameElement; } catch (e) { frame = null; }
  return frame ? hbVisible(frame, depth - 1) : true;
}
return hbVisible(el, 16);
'''

_STATE_ERRORS = (ElementLostError, PageDisconnectedError, ContextLostError, JavaScriptError)


class ElementStates(object):
    def __init__(self, ele):
        self._ele = ele

    @property
    def is_selected(self):
        return self._ele._run_js('return this.selected;')

    @property
    def is_checked(self):
        return self._ele._run_js('return this.checked;')

    @property
    def is_visible(self):
        """A1：统一可见性（wait/expect 的唯一判定入口）。

        与 ``is_displayed`` 的区别：``is_displayed`` 只看元素自身的 display/visibility/hidden
        （clicker 的零尺寸兜底路径依赖它，语义保持不变）；``is_visible`` 额外排除祖先
        display:none、祖先 opacity:0、content-visibility:hidden、零尺寸和隐藏的同源 iframe 宿主。
        屏幕外元素仍是 visible。元素已脱离文档/上下文销毁时返回 False。
        """
        try:
            return bool(self._ele._run_js(_VISIBLE_JS))
        except _STATE_ERRORS:
            return False

    @property
    def is_attached(self):
        """只要求还在文档里（含隐藏、零尺寸）：attached 语义。"""
        try:
            return bool(self._ele._run_js('return this.isConnected;'))
        except _STATE_ERRORS:
            return False

    @property
    def is_displayed(self):
        return not (self._ele.style('visibility') == 'hidden'
                    or self._ele.style('display') == 'none'
                    or self._ele.property('hidden'))

    @property
    def is_enabled(self):
        return not self._ele._run_js('return this.disabled;')

    @property
    def is_alive(self):
        try:
            return self._ele.owner._run_cdp('DOM.describeNode',
                                            backendNodeId=self._ele._backend_id)['node']['nodeId'] != 0
        except ElementLostError:
            return False

    @property
    def is_in_viewport(self):
        x, y = self._ele.rect.click_point
        return self._ele.owner._run_js(location_in_viewport_js(int(x), int(y))) if x else False

    @property
    def is_whole_in_viewport(self):
        x1, y1 = self._ele.rect.location
        w, h = self._ele.rect.size
        x2, y2 = x1 + w, y1 + h
        owner = self._ele.owner
        return (owner._run_js(location_in_viewport_js(int(x1), int(y1)))
                and owner._run_js(location_in_viewport_js(int(x2), int(y2))))

    @property
    def is_covered(self):
        lx, ly = self._ele.rect.click_point
        try:
            bid = self._ele.owner._run_cdp('DOM.getNodeForLocation', x=int(lx), y=int(ly)).get('backendNodeId')
            return bid if bid != self._ele._backend_id else False
        except CDPError:
            return False

    @property
    def is_clickable(self):
        return self.has_rect and self.is_enabled and self.is_displayed and self._ele.style('pointer-events') != 'none'

    @property
    def has_rect(self):
        try:
            return self._ele.rect.corners
        except NoRectError:
            return False


class ShadowRootStates(object):
    def __init__(self, ele):
        self._ele = ele

    @property
    def is_enabled(self):
        return not self._ele._run_js('return this.disabled;')

    @property
    def is_alive(self):
        try:
            return self._ele.owner._run_cdp('DOM.describeNode',
                                            backendNodeId=self._ele._backend_id)['node']['nodeId'] != 0
        except ElementLostError:
            return False


class PageStates(object):
    """Page/Tab 对象使用。"""

    def __init__(self, owner):
        self._owner = owner

    @property
    def is_loading(self):
        return self._owner._is_loading

    @property
    def is_alive(self):
        try:
            self._owner._run_cdp('Page.getLayoutMetrics')
            return True
        except PageDisconnectedError:
            return False

    @property
    def ready_state(self):
        return self._owner._ready_state

    @property
    def has_alert(self):
        return self._owner._has_alert

    @property
    def is_headless(self):
        return self._owner.browser.is_headless

    @property
    def is_existed(self):
        return self._owner.browser.is_alive

    @property
    def is_incognito(self):
        return self._owner.browser.is_incognito


class FrameStates(object):
    """Frame 对象使用：存活/显示状态取自 frame 元素，加载状态取自 Frame 自身。"""

    def __init__(self, frame):
        self._frame = frame

    @property
    def is_loading(self):
        return self._frame._is_loading

    @property
    def is_alive(self):
        try:
            node = self._frame._target_page._run_cdp('DOM.describeNode',
                                                     backendNodeId=self._frame._frame_ele._backend_id)['node']
        except (ElementLostError, PageDisconnectedError):
            return False
        return 'frameId' in node

    @property
    def ready_state(self):
        return self._frame._ready_state

    @property
    def is_displayed(self):
        return not (self._frame.frame_ele.style('visibility') == 'hidden'
                    or self._frame.frame_ele._run_js('return this.offsetParent === null;')
                    or self._frame.frame_ele.style('display') == 'none')

    @property
    def has_alert(self):
        return self._frame._has_alert
