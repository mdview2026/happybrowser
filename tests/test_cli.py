# -*- coding: utf-8 -*-
"""hb CLI 集成测试：subprocess 调 .venv 里的 hb.exe，随机端口 headless 实例，绝不触碰 9222。
覆盖：无参显示帮助/open/find(@n 引用)/input/click/text/attr/js/shot/--json 前后位置/引用失效/explain。"""
import http.server
import json
import os
import socket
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

HTML = '''<!DOCTYPE html><html><head><title>hb-cli 测试页</title></head><body>
<input id="q" type="search" placeholder="输入">
<button id="go" onclick="document.getElementById('out').textContent='你好 '+document.getElementById('q').value">提交</button>
<button id="pop" onclick="window.open('frame.html','_blank')">弹窗</button>
<button id="dl" onclick="var a=document.createElement('a');a.href='/download.txt';a.download='download.txt';a.click()">下载</button>
<p id="out" data-flag="1"></p>
<a class="lnk" href="#a">A</a><a class="lnk" href="#b">B</a>
<div class="card" id="c1"><h3>Card A</h3><button class="buy">buy-A</button></div>
<div class="card" id="c2"><h3>Card B</h3><button class="buy">buy-B</button></div>
<div id="wrap"><ul id="list">
<li class="row" id="r1">1</li><li class="row" id="r2">2</li><li class="row" id="r3">3</li>
</ul></div>
<form id="f2" onsubmit="document.getElementById('out').textContent='submitted '+document.getElementById('q2').value;return false">
<input id="q2" name="kw2" placeholder="Second">
</form>
<select id="sel" name="city" onchange="document.getElementById('out').textContent='city '+this.value">
<option value="bj">北京</option><option value="sh">上海</option>
</select>
<div id="keys" tabindex="0" onkeydown="if(event.key==='ArrowDown')document.getElementById('out').textContent='moved'+(event.ctrlKey?' ctrl':'')"></div>
<div id="panel" class="layout css-1q2w3e active"><span id="deep" class="probe ng-star-inserted">深</span></div>
<iframe id="frm" src="frame.html" title="inner"></iframe>
<iframe id="xfrm" src="http://localhost:__PORT__/x.html" title="cross"></iframe>
</body></html>'''

FRAME_HTML = '''<!DOCTYPE html><html><body style="margin:0">
<button id="in-btn" onclick="parent.document.getElementById('out').textContent='frame click'">inner</button>
<iframe id="frm2" src="frame2.html" style="width:300px;height:80px"></iframe>
</body></html>'''

FRAME2_HTML = '<button id="in-btn2" onclick="top.document.getElementById(\'out\').textContent=\'frame2 click\'">deep</button>'
X_HTML = '<button id="x-btn" onclick="document.getElementById(\'x-out\').textContent=\'x clicked\'">x</button><p id="x-out"></p>'


@pytest.fixture(scope='module')
def server():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            route = self.path.split('?', 1)[0]
            text = {'/frame.html': FRAME_HTML, '/frame2.html': FRAME2_HTML, '/x.html': X_HTML}.get(route, HTML)
            body = (b'happybrowser-download' if route == '/download.txt' else
                    text.replace('__PORT__', str(self.server.server_address[1])).encode())
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8' if route == '/download.txt'
                             else 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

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
    b.new_tab(server)  # 保持 ≥1 个标签页
    p = int(b.address.split(':')[1])
    yield p
    try:
        b.quit()
    finally:
        state_dir = Path.home() / '.happybrowser'
        (state_dir / f'state_{p}.json').unlink(missing_ok=True)
        (state_dir / f'tasks_{p}.json').unlink(missing_ok=True)
        for f in state_dir.glob(f'state_{p}_task_*.json'):
            f.unlink(missing_ok=True)


def hb(port, *args, expect_fail=False):
    exe = Path(sys.executable).parent / 'hb.exe'
    r = subprocess.run([str(exe), '--port', str(port), *args], check=False,
                       capture_output=True, text=True, encoding='utf-8', timeout=60)
    if expect_fail:
        assert r.returncode != 0, f'{args} 应失败却成功：{r.stdout}'
    else:
        assert r.returncode == 0, f'{args} 失败：{r.stderr}'
    return r.stdout.strip()


def test_full_workflow(port, server):
    # open → find(--json 放子命令后) → 引用点击 → 定位符直连 input/click → text
    out = hb(port, 'open', server)
    assert 'hb-cli 测试页' in out
    refs = json.loads(hb(port, 'find', 'a && .lnk', '--json'))
    assert [r['ref'] for r in refs] == ['@1', '@2'] and refs[0]['text'] == 'A'
    hb(port, 'click', '@1')
    hb(port, 'input', '#q', '世界')
    hb(port, 'click', '#go')
    assert '你好 世界' in hb(port, 'text', '#out')
    assert hb(port, 'attr', '#q', 'type') == 'search'
    assert 'hb-cli 测试页' in hb(port, 'js', 'return document.title')


def test_click_popup_receipt_and_download(port, server, tmp_path):
    hb(port, 'open', server)
    main_id = json.loads(hb(port, 'url', '--json'))['url']
    result = json.loads(hb(port, 'click', '#pop', '--wait-popup', '--json'))
    assert result['clicked'] == '#pop' and len(result['popups']) == 1
    popup = result['popups'][0]
    assert popup['tab_id'] != result['tab_id'] and popup['url'].endswith('frame.html')
    assert result['dialog'] is None

    # 回执不会擅自切到新标签；用户明确 tab 后再 close。
    assert json.loads(hb(port, 'url', '--json'))['url'] == main_id
    hb(port, 'tab', popup['tab_id'])
    hb(port, 'close')
    hb(port, 'tab', result['tab_id'])

    out = json.loads(hb(port, 'download', '#dl', '--path', str(tmp_path),
                        '--rename', 'saved.txt', '--json'))
    assert out['state'] in ('completed', 'renamed') and out['name'] == 'saved.txt'
    saved = Path(out['path'])
    assert saved.is_file() and saved.read_bytes() == b'happybrowser-download'


def test_task_space_lifecycle(port, server):
    user = json.loads(hb(port, 'open', server, '--json'))
    first = json.loads(hb(port, '--task', 'job', 'open', server + '?one=1', '--json'))
    assert first['page'] == 'p1' and first['tab_id'] != user['tab_id']
    # 一次性 --task 不把默认会话切走，也没有导航用户原来的标签。
    assert json.loads(hb(port, 'url', '--json'))['url'] == server

    second = json.loads(hb(port, 'open', server + '?two=1', '--new', '--task', 'job', '--json'))
    assert second['page'] == 'p2'
    pages = json.loads(hb(port, '--task', 'job', 'pages', '--json'))
    assert [p['page'] for p in pages] == ['p1', 'p2']
    hb(port, '--task', 'job', 'tab', 'p1')
    assert json.loads(hb(port, '--task', 'job', 'url', '--json'))['url'].endswith('?one=1')

    adopted = json.loads(hb(port, '--task', 'job', 'adopt', user['tab_id'], '--json'))
    assert adopted['page'] == 'p3'
    hb(port, '--task', 'job', 'release', 'p3')       # 用户原标签只释放，不关
    hb(port, '--task', 'job', 'release', 'p1')
    all_tabs = json.loads(hb(port, '--task', 'job', 'tabs', '--json'))
    owned = {t['tab_id']: t['owned'] for t in all_tabs}
    assert owned[user['tab_id']] is False and owned[first['tab_id']] is False
    assert owned[second['tab_id']] is True

    hb(port, '--task', 'job', 'handoff', '请人工登录')
    hb(port, '--task', 'job', 'url', expect_fail=True)  # handoff 后普通命令被拒绝
    assert json.loads(hb(port, 'url', '--json'))['url'] == server  # 默认会话不受阻塞
    shown = json.loads(hb(port, '--task', 'job', 'task', 'show', '--json'))
    assert shown['status'] == 'handoff'
    hb(port, '--task', 'job', 'takeover')
    assert json.loads(hb(port, '--task', 'job', 'url', '--json'))['url'].endswith('?two=1')

    fourth = json.loads(hb(port, '--task', 'job', 'open', server + '?four=1', '--new', '--json'))
    assert fourth['page'] == 'p4'                     # release 后也不复用 p1/p3
    done = json.loads(hb(port, '--task', 'job', 'finish', '--keep', 'p2', '--json'))
    assert [p['tab_id'] for p in done['closed']] == [fourth['tab_id']]
    assert [p['tab_id'] for p in done['kept']] == [second['tab_id']]
    remaining = json.loads(hb(port, 'tabs', '--json'))
    remaining_ids = {t['tab_id'] for t in remaining}
    assert fourth['tab_id'] not in remaining_ids
    assert {user['tab_id'], first['tab_id'], second['tab_id']} <= remaining_ids
    assert json.loads(hb(port, 'task', 'list', '--json')) == []

    # task use 才是 sticky 默认空间；task default 返回兼容的旧会话。
    hb(port, 'task', 'use', 'sticky')
    assert json.loads(hb(port, 'task', 'show', '--json'))['task'] == 'sticky'
    hb(port, 'task', 'default')
    assert json.loads(hb(port, 'task', 'show', '--json'))['task'] is None


def test_finish_never_closes_last_browser_tab(port, server):
    hb(port, 'open', server)
    browser = Browser.attach(port)
    ids = list(browser.tab_ids)
    if len(ids) > 1:
        browser.close_tabs(ids[1:])            # 保留 latest_tab 指向的第一个
    assert len(browser.tab_ids) == 1
    hb(port, '--task', 'last-one', 'adopt')
    out = json.loads(hb(port, '--task', 'last-one', 'finish', '--json'))
    assert out['closed'] == [] and out['kept'][0]['reason'] == 'last_tab'
    assert browser.is_alive and len(browser.tab_ids) == 1
    hb(port, 'url')                            # 默认会话仍可继续接管同一浏览器


def test_snapshot_refs_subtree_and_frame(port, server):
    """snapshot 读懂页面；可操作节点直接复用 @n，子树/Frame 都可聚焦。"""
    hb(port, 'open', server)
    data = json.loads(hb(port, 'snapshot', '--json'))
    assert data['count'] > 0 and data['url'] == server
    submit = next(n for n in data['nodes'] if n['role'] == 'button' and n['name'] == '提交')
    assert submit['ref'].startswith('@') and data['refs'] > 0
    hb(port, 'click', submit['ref'])
    assert hb(port, 'text', '#out') == '你好'  # hb() 会 strip 输出末尾空格

    # 只看第二张卡片：不把第一张卡片的按钮混进来。
    card = json.loads(hb(port, 'snapshot', '#c2', '--json'))
    names = [n.get('name') for n in card['nodes']]
    assert 'buy-B' in names and 'buy-A' not in names
    assert 'StaticText' in {n['role'] for n in card['nodes']}
    human = hb(port, 'snapshot', '#c2')
    assert '@1' in human and 'button "buy-B"' in human

    # iframe 引用复活后也会转成 Frame，读取内部文档而不是只看宿主元素。
    tab = Browser.attach(port).latest_tab
    tab.ele('#frm').wait.doc_loaded()
    hb(port, 'find', '#frm')
    frame = json.loads(hb(port, 'snapshot', '@1', '--json'))
    inner = next(n for n in frame['nodes'] if n['role'] == 'button' and n.get('name') == 'inner')
    hb(port, 'click', inner['ref'])             # Frame 内节点的 @n 也能直接操作
    assert hb(port, 'text', '#out') == 'frame click'

    limited = json.loads(hb(port, 'snapshot', '--max', '1', '--json'))
    assert limited['count'] == 1 and limited['truncated'] is True
    hb(port, 'snapshot', '--max', '0', expect_fail=True)


def test_wait_url_selector_load_and_js(port, server):
    hb(port, 'open', server)
    assert server in hb(port, 'wait', 'url', 'index.html')
    hb(port, 'wait', 'url', server, '--exact')
    hb(port, 'wait', 'url', 'not-this-url', '--exclude')
    hb(port, 'wait', 'load')
    assert json.loads(hb(port, 'wait', 'load', 'interactive', '--json'))['state'] == 'interactive'

    # 异步插入元素：默认等 visible，命中后顺便缓存为 @1。
    hb(port, 'js', "setTimeout(function(){var p=document.createElement('p');"
                   "p.id='later';p.textContent='到了';document.body.appendChild(p)},80);return true")
    out = json.loads(hb(port, '--timeout', '3', 'wait', 'selector', '#later', '--json'))
    assert out['state'] == 'visible' and out['ref'] == '@1'
    assert hb(port, 'text', '@1') == '到了'
    hb(port, 'wait', 'selector', '#later', '--state', 'attached')

    hb(port, 'js', "document.getElementById('later').style.display='none';return true")
    hb(port, 'wait', 'selector', '#later', '--state', 'hidden')
    hb(port, 'js', "setTimeout(function(){document.getElementById('later').remove()},50);return true")
    hb(port, '--timeout', '3', 'wait', 'selector', '#later', '--state', 'detached')
    hb(port, 'find', '#q')
    hb(port, 'js', "document.getElementById('q').remove();return true")
    hb(port, 'wait', 'selector', '@1', '--state', 'detached')  # 已失效引用也算 detached

    hb(port, 'js', "window.__waitFlag=false;setTimeout(function(){window.__waitFlag='ready'},80);return true")
    out = json.loads(hb(port, '--timeout', '3', 'wait', 'js', 'return window.__waitFlag', '--json'))
    assert out['result'] == 'ready'
    # JS 的 {} / [] 都是真值，不能被 Python 的假值规则误判成超时。
    assert json.loads(hb(port, 'wait', 'js', 'return ({})', '--json'))['result'] == {}
    hb(port, '--timeout', '.02', 'wait', 'url', 'never-match', expect_fail=True)


def test_dialog_inspect_accept_dismiss_and_next(port, server):
    hb(port, 'open', server)
    assert json.loads(hb(port, 'dialog', '--json')) == {'open': False}
    # 模态对话框会阻塞“新进程”的 Page.enable；在同一个 -e/脚本/shell 连接里处理。
    out = hb(port, '-e', "js \"setTimeout(function(){alert('注意')},50);return true\"",
             '-e', 'dialog --accept --json').splitlines()
    out = json.loads(out[-1])
    assert out['message'] == '注意' and out['action'] == 'accept'
    assert json.loads(hb(port, 'dialog', '--json')) == {'open': False}

    out = hb(port, '-e', "js \"setTimeout(function(){confirm('继续吗')},50);return true\"",
             '-e', 'dialog --dismiss --json').splitlines()
    out = json.loads(out[-1])
    assert out['message'] == '继续吗' and out['action'] == 'dismiss'

    # --next 用于“下一条 click/js 会触发弹窗”的脚本，不必另起进程抢事件。
    hb(port, '-e', 'dialog --accept --next', '-e', "js \"alert('下一个');return true\"")
    assert json.loads(hb(port, 'dialog', '--json')) == {'open': False}


def test_ref_invalidation_on_navigation(port, server):
    hb(port, 'open', server)
    hb(port, 'find', '#q', '--json')
    hb(port, 'open', server + '?next=1')
    hb(port, 'text', '@1', expect_fail=True)  # 跳转后引用缓存被清，明确报错


def test_shot(port, server, tmp_path):
    hb(port, 'open', server)
    p = tmp_path / 's.png'
    out = hb(port, 'shot', str(p))
    assert str(p) in out and p.is_file() and p.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n'


def js(port, code):
    return json.loads(hb(port, 'js', code, '--json'))['result']


def outline(port, sel, i=0):
    return js(port, f'return document.querySelectorAll("{sel}")[{i}].style.outline')


def test_hl_and_nohl(port, server):
    hb(port, 'open', server)
    hb(port, 'find', 'a && .lnk', '--json')
    # 无目标 → 高亮 find 缓存的全部引用
    out = json.loads(hb(port, 'hl', '--json'))
    assert out['count'] == 2 and [r['target'] for r in out['highlighted']] == ['@1', '@2']
    assert 'red' in outline(port, 'a')
    # 重复高亮不覆盖原状备份（颜色可换）
    hb(port, 'hl', '@1', '--color', 'blue')
    assert 'blue' in outline(port, 'a')
    # 单个取消：@1 还原，@2 仍亮着
    hb(port, 'nohl', '@1')
    assert outline(port, 'a') == ''
    assert 'red' in outline(port, 'a', 1)
    # 无目标取消：清光本页剩余高亮（即使 find 缓存已换代）
    hb(port, 'find', '#q')
    assert json.loads(hb(port, 'nohl', '--json'))['cleared'] == 1
    assert outline(port, 'a', 1) == ''
    assert json.loads(hb(port, 'nohl', '--json'))['cleared'] == 0  # 再清一次是空操作


def test_hl_restores_original_outline(port, server):
    hb(port, 'open', server)
    probe = ('const s = document.querySelector("#q").style; '
             'return [s.outlineWidth, s.outlineStyle, s.outlineColor].join("|")')
    js(port, 'document.querySelector("#q").style.outline = "1px solid green";')
    before = js(port, probe)
    hb(port, 'hl', '#q', '--color', 'blue')
    assert js(port, probe) == '2px|solid|blue'
    hb(port, 'nohl', '#q')
    assert js(port, probe) == before  # 还原到页面原有的内联 outline


def test_hl_all_and_errors(port, server):
    hb(port, 'open', server)
    out = json.loads(hb(port, 'hl', 'a', '--all', '--json'))
    assert out['count'] == 2 and out['highlighted'][1]['target'] == 'a#2'
    hb(port, 'nohl')  # 不带 --all 的定位符只取首个
    assert json.loads(hb(port, 'hl', 'a', '--json'))['count'] == 1
    hb(port, 'nohl')
    hb(port, 'hl', '#nope', expect_fail=True)  # 未找到 → 错误退出
    assert json.loads(hb(port, 'nohl', '--json'))['cleared'] == 0  # 无高亮时不报错


def test_parents_chain(port, server):
    """hb parents：只报 tag / 稳定 id / 稳定 class；省略目标 = @1。"""
    hb(port, 'open', server)
    hb(port, 'find', '#deep')
    out = json.loads(hb(port, 'parents', '--json'))
    # 自身 → div#panel（css-1q2w3e / active 是动态/状态类，滤掉）→ body → html
    assert [n['level'] for n in out] == [0, 1, 2, 3]
    assert [n['tag'] for n in out] == ['span', 'div', 'body', 'html']
    assert out[0] == {'level': 0, 'tag': 'span', 'id': 'deep',
                      'classes': ['probe'], 'selector': 'span#deep.probe'}
    assert out[1]['selector'] == 'div#panel.layout'
    assert out[2]['selector'] == 'body' and out[3]['selector'] == 'html'
    # 人读格式：首行是自身，之后 parent(1)…
    text = hb(port, 'parents', '#deep')
    assert text.splitlines()[0].startswith('#deep') and 'span#deep.probe' in text
    assert 'parent(1)' in text and 'div#panel.layout' in text
    # 定位符目标同样可用；找不到时明确报错
    assert 'parent(1)' in hb(port, 'parents', 'span && .probe')
    hb(port, 'parents', '#nope', expect_fail=True)


def test_common_ancestor(port, server):
    """hb common：两个目标的最近共同父元素（结果存 @1，可继续 @1 >> …）。"""
    hb(port, 'open', server)
    out = json.loads(hb(port, 'common', 'h3 && owntext*="Card A"',
                        'button && text*=buy-A', '--json'))
    assert out['common']['selector'] == 'div#c1.card'
    assert out['up'] == {'a': 1, 'b': 1}
    assert out['a']['tag'] == 'h3' and out['b']['tag'] == 'button'
    assert hb(port, 'text', '@1 >> button && .buy') == 'buy-A'   # @1 = 共同父元素
    # a 包含 b → 共同祖先就是 a 本身（level 0）
    out = json.loads(hb(port, 'common', '#c1', 'button && text*=buy-A', '--json'))
    assert out['common']['selector'] == 'div#c1.card' and out['up'] == {'a': 0, 'b': 1}
    # 人读格式：common 行带距离说明
    text = hb(port, 'common', '#c2', 'button && text*=buy-B')
    assert 'common' in text and 'div#c2.card' in text and '距 b' in text
    hb(port, 'common', '#nope', '#q', expect_fail=True)


def test_bare_ref_and_variable_echo(port, server):
    """单行裸 @1 / 裸变量 = 回显（IPython 习惯），不用非得 echo ${x}。"""
    hb(port, 'open', server)
    hb(port, 'find', '#q')
    out = hb(port, '-e', 'let x = @1', '-e', 'x', '-e', '@1').splitlines()
    assert out[0] == '@1'                     # 变量回显
    assert out[1].startswith('@1  <input>') and "id='q'" in out[1]   # 引用回显
    # 裸引用链直接看：@1 parent
    assert hb(port, '-e', '@1 parent').startswith('@1 parent  <body>')


def _run_shell(port, args, stdin, timeout=90):
    """非 TTY 跑 hb shell（stdin 喂命令），返回 CompletedProcess。"""
    exe = Path(sys.executable).parent / 'hb.exe'
    return subprocess.run([str(exe), '--port', str(port), 'shell', *args], check=False,
                          input=stdin, capture_output=True, text=True, encoding='utf-8',
                          timeout=timeout, env={**os.environ, 'HB_NO_HISTORY': '1'})


def test_shell_task_switch_handoff_and_finish(port, server):
    commands = [
        'open ' + server + '?a=1',
        'find "#go"',
        'task use "shellB"',
        'open ' + server + '?b=1',
        'task use "shellA"',
        'text @1',                       # 切回来后，shellA 的引用仍在
        'pages',
        'handoff "请操作"',
        'url',                         # 被拒绝，但 shell 继续
        'takeover',
        'wait load complete',
        'url',
        'finish --keep-all',
        'task show',
        'exit',
        '',
    ]
    r = _run_shell(port, ['--task', 'shellA'], '\n'.join(commands))
    assert r.returncode == 0, r.stderr
    assert "已切换到任务空间 'shellB'" in r.stdout
    assert "已切换到任务空间 'shellA'" in r.stdout
    assert 'p1' in r.stdout and '提交' in r.stdout and '已取回任务' in r.stdout
    assert "已结束任务 'shellA'" in r.stdout and '默认（非任务空间）' in r.stdout
    assert '已 handoff 给人操作；请先 takeover' in r.stderr


def test_shell_preload_script(port, server, tmp_path):
    """hb shell flow.hb：同 ipython -i —— 先执行脚本（变量/@1 保留）再进交互。"""
    pre = tmp_path / 'flow.hb'
    pre.write_text(chr(10).join([f'open {server}', 'let who = "${1}"', 'find "#q"', '']),
                   encoding='utf-8')
    r = _run_shell(port, [str(pre), '张三'], chr(10).join(['vars', '@1', 'who', 'exit', '']))
    assert r.returncode == 0, r.stderr
    assert '已预加载 flow.hb' in r.stdout
    assert "who = '张三'" in r.stdout and 'argc = 1' in r.stdout
    assert '@1  <input>' in r.stdout          # 预加载里的 find 结果还在
    assert '张三' in r.stdout.split('vars')[-1]   # 交互里继续用变量


def test_shell_preload_stops_on_error(port, server, tmp_path):
    """预加载中途出错：停下来、照样进 shell，出错前的变量保留，失败计数不带走。"""
    pre = tmp_path / 'bad.hb'
    pre.write_text(chr(10).join([f'open {server}', 'let ok = "先执行的"', 'let x = nope',
                                 'let y = "没执行"', '']), encoding='utf-8')
    r = _run_shell(port, [str(pre)], chr(10).join(['vars', 'exit', '']))
    assert r.returncode == 0, r.stderr
    assert '中途出错' in r.stderr and '变量未定义' in r.stderr
    assert "ok = '先执行的'" in r.stdout
    assert '没执行' not in r.stdout


def test_no_args_shows_help():
    exe = Path(sys.executable).parent / 'hb.exe'
    r = subprocess.run([str(exe)], check=False, capture_output=True, text=True,
                       encoding='utf-8', timeout=60)
    assert r.returncode == 0, r.stderr
    assert 'usage: hb' in r.stdout and 'explain' in r.stdout and r.stderr == ''


def test_targeted_help_without_browser():
    exe = Path(sys.executable).parent / 'hb.exe'
    r = subprocess.run([str(exe), 'help', 'wait'], check=False, capture_output=True, text=True,
                       encoding='utf-8', timeout=60)
    assert r.returncode == 0 and 'usage: hb wait' in r.stdout
    assert 'selector' in r.stdout and r.stderr == ''
    r = subprocess.run([str(exe), 'help', 'not-a-command'], check=False, capture_output=True, text=True,
                       encoding='utf-8', timeout=60)
    assert r.returncode != 0 and '未知子命令' in r.stderr


def test_explain_without_browser():
    exe = Path(sys.executable).parent / 'hb.exe'
    r = subprocess.run([str(exe), 'explain', '#q && @placeholder'], check=False,
                       capture_output=True, text=True, encoding='utf-8', timeout=60)
    assert r.returncode == 0
    assert 'pure-xpath' in r.stdout and '@placeholder' in r.stdout


# ----------------------------------------------------------------press / select / iframe 引用链

def test_press(port, server):
    """press 发真实按键事件：Enter 触发表单隐式提交，修饰键组合能到页面监听。"""
    hb(port, 'open', server)
    hb(port, 'find', '#q2')
    hb(port, 'input', '@1', 'abc')
    hb(port, 'press', '@1', 'Enter')                 # 表单只有一个文本框 → 隐式提交 → onsubmit
    assert hb(port, 'text', '#out') == 'submitted abc'
    hb(port, 'press', '#keys', 'ArrowDown')          # 定位符直连；页面 keydown 监听收到方向键
    assert hb(port, 'text', '#out') == 'moved'
    hb(port, 'press', '#keys', 'ctrl+ArrowDown')
    assert hb(port, 'text', '#out') == 'moved ctrl'
    assert json.loads(hb(port, 'press', 'body', 'Tab', '--json')) == {'pressed': 'Tab', 'target': 'body'}
    hb(port, 'press', '#keys', 'ctrlx+a', expect_fail=True)   # 未知修饰键
    hb(port, 'select', '#q2', '上海', expect_fail=True)       # select 只能用于 <select>


def test_select(port, server):
    hb(port, 'open', server)
    hb(port, 'find', '#sel')
    assert hb(port, 'select', '@1', '上海') == '上海'         # 默认按选项文本
    assert hb(port, 'text', '#out') == 'city sh'
    hb(port, 'select', '#sel', '1', '--by', 'index')          # 序号 1 起
    assert hb(port, 'text', '#out') == 'city bj'
    hb(port, 'select', '#sel', 'sh', '--by', 'value')
    assert hb(port, 'text', '#out') == 'city sh'
    hb(port, '--timeout', '1', 'select', '#sel', '不存在', expect_fail=True)   # 找不到选项要等满超时


def test_ref_chain_enters_iframes(port, server):
    """@1 >> … 能进 iframe：同域、嵌套同域、以及跨域（OOPIF，localhost ≠ 127.0.0.1）。"""
    hb(port, 'open', server)
    tab = Browser.attach(port).latest_tab
    tab.ele('#frm').wait.doc_loaded()
    tab.ele('#xfrm').wait.doc_loaded()
    hb(port, 'find', '#frm')
    hb(port, 'click', '@1 >> #in-btn')
    assert hb(port, 'text', '#out') == 'frame click'
    hb(port, 'find', '#frm')
    hb(port, 'find', '@1 >> #frm2')                  # 进一层再找里层的 iframe
    hb(port, 'click', '@1 >> #in-btn2')
    assert hb(port, 'text', '#out') == 'frame2 click'
    hb(port, 'find', '#xfrm')
    hb(port, 'click', '@1 >> #x-btn')                # 跨域 frame
    assert hb(port, 'find', '@1 >> #x-out') and hb(port, 'text', '@1') == 'x clicked'


def test_ref_chain_enters_oopif():
    """真·跨进程 iframe（跨站 + 开着站点隔离）：引用复活后包装成 Frame，@1 >> … 走 frame 自己的 target。

    hb 默认启动参数关了站点隔离，所以这里单独起一只不关的；127.0.0.2 与 127.0.0.1 是不同的站。
    """
    top = '<iframe id="x" style="width:200px;height:60px" src="http://127.0.0.2:__PORT__/x.html"></iframe>'
    x = '<button id="x-btn" onclick="document.getElementById(\'o\').textContent=\'oopif-ok\'">x</button><p id="o"></p>'

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = (top if self.path.startswith('/top') else x).replace('__PORT__', str(self.server.server_address[1])).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(('0.0.0.0', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{srv.server_address[1]}/top.html'
    opts = Options()
    opts.auto_port = True
    opts.set_argument('--headless=new')
    opts.set_argument('--no-sandbox')
    opts.remove_argument('--disable-site-isolation-trials')
    b = Browser(opts)
    b.new_tab('about:blank')
    port = int(b.address.split(':')[1])
    try:
        hb(port, 'open', url)
        assert b.latest_tab.ele('#x')._is_diff_domain is True      # 确认真的是跨进程 frame
        hb(port, 'find', '#x')
        frame = json.loads(hb(port, 'snapshot', '@1', '--json'))
        inner = next(n for n in frame['nodes'] if n['role'] == 'button' and n.get('name') == 'x')
        hb(port, 'click', inner['ref'])
        hb(port, 'find', '#x')                  # snapshot 会换代 @n，重新取 iframe 引用
        hb(port, 'click', '@1 >> #x-btn')       # 原有引用链入口也回归一次
        hb(port, 'find', '@1 >> #o')
        assert hb(port, 'text', '@1') == 'oopif-ok'
    finally:
        try:
            b.quit()          # 进程里持有跨进程 Frame 对象时也要能干净退出（Frame._stop_messenger 不再打断 quit）
        finally:
            (Path.home() / '.happybrowser' / f'state_{port}.json').unlink(missing_ok=True)
            srv.shutdown()


# ----------------------------------------------------------------.hb 脚本

def hb_raw(*args, stdin=None):
    exe = Path(sys.executable).parent / 'hb.exe'
    return subprocess.run([str(exe), *map(str, args)], input=stdin, check=False,
                          capture_output=True, text=True, encoding='utf-8', timeout=120)


def test_run_script(port, server, tmp_path):
    """一个进程跑完全部行：open→find→let→input @n→click→text→echo，引用在脚本内共享。"""
    p = tmp_path / 'flow.hb'
    p.write_text(
        f'#! hb --port {port}\n'
        f'open {server}\n'
        'find "#q"\n'
        'let kw = "世界"\n'
        'input @1 "${kw}"\n'
        'click "#go"\n'
        'text "#out"\n'
        'echo done\n', encoding='utf-8')
    r = hb_raw('run', p)
    assert r.returncode == 0, r.stderr
    assert "已输入 → '世界'" in r.stdout
    assert '你好 世界' in r.stdout
    assert r.stdout.strip().endswith('done')


def test_run_script_shorthand(port, server, tmp_path):
    """hb xxx.hb 等价 hb run xxx.hb；行内 --json 只影响本行。"""
    p = tmp_path / 'q.hb'
    p.write_text(f'open {server}\nfind "a && .lnk" --json\n', encoding='utf-8')
    r = hb_raw('--port', port, p)
    assert r.returncode == 0, r.stderr
    rows = [json.loads(line) for line in r.stdout.splitlines() if line.startswith('[')]
    assert rows and [x['ref'] for x in rows[0]] == ['@1', '@2']


def test_run_script_stops_on_error(port, server, tmp_path):
    p = tmp_path / 'bad.hb'
    p.write_text(f'#! --timeout 0.2\nopen {server}\ntext "#nope"\necho after\n', encoding='utf-8')
    r = hb_raw('--port', port, p)
    assert r.returncode != 0 and 'after' not in r.stdout
    assert '第 3 行' in r.stderr
    r = hb_raw('--port', port, p, '-c')  # --continue：继续跑完，结尾汇总
    assert r.returncode != 0 and 'after' in r.stdout
    assert '1 条命令失败' in r.stderr


def test_eval_code_argument(port, server):
    """hb -e "<多行代码>"：不落盘直接执行，整个流程一个进程。"""
    code = '\n'.join([
        f'open {server}',
        'find "#q"',
        'let kw = "世界"',
        'input @1 "${kw}"',
        'click "#go"',
        'text "#out"',
    ])
    r = hb_raw('--port', port, '-e', code)
    assert r.returncode == 0, r.stderr
    assert '你好 世界' in r.stdout


def test_eval_repeated_segments(port, server):
    """可重复 -e 依次拼接（cmd.exe 不方便传换行时的退化写法）；代码里的 .hb 不当文件。"""
    r = hb_raw('--port', port,
               '-e', f'open {server}', '-e', 'find "#q"',
               '-e', 'attr @1 "id"', '-e', 'echo see flow.hb')
    assert r.returncode == 0, r.stderr
    lines = [ln.strip() for ln in r.stdout.splitlines()]
    assert 'q' in lines and lines[-1] == 'see flow.hb'


def test_eval_json(port, server):
    r = hb_raw('--port', port, '--json', '-e', f'open {server}\nfind "#q"')
    assert r.returncode == 0, r.stderr
    opened, found = [json.loads(ln) for ln in r.stdout.strip().splitlines()]
    assert opened['url'].startswith('http') and found[0]['tag'] == 'input'


def test_eval_rejects_subcommand(port, server):
    r = hb_raw('--port', port, '-e', f'open {server}', 'url')
    assert r.returncode != 0 and '-e 不能和子命令' in r.stderr


def test_eval_syntax_error_needs_no_browser():
    r = hb_raw('-e', 'input @1 "未闭合')
    assert r.returncode != 0 and '<-e>' in r.stderr and '第 1 行' in r.stderr


def test_run_script_js_fence(port, server, tmp_path):
    """```js 围栏块：多行原文（' " # ${} 全是字面，免引号），.hb 变量走 hb 对象；抛错报块内行号。"""
    p = tmp_path / 'fence.hb'
    p.write_text(f'#! hb --port {port}\n'
                 f'open {server}\n'
                 'let kw = "世界"\n'
                 'loop 2:\n'
                 '    ```js\n'
                 '    const q = document.querySelector(\'#q\');   // # \' " 都是字面\n'
                 '    const i = 7;\n'
                 '    q.value = `${i}` + hb.kw;              // ${i} 是 JS 模板串，.hb 的循环变量 i 不会插进来\n'
                 '    return q.value;\n'
                 '    ```\n'
                 'js "return document.querySelector(\'#q\').value"\n', encoding='utf-8')
    r = hb_raw('run', p)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split()[-3:] == ["'7世界'"] * 3   # open 的两行输出之后：两轮围栏块 + 单行 js
    # JS 抛异常：外层报开栏行号，内层报块内行号；默认即停
    p.write_text(f'open {server}\n'
                 '```js\n'
                 'const n = document.querySelectorAll(".nope").length;\n'
                 'if (n !== 1) throw new Error("count=" + n);\n'
                 '```\n'
                 'echo after\n', encoding='utf-8')
    r = hb_raw('--port', port, p)
    assert r.returncode == 1 and 'after' not in r.stdout
    assert '第 2 行' in r.stderr and 'js 块内第 2 行：Error: count=0' in r.stderr
    assert 'document.querySelectorAll' not in r.stderr   # 不回显整段脚本
    # -e 里同样能写围栏（真实换行）
    r = hb_raw('--port', port, '-e', f'open {server}\n```js\nreturn document.title\n```')
    assert r.returncode == 0, r.stderr
    assert 'hb-cli 测试页' in r.stdout


# ----------------------------------------------------------------无头模式

def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def kill_browser(port):
    try:
        Browser.attach(port).quit()   # 只接管，端口没浏览器时不会误启一只
    except Exception:
        pass
    (Path.home() / '.happybrowser' / f'state_{port}.json').unlink(missing_ok=True)


def test_cli_headless_launch(server):
    """--headless 在空端口上启动的实例必须真的是无头（整套参数生效 + 状态记住）。"""
    from happybrowser._core.options import HEADLESS_UA
    port = free_port()
    state = Path.home() / '.happybrowser' / f'state_{port}.json'
    try:
        r = hb_raw('--port', port, '--headless', 'open', server)
        assert r.returncode == 0, r.stderr
        assert json.loads(state.read_text(encoding='utf-8'))['headless'] is True
        ua = json.loads(hb_raw('--port', port, '--json', 'js', 'return navigator.userAgent').stdout)['result']
        assert ua == HEADLESS_UA   # Options.headless() 的参数集（含 --headless=new）已应用
        # 后续命令不必重复 --headless，能稳稳接回同一个无头实例
        assert hb_raw('--port', port, 'text', '#q').returncode == 0
    finally:
        kill_browser(port)


def test_cli_headless_switches_when_port_headed(port, server):
    """端口上是有头实例时，--headless 自动换端口起无头并把选择记进 state。"""
    state = Path.home() / '.happybrowser' / f'state_{port}.json'
    saved = state.read_text(encoding='utf-8') if state.exists() else None
    new_port = None
    try:
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({'headless': False, 'browser_id': 'stale'}), encoding='utf-8')
        r = hb_raw('--port', port, '--headless', 'open', server)
        assert r.returncode == 0, r.stderr
        assert '改用' in r.stderr
        new_port = json.loads(state.read_text(encoding='utf-8'))['headless_port']
        assert new_port != port
        # 第二次 --headless 直接复用记住的无头端口，不再切换/提示
        r2 = hb_raw('--port', port, '--headless', 'url')
        assert r2.returncode == 0, r2.stderr
        assert '改用' not in r2.stderr and server in r2.stdout
        new_state = json.loads((Path.home() / '.happybrowser' / f'state_{new_port}.json')
                               .read_text(encoding='utf-8'))
        assert new_state['headless'] is True and new_state['headless_port'] == new_port
    finally:
        if new_port:
            kill_browser(new_port)
        if saved is None:
            state.unlink(missing_ok=True)
        else:
            state.write_text(saved, encoding='utf-8')


def test_cli_headless_existing_never_launches(port, server):
    """--existing --headless：确认不了无头就不接管，更不会启动。"""
    state = Path.home() / '.happybrowser' / f'state_{port}.json'
    saved = state.read_text(encoding='utf-8') if state.exists() else None
    try:
        state.unlink(missing_ok=True)   # fixture 的 UA 被改写，清掉状态后无法确认无头
        r = hb_raw('--port', port, '--headless', '--existing', 'url')
        assert r.returncode != 0
        assert '只接管' in r.stderr
    finally:
        if saved is not None:
            state.write_text(saved, encoding='utf-8')


def test_hbh_bat_launches_headless():
    """仓库根 hbh.bat == hb --headless：透传参数并以无头模式启动。"""
    root = Path(__file__).resolve().parent.parent
    assert (root / 'hbh.bat').is_file()
    port = free_port()
    try:
        r = subprocess.run(['cmd', '/c', 'hbh.bat', '--port', str(port), 'open', 'about:blank'],
                           check=False, cwd=root, capture_output=True, text=True,
                           encoding='utf-8', timeout=120)
        assert r.returncode == 0, r.stderr
        state = Path.home() / '.happybrowser' / f'state_{port}.json'
        assert json.loads(state.read_text(encoding='utf-8'))['headless'] is True
    finally:
        kill_browser(port)


def test_hbh_bat_propagates_exit_code():
    """脚本失败必须从 bat 透传出非 0（否则批量测试会全部误报通过）。"""
    root = Path(__file__).resolve().parent.parent
    r = subprocess.run(['cmd', '/c', 'hbh.bat', '-e', 'input @1 "未闭合'],
                       check=False, cwd=root, capture_output=True, text=True,
                       encoding='utf-8', timeout=120)
    assert r.returncode == 1, r.stderr
    assert '第 1 行' in r.stderr


def test_script_header_headless(server, tmp_path):
    """#! --headless 在脚本模式同样生效。"""
    from happybrowser._core.options import HEADLESS_UA
    port = free_port()
    script = tmp_path / 'headless.hb'
    script.write_text(f'#! --port {port} --headless\n'
                      f'open {server}\n'
                      'js "return navigator.userAgent"\n', encoding='utf-8')
    try:
        r = hb_raw('run', script)
        assert r.returncode == 0, r.stderr
        assert HEADLESS_UA in r.stdout
    finally:
        kill_browser(port)


def test_run_script_cli_flags_beat_header(port, server, tmp_path):
    """命令行显式给的 --port 覆盖 #! 头行（脚本可复用到任意端口）。"""
    p = tmp_path / 'precedence.hb'
    p.write_text(f'#! --port 1 --timeout 0.1\nopen {server}\nurl\n', encoding='utf-8')
    r = hb_raw('--port', port, p)
    assert r.returncode == 0, r.stderr
    assert server in r.stdout


def test_run_script_from_stdin(port, server):
    r = hb_raw('run', '-', '--port', port, stdin=f'open {server}\nurl\n')
    assert r.returncode == 0, r.stderr
    assert server in r.stdout


def test_run_script_syntax_error_needs_no_browser(tmp_path):
    p = tmp_path / 'broken.hb'
    p.write_text('input @1 "未闭合\n', encoding='utf-8')
    r = hb_raw('run', p)
    assert r.returncode != 0 and '第 1 行' in r.stderr


def test_find_all_index_and_ref_chain(port, server):
    hb(port, 'open', server)
    refs = json.loads(hb(port, 'find', '.card', '--all', '--json'))
    assert [r['ref'] for r in refs] == ['@1', '@2']
    assert refs[0]['text'].startswith('Card A') and refs[1]['text'].startswith('Card B')

    # --index 只缓存选中的那一个，并重新编号为 @1；负数从末尾算
    one = json.loads(hb(port, 'find', '.card', '--index', '2', '--json'))
    assert len(one) == 1 and one[0]['ref'] == '@1' and one[0]['text'].startswith('Card B')
    last = json.loads(hb(port, 'find', '.card', '--index', '-1', '--json'))
    assert last[0]['text'].startswith('Card B')
    hb(port, 'find', '.card', '--index', '9', expect_fail=True)
    hb(port, 'find', '.card', '--index', '0', expect_fail=True)
    hb(port, 'find', '.card', '--index', '2', '--all', expect_fail=True)

    # @n 后面继续匹配：>> 后代 / > 直接子元素 / 多级串联
    hb(port, 'find', '.card', '--all', '--json')
    assert hb(port, 'text', '@1 >> .buy') == 'buy-A'
    assert hb(port, 'text', '@2 > h3') == 'Card B'
    assert hb(port, 'text', '@2 >> h3') == 'Card B'
    assert hb(port, 'text', '@2>>h3') == 'Card B'
    hb(port, 'click', '@1 >> .buy')
    assert hb(port, 'text', '@1 > h3') == 'Card A'
    hb(port, 'text', '@1 >> .nope', expect_fail=True)

    # find 也能在引用作用域里查找，并把结果重新编号
    hb(port, 'find', '.card', '--all', '--json')
    inner = json.loads(hb(port, 'find', '@2 >> .buy', '--json'))
    assert [r['text'] for r in inner] == ['buy-B']
    assert hb(port, 'text', '@1') == 'buy-B'
    single = json.loads(hb(port, 'find', '@1', '--json'))   # 纯引用同样适用
    assert single[0]['text'] == 'buy-B'


def test_at_attribute_locator_is_not_a_ref(port, server):
    # 以 @ 开头的 DSL 属性存在性定位符不能被当成 @n 引用
    hb(port, 'open', server)
    refs = json.loads(hb(port, 'find', '@data-flag', '--json'))
    assert [r['id'] for r in refs] == ['out']
    assert hb(port, 'attr', '@data-flag', 'id') == 'out'


def test_ref_axes(port, server):
    hb(port, 'open', server)
    rows = json.loads(hb(port, 'find', '.row', '--all', '--json'))
    assert [r['ref'] for r in rows] == ['@1', '@2', '@3']

    # 兄弟：next / prev，可带序号或定位符
    assert hb(port, 'text', '@1 next') == '2'
    assert hb(port, 'text', '@3 prev') == '2'
    assert hb(port, 'text', '@1 next(2)') == '3'
    assert hb(port, 'attr', '@3 prev(2)', 'id') == 'r1'
    assert hb(port, 'attr', '@1 next(.row)', 'id') == 'r2'

    # 父元素：parent / parent(层数)
    assert hb(port, 'attr', '@2 parent', 'id') == 'list'
    assert hb(port, 'attr', '@2 parent(2)', 'id') == 'wrap'

    # 轴之后继续接 >> / >，find 也支持
    inner = json.loads(hb(port, 'find', '@2 parent >> .row', '--json'))
    assert [r['id'] for r in inner] == ['r1', 'r2', 'r3']
    hb(port, 'find', '.row', '--all', '--json')
    assert hb(port, 'attr', '@1 parent > li', 'id') == 'r1'
    one = json.loads(hb(port, 'find', '@1 next', '--json'))
    assert one[0]['ref'] == '@1' and one[0]['text'] == '2'

    # 卡片兄弟（嵌套结构里换到兄弟再往下找）
    hb(port, 'find', '.card', '--all', '--json')
    assert hb(port, 'text', '@1 next >> h3') == 'Card B'
    assert hb(port, 'attr', '@2 prev', 'id') == 'c1'
    hb(port, 'hl', '@1 next >> h3', '--json')

    # 错误：未知轴 / 参数非法 / 越界
    hb(port, 'text', '@1 cousin', expect_fail=True)
    hb(port, 'text', '@1 parent(0)', expect_fail=True)
    hb(port, 'text', '@3 next', expect_fail=True)


def test_css_bypass_locator(port, server):
    """`css=<选择器>` 显式旁路：find/text/attr 直连，DSL 表达不了的组合符也能用。"""
    hb(port, 'open', server)
    refs = json.loads(hb(port, 'find', 'css=ul#list > li:nth-child(2)', '--json'))
    assert len(refs) == 1 and refs[0]['tag'] == 'li' and refs[0]['text'] == '2'
    assert hb(port, 'text', 'css=div#c2 > h3') == 'Card B'
    assert hb(port, 'attr', 'css=a.lnk:nth-of-type(2)', 'href').endswith('#b')
    # 引用链里也能用 css= 子定位符
    refs = json.loads(hb(port, 'find', '#wrap', '--json'))
    assert refs[0]['tag'] == 'div'
    assert hb(port, 'text', '@1 >> css=li.row:nth-child(3)') == '3'
    # 非法选择器给明确报错，不静默变成「按文本搜」
    r = hb_raw('--port', port, 'find', 'css=div[')
    assert r.returncode != 0 and 'not a valid selector' in r.stderr


def test_plain_locator_chain_head(port, server):
    """链头可以直接写定位符：`find '.card >> .buy'` 不必先 find 成 @n。

    多个链头取并集；css= 里的 `>` 仍然是 CSS 组合符；iframe 也能直接进。
    """
    hb(port, 'open', server)
    # 直接对子元素操作（不改 @n 缓存）
    assert hb(port, 'text', '.card >> .buy') == 'buy-A'          # 多个链头 → 取第一个
    assert hb(port, 'text', '#c2 > h3') == 'Card B'              # 直接子元素
    assert hb(port, 'text', '#wrap >> ul > .row') == '1'         # 多级
    # find：每个链头都查，结果取并集（文档序）
    inner = json.loads(hb(port, 'find', '.card >> .buy', '--json'))
    assert [r['text'] for r in inner] == ['buy-A', 'buy-B']
    rows = json.loads(hb(port, 'find', '@data-flag >> nothing-here', '--json'))
    assert rows == []
    # css= 的 `>` 不能被当成链分隔符；`>>` 后面仍可接 css=
    refs = json.loads(hb(port, 'find', 'css=div.card > h3', '--json'))
    assert [r['text'] for r in refs] == ['Card A', 'Card B']
    refs = json.loads(hb(port, 'find', 'css=div.card >> .buy', '--json'))
    assert [r['text'] for r in refs] == ['buy-A', 'buy-B']
    # 链头是 iframe：直接进 frame 里找
    assert hb(port, 'text', '#frm >> #in-btn') == 'inner'
    # 普通定位符链找不到时和直接 find 一样：未找到 + 退出码 0
    out = hb(port, 'find', '.card >> .nope')
    assert '未找到' in out
