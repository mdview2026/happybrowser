# -*- coding: utf-8 -*-
"""hb pick 集成测试：真实 Chromium 里“点一下元素 → 多种定位写法”，每条都用 hb 复核过。

点选是阻塞的（等人点），所以 pick 跑在子进程里；本进程（同一个端口另开一条 CDP 连接）
负责把「人点的这一下」用元素 click() 模拟出来，然后回收 pick 的输出。

没装 Chromium 系浏览器时整模块跳过；临时实例 auto_port + headless，绝不碰 9222。
"""
import json
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from happybrowser import Browser, Options, picker

try:
    from happybrowser._core.launcher import get_chromium_path  # noqa: F401 探测浏览器可用性
    HAS_BROWSER = True
except Exception:
    HAS_BROWSER = False

pytestmark = pytest.mark.skipif(not HAS_BROWSER, reason='本机未找到 Chromium 系浏览器')

PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>pick test</title></head>
<body>
  <form id="login-form" action="#">
    <input id="kw" name="keyword" placeholder="搜索关键词" type="text">
    <button class="btn primary" type="submit" data-testid="go">搜索</button>
    <button class="btn secondary" type="button">取消</button>
  </form>
  <ul class="list">
    <li class="item"><span class="title">苹果</span><span class="price">3.5</span></li>
    <li class="item"><span class="title">香蕉</span><span class="price">2.0</span></li>
  </ul>
</body></html>
"""


@pytest.fixture(scope='module')
def browser():
    opts = Options()
    opts.auto_port = True
    opts.headless()
    b = Browser(opts)
    b.new_tab('about:blank')                 # 留一个标签页：最后一个关掉会连带退出浏览器
    port = int(b.address.split(':')[1])
    yield b, port
    try:
        b.quit()
    finally:
        (Path.home() / '.happybrowser' / f'state_{port}.json').unlink(missing_ok=True)


@pytest.fixture(scope='module')
def page(browser):
    b, port = browser
    with tempfile.NamedTemporaryFile('w', suffix='.html', encoding='utf-8', delete=False) as f:
        f.write(PAGE)
        path = f.name
    tab = b.new_tab('about:blank')
    tab.get('file:///' + path.replace('\\', '/'))
    yield tab, port
    Path(path).unlink(missing_ok=True)


def _run_pick(page, click_js, wait=20, extra=(), after=()):
    """在子进程里跑 hb pick（after 可放 parent 等模式），等点选器装上后替人点，返回 (码, out, err)。"""
    tab, port = page
    cmd = [sys.executable, '-m', 'happybrowser.cli', '--port', str(port), *extra,
           'pick', *after, '--wait', str(wait)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding='utf-8')
    try:
        deadline = time.time() + wait
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                if tab.run_js('return !!(window.__hbPickCleanup);'):
                    break
            except Exception:                # 脚本正要注入/页面正忙：再等一拍
                pass
            time.sleep(0.1)
        if click_js:
            tab.run_js(click_js)
        out, err = proc.communicate(timeout=wait + 30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
    return proc.returncode, out, err


def test_pick_input_gives_multiple_locators(page):
    code, out, err = _run_pick(page, "document.querySelector('#kw').click(); return 1;")
    assert code == 0, (out, err)
    assert '点选：input#kw' in out
    # 至少给出 id / name / placeholder / 标签 这几种写法，且都复核为唯一
    assert 'find "#kw"' in out
    assert '@name=' in out
    assert '@placeholder=' in out
    assert '已把点选的元素存为 @1' in out
    # 复核失败的（×）不该出现：这些候选都是 hb 真能命中的
    assert '×' not in out


def test_pick_ambiguous_element_offers_index_or_text(page):
    code, out, err = _run_pick(
        page, "document.querySelectorAll('li.item')[1].click(); return 1;")
    assert code == 0, (out, err)
    assert '点选：' in out
    assert '--index' in out or 'text*=' in out
    # 同款元素的“全部同类”能批量抓
    assert '--all' in out


def test_pick_escape_cancels(page):
    code, out, err = _run_pick(
        page, "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));"
              ' return 1;')
    assert code == 0, (out, err)
    assert '已取消点选' in out


def test_pick_json_output(page):
    code, out, err = _run_pick(page, "document.querySelector('#kw').click(); return 1;",
                               extra=('--json',))
    assert code == 0, (out, err)
    import json
    data = json.loads([ln for ln in out.splitlines() if ln.startswith('{')][0])
    assert data['element']['id'] == 'kw'
    assert data['ref'] == '@1'
    cmds = [c for item in data['locators'] for c in item['commands']]
    assert 'find "#kw"' in cmds
    assert all(item['verified'] for item in data['locators'])

def test_pick_parent_two_clicks_common(page):
    """hb pick parent：依次点两个元素 → 返回最近共同父元素（结果存 @1）。"""
    code, out, err = _run_pick(
        page,
        "document.querySelector('#kw').click();"
        "document.querySelector('.btn.primary').click(); return 1;",
        extra=('--json',), after=('parent',))
    assert code == 0, (out, err)
    data = json.loads(out)
    assert data['common']['selector'] == 'form#login-form'
    assert data['up'] == {'a': 1, 'b': 1}
    assert (data['a']['tag'], data['b']['tag']) == ('input', 'button')
    assert '请依次点击两个元素' in err


def test_pick_parent_same_element_twice(page):
    """同一个元素点了两次：共同父元素就是它自己（level 0），不报错。"""
    code, out, err = _run_pick(
        page,
        "document.querySelector('#kw').click();"
        "document.querySelector('#kw').click(); return 1;",
        extra=('--json',), after=('parent',))
    assert code == 0, (out, err)
    data = json.loads(out)
    assert data['common']['selector'] == 'input#kw' and data['up'] == {'a': 0, 'b': 0}


def test_pick_survives_navigation(page):
    """点选过程中页面跳转（用户点了链接 / SPA 换文档）：监听要跟着新文档补装上，
    否则会「点了没反应、也没描边」，一直傻等到超时。"""
    tab, port = page
    url_back = tab.url
    with tempfile.NamedTemporaryFile('w', suffix='.html', encoding='utf-8', delete=False) as f:
        f.write('<!doctype html><meta charset="utf-8"><title>after nav</title>'
                '<h2 id="after-nav">跳转后</h2>')
        path = f.name
    proc = subprocess.Popen(
        [sys.executable, '-m', 'happybrowser.cli', '--port', str(port), 'pick', '--wait', '20'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')
    try:
        _wait_armed(tab, 20)
        tab.get('file:///' + path.replace('\\', '/'))   # 跳转：旧文档的监听随文档一起没了
        _wait_armed(tab, 20)                            # pick 应该在新文档里补装
        tab.run_js("document.querySelector('#after-nav').click(); return 1;")
        out, err = proc.communicate(timeout=40)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
        Path(path).unlink(missing_ok=True)
        tab.get(url_back)
    assert proc.returncode == 0, (out, err)
    assert '跳转后' in out
    assert '已把点选的元素存为 @1' in out


def _wait_armed(tab, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if tab.run_js('return !!(window.__hbPickCleanup);'):
                return True
        except Exception:                    # 正在跳转/注入：再等一拍
            pass
        time.sleep(0.1)
    raise AssertionError('点选器没在页面上出现')


# ---------------------------------------------------------------- 高亮层 / 滚轮 / 属性面板
# 这几条不走子进程的 pick（那要等人点），而是直接把点选器注入页面，
# 用脚本模拟鼠标移动 / 滚轮，检查页面侧的高亮框、祖先链和右下角面板。

def _inject_ui(tab, token='hbui0001', clicks=1):
    tab.run_js(picker._install_js(token, clicks))
    assert tab.run_js('return typeof window.__hbPickCleanup') == 'function'
    return token


def _ui_state(tab):
    return json.loads(tab.run_js("""
      var h = document.querySelector('hb-pick-root'), s = h && h.shadowRoot;
      if (!s) return JSON.stringify({mounted: false});
      var box = s.querySelector('.box'), hud = s.querySelector('.hud');
      var locked = s.querySelector('.box.locked');
      var rows = [].map.call(hud.querySelectorAll('.row .k'), function (n) { return n.textContent; });
      var vals = [].map.call(hud.querySelectorAll('.row .v'), function (n) { return n.textContent; });
      return JSON.stringify({
        mounted: true, box: box.style.display, boxW: box.style.width,
        boxT: box.style.transform, locked: locked && locked.style.display,
        hud: hud.style.display, text: hud.textContent,
        keys: rows, vals: vals
      });
    """))


def _hover(tab, selector):
    tab.run_js(
        "var e = document.querySelector(%r); var r = e.getBoundingClientRect();"
        "document.dispatchEvent(new MouseEvent('mousemove', {clientX: r.left + r.width / 2,"
        "clientY: r.top + r.height / 2, bubbles: true})); return 1;" % selector)
    time.sleep(0.2)


def _wheel(tab, dy, selector='#kw'):
    tab.run_js(
        "var r = document.querySelector(%r).getBoundingClientRect();"
        "window.dispatchEvent(new WheelEvent('wheel', {deltaY: %d, clientX: r.left + 2,"
        "clientY: r.top + 2, bubbles: true, cancelable: true})); return 1;" % (selector, dy))
    time.sleep(0.2)


def test_pick_highlight_box_and_hud(page):
    """悬停画红色边框（覆盖层，不动元素自己的 outline），右下角列出可定位属性。"""
    tab, _ = page
    _inject_ui(tab)
    try:
        assert tab.run_js("return document.querySelector('#kw').style.outline") == ''
        _hover(tab, '#kw')
        st = _ui_state(tab)
        assert st['mounted'] and st['box'] == 'block'
        assert st['boxW'] and st['boxW'].endswith('px') and st['boxW'] != '0px'
        assert st['hud'] == 'block'
        # 稳定 id / name / placeholder 都列出来，还给一条祖先路径
        assert 'id' in st['keys'] and 'class' not in st['keys']
        assert '@name' in st['keys'] and '@placeholder' in st['keys']
        assert '路径' in st['text'] and 'form#login-form' in st['text']
        # 绝不改页面元素自己的样式（以前是备份/还原内联 outline）
        assert tab.run_js("return document.querySelector('#kw').style.outline") == ''
    finally:
        tab.run_js('window.__hbPickCleanup && window.__hbPickCleanup(); return 1;')


def test_pick_wheel_walks_ancestors_and_click_picks_pinned(page):
    """滚轮向上逐级选父元素，向下回到子元素；此时点击落在滚轮钉住的元素上。"""
    tab, _ = page
    token = _inject_ui(tab)
    try:
        _hover(tab, 'li.item .price')
        # 祖先链：body > ul.list > li.item > span.price
        _wheel(tab, -120, 'li.item .price')
        assert 'li.item' in _ui_state(tab)['text']
        _wheel(tab, -120, 'li.item .price')
        st = _ui_state(tab)
        assert 'ul.list' in st['text'] and '第 2/' in st['text']
        # 向下回到 li：链没有在滚轮向上时被重置
        _wheel(tab, 120, 'li.item .price')
        assert 'li.item' in _ui_state(tab)['text']
        tab.run_js("document.querySelector('li.item .price').click(); return 1;")
        time.sleep(0.2)
        res = tab.run_js('return window.__hbPick')
        assert res and not res.get('cancelled')
        assert res.get('tag') == 'li'
        assert tab.run_js(
            "return document.querySelector('li.item').getAttribute('data-hb-pick')") == token
    finally:
        tab.run_js('window.__hbPickCleanup && window.__hbPickCleanup(); return 1;')
        tab.run_js("document.querySelectorAll('[data-hb-pick]').forEach("
                   "function (n) { n.removeAttribute('data-hb-pick'); }); return 1;")


def test_pick_hud_hides_dynamic_id_and_class(page):
    """每次渲染都会变的 id/class（#app-17283 / .css-1x2y3z）不当作定位属性列出。"""
    tab, _ = page
    _inject_ui(tab)
    try:
        tab.run_js("""
          var d = document.createElement('div');
          d.id = 'app-17283';
          d.className = 'css-1x2y3z card';
          d.setAttribute('data-qa', 'tile');
          d.textContent = '卡片';
          d.style.cssText = 'position:fixed;left:10px;top:300px;width:120px;height:40px';
          document.body.appendChild(d);
          return 1;
        """)
        _hover(tab, '#app-17283')
        st = _ui_state(tab)
        assert 'class' in st['keys'] and any('.card' in v for v in st['vals'])
        assert '@data-qa' in st['keys']
        assert 'id' not in st['keys']                      # 动态 id 不单独列出
        assert '已忽略动态' in st['text']
        assert '#app-17283' in st['text'] and '.css-1x2y3z' in st['text']   # 只折叠成提示
    finally:
        tab.run_js('window.__hbPickCleanup && window.__hbPickCleanup(); return 1;')
        tab.run_js("var d = document.getElementById('app-17283');"
                   "if (d) d.remove(); return 1;")


def test_pick_two_clicks_show_progress(page):
    """pick parent 模式：点掉第一个元素后，面板提示「已选 1/2」并恢复鼠标跟随。"""
    tab, _ = page
    _inject_ui(tab, clicks=2)
    try:
        _hover(tab, '#kw')
        tab.run_js("document.querySelector('#kw').click(); return 1;")
        time.sleep(0.2)
        st = _ui_state(tab)
        assert '已选 1/2' in st['text']
        assert st['locked'] == 'block'          # 已点中的 A 留蓝色虚线框
        assert 'li.item' not in st['text']
        # 第二个元素照样能点，点完才出结果
        _hover(tab, '.btn.primary')
        tab.run_js("document.querySelector('.btn.primary').click(); return 1;")
        time.sleep(0.2)
        res = tab.run_js('return window.__hbPick')
        assert res and [p['tag'] for p in res['picked']] == ['input', 'button']
    finally:
        tab.run_js('window.__hbPickCleanup && window.__hbPickCleanup(); return 1;')
        tab.run_js("document.querySelectorAll('[data-hb-pick]').forEach("
                   "function (n) { n.removeAttribute('data-hb-pick'); }); return 1;")


# ---------------------------------------------------------------- pick anchor（父 >> 子）

def test_pick_anchor_parent_then_child(page):
    """先点父、再点子：生成 `父 >> 子`，目标（子）存 @1。"""
    code, out, err = _run_pick(
        page,
        "document.querySelector('#login-form').click();"
        "document.querySelector('#kw').click(); return 1;",
        extra=('--json',), after=('anchor',))
    assert code == 0, (out, err)
    data = json.loads(out)
    assert data['target']['id'] == 'kw'
    assert data['anchor']['id'] == 'login-form'
    assert data['ref'] == '@1' and data['scoped'] is True
    cmds = [c for r in data['locators'] for c in r['commands']]
    assert any('#' in c and '>>' in c and '#kw' in c for c in cmds)
    assert '请依次点击两个元素（一个父节点' in err
    # 生成的定位命令真的能跑：find 出来就是那个子元素
    r = subprocess.run([sys.executable, '-m', 'happybrowser.cli', '--port', str(page[1]),
                        '--json'] + shlex.split(cmds[0]), check=False,
                       capture_output=True, text=True, encoding='utf-8')
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)[0]['id'] == 'kw'


def test_pick_anchor_child_then_parent(page):
    """反过来点（先子后父）也能识别父子关系，定位仍然落到子元素。"""
    code, out, err = _run_pick(
        page,
        "document.querySelector('#kw').click();"
        "document.querySelector('#login-form').click(); return 1;",
        extra=('--json',), after=('--anchor',))
    assert code == 0, (out, err)
    data = json.loads(out)
    assert data['anchor']['id'] == 'login-form' and data['target']['id'] == 'kw'
    assert any('>> #kw' in c for r in data['locators'] for c in r['commands'])


def test_pick_anchor_requires_containment(page):
    """两个元素没有包含关系（兄弟）→ 明确报错，不生成 父 >> 子。"""
    code, out, err = _run_pick(
        page,
        "document.querySelector('#kw').click();"
        "document.querySelector('.btn.primary').click(); return 1;",
        extra=('--json',), after=('anchor',))
    assert code != 0
    assert '没有包含关系' in err


def test_locator_best_with_scope(page):
    """locator.js：给定父节点（scope）时只在它内部算唯一/序号。"""
    tab, _ = page
    tab.run_js(picker._locator_source())
    r = json.loads(tab.run_js("""
      var wrap = document.createElement('div');
      wrap.id = 'scope-test';
      wrap.innerHTML = '<div class="dup"><span class="cell">X</span></div>' +
                       '<div class="dup"><span class="cell">X</span></div>';
      document.body.appendChild(wrap);
      var dup = wrap.firstChild;
      var cell = dup.querySelector('.cell');
      var L = window.HbLocator;
      var full = L.best(cell);                                  // 整页：两个完全一样的 .cell
      var scoped = L.best(cell, {scope: dup});                  // 父节点里只有它一个
      var wide = L.best(cell, {scope: wrap});                   // 父节点里仍有两个 → 序号
      var outside = L.best(wrap.lastChild.querySelector('.cell'), {scope: dup});
      wrap.remove();
      return JSON.stringify({full: full, scoped: scoped, wide: wide, outside: outside});
    """))
    assert r['full']['kind'] in ('index', 'anchored')    # 整页同类太多：靠序号/父级锚点
    assert r['scoped']['kind'] == 'flat'                 # 父节点里唯一：不需要序号
    assert 'cell' in r['scoped']['dsl']
    assert r['wide']['kind'] == 'index'                  # 父节点里还有两个
    assert r['outside']['kind'] == 'none'                # 目标不在 scope 里
    assert '不在给定的父节点里' in r['outside']['reason']
