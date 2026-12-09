# -*- coding: utf-8 -*-
"""cli.py 纯函数单测：@n 引用链解析（不需要浏览器）。"""
import pytest

from happybrowser.cli import _CliError, _parse_chain, _parse_keys, _parse_ref_chain
from happybrowser._core.keys import Keys


@pytest.mark.parametrize('target, expected', [
    ('@1', ('@1', [])),
    ('@12', ('@12', [])),
    ('@3 >> .price', ('@3', [('>>', '.price')])),
    ('@3>.price', ('@3', [('>', '.price')])),
    ('@2 >> .body > .price', ('@2', [('>>', '.body'), ('>', '.price')])),
    ('@2>>div.a>>span.b', ('@2', [('>>', 'div.a'), ('>>', 'span.b')])),
    ('@2 >> a && .lnk', ('@2', [('>>', 'a && .lnk')])),
    ('@3 parent', ('@3', [('parent', None)])),
    ('@3 parent(2)', ('@3', [('parent', 2)])),
    ('@3 next', ('@3', [('next', None)])),
    ('@3 prev(2)', ('@3', [('prev', 2)])),
    ('@3 next(.row)', ('@3', [('next', '.row')])),
    ('@3 next(text*="登 录")', ('@3', [('next', 'text*="登 录"')])),
    ('@3 parent next >> .x', ('@3', [('parent', None), ('next', None), ('>>', '.x')])),
    ('@3 next(.row) > span', ('@3', [('next', '.row'), ('>', 'span')])),
])
def test_parse_ref_chain(target, expected):
    assert _parse_ref_chain(target) == expected


@pytest.mark.parametrize('target', ['#kw', '.lnk', '@data-id', '@class=x'])
def test_not_a_ref_chain(target):
    assert _parse_ref_chain(target) is None


# ---------------------------------------------------------------- 普通定位符开头的链
@pytest.mark.parametrize('target, expected', [
    ('.card >> .buy', ('.card', [('>>', '.buy')])),
    ('.card>.buy', ('.card', [('>', '.buy')])),
    ('div.a >> .b > span', ('div.a', [('>>', '.b'), ('>', 'span')])),
    ('@data-testid="project.card_create" >> .buy',
     ('@data-testid="project.card_create"', [('>>', '.buy')])),
    ('#c2>>h3', ('#c2', [('>>', 'h3')])),
    # css= 里的单 > 是选择器组合符，不能当成链分隔符
    ('css=div > a', None),
    ('?css=ul > li', None),
    ('css=a[href*=">>"]', None),
    ('css=div > a >> .buy', ('css=div > a', [('>>', '.buy')])),
    # 引用链里的 css= 子定位符同样保留 >
    ('@1 >> css=div > a', ('@1', [('>>', 'css=div > a')])),
])
def test_parse_chain_plain_head(target, expected):
    assert _parse_chain(target) == expected


@pytest.mark.parametrize('target', ['#kw', '.lnk', 'css=div > a', '@data-id'])
def test_parse_chain_single_locator(target):
    assert _parse_chain(target) is None


@pytest.mark.parametrize('target', ['>> .x', ' > .x', 'div >>', 'div > ', 'div >>> .x'])
def test_bad_plain_chain(target):
    with pytest.raises(_CliError):
        _parse_chain(target)


@pytest.mark.parametrize('target', [
    '@1 >>', '@1 > .x >>', '@1 >>> .x',          # 定位链缺定位符
    '@1x', '@1 cousin', '@1 parentx',            # 未知步骤/轴拼写错
    '@1 parent(', '@1 parent()', '@1 parent(2',  # 括号/参数
    '@1 parent(0)', '@1 next(-1)',
])
def test_bad_chain(target):
    with pytest.raises(_CliError):
        _parse_ref_chain(target)


@pytest.mark.parametrize('text, expected', [
    ('Enter', (Keys.ENTER,)), ('escape', (Keys.ESCAPE,)), ('ArrowDown', (Keys.DOWN,)),
    ('shift+Tab', (Keys.SHIFT, Keys.TAB)), ('Ctrl+a', (Keys.CTRL, 'a')), ('ctrl+shift+ArrowUp', (Keys.CTRL, Keys.SHIFT, Keys.UP)),
    ('F5', (Keys.F5,)), (' ', (' ',)), ('ctrl++', (Keys.CTRL, '+')),
])
def test_parse_keys(text, expected):
    assert _parse_keys(text) == expected


@pytest.mark.parametrize('text', ['ctrlx+a', 'win+a', 'shift++ctrl+a'])
def test_parse_keys_bad_modifier(text):
    with pytest.raises(_CliError):
        _parse_keys(text)


def test_pick_mode_parsing_and_hbscript_quoting():
    """`pick parent` 在 .hb / shell 里要写成 `pick "parent"` 或 `pick --parent`（裸词是变量）。"""
    from happybrowser.cli import _build_parser
    from happybrowser.hbscript import parse_script

    ap = _build_parser()
    assert ap.parse_args(['pick', 'parent']).mode == 'parent'
    assert ap.parse_args(['pick', '--parent']).parent is True
    assert ap.parse_args(['pick']).mode is None
    # .hb 里：裸 parent 会被当变量（未定义 → 报错），加引号/用开关都正常
    script = parse_script('pick parent\n')
    assert script.commands[0].tokens == ['pick', 'parent']


# ---------------------------------------------------------------- hb upload
def test_upload_argparse():
    from happybrowser.cli import _build_parser

    ap = _build_parser()
    a = ap.parse_args(['upload', '#f', 'a.xlsx', 'b.xlsx'])
    assert a.target == '#f' and a.files == ['a.xlsx', 'b.xlsx'] and a.by_js is False
    assert ap.parse_args(['upload', '--by-js', '#f', 'a.xlsx']).by_js is True
    with pytest.raises(SystemExit):
        ap.parse_args(['upload', '#f'])             # 缺文件
    with pytest.raises(SystemExit):
        ap.parse_args(['upload', '#f', 'a.xlsx', '--nope'])
    assert ap.parse_args(['click', '@1', '--by-js']).by_js is True


class _UpClick:
    def __init__(self):
        self.calls = []

    def to_upload(self, paths, by_js=False):
        self.calls.append((paths, by_js))


class _UpEle:
    def __init__(self):
        self.click = _UpClick()


def test_upload_missing_file(monkeypatch, tmp_path):
    from happybrowser import cli
    from types import SimpleNamespace

    monkeypatch.setattr(cli, '_resolve', lambda ctx, target, method: _UpEle())
    a = SimpleNamespace(target='#f', files=[str(tmp_path / 'nope.xlsx')], by_js=False)
    with pytest.raises(_CliError) as e:
        cli.cmd_upload(SimpleNamespace(json=False), a)
    assert '文件不存在：' in str(e.value)
    assert e.value.code == 1


def test_upload_json_receipt(monkeypatch, tmp_path, capsys):
    import json
    from happybrowser import cli
    from types import SimpleNamespace

    ele = _UpEle()
    monkeypatch.setattr(cli, '_resolve', lambda ctx, target, method: ele)
    f = tmp_path / 'a.xlsx'
    f.write_text('x', encoding='utf-8')
    a = SimpleNamespace(target='#f', files=[str(f)], by_js=True)
    cli.cmd_upload(SimpleNamespace(json=True), a)
    out = json.loads(capsys.readouterr().out)
    assert out['upload'] == '#f'
    assert out['files'] == [str(f.resolve())]
    assert ele.click.calls == [([str(f.resolve())], True)]


# ---------------------------------------------------------------- P2: click --expect / drag
def test_click_expect_retry_argparse():
    from happybrowser.cli import _build_parser

    ap = _build_parser()
    a = ap.parse_args(['click', '#btn', '--expect', '#dlg', '--retry', '3'])
    assert a.expect == '#dlg' and a.retry == 3 and a.by_js is False
    a = ap.parse_args(['click', '#btn'])
    assert a.expect is None and a.retry == 0


def test_drag_argparse():
    from happybrowser.cli import _build_parser

    ap = _build_parser()
    a = ap.parse_args(['drag', '#src', '#dst', '--duration', '0.2'])
    assert a.target == '#src' and a.to == '#dst' and a.offset is None and a.duration == 0.2
    a = ap.parse_args(['drag', '#src', '--offset', '10,-5'])
    assert a.offset == '10,-5' and a.to is None


class _DragSrc:
    def __init__(self):
        self.moves = []

    def drag(self, dx, dy, duration=.5):
        self.moves.append(('offset', dx, dy, duration))

    def drag_to(self, dst, duration=.5):
        self.moves.append(('to', dst, duration))


def test_drag_needs_one_target():
    from happybrowser.cli import cmd_drag
    from types import SimpleNamespace

    with pytest.raises(_CliError) as e:
        cmd_drag(SimpleNamespace(json=False), SimpleNamespace(
            target='#src', to=None, offset=None, duration=.5))
    assert '二选一' in str(e.value)

    with pytest.raises(_CliError) as e:
        cmd_drag(SimpleNamespace(json=False), SimpleNamespace(
            target='#src', to='#dst', offset='1,2', duration=.5))
    assert '二选一' in str(e.value)


def test_drag_bad_offset_and_ok(monkeypatch):
    from happybrowser import cli
    from types import SimpleNamespace

    src = _DragSrc()
    monkeypatch.setattr(cli, '_resolve', lambda ctx, target, method: src)
    monkeypatch.setattr(cli, '_prepare_drag', lambda ele: None)

    with pytest.raises(_CliError) as e:
        cli.cmd_drag(SimpleNamespace(json=False), SimpleNamespace(
            target='#src', to=None, offset='10', duration=.5))
    assert '--offset 格式应为 X,Y' in str(e.value)

    cli.cmd_drag(SimpleNamespace(json=False), SimpleNamespace(
        target='#src', to=None, offset='10,-5', duration=.5))
    assert src.moves == [('offset', 10, -5, .5)]
