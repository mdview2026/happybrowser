# -*- coding: utf-8 -*-
"""新增显式等待语义的轻量单测（fake page，不需要浏览器）。"""
import pytest

from happybrowser._units.waiter import PageWaiter


class FakePage:
    timeout = .2
    _target_id = 'tab-1'

    def __init__(self, states=(), js_results=(), url='https://example.com/index'):
        self.states = iter(states)
        self.js_results = iter(js_results)
        self.url = url
        self.calls = 0

    @property
    def _js_ready_state(self):
        self.calls += 1
        return next(self.states, 'complete')

    def run_js(self, script, *args):
        self.calls += 1
        assert 'Boolean(v)' in script       # 真值必须在 JS 侧判断，不能用 Python bool
        return next(self.js_results, [False, False])

    def _run_cdp(self, cmd, **kwargs):
        assert cmd == 'Target.getTargetInfo'
        return {'targetInfo': {'url': self.url, 'title': 'Demo'}}


def test_wait_function_polls_until_truthy_and_returns_value():
    page = FakePage(js_results=[[False, False], [False, None], [True, {'ok': True}]])
    assert PageWaiter(page).function('return window.ok', poll=0) == {'ok': True}
    assert page.calls == 3

    # [] / {} 在 JS 里是真值，即使 Python bool 为 False 也必须立即成功。
    page = FakePage(js_results=[[True, {}]])
    assert PageWaiter(page).function('return {}', poll=0) == {}


def test_wait_function_timeout_and_load_state():
    page = FakePage(js_results=[[False, False]])
    assert PageWaiter(page).function('return false', timeout=0, poll=0) is False

    page = FakePage(states=['loading', 'interactive'])
    waiter = PageWaiter(page)
    assert waiter.load_state('interactive', timeout=.2) is page
    assert waiter.load_state('complete', timeout=.2) is page
    with pytest.raises(ValueError, match='interactive'):
        waiter.load_state('loaded')


def test_wait_url_exact_and_exclude():
    page = FakePage()
    waiter = PageWaiter(page)
    assert waiter.url_change('example.com', exact=False) is page
    assert waiter.url_change('https://example.com/index', exact=True) is page
    assert waiter.url_change('other', exclude=True) is page
    assert waiter.url_change('example.com', exact=True, timeout=0) is False
