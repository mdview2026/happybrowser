# -*- coding: utf-8 -*-
"""Accessibility 语义快照的纯数据整形测试（不需要浏览器）。"""
import pytest

from happybrowser._functions.snapshot import build_snapshot


def ax(node_id, role, name=None, parent=None, children=(), backend=None, ignored=False, props=()):
    return {
        'nodeId': node_id,
        'parentId': parent,
        'childIds': list(children),
        'backendDOMNodeId': backend,
        'ignored': ignored,
        'role': {'value': role},
        'name': {'value': name},
        'properties': [{'name': k, 'value': {'value': v}} for k, v in props],
    }


def raw_tree():
    return [
        ax('root', 'RootWebArea', 'Demo', children=['layout', 'go']),
        ax('layout', 'generic', parent='root', children=['text', 'title'], backend=2),
        ax('text', 'StaticText', '正文', parent='layout', backend=4),
        ax('title', 'heading', '标题', parent='layout', props=[('level', 2)]),
        ax('go', 'button', '提交', parent='root', backend=3, props=[('focusable', True)]),
    ]


def test_default_filters_layout_and_reparents_children():
    result = build_snapshot(raw_tree())
    assert result['count'] == result['total'] == 4
    assert result['truncated'] is False
    assert [n['role'] for n in result['nodes']] == ['RootWebArea', 'StaticText', 'heading', 'button']
    text, heading, button = result['nodes'][1:]
    # generic 被省略后，后代重接到 RootWebArea，而不是留下悬空的 parent/depth。
    assert text['parent_id'] == heading['parent_id'] == 'root'
    assert text['depth'] == heading['depth'] == 1
    assert heading['properties']['level'] == 2
    assert button['backend_id'] == 3


def test_full_and_subtree():
    full = build_snapshot(raw_tree(), full=True)
    assert full['count'] == 5 and full['nodes'][1]['role'] == 'generic'

    subtree = build_snapshot(raw_tree(), target_backend_id=2)
    # 子树根 generic 默认被省略，但后代保留并重新从 depth 0 开始。
    assert [n['name'] for n in subtree['nodes']] == ['正文', '标题']
    assert all(n['depth'] == 0 and n['parent_id'] is None for n in subtree['nodes'])
    assert all(n['name'] != '提交' for n in subtree['nodes'])

    full_subtree = build_snapshot(raw_tree(), target_backend_id=2, full=True)
    assert [n['role'] for n in full_subtree['nodes']] == ['generic', 'StaticText', 'heading']
    assert [n['depth'] for n in full_subtree['nodes']] == [0, 1, 1]


def test_max_nodes_truncation_and_validation():
    result = build_snapshot(raw_tree(), max_nodes=2)
    assert result['count'] == 2 and result['total'] == 4 and result['truncated'] is True
    assert len(result['nodes']) == 2
    assert build_snapshot(raw_tree(), max_nodes=4)['truncated'] is False
    with pytest.raises(ValueError, match='正整数'):
        build_snapshot(raw_tree(), max_nodes=0)
    with pytest.raises(ValueError, match='不在当前文档'):
        build_snapshot(raw_tree(), target_backend_id=999)


def test_ignored_node_still_traverses_children():
    raw = [ax('root', 'RootWebArea', children=['hidden']),
           ax('hidden', 'generic', parent='root', children=['ok'], ignored=True),
           ax('ok', 'button', '仍可操作', parent='hidden', backend=8)]
    result = build_snapshot(raw)
    assert result['nodes'][-1]['name'] == '仍可操作'
    assert result['nodes'][-1]['parent_id'] == 'root'
