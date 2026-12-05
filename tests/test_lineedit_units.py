# -*- coding: utf-8 -*-
"""_lineedit 单元测试：不碰真控制台，把「按键」直接喂给 Editor。"""
import io
import sys

import pytest

from happybrowser import _lineedit


def _read(keys, history=None, prompt='hb [1]> '):
    """喂一串按键 → (返回的行, stdout 文本, editor)。按键替换 _getch，不碰真控制台。"""
    it = iter(keys)

    def fake_getch():
        try:
            return next(it)
        except StopIteration:
            return '\x04'                      # 按完了：当成 Ctrl+D（页面上不该用到）

    out = io.StringIO()
    editor = _lineedit.Editor(history if history is not None else [])
    editor._vt = False                         # 测试里没有真控制台，走 \b 分支
    old_getch, old_stdout = _lineedit._getch, sys.stdout
    _lineedit._getch, sys.stdout = fake_getch, out
    try:
        line = editor.read(prompt)
    finally:
        _lineedit._getch, sys.stdout = old_getch, old_stdout
    return line, out.getvalue(), editor


def test_typing_returns_line():
    line, out, _ = _read(['f', 'i', 'n', 'd', '\r'])
    assert line == 'find'
    assert 'find' in out


def test_cjk_width_counts_two_columns():
    assert _lineedit.display_width('abc') == 3
    assert _lineedit.display_width('中文') == 4
    assert _lineedit.display_width('a中b') == 4


def test_backspace_and_cursor_editing():
    # 打 'find x' → 左两格 → 退格 = 'fin x'
    keys = list('find x') + ['\x00K', '\x00K', '\x08', '\r']
    line, _, _ = _read(keys)
    assert line == 'fin x'


def test_home_end_and_insert():
    keys = ['a', 'b', '\x00G', 'X', '\x00O', 'Y', '\r']
    line, _, _ = _read(keys)
    assert line == 'XabY'


def test_delete_key():
    keys = ['a', 'b', 'c', '\x00G', '\x00S', '\r']
    assert _read(keys)[0] == 'bc'


def test_ctrl_u_and_ctrl_k():
    keys = ['a', 'b', 'c', '\x01', '\x0b', '\r']
    assert _read(keys)[0] == ''
    keys = ['a', 'b', 'c', '\x00K', '\x00K', '\x15', '\r']
    assert _read(keys)[0] == 'bc'          # Ctrl+U = 删到行首（光标在 b、c 之间）


def test_ctrl_w_deletes_word():
    keys = list('find "#kw"') + ['\x17', '\r']
    assert _read(keys)[0] == 'find '


def test_up_recalls_history_and_down_restores_draft():
    history = ['open example.com', 'find "#kw"']
    # 先敲草稿 'draft'，Up 两次翻到第一条，Down 两次回到草稿
    keys = list('draft') + ['\x00H', '\x00H', '\x00P', '\x00P', '\r']
    line, _, _ = _read(keys, history)
    assert line == 'draft'


def test_up_then_enter_returns_history_entry():
    history = ['find "#kw"']
    assert _read(['\x00H', '\r'], history)[0] == 'find "#kw"'


def test_two_ups_walk_back():
    history = ['open example.com', 'find "#kw"']
    assert _read(['\x00H', '\x00H', '\r'], history)[0] == 'open example.com'


def test_new_entry_is_visible_to_editor_after_append():
    history = ['open example.com']
    _, _, editor = _read(['\r'], history)
    assert editor.history is history
    history.append('find "a"')                 # 调用方 append 后立刻能翻到
    assert _read(['\x00H', '\r'], history)[0] == 'find "a"'


def test_ctrl_c_and_eof():
    with pytest.raises(KeyboardInterrupt):
        _read(['a', '\x03'])
    with pytest.raises(EOFError):
        _read(['\x04'])
    with pytest.raises(EOFError):
        _read(['\x1a'])


def test_usable_false_for_pipes(monkeypatch):
    monkeypatch.setattr('sys.stdin.isatty', lambda: False)
    assert _lineedit.usable() is False

def test_getch_normalises_function_key_prefix(monkeypatch):
    """方向键在 Windows 上是 0xE0+扫描码，F 键是 0x00+扫描码：统一成 \x00 前缀。"""
    import msvcrt
    keys = iter(['\xe0', 'H'])                      # 真实的上方向键
    monkeypatch.setattr(msvcrt, 'getwch', lambda: next(keys))
    assert _lineedit._getch() == '\x00H'
    keys = iter(['\x00', 'S'])                      # Delete
    monkeypatch.setattr(msvcrt, 'getwch', lambda: next(keys))
    assert _lineedit._getch() == '\x00S'
    monkeypatch.setattr(msvcrt, 'getwch', lambda: 'a')
    assert _lineedit._getch() == 'a'
