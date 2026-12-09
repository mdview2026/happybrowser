# -*- coding: utf-8 -*-
"""hb pick：在浏览器里点一下元素，拿到它的多种 .hb 定位写法。

定位候选由 `extension/lib/locator.js` 生成——与录制器同一套算法（稳定 id/属性/class、
文本片段、序号、父级锚点），再把每条候选拿 hb 自己的 find 语义复核一遍，只报真能命中的。
点中的元素同时存成 `@1`，所以 pick 完可以直接 `click @1` / `text @1`。
`pick anchor` 点两个元素（一个父节点 + 它里面的子节点，顺序不限）→ 生成 `父 >> 子` 的
定位写法，目标永远是子元素（存 `@1`），父节点只当锚点。

页面侧只做“点选 + 打标记”：点击时给元素打一个一次性的 `data-hb-pick=<token>`，
Python 再用 hb 定位到它。高亮是挂在 `<html>` 下的独立覆盖层（shadow root），只读元素的
`getBoundingClientRect()`，**不碰页面元素的任何样式**；滚轮 / ↑↓ 沿祖先链上下选父级，
右下角面板实时列出可用于定位的属性（稳定 id/class、test 钩子、name/aria-* 等，动态
id/class 只折叠成一行提示）。

局限（与 hb 页面级查找一致）：只能点本文档 light DOM 里的元素。shadow DOM 内的元素
能点中、能拿到引用，但给不出可靠定位符；iframe 里的元素当前监听不到（先把 iframe
`find` 出来再操作，或用 `@1 >> …` 链）。页面跳转不会让点选卡死：监听丢了会在新文档里
自动补装（`_arm`），所以 click 刚触发跳转、或点选时自己点到了链接，都还能继续点。
"""
import hashlib
import json
import os
import sys
import time
from functools import lru_cache
from pathlib import Path

# 候选来源：与录制器共用同一份 locator.js（优先取打包进 wheel 的副本，开发态回落到仓库）
_JS_FILE = Path(__file__).with_name('_js') / 'locator.js'
_REPO_JS = Path(__file__).resolve().parents[2] / 'extension' / 'lib' / 'locator.js'

# 点选模式：悬停画红色边框 → 滚轮上下走父级/子级 → 左键取元素（阻止默认跳转/提交）
# → 交给 HbLocator 出方案；右下角面板列出可用于定位的属性（稳定 id/class、test 钩子、
# name/aria-* 等；动态 id/class 不列出，只折叠成一行提示）。Esc 取消。
# 高亮层是挂在 <html> 下的自定义元素 + shadow root：页面 CSS 改不到它，也绝不碰页面
# 元素自己的 outline，所以不用备份/还原任何样式。need>1 时不生成定位方案：只按次序
# 打标记（token-1 / token-2），交给 Python 算共同父元素。
_PICK_JS = r'''
(function (token, need) {
  var doc = document;
  var prevPick = window.__hbPick;
  if (window.__hbPickCleanup) { try { window.__hbPickCleanup(); } catch (e) {} }
  // 同一 token 已点完的结果不能被「补装」抹掉（补装可能恰好赶在点击与轮询之间）
  window.__hbPick = (prevPick && prevPick.token === token) ? prevPick : null;
  window.__hbPickToken = token;

  var RED = '#f5222d', BLUE = '#1677ff';
  var pickedEls = [], picked = [];
  var hovered = null;              // 当前高亮的元素（鼠标下的，或滚轮钉住的）
  var pinned = false;              // 滚轮选过父级：指针还在它内部时不再跟随鼠标
  var chain = [], ci = -1;         // 祖先链 body…当前元素，ci 是当前下标
  var lastX = 0, lastY = 0;
  var wheelAcc = 0, wheelAt = 0;
  var alive = true;

  // ───────── 高亮层（shadow DOM，页面 CSS 进不来）─────────
  var UI_CSS = [
    '.box{position:fixed;left:0;top:0;margin:0;padding:0;box-sizing:border-box;display:none;',
    'border:2px solid ' + RED + ';border-radius:2px;pointer-events:none;',
    'background:rgba(245,34,45,.06);',
    'box-shadow:0 0 0 1px rgba(255,255,255,.85),inset 0 0 0 1px rgba(255,255,255,.5);}',
    '.box.locked{border-style:dashed;border-color:' + BLUE + ';background:rgba(22,119,255,.08);}',
    '.tag{position:fixed;left:0;top:0;display:none;pointer-events:none;padding:1px 6px;',
    'border-radius:3px;background:' + RED + ';color:#fff;white-space:nowrap;',
    'font:600 11px/1.6 ui-monospace,Consolas,"Microsoft YaHei",monospace;',
    'box-shadow:0 1px 4px rgba(0,0,0,.35);}',
    '.tag.locked{background:' + BLUE + ';}',
    '.hud{position:fixed;right:12px;bottom:12px;display:none;pointer-events:none;',
    'max-width:min(460px,48vw);padding:8px 10px;border-radius:8px;',
    'background:rgba(16,16,22,.95);color:#e7e7ef;',
    'border:1px solid rgba(245,34,45,.55);box-shadow:0 8px 28px rgba(0,0,0,.45);',
    'font:12px/1.55 ui-monospace,Consolas,"Microsoft YaHei",monospace;}',
    '.hud .head{color:#ff88ab;font-weight:600;margin-bottom:5px;overflow:hidden;',
    'text-overflow:ellipsis;white-space:nowrap;}',
    '.hud .row{display:flex;gap:6px;overflow:hidden;white-space:nowrap;}',
    '.hud .k{color:#ffc857;flex:0 0 auto;}',
    '.hud .v{color:#fff;overflow:hidden;text-overflow:ellipsis;}',
    '.hud .path{color:#9aa4b2;margin-top:5px;overflow:hidden;',
    'text-overflow:ellipsis;white-space:nowrap;}',
    '.hud .foot{color:#7d8590;margin-top:3px;overflow:hidden;',
    'text-overflow:ellipsis;white-space:nowrap;}',
    '.hud .hint{color:#7f8ea3;margin-top:5px;padding-top:4px;overflow:hidden;',
    'border-top:1px solid rgba(255,255,255,.09);white-space:nowrap;}'
  ].join('');

  var host = null, shadow = null, boxes = [], hud = null, hudEl = null;

  function node(tag, cls, text) {
    var n = doc.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function mount() {
    if (!host) {
      host = doc.createElement('hb-pick-root');       // 自定义标签：躲开页面的 div 选择器
      host.setAttribute('data-hb-pick-ui', '1');
      host.style.cssText = 'all:initial;position:fixed;left:0;top:0;width:0;height:0;' +
        'overflow:visible;pointer-events:none;z-index:2147483647;';
      shadow = host.attachShadow({mode: 'open'});
      // 用 constructable stylesheet：不走 <style>，严格 CSP（style-src 不含 unsafe-inline）
      // 的页面上也能生效；不支持时回退成普通 <style>
      try {
        var sheet = new CSSStyleSheet();
        sheet.replaceSync(UI_CSS);
        shadow.adoptedStyleSheets = [sheet];
      } catch (e) {
        var st = doc.createElement('style');
        st.textContent = UI_CSS;
        shadow.appendChild(st);
      }
      hud = node('div', 'hud');
      shadow.appendChild(hud);
    }
    // 平时挂在 <html> 下（body 被框架整体重绘也不会把它清掉）；全屏时跟着全屏元素走
    var root = doc.fullscreenElement || doc.documentElement;
    if (host.parentNode !== root) root.appendChild(host);
  }

  function boxAt(i, locked) {
    var b = boxes[i];
    if (!b) {
      b = boxes[i] = {box: node('div', 'box' + (locked ? ' locked' : '')),
                      tag: node('div', 'tag' + (locked ? ' locked' : ''))};
      shadow.appendChild(b.box);
      shadow.appendChild(b.tag);
    }
    return b;
  }

  function hideBox(i) {
    var b = boxes[i];
    if (!b) return;
    b.box.style.display = 'none';
    b.tag.style.display = 'none';
  }

  // 元素边界 → 覆盖层（用 transform，避免每帧改 left/top 触发重排）
  function place(b, n, text) {
    var r = n.getBoundingClientRect();
    var off = (r.width <= 0 && r.height <= 0) || r.bottom <= 0 || r.right <= 0 ||
              r.top >= window.innerHeight || r.left >= window.innerWidth;
    if (off) { b.box.style.display = 'none'; b.tag.style.display = 'none'; return; }
    b.box.style.display = 'block';
    b.box.style.transform = 'translate(' + r.left + 'px,' + r.top + 'px)';
    b.box.style.width = Math.max(0, r.width) + 'px';
    b.box.style.height = Math.max(0, r.height) + 'px';
    b.tag.style.display = 'block';
    b.tag.textContent = text;
    var ty = r.top >= 20 ? r.top - 19 : r.top + 2;
    b.tag.style.transform = 'translate(' + Math.max(0, Math.min(r.left, window.innerWidth - 40)) +
      'px,' + Math.max(0, ty) + 'px)';
  }

  // ───────── 右下角属性面板 ─────────
  // 只列“能拿来定位”的属性；动态 id/class（每次渲染都会变的那种）不列，只折叠成一行。
  var VOLATILE_DATA = {
    'data-index': 1, 'data-idx': 1, 'data-state': 1, 'data-status': 1, 'data-loaded': 1,
    'data-active': 1, 'data-disabled': 1, 'data-open': 1, 'data-expanded': 1, 'data-selected': 1,
    'data-visible': 1, 'data-count': 1, 'data-pos': 1, 'data-position': 1, 'data-offset': 1,
    'data-dirty': 1, 'data-pristine': 1, 'data-valid': 1, 'data-invalid': 1, 'data-pending': 1,
    'data-rendered': 1, 'data-ready': 1, 'data-scroll': 1, 'data-top': 1, 'data-left': 1,
    'data-width': 1, 'data-height': 1, 'data-x': 1, 'data-y': 1
  };
  var PRIORITY_ATTRS = ['data-testid', 'data-test-id', 'data-test', 'data-qa', 'data-cy',
    'data-automation-id', 'name', 'placeholder', 'aria-label', 'aria-labelledby',
    'role', 'type', 'title', 'alt', 'value', 'for', 'action', 'href', 'src'];

  function attrRows(n) {
    var L = window.HbLocator || {};
    var rows = [], ignored = [], seen = {};
    function clip(v, max) {
      v = String(v == null ? '' : v).replace(/\s+/g, ' ').trim();
      return v.length > max ? v.slice(0, max) + '…' : v;
    }
    function add(k, v, max) {
      var s = clip(v, max || 72);
      if (!s || seen[k + '\n' + s]) return;
      seen[k + '\n' + s] = 1;
      rows.push([k, s]);
    }
    function keepIgnored(s) {
      if (s && ignored.indexOf(s) === -1 && ignored.length < 4) ignored.push(s);
    }
    if (n.id) {
      var okId = true;
      try { okId = !L.isStableId || L.isStableId(n.id); } catch (e) {}
      if (okId) add('id', '#' + clip(n.id, 60));
      else keepIgnored('#' + clip(n.id, 24));
    }
    var cls = [], dyn = [];
    try {
      for (var i = 0; i < n.classList.length; i++) {
        var c = n.classList[i], ok = true;
        try { ok = !L.isStableClass || L.isStableClass(c); } catch (e) {}
        if (ok) cls.push(c); else dyn.push('.' + c);
      }
    } catch (e) {}
    if (cls.length) add('class', '.' + cls.join('.'), 96);
    for (var d = 0; d < dyn.length && d < 3; d++) keepIgnored(dyn[d]);
    for (var p = 0; p < PRIORITY_ATTRS.length; p++) {
      var nm = PRIORITY_ATTRS[p], v = n.getAttribute(nm);
      if (v) add('@' + nm, v, (nm === 'href' || nm === 'src') ? 64 : 72);
    }
    var extra = 0;
    for (var j = 0; j < n.attributes.length && extra < 3; j++) {
      var a = n.attributes[j];
      if (!/^data-/.test(a.name) || VOLATILE_DATA[a.name] || /^data-v-/.test(a.name) ||
          a.name === 'data-hb-pick' || a.name === 'data-hb-pick-ui' ||
          PRIORITY_ATTRS.indexOf(a.name) !== -1) continue;
      extra++;
      add('@' + a.name, a.value, 64);
    }
    var own = '';
    for (var t = n.firstChild; t; t = t.nextSibling) {
      if (t.nodeType === 3 && t.data.trim()) { own = t.data; break; }
    }
    try { own = own ? L.snippetOf(own, 24) : ''; } catch (e) { own = ''; }
    if (own) add('自身文本', own, 40);
    var deep = '';
    try { deep = L.snippetOf(n.innerText || n.textContent || '', 24); } catch (e) { deep = ''; }
    if (deep && deep !== own) add('文本', deep, 40);
    return {rows: rows.slice(0, 10), ignored: ignored};
  }

  function pathOf(n) {
    var L = window.HbLocator || {};
    var segs = [], x = n;
    while (x && x.nodeType === 1 && x !== doc.documentElement) {
      var tag = (x.localName || x.tagName || '?').toLowerCase();
      if (tag === 'head') break;
      var s = tag;
      try { if (x.id && L.isStableId && L.isStableId(x.id)) s += '#' + x.id; } catch (e) {}
      if (s === tag) {            // 没稳定 id 就带一个稳定 class，路径才认得出是哪一层
        try {
          for (var k = 0; L.isStableClass && k < x.classList.length; k++) {
            if (L.isStableClass(x.classList[k])) { s += '.' + x.classList[k]; break; }
          }
        } catch (e) {}
      }
      segs.unshift(s);
      x = x.parentElement;
    }
    return (segs.length > 5 ? '… > ' : '') + segs.slice(-5).join(' > ');
  }

  function renderHud(n) {
    var L = window.HbLocator || {};
    var desc = (n.localName || n.tagName || '?').toLowerCase();
    try { if (L.describe) desc = L.describe(n); } catch (e) {}
    if (pinned && chain.length) desc += '  ·  第 ' + (ci + 1) + '/' + chain.length + ' 层';
    var data = attrRows(n), path = pathOf(n);
    var frag = doc.createDocumentFragment();
    frag.appendChild(node('div', 'head', desc));
    for (var i = 0; i < data.rows.length; i++) {
      var row = node('div', 'row');
      row.appendChild(node('span', 'k', data.rows[i][0]));
      row.appendChild(node('span', 'v', data.rows[i][1]));
      frag.appendChild(row);
    }
    if (path) frag.appendChild(node('div', 'path', '路径  ' + path));
    if (data.ignored.length) {
      frag.appendChild(node('div', 'foot', '已忽略动态：' + data.ignored.join(' ')));
    }
    frag.appendChild(node('div', 'hint',
      (need > 1 ? '已选 ' + picked.length + '/' + need + ' · ' : '') +
      '滚轮 ↑↓ 父级/子级 · 点击选中 · Esc 取消'));
    while (hud.firstChild) hud.removeChild(hud.firstChild);
    hud.appendChild(frag);
    hud.style.display = 'block';
  }

  // ───────── 高亮 / 跟随 / 滚轮 ─────────
  function tidyTarget(t) {
    if (!t || t.nodeType !== 1 || (host && t === host)) return null;
    var tag = (t.localName || '').toLowerCase();
    return (!tag || tag === 'html') ? null : t;
  }

  function frame() {
    if (!alive) return;
    try {
      mount();
      var n = hovered;
      if (n && !n.isConnected) hovered = n = null;
      if (n) {
        // 已点中的元素用蓝色虚线框表示（pick parent 时的 A/B），不再叠一层红色
        if (pickedEls.indexOf(n) === -1) {
          var r = n.getBoundingClientRect();
          place(boxAt(0), n, (n.localName || '?') + '  ' +
            Math.round(r.width) + '×' + Math.round(r.height));
        } else {
          hideBox(0);
        }
        if (n !== hudEl) { hudEl = n; renderHud(n); }
      } else {
        hideBox(0);
        hud.style.display = 'none';
        hudEl = null;
      }
      for (var i = 0; i < pickedEls.length; i++) {
        var p = pickedEls[i];
        if (!p.isConnected) { hideBox(i + 1); continue; }
        place(boxAt(i + 1, true), p, (i + 1) + '  ' + (p.localName || '?'));
      }
      for (var j = pickedEls.length + 1; j < boxes.length; j++) hideBox(j);
    } catch (e) {}
    requestAnimationFrame(frame);
  }

  // 从当前元素往上收集祖先链（到 body 为止），滚轮就在这条链上上下走
  function pinFrom(base) {
    base = tidyTarget(base);
    if (!base) return false;
    chain = [];
    var x = base;
    while (x && x.nodeType === 1) {
      var tag = (x.localName || '').toLowerCase();
      if (tag === 'html' || tag === 'head') break;
      chain.unshift(x);
      x = x.parentElement;
    }
    if (!chain.length) return false;
    ci = chain.length - 1;
    hovered = chain[ci];
    pinned = true;
    return true;
  }

  function stepParent(dir) {
    if (!pinned) {                                  // 第一次滚：先按鼠标位置建祖先链
      if (!pinFrom(tidyTarget(doc.elementFromPoint(lastX, lastY)) || hovered)) return;
    }
    var ni = ci + (dir < 0 ? -1 : 1);
    if (ni < 0 || ni >= chain.length) return;      // 走到 body 就停住
    ci = ni;
    hovered = chain[ci];
  }

  function onMove(e) {
    lastX = e.clientX; lastY = e.clientY;
    var t = tidyTarget(doc.elementFromPoint(e.clientX, e.clientY));
    if (pinned) {
      // 指针还在钉住的元素里（含它的子元素）就保持不动，否则恢复跟随鼠标
      if (hovered && t && (t === hovered || hovered.contains(t))) return;
      pinned = false; chain = []; ci = -1;
    }
    if (t) hovered = t;
  }

  function onWheel(e) {
    if (!e.deltaY) return;
    var unit = e.deltaMode === 1 ? 16 : (e.deltaMode === 2 ? (window.innerHeight || 800) : 1);
    var now = Date.now();
    if (now - wheelAt > 300) wheelAcc = 0;           // 停顿后重新累计
    wheelAt = now;
    wheelAcc += e.deltaY * unit;
    if (e.cancelable) e.preventDefault();            // 滚轮只用来换父级，不滚页面
    e.stopPropagation();
    if (Math.abs(wheelAcc) < 40) return;             // 触控板的小增量先攒着
    var dir = wheelAcc < 0 ? -1 : 1;
    wheelAcc = 0;
    stepParent(dir);
  }

  function onKey(e) {
    var k = e.key;
    if (k === 'Escape' || e.keyCode === 27) {
      e.preventDefault();
      cleanup();
      window.__hbPick = {token: token, cancelled: true};
      return;
    }
    if (k === 'ArrowUp' || k === 'ArrowDown') {      // 键盘也能走父级，方便无滚轮环境
      e.preventDefault();
      stepParent(k === 'ArrowUp' ? -1 : 1);
    }
  }

  function info(el, marker) {
    var desc = (el.localName || el.tagName || '?').toLowerCase();
    try { if (window.HbLocator) desc = window.HbLocator.describe(el); } catch (e) {}
    var text = '';
    try { text = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60); } catch (e) {}
    return {marker: marker, tag: (el.localName || el.tagName || '?').toLowerCase(),
            id: el.id || '', text: text, desc: desc};
  }

  function take(el) {
    var pos = pickedEls.indexOf(el);
    var marker;
    if (pos >= 0) {                       // 同一个元素点了两次（LCA 就是它自己），复用标记
      marker = picked[pos].marker;
    } else {
      marker = token + '-' + (pickedEls.length + 1);
      el.setAttribute('data-hb-pick', marker);
      pickedEls.push(el);
    }
    picked.push(info(el, marker));
    pinned = false; chain = []; ci = -1;  // 下一个元素重新按鼠标走
    hudEl = null;                         // 让「已选 n/m」立刻刷新
    if (picked.length >= need) {
      var res = {token: token, cancelled: false, need: need, picked: picked};
      cleanup();
      window.__hbPick = res;
    }
  }

  function finish(el) {
    // 先出方案再打标记：否则生成器会把 data-hb-pick 当成一个（唯一的）属性候选
    var plan = {kind: 'none', reason: 'HbLocator 未加载'};
    try {
      if (window.HbLocator) plan = window.HbLocator.best(el);
    } catch (e) {
      plan = {kind: 'none', reason: '生成定位符失败：' + e};
    }
    var desc = (el.localName || el.tagName || '?').toLowerCase();
    try { if (window.HbLocator) desc = window.HbLocator.describe(el); } catch (e) {}
    var text = '';
    try { text = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60); } catch (e) {}
    var extras = [];
    try { extras = __EXTRAS__.call(el); } catch (e) {}
    el.setAttribute('data-hb-pick', token);
    var res = {
      token: token, cancelled: false, plan: plan, desc: desc,
      tag: (el.localName || el.tagName || '?').toLowerCase(), id: el.id || '',
      text: text, extras: extras
    };
    cleanup();
    window.__hbPick = res;
  }

  function onClick(e) {
    e.preventDefault();
    e.stopPropagation();
    if (e.stopImmediatePropagation) e.stopImmediatePropagation();
    var el = pinned ? hovered : tidyTarget(e.target);
    if (!el) el = tidyTarget(doc.elementFromPoint(e.clientX, e.clientY));
    if (!el) return;
    if (need > 1) take(el);
    else finish(el);
  }

  function cleanup() {
    alive = false;
    doc.removeEventListener('mousemove', onMove, true);
    doc.removeEventListener('click', onClick, true);
    doc.removeEventListener('keydown', onKey, true);
    window.removeEventListener('wheel', onWheel, true);
    if (host && host.parentNode) host.parentNode.removeChild(host);
    host = shadow = hud = null;
    boxes = [];
    window.__hbPickCleanup = null;
  }

  doc.addEventListener('mousemove', onMove, true);
  doc.addEventListener('click', onClick, true);
  doc.addEventListener('keydown', onKey, true);
  window.addEventListener('wheel', onWheel, {capture: true, passive: false});
  window.__hbPickCleanup = cleanup;
  requestAnimationFrame(frame);
  return 'ready';
})(__TOKEN__, __CLICKS__)
'''

_UNINSTALL_JS = '''
window.__hbPick = null;
if (window.__hbPickCleanup) { try { window.__hbPickCleanup(); } catch (e) {} }
return 1;
'''

# 额外候选：把元素自身“可认出的特征”逐条铺开（id / 属性 / class / 文本 / 标签）。
# DSL 一律交给 HbLocator.dslOf 拼（引号规则与 hb 一致），唯一性交回 Python 用 hb 的
# find 语义复核——页面侧只负责枚举，不重复打一遍分。
_EXTRAS_JS = r'''
function () {
  var L = window.HbLocator;
  if (!L) return [];
  var out = [], seen = {};
  function push(conds, why) {
    var dsl;
    try { dsl = L.dslOf(conds); } catch (e) { return; }
    if (!dsl || seen[dsl]) return;
    seen[dsl] = 1;
    out.push({dsl: dsl, why: why});
  }
  var el = this, tag = el.tagName.toLowerCase();
  function usable(v) {
    return typeof v === 'string' && v && v.length <= 60 && !/[\r\n]/.test(v) && v.indexOf('${') === -1;
  }
  function attr(name, why) {
    var v = el.getAttribute(name);
    if (!usable(v)) return;
    push([{k: 'tag', v: tag}, {k: 'attr', n: name, op: '=', v: v}], why);
    push([{k: 'attr', n: name, op: '=', v: v}], why);
  }
  if (L.isStableId(el.id)) push([{k: 'attr', n: 'id', op: '=', v: el.id}], 'id');
  ['data-testid', 'data-test', 'data-id', 'name', 'placeholder', 'aria-label', 'role', 'type',
   'title', 'alt', 'value', 'href', 'action', 'for'].forEach(function (n) { attr(n, n); });
  var extraAttrs = 0;
  for (var i = 0; i < el.attributes.length && extraAttrs < 2; i++) {
    var a = el.attributes[i];
    if (!/^data-/.test(a.name) || a.name === 'data-hb-pick' || !usable(a.value)) continue;
    extraAttrs++;
    attr(a.name, a.name);
  }
  var cls = [];
  for (var j = 0; j < el.classList.length && cls.length < 3; j++) {
    if (L.isStableClass(el.classList[j])) cls.push(el.classList[j]);
  }
  if (cls[0]) {
    push([{k: 'tag', v: tag}, {k: 'attr', n: 'class', op: '~=', v: cls[0]}], 'class');
    push([{k: 'attr', n: 'class', op: '~=', v: cls[0]}], 'class');
  }
  if (cls[1]) {
    push([{k: 'attr', n: 'class', op: '~=', v: cls[0]},
          {k: 'attr', n: 'class', op: '~=', v: cls[1]}], 'class');
  }
  function addText(kind, text, why) {
    var frag = '';
    try { frag = text ? L.snippetOf(text, 20) : ''; } catch (e) { return; }
    if (frag.length < 2) return;
    push([{k: 'tag', v: tag}, {k: kind, op: '*=', v: frag}], why);
    if (kind === 'owntext') push([{k: kind, op: '*=', v: frag}], why);
    if (frag.length >= 4) push([{k: 'tag', v: tag}, {k: kind, op: '=', v: frag}], why);
  }
  var own = '';
  for (var n = el.firstChild; n; n = n.nextSibling) {
    if (n.nodeType === 3 && n.data.trim()) { own = n.data; break; }
  }
  addText('owntext', own, '自身文本');
  var deep = '';
  try { deep = L.hbText(el); } catch (e) {}
  addText('text', deep, '文本');
  push([{k: 'tag', v: tag}], '标签');
  return out;
}
'''


@lru_cache(maxsize=1)
def _locator_parts():
    for path in (_JS_FILE, _REPO_JS):
        try:
            return path.read_text(encoding='utf-8')
        except OSError:
            continue
    raise RuntimeError(f'找不到定位符生成器 locator.js（试过 {_JS_FILE} 与 {_REPO_JS}）')


def locator_fingerprint():
    """locator.js 的指纹：页面里注入的是旧版本（文件改过/旧副本）时能识别出来并重装。"""
    return hashlib.sha1(_locator_parts().encode('utf-8')).hexdigest()[:12]


def _locator_source():
    """注入用源码 = locator.js + 版本戳（页面里用 window.__hbLocatorVer 判断新旧）。"""
    return (f'{_locator_parts()}' + chr(10)
            + f'window.__hbLocatorVer = {json.dumps(locator_fingerprint())};')


def _install_js(token, clicks=1):
    """注入脚本 = 定位器 + 点选器（__EXTRAS__ 换成额外候选枚举；clicks=2 时只打标记不算方案）。"""
    pick = (_PICK_JS.replace('__EXTRAS__', '(' + _EXTRAS_JS + ')')
            .replace('__TOKEN__', json.dumps(token))
            .replace('__CLICKS__', str(int(clicks))))
    return _locator_source() + '\n' + pick


# ---------------------------------------------------------------- DSL 拼装

def _q(s):
    """定位符 → .hb 引号参数：含 " 就用 '，两种引号都有时去掉 "（与 hbgen 一致）。"""
    s = ' '.join(str(s).replace('\r', ' ').replace('\n', ' ').split())
    if '"' not in s:
        return '"' + s + '"'
    if "'" not in s:
        return "'" + s + "'"
    return '"' + s.replace('"', '') + '"'


def _find_cmd(dsl, index=None, all_=False):
    return ('find ' + _q(dsl) + (f' --index {index}' if index else '')
            + (' --all' if all_ else ''))


def _target_expr(plan):
    """方案 → 目标表达式（喂给 click/text/attr 的那个「引用/引用链」）。"""
    if plan.get('kind') == 'anchored':
        return f'@1 {plan.get("rel") or ">>"} {plan.get("dsl")}'
    return '@1'


def _candidates(plan):
    """best() 的方案 + 备选（alts），去掉重复。"""
    out, seen = [], set()
    for p in [plan] + list(plan.get('alts') or []):
        if not isinstance(p, dict) or p.get('kind') == 'none':
            continue
        anchor = p.get('anchor') or {}
        key = json.dumps([p.get('kind'), p.get('dsl'), p.get('index'),
                          anchor.get('dsl'), anchor.get('index')], sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _verify(ctx, plan, backend_id):
    """拿 hb 的 find 语义复核方案 → (state, detail)，state ∈ unique/among/index/miss。"""
    kind = plan.get('kind')
    try:
        if kind == 'anchored':
            anchor = plan.get('anchor') or {}
            base = _matches(ctx, anchor.get('dsl') or '')
            if not base:
                return 'miss', '锚点定位符在 hb 里没命中'
            pos = anchor.get('index')
            if pos is not None and not 0 < pos <= len(base):
                return 'miss', f'锚点只有 {len(base)} 个匹配'
            base_ele = base[(pos or 1) - 1]
            hits = list(base_ele.eles(plan.get('dsl') or '', timeout=0.5))
            ids = [getattr(e, '_backend_id', None) for e in hits]
            if backend_id not in ids:
                return 'miss', '按锚点找不到它（hb 解析结果与页面不同）'
            detail = f'锚点 {len(base)} 个'
            if len(hits) > 1:
                detail += f'，锚点内第 {ids.index(backend_id) + 1}/{len(hits)} 个'
            return 'unique', detail
        hits = _matches(ctx, plan.get('dsl') or '')
        ids = [getattr(e, '_backend_id', None) for e in hits]
        if backend_id not in ids:
            return 'miss', 'hb 找不到它（可能落在 shadow DOM / iframe 里）'
        pos = ids.index(backend_id) + 1
        if kind == 'index':
            want = plan.get('index')
            if want and want != pos:
                return 'miss', f'hb 里它是第 {pos} 个，不是第 {want} 个'
            return 'index', f'第 {pos}/{len(hits)} 个'
        if len(hits) == 1:
            return 'unique', '唯一'
        return 'among', f'第 {pos}/{len(hits)} 个（要 --index {pos}）'
    except Exception as e:                       # 元素消失/页面变动等：只标记，不炸掉 pick
        return 'miss', str(e)


def _matches(ctx, dsl, timeout=0.5):
    """用 hb 的 find 语义求一次匹配集（短超时：复核用，没匹配就别干等）。"""
    try:
        return list(ctx.tab.eles(dsl, timeout=timeout))
    except Exception:
        return []


def _extra_rows(ctx, extras, backend_id, limit=8):
    """点选页给的「特征候选」→ 复核后只留真能命中目标的（唯一，或给 --index）。"""
    rows, locators = [], []
    for e in extras or []:
        dsl = e.get('dsl') or ''
        if not dsl:
            continue
        hits = _matches(ctx, dsl)
        ids = [getattr(h, '_backend_id', None) for h in hits]
        if backend_id not in ids:
            continue
        pos, count = ids.index(backend_id) + 1, len(hits)
        if count == 1:
            rows.append({'kind': e.get('why') or '属性', 'commands': [_find_cmd(dsl)],
                         'locator': dsl, 'target': '@1', 'verified': True,
                         'matches': '唯一', 'why': e.get('why') or '', 'plan': None})
        elif count <= 200:
            rows.append({'kind': '序号', 'commands': [_find_cmd(dsl, pos)],
                         'locator': dsl, 'target': '@1', 'verified': True,
                         'matches': f'第 {pos}/{count} 个（.hb 里写 --index {pos}）',
                         'why': f'{e.get("why") or ""} + 序号', 'plan': None})
        else:
            continue
        locators.append(dsl)
    # `@name=x` 与 `input && @name=x` 是同一件事：前者能被后者的行代表时就不重复列
    kept = []
    for r in rows:
        dsl = r['locator']
        if ' && ' not in dsl:
            tagged = [x for x in locators if x.endswith(' && ' + dsl)]
            if tagged:
                continue
        kept.append(r)
        if len(kept) >= limit:
            break
    return kept


def _rows(ctx, plan, backend_id, extras=None):
    """方案 → 展示行（含复核结果与可直接粘贴的 hb 命令）。"""
    rows = []
    for p in _candidates(plan):
        state, detail = _verify(ctx, p, backend_id)
        kind = p.get('kind')
        cmds = []
        if kind == 'flat':
            cmds.append(_find_cmd(p.get('dsl')))
        elif kind == 'index':
            cmds.append(_find_cmd(p.get('dsl'), p.get('index')))
        elif kind == 'anchored':
            anchor = p.get('anchor') or {}
            cmds.append(_find_cmd(anchor.get('dsl'), anchor.get('index')))
        rows.append({
            'kind': {'flat': '属性/文本', 'index': '序号', 'anchored': '父级锚点'}.get(kind, kind),
            'locator': p.get('dsl') or (p.get('anchor') or {}).get('dsl') or '',
            'target': _target_expr(p),
            'commands': cmds,
            'verified': state != 'miss',
            'matches': detail,
            'why': p.get('why') or '',
            'plan': p,
        })
        # 「全部同类」：带序号的那一层就是同款元素，可 --all + loop 批量抓
        group = p.get('all')
        if group and (group.get('n') or 0) > 1 and state != 'miss':
            rel_op = group.get('relOp') or '>>'
            rel = group.get('rel') or ''
            rows.append({
                'kind': '全部同类',
                'locator': group.get('dsl') or '',
                'target': f'@1 {rel_op} {rel}' if rel else '@${i}',
                'commands': [_find_cmd(group.get('dsl'), all_=True)],
                'verified': True,
                'matches': f'共 {group.get("n")} 个（loop 里用 ${{i}}）',
                'why': '同款元素批量处理',
                'plan': None,
            })
    # 录制器只给「最好那条 + 备选」，同质元素上常只有 1 条；再补上元素自身特征枚举的写法
    seen = set()
    for r in rows:
        seen.add((r['commands'][0], r['kind'] == '序号'))
    for r in _extra_rows(ctx, extras, backend_id):
        if (r['commands'][0], r['kind'] == '序号') in seen:
            continue
        rows.append(r)
    # 同一个条件的不同写法（`@name=x` / `input && @name=x`）只留第一条：生成器那条排最前
    kept, seen = [], {}
    for r in rows:
        cond = canonical = r['locator']
        if ' && ' in cond:
            head, _, tail = cond.partition(' && ')
            if head and ' ' not in head and not any(ch in head for ch in '@.#[]'):
                canonical = tail               # 去掉标签前缀后再比
        key = (canonical, r['kind'] == '序号', r['commands'][0].endswith('--all'))
        if key in seen:
            continue
        seen[key] = True
        kept.append(r)
    for n, r in enumerate(kept, 1):
        r['n'] = n
    return kept


def _print_rows(desc, rows):
    verified = [r for r in rows if r['verified']]
    head = f'点选：{desc}'
    print(head + (f'  （候选 {len(rows)} 条，复核通过 {len(verified)} 条）' if rows else ''))
    if not rows:
        print('  没有可用的定位符（元素可能在 shadow DOM 内，或页面结构太同质）。')
        return
    for r in rows:
        mark = ' ' if r['verified'] else '×'
        why = f'  [{r["kind"]}] {r["matches"]}' if r['matches'] else f'  [{r["kind"]}]'
        print(f'  {mark}{r["n"]}. {r["commands"][0]:<44}{why}')
        if r['kind'] == '父级锚点':
            print(f'     目标：{r["target"]}')
        elif r['kind'] == '全部同类':
            print(f'     loop 用法：text "{r["target"]}"')
    if any(not r['verified'] for r in rows):
        print('  （× = hb 复核没命中，仅供参考，别直接粘）')


def _cli():
    from . import cli                     # 延迟导入：cli 里的 _fail/_out 与状态都在那边
    return cli


def _armed(ctx):
    """页面里还有点选监听吗？（页面正在跳转时 context 没了，返回 False 而不是报错）"""
    try:
        return ctx.tab.run_js('return typeof window.__hbPickCleanup') == 'function'
    except Exception:                      # ContextLostError / 连接抖动：都当作“没装上”
        return False


def _arm(ctx, token, budget=8.0, clicks=1):
    """注入点选器（可在页面跳转途中反复重试）→ (是否装上, 最后一条错误)。

    跳转中 `Runtime.evaluate` 会报 ContextLostError（新文档换了 execution context），
    这时不能当成「注入失败」直接退出——等新文档 ready 再装一次就行。
    """
    js = _install_js(token, clicks)
    deadline = time.time() + max(1.0, float(budget))
    err = None
    while True:
        try:
            if ctx.tab._js_ready_state == 'complete':   # 别往即将被替换的旧文档上装
                ctx.tab.run_js(js)
                if _armed(ctx):
                    return True, None
        except Exception as e:             # 跳转中/元素脚本被页面禁用：记下来，继续试
            err = e
        if time.time() >= deadline:
            return False, err
        time.sleep(0.15)


def _await_pick(ctx, token, wait, clicks=1):
    """等页面回报点选结果（要几次点击由 clicks 决定）；监听被跳转冲掉就补装。"""
    cli = _cli()
    deadline = time.time() + max(1.0, float(wait))
    result = None
    last_arm = time.time()
    try:
        while time.time() < deadline:
            try:
                result = ctx.tab.run_js('return window.__hbPick')
            except cli.BaseError:         # 页面正在跳转/关闭：不算失败，等它稳下来
                result = None
            if result:
                break
            # 监听被跳转冲掉了（或新文档还没装）：补装一次，别让 pick 卡死在这一步
            if not _armed(ctx) and time.time() - last_arm >= 0.5:
                try:
                    if ctx.tab.run_js('return window.__hbPick'):   # 刚好点完了，别再装一次
                        continue
                except cli.BaseError:
                    pass
                _arm(ctx, token, budget=1.0, clicks=clicks)
                last_arm = time.time()
            time.sleep(0.25)
    finally:
        try:
            ctx.tab.run_js(_UNINSTALL_JS)
        except cli.BaseError:
            pass
    return result


def pick(ctx, wait=60.0):
    """进点选模式等一次点击，打印多种定位写法，并把点中的元素存成 @1。"""
    cli = _cli()
    if getattr(getattr(ctx, 'browser', None), 'is_headless', False):
        print('注意：当前是无头实例，看不到窗口——点选要在有头窗口里点（headful / 有头实例）。',
              file=sys.stderr)
    token = 'hb' + os.urandom(4).hex()
    if ctx.json:
        print(f'点选模式：请在浏览器里点击目标元素（Esc 取消，最多等 {wait:g} 秒）', file=sys.stderr)
    else:
        print(f'点选模式：请在浏览器里点击目标元素（Esc 取消，最多等 {wait:g} 秒）…',
              file=sys.stderr)
    tabs_before = set(getattr(ctx.browser, 'tab_ids', ()) or ())
    mounted, err = _arm(ctx, token)
    if not mounted:
        cli._fail('注入点选脚本失败：页面一直在跳转/尚未就绪'
                  + (f'（{err}）' if str(err) else ''))

    result = _await_pick(ctx, token, wait)

    if not result and tabs_before:
        new_ids = [t for t in (getattr(ctx.browser, 'tab_ids', ()) or ()) if t not in tabs_before]
        if new_ids:
            print(f'提示：点选期间新开了标签页 {new_ids[0][:12]}（点选监听在原标签页上）。\n'
                  f'      先 hb tab {new_ids[0][:8]} 切过去，再 pick 一次。', file=sys.stderr)

    if not result:
        cli._fail(f'{wait:g} 秒内没点到元素（iframe 里的元素当前监听不到：先 find "iframe" 再操作）')
    if result.get('cancelled'):
        print('已取消点选')
        return

    # 用一次性标记把「点中的元素」交给 hb 的引用体系：找到它就等于拿到 backendNodeId
    target = None
    try:
        found = _matches(ctx, f'@data-hb-pick={token}', timeout=1.0)
        target = found[0] if found else None
    except cli.BaseError:
        target = None
    plan = result.get('plan') or {'kind': 'none'}
    if target is not None:
        try:
            target.run_js('this.removeAttribute("data-hb-pick");')
        except cli.BaseError:
            pass
        cli._save_refs(ctx, [target])         # 点中的元素直接成为 @1
    backend_id = getattr(target, '_backend_id', None)
    rows = (_rows(ctx, plan, backend_id, result.get('extras'))
            if backend_id is not None else [])
    if plan.get('kind') == 'none':
        rows = []

    if ctx.json:
        cli._out(ctx, {
            'element': {'tag': result.get('tag'), 'id': result.get('id'),
                        'text': result.get('text'), 'desc': result.get('desc')},
            'ref': '@1' if target is not None else None,
            'locators': [{'n': r['n'], 'kind': r['kind'], 'locator': r['locator'],
                          'target': r['target'], 'commands': r['commands'],
                          'verified': r['verified'], 'matches': r['matches']} for r in rows],
            'reason': plan.get('reason'),
        }, '')
        return

    _print_rows(result.get('desc') or result.get('tag') or '元素', rows)
    if plan.get('kind') == 'none' and plan.get('reason'):
        print(f'  定位符生成失败：{plan["reason"]}')
    if target is not None:
        print('已把点选的元素存为 @1：click @1 / text @1 / input @1 "…" 直接可用'
              '（页面跳转后失效，重新 pick 或 find）')

def pick_common(ctx, wait=60.0):
    """点选两个元素 → 打印它们的最近共同父元素，并存成 @1（`hb pick parent` 走这里）。"""
    cli = _cli()
    if getattr(getattr(ctx, 'browser', None), 'is_headless', False):
        print('注意：当前是无头实例，看不到窗口——点选要在有头窗口里点（headful / 有头实例）。',
              file=sys.stderr)
    token = 'hb' + os.urandom(4).hex()
    tail = f'（Esc 取消，最多等 {wait:g} 秒）' + ('' if ctx.json else '…')
    print(f'点选模式：请依次点击两个元素（第 1 个是 A、第 2 个是 B）{tail}', file=sys.stderr)
    tabs_before = set(getattr(ctx.browser, 'tab_ids', ()) or ())
    mounted, err = _arm(ctx, token, clicks=2)
    if not mounted:
        cli._fail('注入点选脚本失败：页面一直在跳转/尚未就绪'
                  + (f'（{err}）' if str(err) else ''))
    result = _await_pick(ctx, token, wait, clicks=2)
    if not result:
        new_ids = [t for t in (getattr(ctx.browser, 'tab_ids', ()) or ()) if t not in tabs_before]
        if new_ids:
            print('提示：点选期间新开了标签页 ' + new_ids[0][:12] + '（点选监听在原标签页上）。',
                  file=sys.stderr)
            print('      先 hb tab ' + new_ids[0][:8] + ' 切过去，再 pick 一次。', file=sys.stderr)
        cli._fail(f'{wait:g} 秒内没点够两个元素（Esc 取消；iframe 里的元素当前监听不到：'
                  f'先 find "iframe" 再操作）')
    if result.get('cancelled'):
        print('已取消点选')
        return
    picked = result.get('picked') or []
    if len(picked) < 2:
        cli._fail('只点到一个元素就结束了，请重试（需要依次点两个）')
    eles = []
    for item in picked[:2]:
        try:
            found = _matches(ctx, f'@data-hb-pick={item["marker"]}', timeout=1.0)
        except Exception:
            found = []
        if not found:
            cli._fail(f'点中的元素已不在页面上（{item.get("desc")}）：页面跳转/重绘了？')
        eles.append(found[0])
    for ele in eles:                    # 先全部定位完再擦标记（同一元素点两次时标记相同）
        try:
            ele.run_js('this.removeAttribute("data-hb-pick");')
        except Exception:
            pass
    print(f'已点选：{picked[0].get("desc")}  →  {picked[1].get("desc")}', file=sys.stderr)
    data = cli._common_data(ctx, eles[0], eles[1])
    cli._out(ctx, data, cli._common_lines(data))


# ---------------------------------------------------------------- 锚点模式（父 >> 子）

def _scope_matches(scope_ele, dsl, timeout=0.5):
    """在父节点内部复核（语义与 @1 >> dsl 相同）。"""
    try:
        return list(scope_ele.eles(dsl, timeout=timeout))
    except Exception:
        return []


def _verify_scoped(scope_ele, plan, backend_id):
    """父节点内复核 → (state, detail, pos)，state ∈ unique/index/among/miss。"""
    hits = _scope_matches(scope_ele, plan.get('dsl') or '')
    ids = [getattr(h, '_backend_id', None) for h in hits]
    if backend_id not in ids:
        return 'miss', '父节点里找不到它（页面结构变了？）', None
    pos = ids.index(backend_id) + 1
    if plan.get('kind') == 'index':
        want = plan.get('index')
        if want and want != pos:
            return 'miss', f'父节点里它是第 {pos} 个，不是第 {want} 个', pos
        return 'index', f'父节点内第 {pos}/{len(hits)} 个', pos
    if len(hits) == 1:
        return 'unique', '父节点内唯一', pos
    return 'among', f'父节点内第 {pos}/{len(hits)} 个（要 --index {pos}）', pos


def _anchor_scope(ctx, plan, backend_id):
    """父节点的定位方案 → 可复制执行的锚点步骤。

    返回 {commands, inline, display, how}：
    - inline 非 None 时可以直接和子定位符拼成一条 `find '父 >> 子'`；
    - 否则先执行 commands（结果 @1 = 父节点），再用 `@1 >> 子`。
    """
    cands = []
    for p in _candidates(plan):
        dsl = p.get('dsl') or ''
        if not dsl:
            continue
        hits = _matches(ctx, dsl)
        ids = [getattr(h, '_backend_id', None) for h in hits]
        if backend_id not in ids:
            continue
        pos = ids.index(backend_id) + 1
        if p.get('kind') == 'index' and p.get('index') and p['index'] != pos:
            continue                              # 页面序号与方案对不上：别用
        rank = {'flat': 0, 'anchored': 1}.get(p.get('kind'), 2)   # 优先一条命令能搞定的
        cands.append((rank, -float(p.get('score') or 0), p, len(hits), pos))
    cands.sort(key=lambda x: (x[0], x[1]))
    for _, _, p, count, pos in cands:
        kind = p.get('kind')
        dsl = p.get('dsl') or ''
        if kind == 'flat' and count == 1:
            return {'commands': [_find_cmd(dsl)], 'inline': dsl, 'display': dsl, 'how': '唯一'}
        if kind in ('flat', 'index'):
            idx = p.get('index') or pos
            return {'commands': [_find_cmd(dsl, idx)], 'inline': None,
                    'display': f'{dsl} --index {idx}', 'how': f'第 {idx} 个'}
        if kind == 'anchored':
            a = p.get('anchor') or {}
            head = _find_cmd(a.get('dsl'), a.get('index'))
            rel = '@1 {} {}'.format(p.get('rel') or '>>', dsl)
            return {'commands': [head, _find_cmd(rel)], 'inline': None,
                    'display': f'{(a.get("dsl") or "")} {p.get("rel") or ">>"} {dsl}',
                    'how': '父级锚点'}
    return None


def _anchor_rows(scope_ele, scope, plan, backend_id, limit=6):
    """父节点内生成 `父 >> 子` 候选 → 展示行（每条都按 hb 语义在父节点里复核过）。"""
    rows, seen = [], set()
    for p in _candidates(plan):
        dsl = p.get('dsl') or ''
        if not dsl:
            continue
        state, detail, pos = _verify_scoped(scope_ele, p, backend_id)
        if state == 'miss':
            continue
        index = p.get('index') if p.get('kind') == 'index' else (pos if state == 'among' else None)
        key = (dsl, index)
        if key in seen:
            continue
        seen.add(key)
        if scope['inline']:
            cmds = [_find_cmd(f'{scope["inline"]} >> {dsl}', index)]
        else:
            cmds = list(scope['commands']) + [_find_cmd(f'@1 >> {dsl}', index)]
        rows.append({'kind': '锚点+目标', 'locator': dsl, 'index': index, 'target': '@1',
                     'commands': cmds, 'verified': True, 'matches': detail,
                     'why': p.get('why') or ''})
        if len(rows) >= limit:
            break
    return rows


def _anchor_data(ctx, anchor, target):
    """父节点 + 子节点 → 带 >> 的定位候选（子元素作为目标，父节点作为锚点）。"""
    cli = _cli()
    cli._ensure_locator(ctx)
    aplan = anchor.run_js('return window.HbLocator ? window.HbLocator.best(this) : null')
    if not aplan or aplan.get('kind') == 'none':
        cli._fail('父节点没有可用的定位符：' + str((aplan or {}).get('reason') or '认不出它'))
    scope = _anchor_scope(ctx, aplan, getattr(anchor, '_backend_id', None))
    if scope is None:
        cli._fail('父节点的候选定位符都没能命中（页面刚刚变过？重试一次）')
    try:
        tplan = target.run_js(
            'return window.HbLocator ? window.HbLocator.best(this, {scope: arguments[0]}) : null',
            anchor)
    except cli.BaseError as e:
        cli._fail(f'在父节点里生成定位符失败：{e}')
    rows = _anchor_rows(anchor, scope, tplan or {'kind': 'none'},
                        getattr(target, '_backend_id', None))
    brief_a, brief_b = cli._ele_brief(anchor), cli._ele_brief(target)
    data = {
        'anchor': {'tag': brief_a['tag'], 'id': brief_a['id'], 'text': brief_a['text'],
                   'commands': scope['commands'], 'locator': scope['display'],
                   'how': scope['how']},
        'target': {'tag': brief_b['tag'], 'id': brief_b['id'], 'text': brief_b['text']},
        'ref': '@1',
        'scoped': bool(rows),
        'locators': rows,
    }
    if not rows:
        # 父节点里同类太多、认不出这个子元素：退回整页定位（至少还能用）
        full = target.run_js('return window.HbLocator ? window.HbLocator.best(this) : null')
        data['locators'] = _rows(ctx, full or {'kind': 'none'},
                                 getattr(target, '_backend_id', None))
        data['reason'] = (full or {}).get('reason') or (tplan or {}).get('reason')
    for n, r in enumerate(data['locators'], 1):
        r['n'] = n
    return data


def _print_anchor(data, target_desc):
    rows = data['locators']
    head = f'点选：{data.get("anchor_desc") or data["anchor"]["tag"]}  ⊃  {target_desc}'
    if data.get('scoped'):
        head += f'  （锚点内候选 {len(rows)} 条）'
    print(head)
    if not data.get('scoped'):
        print('  父节点里认不出这个子元素（同类太多），退回整页定位：')
        _print_rows(target_desc, rows)
        return
    print(f'  锚点：{data["anchor"]["locator"]}    [{data["anchor"]["how"]}]')
    for r in rows:
        cmds = r['commands']
        ind = f'   {r["n"]}. '
        for i, cmd in enumerate(cmds):
            prefix = ind if i == 0 else ' ' * len(ind)
            tail = f'[{r["kind"]}] {r["matches"]}' if i == len(cmds) - 1 else ''
            print(f'{prefix}{cmd}' + (f'  {tail}' if tail else ''))


def pick_anchor(ctx, wait=60.0):
    """点两个元素（一个父节点 + 它里面的子节点，顺序不限）→ 生成 `父 >> 子` 的定位写法。

    目标永远是**子元素**（存成 @1），父节点只当锚点：`find '父定位符 >> 子定位符'`。
    父子关系自动判断：先点哪个都行；没有包含关系时报错（要共同父元素用 `pick parent`）。
    """
    cli = _cli()
    if getattr(getattr(ctx, 'browser', None), 'is_headless', False):
        print('注意：当前是无头实例，看不到窗口——点选要在有头窗口里点（headful / 有头实例）。',
              file=sys.stderr)
    token = 'hb' + os.urandom(4).hex()
    tail = f'（Esc 取消，最多等 {wait:g} 秒）' + ('' if ctx.json else '…')
    print(f'点选模式：请依次点击两个元素（一个父节点 + 它里面的子节点，顺序不限）{tail}',
          file=sys.stderr)
    tabs_before = set(getattr(ctx.browser, 'tab_ids', ()) or ())
    mounted, err = _arm(ctx, token, clicks=2)
    if not mounted:
        cli._fail('注入点选脚本失败：页面一直在跳转/尚未就绪'
                  + (f'（{err}）' if str(err) else ''))
    result = _await_pick(ctx, token, wait, clicks=2)
    if not result:
        new_ids = [t for t in (getattr(ctx.browser, 'tab_ids', ()) or ()) if t not in tabs_before]
        if new_ids:
            print('提示：点选期间新开了标签页 ' + new_ids[0][:12] + '（点选监听在原标签页上）。',
                  file=sys.stderr)
            print('      先 hb tab ' + new_ids[0][:8] + ' 切过去，再 pick 一次。', file=sys.stderr)
        cli._fail(f'{wait:g} 秒内没点够两个元素（Esc 取消；iframe 里的元素当前监听不到：'
                  f'先 find "iframe" 再操作）')
    if result.get('cancelled'):
        print('已取消点选')
        return
    picked = result.get('picked') or []
    if len(picked) < 2:
        cli._fail('只点到一个元素就结束了，请重试（需要两个：父节点 + 子节点）')
    eles = []
    for item in picked[:2]:
        try:
            found = _matches(ctx, f'@data-hb-pick={item["marker"]}', timeout=1.0)
        except Exception:
            found = []
        if not found:
            cli._fail(f'点中的元素已不在页面上（{item.get("desc")}）：页面跳转/重绘了？')
        eles.append(found[0])
    for ele in eles:                    # 先全部定位完再擦标记（同一元素点两次时标记相同）
        try:
            ele.run_js('this.removeAttribute("data-hb-pick");')
        except Exception:
            pass
    a, b = eles
    if getattr(a, '_backend_id', None) == getattr(b, '_backend_id', None):
        cli._fail('两次点到同一个元素：请分别点父节点和它里面的子节点')
    try:
        a_has_b = bool(a.run_js('return this.contains(arguments[0]);', b))
        b_has_a = False if a_has_b else bool(b.run_js('return this.contains(arguments[0]);', a))
    except cli.BaseError as e:
        cli._fail(f'判断父子关系失败：{e}')
    if a_has_b:
        anchor, target = a, b
    elif b_has_a:
        anchor, target = b, a
    else:
        cli._fail('两个元素没有包含关系：要一个父节点 + 它里面的子元素（'
                  '要两者的最近共同父元素请用 pick parent）')
    descs = [p.get('desc') or p.get('tag') or '元素' for p in picked[:2]]
    anchor_desc, target_desc = (descs[0], descs[1]) if anchor is a else (descs[1], descs[0])
    print(f'已点选：{anchor_desc}  ⊃  {target_desc}', file=sys.stderr)
    data = _anchor_data(ctx, anchor, target)
    data['anchor_desc'], data['target_desc'] = anchor_desc, target_desc
    cli._save_refs(ctx, [target])      # 目标存成 @1
    if ctx.json:
        cli._out(ctx, {
            'anchor': data['anchor'], 'target': data['target'], 'ref': '@1',
            'scoped': data['scoped'],
            'locators': [{'n': r['n'], 'kind': r['kind'], 'locator': r['locator'],
                          'index': r.get('index'), 'target': r['target'],
                          'commands': r['commands'], 'verified': r['verified'],
                          'matches': r['matches']} for r in data['locators']],
            'reason': data.get('reason'),
        }, '')
        return
    _print_anchor(data, target_desc)
    if data.get('scoped'):
        print('已把目标（子元素）存为 @1：click @1 / text @1 直接可用'
              '（多条命令的行要按顺序执行，最后一条才会把目标存成 @1）')
    elif data.get('reason'):
        print(f'  定位符生成失败：{data["reason"]}')