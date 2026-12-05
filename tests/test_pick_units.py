# -*- coding: utf-8 -*-
"""picker.py 单元测试：DSL 拼装、候选去重、复核结果分类（不需要浏览器）。"""
import pytest

from happybrowser import picker


class _Ele:
    def __init__(self, backend_id):
        self._backend_id = backend_id


class _Ctx:
    """picker 只用得上这些字段（复核走 monkeypatch 过的 _matches）。"""

    class tab:                      # 只要有个对象；pick 的复核走 monkeypatch
        pass

    json = False
    timeout = 1
    state = {}
    port = 9222


# ----------------------------------------------------------------DSL 拼装

@pytest.mark.parametrize('dsl, quoted', [
    ('#kw', '"#kw"'),
    ('a && text*=登录', '"a && text*=登录"'),
    ('button && @title="a"', "'button && @title=\"a\"'"),      # 含 " → 外层用 '
    ("x && @title=\"a'b\"", "\"x && @title=a'b\""),   # 两种都有引号 -> 去掉双引号
])
def test_q_quotes_for_hb_tokens(dsl, quoted):
    assert picker._q(dsl) == quoted


def test_q_collapses_newlines():
    assert picker._q('a\n  b') == '"a b"'


def test_find_cmd_variants():
    assert picker._find_cmd('#kw') == 'find "#kw"'
    assert picker._find_cmd('li && .item', 2) == 'find "li && .item" --index 2'
    assert picker._find_cmd('.item', all_=True) == 'find ".item" --all'


def test_target_expr_flat_and_anchored():
    assert picker._target_expr({'kind': 'flat', 'dsl': '#kw'}) == '@1'
    assert picker._target_expr({'kind': 'anchored', 'dsl': 'td && .price', 'rel': '>>',
                                'anchor': {'dsl': 'tr && .row'}}) == '@1 >> td && .price'


def test_candidates_skip_none_and_dedupe():
    plan = {'kind': 'flat', 'dsl': '#kw', 'alts': [
        {'kind': 'index', 'dsl': '.item', 'index': 2},
        {'kind': 'index', 'dsl': '.item', 'index': 2},     # 重复
        {'kind': 'none', 'reason': '认不出'},
    ]}
    assert [p['dsl'] for p in picker._candidates(plan)] == ['#kw', '.item']


def test_install_js_has_no_placeholder_left():
    js = picker._install_js('hbabc123')
    assert '__TOKEN__' not in js and '__EXTRAS__' not in js
    assert 'hbabc123' in js
    assert 'HbLocator' in js and 'data-hb-pick' in js


def test_locator_source_is_available():
    src = picker._locator_source()
    assert 'function best(' in src and 'HbLocator' in src


# ----------------------------------------------------------------复核分类

def _patch_matches(monkeypatch, mapping, backend_id=7):
    """mapping：dsl → 命中个数（用 backend_id 标记目标在第几个）。"""
    def fake_matches(ctx, dsl, timeout=0.5):
        n = mapping.get(dsl)
        if not n:
            return []
        return [_Ele(backend_id if i == 0 else 1000 + i) for i in range(n)]
    monkeypatch.setattr(picker, '_matches', fake_matches)


def test_verify_unique_among_index(monkeypatch):
    _patch_matches(monkeypatch, {'#kw': 1, '.item': 3, 'li && .item': 3})
    assert picker._verify(None, {'kind': 'flat', 'dsl': '#kw'}, 7) == ('unique', '唯一')
    state, detail = picker._verify(None, {'kind': 'flat', 'dsl': '.item'}, 7)
    assert state == 'among' and '第 1/3' in detail
    state, detail = picker._verify(None, {'kind': 'index', 'dsl': 'li && .item', 'index': 3}, 7)
    assert state == 'miss'                          # 目标是第 1 个，不是第 3 个
    state, detail = picker._verify(None, {'kind': 'index', 'dsl': 'li && .item', 'index': 1}, 7)
    assert state == 'index' and '第 1/3' in detail


def test_verify_miss_when_not_found(monkeypatch):
    _patch_matches(monkeypatch, {})
    state, detail = picker._verify(None, {'kind': 'flat', 'dsl': '#nope'}, 7)
    assert state == 'miss' and '找不到' in detail


def test_verify_anchored(monkeypatch):
    _patch_matches(monkeypatch, {'ul && .list': 1})
    plan = {'kind': 'anchored', 'dsl': 'li && .item', 'rel': '>>',
            'anchor': {'dsl': 'ul && .list', 'index': None}}

    class _Base:
        _backend_id = 999

        def eles(self, dsl, timeout=None):
            return [_Ele(7)]

    monkeypatch.setattr(picker, '_matches', lambda ctx, dsl, timeout=0.5: [_Base()])
    assert picker._verify(None, plan, 7) == ('unique', '锚点 1 个')


# ----------------------------------------------------------------候选合并

def test_extra_rows_dedupes_tag_variant(monkeypatch):
    _patch_matches(monkeypatch, {'@name="k"': 1, 'input && @name="k"': 1})
    rows = picker._extra_rows(None, [{'dsl': '@name="k"', 'why': 'name'},
                                     {'dsl': 'input && @name="k"', 'why': 'name'}], 7)
    assert [r['locator'] for r in rows] == ['input && @name="k"']   # 同一个条件只留一条


def test_extra_rows_offers_index_for_ambiguous(monkeypatch):
    _patch_matches(monkeypatch, {'li && .item': 3})
    rows = picker._extra_rows(None, [{'dsl': 'li && .item', 'why': 'class'}], 7)
    assert rows and rows[0]['kind'] == '序号'
    assert rows[0]['commands'] == ['find "li && .item" --index 1']


def test_extra_rows_skips_miss_and_caps(monkeypatch):
    _patch_matches(monkeypatch, {'.a': 1, '.b': 1, '.c': 1})
    rows = picker._extra_rows(None, [{'dsl': '.x', 'why': 'class'}, {'dsl': '.a', 'why': 'class'},
                                     {'dsl': '.b', 'why': 'class'}, {'dsl': '.c', 'why': 'class'}], 7,
                              limit=2)
    assert [r['locator'] for r in rows] == ['.a', '.b']


def test_rows_merge_dedupes_between_generator_and_extras(monkeypatch):
    _patch_matches(monkeypatch, {'input && @name="k"': 1, '@name="k"': 1})
    plan = {'kind': 'flat', 'dsl': 'input && @name="k"'}
    rows = picker._rows(None, plan, 7, [{'dsl': '@name="k"', 'why': 'name'}])
    assert len(rows) == 1
    assert rows[0]['commands'] == ["find 'input && @name=\"k\"'"]
    assert rows[0]['n'] == 1


def test_rows_marks_unverified(monkeypatch):
    _patch_matches(monkeypatch, {})
    rows = picker._rows(None, {'kind': 'flat', 'dsl': '#gone'}, 7, [])
    assert rows and rows[0]['verified'] is False