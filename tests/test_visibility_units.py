# -*- coding: utf-8 -*-
"""A1：统一 visible/attached 语义的轻量单测（fake 元素/ctx，不需要浏览器）。

真实 CSS 语义（祖先隐藏、零尺寸、opacity:0、屏幕外）由 test_visibility_integration.py
在真实 Chromium 里验证；这里固定「多匹配任意一个满足」「共享总超时」两件事。
"""
import time
from types import SimpleNamespace

import pytest

from happybrowser import cli
from happybrowser._units.states import ElementStates
from happybrowser.errors import ElementLostError


class FakeStates:
    def __init__(self, visible=True, attached=True):
        self.is_visible = visible
        self.is_attached = attached


class FakeEle:
    def __init__(self, visible=True, attached=True, name=None):
        self.states = FakeStates(visible, attached)
        self.name = name or ('v' if visible else 'h')


def _ctx(timeout=.4):
    return SimpleNamespace(timeout=timeout)


def _patch_find(monkeypatch, rounds):
    """按轮次返回 _find_matches 结果，同时记录每轮传入的探测超时。"""
    rounds = list(rounds)
    probes = []

    def fake_find(ctx, locator, timeout=None):
        probes.append(timeout)
        got = rounds.pop(0) if len(rounds) > 1 else rounds[0]
        return got if isinstance(got, tuple) else (got, None)

    monkeypatch.setattr(cli, '_find_matches', fake_find)
    monkeypatch.setattr(cli, '_save_refs', lambda ctx, eles: None)
    return probes


def test_state_ok_semantics():
    hidden_but_attached = FakeEle(visible=False, attached=True)
    assert cli._state_ok(hidden_but_attached, 'visible') is False
    assert cli._state_ok(hidden_but_attached, 'attached') is True
    gone = FakeEle(visible=False, attached=False)
    assert cli._state_ok(gone, 'attached') is False


def test_wait_expect_needs_visible_not_just_matched(monkeypatch):
    saved = []
    probes = _patch_find(monkeypatch, [[], [FakeEle(visible=False)], [FakeEle(visible=False)]])
    monkeypatch.setattr(cli, '_save_refs', lambda ctx, eles: saved.append(eles))
    # 只有隐藏匹配 → 超时失败，且成功时不保存引用
    assert cli._wait_expect(_ctx(.3), '#dlg', .3) is False
    assert saved == []
    # 每轮只花剩余预算的一小段（不是每轮内部再等一个完整 timeout）
    assert probes and all(p is not None and p <= .1 for p in probes)


def test_wait_expect_any_match_visible(monkeypatch):
    first, second = FakeEle(visible=False, name='a'), FakeEle(visible=True, name='b')
    saved = []
    _patch_find(monkeypatch, [[first, second]])
    monkeypatch.setattr(cli, '_save_refs', lambda ctx, eles: saved.append(eles))
    assert cli._wait_expect(_ctx(), '.dup', .3) is True
    assert saved == [[first, second]]      # 引用顺序与 find 一致，不因可见性重排


def test_wait_expect_attached_accepts_hidden(monkeypatch):
    hidden = FakeEle(visible=False)
    saved = []
    _patch_find(monkeypatch, [[hidden]])
    monkeypatch.setattr(cli, '_save_refs', lambda ctx, eles: saved.append(eles))
    assert cli._wait_expect(_ctx(), '#dlg', .3, 'attached') is True
    assert saved == [[hidden]]


def test_wait_expect_reraises_locator_error(monkeypatch):
    _patch_find(monkeypatch, [([], '定位符语法错误')])
    with pytest.raises(cli._CliError) as e:
        cli._wait_expect(_ctx(), 'bad >>', .3)
    assert '定位符语法错误' in str(e.value)


def test_wait_expect_waits_until_visible(monkeypatch):
    hidden, shown = FakeEle(visible=False), FakeEle(visible=True)
    _patch_find(monkeypatch, [[hidden], [shown]])
    assert cli._wait_expect(_ctx(1), '#dlg', 1) is True


def _wait_selector(value, state, timeout=.3):
    return SimpleNamespace(value=value, state=state)


def test_wait_selector_multi_match_visible(monkeypatch):
    first, second = FakeEle(visible=False, name='a'), FakeEle(visible=True, name='b')
    _patch_find(monkeypatch, [[first, second]])
    assert cli._wait_selector(_ctx(), _wait_selector('.dup', 'visible')) is second


def test_wait_selector_hidden_requires_all_hidden(monkeypatch):
    visible = FakeEle(visible=True)
    _patch_find(monkeypatch, [[visible]])
    with pytest.raises(cli._CliError) as e:
        cli._wait_selector(_ctx(.2), _wait_selector('.dup', 'hidden'))
    assert 'hidden' in str(e.value) and 'timeout=0.2s' in str(e.value)

    hidden = FakeEle(visible=False, attached=True)
    _patch_find(monkeypatch, [[visible, hidden]])
    with pytest.raises(cli._CliError):
        cli._wait_selector(_ctx(.2), _wait_selector('.dup', 'hidden'))

    _patch_find(monkeypatch, [[hidden, FakeEle(visible=False, attached=True)]])
    assert cli._wait_selector(_ctx(.2), _wait_selector('.dup', 'hidden')) is None


def test_wait_selector_detached_and_missing(monkeypatch):
    _patch_find(monkeypatch, [[]])
    assert cli._wait_selector(_ctx(.2), _wait_selector('#gone', 'detached')) is None
    assert cli._wait_selector(_ctx(.2), _wait_selector('#gone', 'hidden')) is None

    alive = FakeEle(attached=True)
    _patch_find(monkeypatch, [[alive]])
    with pytest.raises(cli._CliError):                     # 还连着文档 → detached 不成立
        cli._wait_selector(_ctx(.2), _wait_selector('#x', 'detached'))
    _patch_find(monkeypatch, [[FakeEle(attached=False)]])  # 脱离文档 → detached 成立
    assert cli._wait_selector(_ctx(.2), _wait_selector('#x', 'detached')) is None


def test_wait_selector_timeout_message(monkeypatch):
    _patch_find(monkeypatch, [[FakeEle(visible=False)]])
    start = time.monotonic()
    with pytest.raises(cli._CliError) as e:
        cli._wait_selector(_ctx(.25), _wait_selector('#dlg', 'visible'))
    assert 'timeout=0.25s' in str(e.value) and '#dlg' in str(e.value)
    assert time.monotonic() - start < 2


class _FakeRunJsEle:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.scripts = []

    def _run_js(self, script, *args, **kwargs):
        self.scripts.append(script)
        if self.error:
            raise self.error
        return self.result


def test_states_is_visible_and_attached_survive_lost_element():
    assert ElementStates(_FakeRunJsEle(result=True)).is_visible is True
    assert ElementStates(_FakeRunJsEle(result=0)).is_visible is False
    assert ElementStates(_FakeRunJsEle(error=ElementLostError())).is_visible is False
    assert ElementStates(_FakeRunJsEle(error=ElementLostError())).is_attached is False


def test_states_is_displayed_unchanged_for_clicker():
    """clicker 的零尺寸兜底依赖 is_displayed 的旧语义，不能被 A1 改变。"""

    class _StyleEle:
        def style(self, name):
            return {'visibility': 'visible', 'display': 'block'}.get(name)

        def property(self, name):
            return False

    assert ElementStates(_StyleEle()).is_displayed is True
