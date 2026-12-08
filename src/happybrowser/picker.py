# -*- coding: utf-8 -*-
"""hb pick：在浏览器里点一下元素，拿到它的多种 .hb 定位写法。

定位候选由 `extension/lib/locator.js` 生成——与录制器同一套算法（稳定 id/属性/class、
文本片段、序号、父级锚点），再把每条候选拿 hb 自己的 find 语义复核一遍，只报真能命中的。
点中的元素同时存成 `@1`，所以 pick 完可以直接 `click @1` / `text @1`。

页面侧只做“点选 + 打标记”：点击时给元素打一个一次性的 `data-hb-pick=<token>`，
Python 再用 hb 定位到它，画高亮时不会碰页面原有样式（只备份/还原内联 outline）。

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

# 点选模式：悬停描边 → 左键取元素（阻止默认跳转/提交）→ 交给 HbLocator 出方案；Esc 取消。
# need>1 时不生成定位方案：只按次序打标记（token-1 / token-2），交给 Python 算共同父元素。
_PICK_JS = r'''
(function (token, need) {
  var doc = document;
  var prevPick = window.__hbPick;
  if (window.__hbPickCleanup) { try { window.__hbPickCleanup(); } catch (e) {} }
  // 同一 token 已点完的结果不能被「补装」抹掉（补装可能恰好赶在点击与轮询之间）
  window.__hbPick = (prevPick && prevPick.token === token) ? prevPick : null;
  window.__hbPickToken = token;
  var hovered = null, prevOutline = '', prevOffset = '';
  var locked = [], pickedEls = [], picked = [];

  function isLocked(el) {
    for (var i = 0; i < locked.length; i++) if (locked[i][0] === el) return true;
    return false;
  }

  function paint(el) {
    if (hovered === el) return;
    if (hovered && !isLocked(hovered)) {
      hovered.style.outline = prevOutline;
      hovered.style.outlineOffset = prevOffset;
    }
    hovered = el;
    if (!el || !el.style || isLocked(el)) return;   // 已点中的保持蓝色虚线，不再改
    prevOutline = el.style.outline;
    prevOffset = el.style.outlineOffset;
    el.style.outline = '2px solid #e91e63';
    el.style.outlineOffset = '1px';
  }

  function restoreLocked() {
    for (var i = 0; i < locked.length; i++) {
      try {
        locked[i][0].style.outline = locked[i][1];
        locked[i][0].style.outlineOffset = locked[i][2];
      } catch (e) {}
    }
    locked = [];
  }

  function cleanup() {
    doc.removeEventListener('mousemove', onMove, true);
    doc.removeEventListener('click', onClick, true);
    doc.removeEventListener('keydown', onKey, true);
    paint(null);
    restoreLocked();
    window.__hbPickCleanup = null;
  }

  function info(el, marker) {
    var desc = el.tagName.toLowerCase();
    try { if (window.HbLocator) desc = window.HbLocator.describe(el); } catch (e) {}
    var text = '';
    try { text = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60); } catch (e) {}
    return {marker: marker, tag: el.tagName.toLowerCase(), id: el.id || '', text: text, desc: desc};
  }

  function take(el) {
    if (!el || el.nodeType !== 1) return;
    var pos = pickedEls.indexOf(el);
    var marker;
    if (pos >= 0) {                       // 同一个元素点了两次（LCA 就是它自己），复用标记
      marker = picked[pos].marker;
    } else {
      marker = token + '-' + (pickedEls.length + 1);
      el.setAttribute('data-hb-pick', marker);
      pickedEls.push(el);
      var baseOutline = (el === hovered) ? prevOutline : el.style.outline;
      var baseOffset = (el === hovered) ? prevOffset : el.style.outlineOffset;
      locked.push([el, baseOutline, baseOffset]);
      el.style.outline = '2px dashed #2196f3';
      el.style.outlineOffset = '1px';
    }
    picked.push(info(el, marker));
    if (picked.length >= need) {
      cleanup();
      window.__hbPick = {token: token, cancelled: false, need: need, picked: picked};
    }
  }

  function finish(el) {
    cleanup();
    if (!el || el.nodeType !== 1) { window.__hbPick = {token: token, cancelled: true}; return; }
    // 先出方案再打标记：否则生成器会把 data-hb-pick 当成一个（唯一的）属性候选
    var plan = {kind: 'none', reason: 'HbLocator 未加载'};
    try {
      if (window.HbLocator) plan = window.HbLocator.best(el);
    } catch (e) {
      plan = {kind: 'none', reason: '生成定位符失败：' + e};
    }
    var desc = el.tagName.toLowerCase();
    try { if (window.HbLocator) desc = window.HbLocator.describe(el); } catch (e) {}
    var text = '';
    try { text = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60); } catch (e) {}
    el.setAttribute('data-hb-pick', token);
    window.__hbPick = {
      token: token, cancelled: false, plan: plan,
      desc: desc, tag: el.tagName.toLowerCase(), id: el.id || '', text: text,
      extras: (function () { try { return __EXTRAS__.call(el); } catch (e) { return []; } })()
    };
  }

  function onMove(e) { paint(e.target); }
  function onKey(e) {
    if (e.key === 'Escape' || e.keyCode === 27) {
      e.preventDefault();
      cleanup();
      window.__hbPick = {token: token, cancelled: true};
    }
  }
  function onClick(e) {
    e.preventDefault();
    e.stopPropagation();
    if (e.stopImmediatePropagation) e.stopImmediatePropagation();
    if (need > 1) take(e.target);
    else finish(e.target);
  }

  doc.addEventListener('mousemove', onMove, true);
  doc.addEventListener('click', onClick, true);
  doc.addEventListener('keydown', onKey, true);
  window.__hbPickCleanup = cleanup;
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
