# -*- coding: utf-8 -*-
"""hb pick 集成测试：真实 Chromium 里“点一下元素 → 多种定位写法”，每条都用 hb 复核过。

点选是阻塞的（等人点），所以 pick 跑在子进程里；本进程（同一个端口另开一条 CDP 连接）
负责把「人点的这一下」用元素 click() 模拟出来，然后回收 pick 的输出。

没装 Chromium 系浏览器时整模块跳过；临时实例 auto_port + headless，绝不碰 9222。
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from happybrowser import Browser, Options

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
