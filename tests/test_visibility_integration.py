# -*- coding: utf-8 -*-
"""A1 集成测试：真实 Chromium 里的 visible/attached 语义（本地 http 夹具）。

覆盖：自身 display:none、祖先隐藏、零宽/零高、opacity:0、第一个匹配隐藏第二个可见、
屏幕外但有布局、attached 对隐藏元素成功、wait selector 与 click --expect 结果一致、
--retry 后 attempts 正确、超时报错包含 expect/次数/timeout。
"""
import http.server
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from happybrowser import Browser, Options

try:
    from happybrowser._core.launcher import get_chromium_path  # noqa: F401 探测浏览器可用性
    HAS_BROWSER = True
except Exception:
    HAS_BROWSER = False

pytestmark = pytest.mark.skipif(not HAS_BROWSER, reason='本机未找到 Chromium 系浏览器')

HTML = '''<!DOCTYPE html><html><head><title>hb-a1</title><style>
#offscreen {margin-top: 3000px;}
#opac {opacity: 0;}
</style></head><body>
<button id="noop">noop</button>
<button id="show-dlg" onclick="document.getElementById('dlg').style.display='block'">show</button>
<button id="slow" onclick="
  window.n = (window.n || 0) + 1;
  if (window.n >= 2) { var d = document.createElement('div'); d.id = 'later';
                       d.textContent = 'later'; document.body.appendChild(d); }">slow</button>
<div id="dlg" style="display:none">dlg</div>
<div id="hidden-wrap" style="display:none"><span id="inner">inner</span></div>
<div id="vh" style="visibility:hidden">vh</div>
<div id="vh-child" style="visibility:hidden"><span id="vh-ok" style="visibility:visible">ok</span></div>
<div id="zero" style="width:0;height:0;overflow:hidden">zero</div>
<div id="opac">opac</div>
<div id="opac-wrap" style="opacity:0"><span id="opac-child">opac child</span></div>
<div id="cv-wrap" style="content-visibility:hidden"><span id="cv-child">cv</span></div>
<div class="dup" style="display:none">first-hidden</div>
<div class="dup" id="dup-visible">second-visible</div>
<div id="offscreen">offscreen</div>
</body></html>'''


@pytest.fixture(scope='module')
def server(tmp_path_factory):
    d = tmp_path_factory.mktemp('hba1')
    (d / 'index.html').write_text(HTML, encoding='utf-8')

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(d), **kw)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{srv.server_address[1]}/index.html'
    srv.shutdown()


@pytest.fixture(scope='module')
def port(server):
    opts = Options()
    opts.auto_port = True
    opts.headless()
    b = Browser(opts)
    b.new_tab(server)
    p = int(b.address.split(':')[1])
    yield p
    try:
        b.quit()
    finally:
        state_dir = Path.home() / '.happybrowser'
        for f in list(state_dir.glob(f'state_{p}*.json')) + list(state_dir.glob(f'tasks_{p}*.json')):
            f.unlink(missing_ok=True)


def hb(port, *args, expect_fail=False):
    exe = Path(sys.executable).parent / 'hb.exe'
    r = subprocess.run([str(exe), '--port', str(port), *args], check=False,
                       capture_output=True, text=True, encoding='utf-8', timeout=120)
    if expect_fail:
        assert r.returncode != 0, f'{args} 应失败却成功：{r.stdout}'
    else:
        assert r.returncode == 0, f'{args} 失败：{r.stderr}'
    return r


@pytest.fixture(scope='module', autouse=True)
def _open(port, server):
    hb(port, 'open', server)


def _expect(port, locator, *, state=None, timeout='.4', expect_fail=False):
    args = ['--timeout', timeout, 'click', '#noop', '--expect', locator]
    if state:
        args += ['--expect-state', state]
    return hb(port, *args, expect_fail=expect_fail)


# ---------------------------------------------------------------- click --expect

def test_expect_hidden_dialog_is_not_success(port):
    hb(port, 'js', "document.getElementById('dlg').style.display='none'")
    r = _expect(port, '#dlg', expect_fail=True)
    assert '#dlg' in r.stderr and 'timeout=' in r.stderr and 'clicked 1 次' in r.stderr


def test_expect_attached_state_accepts_hidden(port):
    out = hb(port, '--timeout', '.4', 'click', '#noop', '--expect', '#dlg',
             '--expect-state', 'attached', '--json')
    data = json.loads(out.stdout)
    assert data['expect'] == '#dlg' and data['expect_state'] == 'attached'


def test_expect_ancestor_hidden(port):
    _expect(port, '#inner', expect_fail=True)          # 父元素 display:none
    _expect(port, '#inner', state='attached')


def test_expect_visibility_hidden(port):
    _expect(port, '#vh', expect_fail=True)
    _expect(port, '#vh', state='attached')
    _expect(port, '#vh-ok')                            # 子元素覆盖回 visible → 可见


def test_expect_zero_size(port):
    _expect(port, '#zero', expect_fail=True)
    _expect(port, '#zero', state='attached')


def test_expect_opacity_zero(port):
    _expect(port, '#opac', expect_fail=True)            # 自身 opacity:0
    _expect(port, '#opac-child', expect_fail=True)      # 祖先 opacity:0
    _expect(port, '#cv-child', expect_fail=True)        # 祖先 content-visibility:hidden
    _expect(port, '#cv-child', state='attached')


def test_expect_offscreen_is_visible(port):
    _expect(port, '#offscreen')


def test_expect_first_match_hidden_second_visible(port):
    out = hb(port, '--timeout', '.4', 'click', '#noop', '--expect', '.dup', '--json')
    assert json.loads(out.stdout)['expect'] == '.dup'
    # 引用顺序仍按 find（@1 是隐藏的那个，@2 是可见的那个），--expect 不会重排
    hb(port, 'find', '.dup', '--all')
    assert hb(port, 'text', '@1').stdout.strip() == 'first-hidden'
    assert hb(port, 'text', '@2').stdout.strip() == 'second-visible'


def test_expect_after_real_click(port):
    hb(port, '--timeout', '1', 'click', '#show-dlg', '--expect', '#dlg')
    # 现在 #dlg 已可见：wait selector 与 expect 判定一致
    hb(port, 'wait', 'selector', '#dlg', '--timeout', '1')


def test_expect_retry_attempts(port):
    out = hb(port, '--timeout', '.4', 'click', '#slow', '--expect', '#later',
             '--retry', '2', '--json')
    data = json.loads(out.stdout)
    assert data['attempts'] == 2 and data['expect'] == '#later'


def test_expect_retry_exhausted_message(port):
    r = hb(port, '--timeout', '.3', 'click', '#noop', '--expect', '#never',
           '--retry', '1', expect_fail=True)
    assert '#never' in r.stderr and 'clicked 2 次' in r.stderr and 'timeout=0.3s' in r.stderr


# ---------------------------------------------------------------- wait selector

def test_wait_selector_matches_expect_semantics(port):
    hb(port, 'js', "document.getElementById('dlg').style.display='block'")
    hb(port, 'wait', 'selector', '#dlg', '--timeout', '.4')          # 已可见
    hb(port, 'wait', 'selector', '#zero', '--timeout', '.3', expect_fail=True)
    hb(port, 'wait', 'selector', '#zero', '--state', 'attached', '--timeout', '.3')
    hb(port, 'wait', 'selector', '#opac', '--timeout', '.3', expect_fail=True)
    hb(port, 'wait', 'selector', '#offscreen', '--timeout', '.3')


def test_wait_selector_hidden(port):
    hb(port, 'wait', 'selector', '#zero', '--state', 'hidden', '--timeout', '.3')
    hb(port, 'wait', 'selector', '#opac', '--state', 'hidden', '--timeout', '.3')
    hb(port, 'js', "document.getElementById('dlg').style.display='none'")
    hb(port, 'wait', 'selector', '#dlg', '--state', 'hidden', '--timeout', '.3')
    hb(port, 'js', "document.getElementById('dlg').style.display='block'")
    hb(port, 'wait', 'selector', '#dlg', '--state', 'hidden', '--timeout', '.3',
       expect_fail=True)


def test_wait_selector_hidden_waits_for_transition(port):
    # 隐藏弹窗被 JS 改成可见后，hidden 必须继续等而不是立刻成功
    hb(port, 'js', "document.getElementById('zero').style.width='10px'")
    hb(port, 'js', "document.getElementById('zero').style.height='10px'")
    hb(port, 'wait', 'selector', '#zero', '--timeout', '.3')
    hb(port, 'js', "document.getElementById('zero').style.width='0px'")
    hb(port, 'js', "document.getElementById('zero').style.height='0px'")
    hb(port, 'wait', 'selector', '#zero', '--state', 'hidden', '--timeout', '.3')