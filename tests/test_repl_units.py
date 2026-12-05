# -*- coding: utf-8 -*-
"""repl.py 单元测试：输入组装状态机 + 元命令 + 端到端 shell 循环（不需要浏览器）。"""
import pytest

from happybrowser import cli
from happybrowser.repl import (_CellReader, _HISTORY_SIZE, _append_history, _exec_cell,
                               _fence_open, _history_command, _is_fence_close, _load_history,
                               _meta_command, run_shell)


# ----------------------------------------------------------------输入组装

def test_single_line_immediate():
    r = _CellReader()
    assert r.feed('echo hi') == 'echo hi'


def test_blank_line_ignored_at_top():
    r = _CellReader()
    assert r.feed('') is None
    assert r.feed('   ') is None
    assert r.feed('echo hi') == 'echo hi'


def test_block_ends_on_blank():
    r = _CellReader()
    assert r.feed('if ok:') is None
    assert r.feed('    info 相等') is None
    assert r.feed('    warn 继续') is None
    assert r.feed('') == 'if ok:\n    info 相等\n    warn 继续'


def test_block_allows_elif_else_before_blank():
    r = _CellReader()
    assert r.feed('if a:') is None
    assert r.feed('    info x') is None
    assert r.feed('else:') is None
    assert r.feed('    info y') is None
    assert r.feed('') == 'if a:\n    info x\nelse:\n    info y'


def test_loop_inline_does_not_enter_block_mode():
    r = _CellReader()
    # 单行内联块语句（冒号后同行还有内容）：不是续行模式，回车即执行
    assert r.feed('if ok: info 单行') == 'if ok: info 单行'


def test_fence_closes_immediately_at_top():
    r = _CellReader()
    assert r.feed('```js') is None
    assert r.feed('return 1;') is None
    assert r.feed('```') == '```js\nreturn 1;\n```'


def test_blank_line_inside_fence_is_js_not_block_end():
    r = _CellReader()
    assert r.feed('if ok:') is None
    assert r.feed('    ```js') is None
    assert r.feed('') is None                      # 围栏里的空行是 JS 原文
    assert r.feed('    return 1;') is None
    assert r.feed('    ```') is None               # 闭栏后仍在块模式
    assert r.feed('') == 'if ok:\n    ```js\n\n    return 1;\n    ```'


def test_more_backticks_close_fence():
    r = _CellReader()
    assert r.feed('````js') is None
    assert r.feed('code') is None
    assert r.feed('```') is None                   # 反引号数少于开栏，不算闭栏
    assert r.feed('`````') == '````js\ncode\n```\n`````'


def test_reset_discards_half_cell():
    r = _CellReader()
    r.feed('if ok:')
    r.feed('    info x')
    r.reset()
    assert r.feed('echo hi') == 'echo hi'


# ----------------------------------------------------------------小工具

@pytest.mark.parametrize('line, ticks', [('```js', 3), ('````javascript', 4), ('```JS', 3)])
def test_fence_open(line, ticks):
    assert _fence_open(line) == ticks


@pytest.mark.parametrize('line', ['```', '```python', '``js', 'code ```'])
def test_fence_open_rejects(line):
    assert _fence_open(line) == 0


def test_fence_close_needs_enough_ticks():
    assert _is_fence_close('```', 3)
    assert _is_fence_close('````', 3)
    assert not _is_fence_close('``', 3)
    assert not _is_fence_close('``` js', 3)


@pytest.mark.parametrize('line, meta', [
    ('exit', 'exit'), ('quit()', 'exit'), ('EXIT', 'exit'), (':q', 'exit'),
    ('help', 'help'), ('?', 'help'),
    ('vars', 'vars'), ('reconnect', 'reconnect'),
    ('headful', 'headful'), ('head', 'headful'), ('stop', 'stop'),
])
def test_meta_command(line, meta):
    assert _meta_command(line) == meta


@pytest.mark.parametrize('line', ['echo exit', 'exitcode', 'find "#kw"', 'vars x'])
def test_not_meta_command(line):
    assert _meta_command(line) is None


# ----------------------------------------------------------------端到端循环

def _feed_input(monkeypatch, lines):
    it = iter(lines)

    def fake_input(prompt=''):
        try:
            return next(it)
        except StopIteration:
            raise EOFError

    monkeypatch.setattr('builtins.input', fake_input)


def _no_browser(monkeypatch):
    monkeypatch.setattr(cli, '_connect', lambda ctx: None)
    monkeypatch.setattr(cli, '_close', lambda ctx: None)


def _run(monkeypatch, lines):
    _no_browser(monkeypatch)
    _feed_input(monkeypatch, lines)
    ap = cli._build_parser()
    args = ap.parse_args(['shell'])
    return run_shell(ap, args)


def test_shell_echo_and_vars(monkeypatch, capsys):
    assert _run(monkeypatch, ['let x = 2', 'echo ${x}', 'exit']) == 0
    out = capsys.readouterr().out
    assert '2' in out
    assert 'hb shell' in out


def test_shell_multiline_block(monkeypatch, capsys):
    lines = ['let n = 3', 'if n == 3:', '    echo 相等', '', 'exit']
    assert _run(monkeypatch, lines) == 0
    assert '相等' in capsys.readouterr().out


def test_shell_error_does_not_kill_loop(monkeypatch, capsys):
    lines = ['frobnicate', 'echo 还活着', 'exit']
    assert _run(monkeypatch, lines) == 0
    captured = capsys.readouterr()
    assert '还活着' in captured.out
    assert '错误' in captured.err              # 未知命令报错但继续


def test_shell_syntax_error_reported(monkeypatch, capsys):
    lines = ['if :', '', 'echo 继续', 'exit']
    assert _run(monkeypatch, lines) == 0
    captured = capsys.readouterr()
    assert '错误' in captured.err
    assert '继续' in captured.out


def test_shell_eof_executes_pending_block(monkeypatch, capsys):
    # 管道喂入时没有 exit：EOF 执行缓冲区里收齐的块
    lines = ['let n = 3', 'if n == 3:', '    echo 相等']
    assert _run(monkeypatch, lines) == 0
    assert '相等' in capsys.readouterr().out


class _FakeHeadlessBrowser:
    """只带 is_headless 的最小替身：用于「接到的实例是无头」分支。"""
    is_headless = True


def _run_headless(monkeypatch, lines, argv=('shell',)):
    monkeypatch.setattr(cli, '_load_state', lambda port: {})   # 不读用户真实状态文件
    monkeypatch.setattr(cli, '_connect', lambda ctx: setattr(ctx, 'browser', _FakeHeadlessBrowser()))
    monkeypatch.setattr(cli, '_close', lambda ctx: None)
    _feed_input(monkeypatch, lines)
    ap = cli._build_parser()
    return run_shell(ap, ap.parse_args(list(argv)))


def test_shell_headless_hint_without_switching(monkeypatch, capsys):
    # 非 TTY（管道）不自动切换，只提醒；横幅明说无头
    monkeypatch.setattr(cli, '_switch_headful',
                        lambda ctx: pytest.fail('非 TTY 不应自动切换'))
    assert _run_headless(monkeypatch, ['exit']) == 0
    captured = capsys.readouterr()
    assert '无头实例' in captured.out          # 横幅标无头
    assert '非交互环境不自动切换' in captured.err
    assert 'headful' in captured.out


def test_shell_explicit_headless_skips_offer(monkeypatch, capsys):
    # hb --headless shell：用户明确要无头，不问、不提醒非交互
    monkeypatch.setattr(cli, '_switch_headful',
                        lambda ctx: pytest.fail('--headless 不应切换'))
    assert _run_headless(monkeypatch, ['exit'], ('shell', '--headless')) == 0
    captured = capsys.readouterr()
    assert '无头实例' in captured.out
    assert '非交互环境' not in captured.err


def test_shell_headful_meta_reports_already_headful(monkeypatch, capsys):
    # 已经有头（browser 为 None 之外）：headful 只提示一句，不重启浏览器
    lines = ['headful', 'exit']
    assert _run(monkeypatch, lines) == 0            # _no_browser：ctx.browser 为 None
    assert '当前没有连接浏览器' in capsys.readouterr().out


def test_shell_tty_accepts_headful_switch(monkeypatch, capsys):
    # TTY 下直接回车（默认 Y）= 切成有头，并回报恢复的标签页数
    monkeypatch.setattr('sys.stdin.isatty', lambda: True)

    def fake_switch(ctx):
        ctx.browser.is_headless = False
        return 2

    monkeypatch.setattr(cli, '_switch_headful', fake_switch)
    assert _run_headless(monkeypatch, ['', 'exit']) == 0   # 第一个 input = [Y/n] 的回车
    captured = capsys.readouterr()
    assert '已切换为有头窗口（恢复 2 个标签页）' in captured.out
    assert '无头实例' not in captured.out            # 切完后横幅不再标无头


def test_shell_tty_declines_headful_switch(monkeypatch, capsys):
    monkeypatch.setattr('sys.stdin.isatty', lambda: True)
    monkeypatch.setattr(cli, '_switch_headful',
                        lambda ctx: pytest.fail('用户答 n 时不应切换'))
    assert _run_headless(monkeypatch, ['n', 'exit']) == 0
    captured = capsys.readouterr()
    assert '保持无头实例' in captured.out
    assert '无头实例' in captured.out                # 横幅仍标无头


def test_shell_vars_meta(monkeypatch, capsys):
    assert _run(monkeypatch, ['let kw = "关键词"', 'vars', 'exit']) == 0
    assert "kw = '关键词'" in capsys.readouterr().out


def test_exec_cell_bad_syntax_keeps_env(monkeypatch, capsys):
    _no_browser(monkeypatch)
    ap = cli._build_parser()
    ctx = cli._new_ctx(ap.parse_args(['shell']))
    env = cli._ScriptEnv()
    import argparse
    exec_args = argparse.Namespace(keep_going=True, echo=False)
    _exec_cell(ctx, ap, exec_args, env, 'let a = 1')
    _exec_cell(ctx, ap, exec_args, env, 'if :')   # 语法错：打印，不抛
    assert env.variables['a'] == 1               # 变量表仍在
    assert '错误' in capsys.readouterr().err


# ----------------------------------------------------------------行历史

def test_history_append_writes_file_and_dedupes(tmp_path, monkeypatch):
    monkeypatch.setenv('HB_HISTORY_FILE', str(tmp_path / 'h'))
    hist = []
    assert _append_history(hist, 'find "#kw"')
    assert _append_history(hist, '') is False          # 空行不记
    assert _append_history(hist, '   ') is False
    assert _append_history(hist, 'find "#kw"') is False  # 连续重复只留一条
    assert _append_history(hist, 'text @1')
    assert hist == ['find "#kw"', 'text @1']
    assert (tmp_path / 'h').read_text(encoding='utf-8') == 'find "#kw"\ntext @1\n'
    assert _load_history() == hist                     # 下一个 session 读回来


def test_history_load_trims_oversized_file(tmp_path, monkeypatch):
    path = tmp_path / 'h'
    path.write_text(''.join(f'echo {i}\n' for i in range(_HISTORY_SIZE + 5)), encoding='utf-8')
    monkeypatch.setenv('HB_HISTORY_FILE', str(path))
    loaded = _load_history()
    assert len(loaded) == _HISTORY_SIZE
    assert loaded[-1] == f'echo {_HISTORY_SIZE + 4}'
    assert len(path.read_text(encoding='utf-8').splitlines()) == _HISTORY_SIZE   # 顺手裁盘上文件


def test_history_no_file_is_empty(tmp_path, monkeypatch):
    monkeypatch.setenv('HB_HISTORY_FILE', str(tmp_path / 'missing'))
    assert _load_history() == []
    monkeypatch.setenv('HB_NO_HISTORY', '1')
    assert _append_history([], 'echo hi')
    assert not (tmp_path / 'missing').exists()         # 关掉持久化：只在内存里


def test_hist_command_lists_tail_and_clears(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('HB_HISTORY_FILE', str(tmp_path / 'h'))
    hist = []
    for line in ('echo 1', 'echo 2', 'echo 3'):
        _append_history(hist, line)
    hist = _load_history()
    assert _history_command('hist 2', hist)
    out = capsys.readouterr().out
    assert '3  echo 3' in out and 'echo 1' not in out
    assert _history_command('hist all', hist)
    assert 'echo 1' in capsys.readouterr().out
    assert _history_command('hist clear', hist)
    assert hist == [] and not (tmp_path / 'h').exists()


@pytest.mark.parametrize('line', ['echo hi', 'fin', 'histogram', 'text "@1"'])
def test_not_hist_command(line):
    assert _history_command(line, ['x']) is False


def test_hist_command_bad_arg_keeps_history(capsys):
    hist = ['echo 1']
    assert _history_command('hist abc', hist)
    assert '用法' in capsys.readouterr().err
    assert hist == ['echo 1']


def test_shell_records_history_and_hist_prints_it(monkeypatch, capsys):
    lines = ['let n = 3', 'echo ${n}', 'hist', 'exit']
    assert _run(monkeypatch, lines) == 0
    out = capsys.readouterr().out
    assert 'let n = 3' in out
    assert 'echo ${n}' in out
    # 跨 session：下一条命令读同一个文件
    assert _load_history() == ['let n = 3', 'echo ${n}', 'hist', 'exit']


def test_shell_multiline_block_records_each_line(monkeypatch):
    lines = ['if 1 == 1:', '    echo 相等', '', 'exit']
    assert _run(monkeypatch, lines) == 0
    assert _load_history() == ['if 1 == 1:', '    echo 相等', 'exit']
