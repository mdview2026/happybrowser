# -*- coding: utf-8 -*-
"""基于 Chrome Accessibility 域的轻量语义快照。

快照保留“读页面”所需的角色、名称、值和状态，并留下 backendDOMNodeId，供 CLI
把可操作节点接进现有 @n 引用体系。这里只负责当前文档；iframe 由 Frame 自己调用。
"""

# 默认省略纯布局/包装节点，但保留 StaticText，避免快照只剩按钮而读不到正文。
_DEFAULT_SKIP_ROLES = {'generic', 'none', 'InlineTextBox', 'LineBreak'}

# 只有这些角色自动获得 @n。StaticText 的 backendDOMNodeId 常指向文本节点而非
# Element，不能为了“每个节点都有 ref”而把不可操作节点硬塞进元素引用表。
ACTIONABLE_ROLES = {
    'button', 'link', 'textbox', 'searchbox', 'combobox', 'listbox', 'checkbox',
    'radio', 'switch', 'slider', 'spinbutton', 'menu', 'menuitem',
    'menuitemcheckbox', 'menuitemradio', 'option', 'tab', 'treeitem',
    'disclosuretriangle',
}


def _value(obj):
    """CDP {type, value} → value；缺值统一成 None。"""
    return obj.get('value') if isinstance(obj, dict) else None


def build_snapshot(raw_nodes, target_backend_id=None, full=False, max_nodes=200):
    """把 Accessibility.getFullAXTree 的扁平结果整理成稳定的先序列表。

    - ignored 节点本身不输出，但其未忽略后代仍会输出；
    - 默认再省略 generic 等布局角色，full=True 时保留所有未忽略角色；
    - target_backend_id 用于取子树；目标自身被过滤时仍保留它的后代；
    - parent_id/depth 会重接到“实际输出的最近祖先”，避免缩进出现空洞。
    """
    if max_nodes < 1:
        raise ValueError('max_nodes 必须是正整数')

    nodes = {str(n['nodeId']): n for n in raw_nodes if n.get('nodeId') is not None}
    if not nodes:
        return {'nodes': [], 'count': 0, 'total': 0, 'truncated': False}

    root_ids = []
    allowed = None
    if target_backend_id is not None:
        matches = [str(n['nodeId']) for n in raw_nodes
                   if n.get('backendDOMNodeId') == target_backend_id]
        if not matches:
            raise ValueError('目标不在当前文档的无障碍树中（可能是隐藏或纯布局节点）')
        # 同一 backend id 正常只对应一个 AX 节点；若浏览器返回重复项，以首个为准。
        root_ids = [matches[0]]
        allowed = set()

        def mark_subtree(node_id):
            if node_id in allowed or node_id not in nodes:
                return
            allowed.add(node_id)
            for child_id in nodes[node_id].get('childIds') or []:
                mark_subtree(str(child_id))

        mark_subtree(root_ids[0])
    else:
        root_ids = [node_id for node_id, node in nodes.items()
                    if str(node.get('parentId')) not in nodes]

    ordered, visited = [], set()

    def walk(node_id):
        if node_id in visited or node_id not in nodes:
            return
        if allowed is not None and node_id not in allowed:
            return
        visited.add(node_id)
        node = nodes[node_id]
        role = _value(node.get('role')) or 'unknown'
        if not node.get('ignored') and (full or role not in _DEFAULT_SKIP_ROLES):
            properties = {}
            for prop in node.get('properties') or []:
                name = prop.get('name')
                if name:
                    properties[name] = _value(prop.get('value'))
            ordered.append({
                'node_id': node_id,
                'parent_id': str(node['parentId']) if node.get('parentId') is not None else None,
                'backend_id': node.get('backendDOMNodeId'),
                'role': role,
                'name': _value(node.get('name')),
                'value': _value(node.get('value')),
                'description': _value(node.get('description')),
                'properties': properties,
            })
        for child_id in node.get('childIds') or []:
            walk(str(child_id))

    for root_id in root_ids:
        walk(root_id)

    total = len(ordered)
    truncated = total > max_nodes
    selected = ordered[:max_nodes]
    selected_ids = {n['node_id'] for n in selected}
    depths = {}
    for node in selected:
        parent_id = node['parent_id']
        while parent_id is not None and parent_id not in selected_ids:
            parent = nodes.get(parent_id)
            parent_id = str(parent['parentId']) if parent and parent.get('parentId') is not None else None
        node['parent_id'] = parent_id
        node['depth'] = 0 if parent_id is None else depths.get(parent_id, 0) + 1
        depths[node['node_id']] = node['depth']
    return {'nodes': selected, 'count': len(selected), 'total': total, 'truncated': truncated}


def get_snapshot(page, target=None, full=False, max_nodes=200):
    """获取 page（Tab/Frame）或 target 元素子树的语义快照。"""
    backend_id = getattr(target, '_backend_id', None) if target is not None else None
    if target is not None and backend_id is None:
        raise TypeError('target 必须是 happybrowser Element')
    # 同域 Frame 与 Tab 共用 target；不带 frameId 会错误拿回整个顶层页面。
    args = {'frameId': page._frame_id} if getattr(page, '_type', None) == 'Frame' else {}
    result = page._run_cdp_loaded('Accessibility.getFullAXTree', **args)
    return build_snapshot(result.get('nodes') or [], target_backend_id=backend_id,
                          full=full, max_nodes=max_nodes)
