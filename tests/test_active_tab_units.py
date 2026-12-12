# -*- coding: utf-8 -*-
"""active_tab / responsive 的轻量单测（fake browser/tab，不需要真实浏览器）。"""
import time

from happybrowser._core import browser as browser_mod
from happybrowser._core.browser import Browser
from happybrowser._pages.tab import Tab


class FakeTab:
    instances = []

    def __init__(self, browser, tab_id, context_id=None):
        self.browser = browser
        self.tab_id = tab_id
        self.context_id = context_id
        self.probed = []
        FakeTab.instances.append(self)

    @property
    def title(self):
        raise AssertionError('active_tab 不应访问页面级 title（挂起的标签页会卡住）')

    def responsive(self, timeout=1.5):
        self.probed.append(timeout)
        return self.browser.awake.get(self.tab_id, False)


class FakeBrowser(Browser):
    def __new__(cls, *args, **kwargs):  # 跳过 Browser.__new__ 的启动/接管逻辑
        return object.__new__(cls)

    def __init__(self, ids, titles=None, awake=()):
        self._ids = list(ids)
        self._browser_id = 'ctx'
        self.titles = dict(titles or {})
        self.awake = dict(awake) if isinstance(awake, dict) else {i: True for i in awake}
        self.created = 0
        self.cdp_calls = []

    @property
    def tab_ids(self):
        return list(self._ids)

    def _run_cdp(self, cmd, **kwargs):
        self.cdp_calls.append(cmd)
        assert cmd == 'Target.getTargets'
        return {'targetInfos': [{'targetId': i, 'title': self.titles.get(i, '')} for i in self._ids]}

    def new_tab(self):
        self.created += 1
        return 'new-tab'


def make_browser(monkeypatch, ids, titles=None, awake=()):
    monkeypatch.setattr(browser_mod, 'Tab', FakeTab)
    FakeTab.instances = []
    return FakeBrowser(ids, titles=titles, awake=awake)


def test_no_target_creates_one(monkeypatch):
    b = make_browser(monkeypatch, [])
    assert b.active_tab() == 'new-tab'
    assert b.created == 1


def test_title_hint_wins_without_page_level_cdp(monkeypatch):
    b = make_browser(monkeypatch, ['a', 'b', 'c'],
                     titles={'a': 'other', 'c': 'Reader - chapter 2'})
    tab = b.active_tab(title_hint='Reader')
    assert tab.tab_id == 'c'
    # 只查浏览器级 target 列表；FakeTab.title 一旦被访问就会抛 AssertionError。
    assert b.cdp_calls == ['Target.getTargets']


def test_suspended_tab_is_skipped(monkeypatch):
    b = make_browser(monkeypatch, ['a', 'b'], awake={'a': False, 'b': True})
    tab = b.active_tab()
    assert tab.tab_id == 'b'
    assert [t.tab_id for t in FakeTab.instances] == ['a', 'b']
    assert all(t.probed == [1.5] for t in FakeTab.instances)


def test_all_suspended_falls_back_to_first(monkeypatch):
    b = make_browser(monkeypatch, ['a', 'b'], awake={})
    tab = b.active_tab()
    assert tab.tab_id == 'a'


def test_max_probe_limits_attempts(monkeypatch):
    b = make_browser(monkeypatch, ['a', 'b', 'c'], awake={})
    tab = b.active_tab(max_probe=2)
    assert [t.tab_id for t in FakeTab.instances if t.probed] == ['a', 'b']
    assert tab.tab_id == 'a'


def test_unmatched_title_hint_keeps_order(monkeypatch):
    b = make_browser(monkeypatch, ['a', 'b'], titles={'b': 'X'})
    assert b.active_tab(title_hint='Reader').tab_id == 'a'


class DummyPage:
    def __init__(self, exc=None):
        self.exc = exc

    def _run_cdp(self, cmd, **kwargs):
        assert cmd == 'Runtime.evaluate'
        if self.exc:
            raise self.exc


def test_responsive_true_on_reply():
    assert Tab.responsive(DummyPage(), timeout=1.5) is True


def test_responsive_false_on_timeout():
    assert Tab.responsive(DummyPage(exc=TimeoutError()), timeout=1.5) is False


def test_responsive_false_when_reply_exceeds_timeout(monkeypatch):
    times = iter([0.0, 2.0])
    monkeypatch.setattr(time, 'perf_counter', lambda: next(times))
    assert Tab.responsive(DummyPage(), timeout=1.5) is False
