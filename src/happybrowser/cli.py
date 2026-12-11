# -*- coding: utf-8 -*-
"""hb 命令行：用 happybrowser 快速驱动浏览器，供人工或 AI（shell 调用）使用。

    hb open https://example.com          # 打开页面（无 --new 则用当前标签页导航）
    hb --headless open https://a.com     # 无头模式：不占窗口（仅影响新启动的浏览器）
    hb open www.baidu.com                # 缺协议自动补：裸域名 https，localhost/IP http
    hb find "#kw"                        # DSL 定位（? 可省略），输出 @1/@2… 引用
    hb find ".card >> .buy"              # 链头直接写定位符：后代 / 直接子元素不需要先 find 成 @n
    hb find ".item" --all               # 返回全部匹配；--index 3 只取第 3 个（-1 末尾）
    hb find "css=div.item > a"            # 显式 CSS 旁路（组合符/:has/:nth-child 等 DSL 写不出的）
    hb text "@2 >> .price"              # 在第 2 个匹配里继续找（>> 后代，> 直接子元素）
    hb attr "@2 parent" id              # 方向轴：parent / next / prev；next(2)、next(.btn) 也行
    hb parents "@1"                     # 祖先链：自身+所有父级，只报 tag / 稳定 id / 稳定 class
    hb common "@1" "@2"                 # 两个目标的最近共同父元素（结果存 @1，接着 @1 >> … 用）
    hb click "@1"                        # 按引用点击（也可直接 hb click "#kw"）
    hb input "@1" "关键词"               # 清空后输入
    hb press "@1" Enter                  # 按键：Enter / Tab / Escape / ArrowDown / ctrl+a …
    hb select "#city" "上海" --by value    # 下拉框选择（默认按选项文本；--by value / --by index）
    hb text "#result"                    # 读文本；attr/html/js/shot 同理
    hb pick                              # 在浏览器里点元素 → 多种定位写法，并存成 @1
                                         #   红框高亮；滚轮 ↑↓ 选父级/子级；右下角列可定位属性
    hb pick parent                       # 依次点两个元素 → 它们的最近共同父元素（存 @1）
    hb pick anchor                       # 父节点 + 子节点两次点击（顺序不限）→ find '父 >> 子'，子存 @1
    hb pick --anchor                     # 同上；.hb 脚本 / hb shell 里裸词是变量，用这个免加引号
    hb pick --parent                     # 同 pick parent（hb shell / .hb 里裸词是变量，用这个免加引号）
    hb pick --wait 120                   # 等多一点时间再点（默认 60 秒）
    hb hl / hb hl "@1"                   # 高亮（无参=高亮 find 缓存的所有引用；nohl 取消）
    hb tabs / hb tab <id前缀>            # 标签页列表与切换
    hb explain "a && .btn"               # DSL 调试：AST / 执行策略 / 下推 XPath
    hb run flow.hb                       # 执行 .hb 脚本（等价简写 hb flow.hb）
    hb -e "open https://a.com" -e "find '#q'"   # 代码直接当参数执行（可重复 -e 拼行）
    hb shell                             # IPython 风格交互 shell：单进程长连接
    hb shell flow.hb 张三                # 同 ipython -i：先跑 flow.hb（变量/@n 保留）再进交互
    hb stop                              # 关闭端口上的浏览器（含之前 --headless 起的无头实例）
    hb                                   # 不带参数：打印帮助后退出（退出码 0）

脚本模式（hb run / hb xxx.hb / hb -e）：
- 每行就是去掉 hb 前缀的子命令，一次进程、一次 CDP 连接跑完全部命令，
  比逐条 hb 调用快得多；@n 引用 / 当前标签页在脚本内自然共享。
- AI 用 `hb -e "<代码>"` 最方便：不落盘、不需要文件路径，可多次 -e 依次拼接。
- `--headless` 可写进 `#!` 头行（`#! --headless --port 9222`），无头模式不占窗口。
- 语法见 happybrowser.hbscript：注释、#! 头行、let 变量 + ${name} 插值、sleep/echo、
  debug/info/warn/error 日志 + loglevel、assert 断言、if/elif/else、loop/for 缩进块、
  ```js 围栏块（多行 JS 原文，免引号、不插值；.hb 变量以 hb 对象注入）。
- `run 子脚本.hb 参数…`：同进程嵌套执行另一个脚本；子脚本用 ${1}/${2}…、
  ${argc}、${argv} 取参数；变量隔离，日志门槛与失败计数共享。
- 默认遇错即停（退出码 1）；-c/--continue 继续后续行，结尾汇总失败条数。

会话规则：
- 默认接管 127.0.0.1:9222 上已在跑的浏览器；端口空着则启动一只（--existing 可禁止启动）。
  接管语义三原则内建：绝不重启/清空别人的浏览器（唯一例外：hb shell 里你显式同意
  「换成有头窗口」时，会重启这个端口的浏览器）。
- 想关掉端口上的浏览器（包括以前 --headless 起的无头实例）：hb stop [--port N]。
- `--headless` 不占窗口：端口空着就在该端口启动无头实例；端口上已有有头实例时
  自动换一个空闲端口启动（并在 state 里记住，后续 --headless 自动复用），绝不重启有头实例。
- 每条命令是独立进程，通过 ~/.happybrowser/state_{port}.json 共享状态：
  当前标签页 + find 缓存的元素引用（@n 按 backendNodeId 复活，页面跳转后失效需重新 find）。
- 全局 --json 输出结构化结果（AI 友好）；错误走 stderr、退出码 1。
"""
import argparse
from hashlib import sha256
import json
import re
import sys
import time
from pathlib import Path

from requests import Session

from . import Options, __version__, explain_loc
from ._core.browser import Browser
from ._core.keys import Keys, keys_to_typing, send_key
from ._core.tools import port_is_using
from ._elements.element import Element, _get_node_by_backend_id
from ._elements.none_element import NoneElement
from .errors import BaseError, ContextLostError, ElementLostError, JavaScriptError
from ._units.clicker import _ensure_clickable
from ._functions.snapshot import ACTIONABLE_ROLES
from .hbscript import (LOG_LEVELS, Assert, For, If, JsBlock, ListLit, Loop, Retry, ScriptError,
                       eval_expr, interpolate, parse_let, parse_script, value_of)

STATE_DIR = Path.home() / '.happybrowser'
_MAX_REFS = 50          # find 最多缓存的引用数，防止状态文件膨胀
_TEXT_SNIPPET = 60       # 列表输出的文本截断长度


# ----------------------------------------------------------------状态文件

def _state_file(port, task=None):
    if task is None:
        return STATE_DIR / f'state_{port}.json'
    digest = sha256(task.encode('utf-8')).hexdigest()[:16]
    return STATE_DIR / f'state_{port}_task_{digest}.json'


def _registry_file(port):
    return STATE_DIR / f'tasks_{port}.json'


def _load_state(port, task=None):
    try:
        return json.loads(_state_file(port, task).read_text(encoding='utf-8'))
    except Exception:
        return {}


def _save_state(port, state, task=None):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    _state_file(port, task).write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')


def _load_registry(port):
    try:
        data = json.loads(_registry_file(port).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_registry(port, registry):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    _registry_file(port).write_text(json.dumps(registry, ensure_ascii=False), encoding='utf-8')


def _task_name(name):
    name = str(name).strip() if name is not None else ''
    if not name or len(name) > 100:
        _fail('任务空间名需要 1～100 个字符（含空格时请使用引号）')
    return name


def _ensure_task(ctx):
    """登记任务并补默认字段；--task 只选择，不修改全局 current。"""
    if not ctx.task:
        return
    ctx.task = _task_name(ctx.task)
    now = time.time()
    ctx.state.setdefault('status', 'active')
    ctx.state.setdefault('pages', {})
    ctx.state.setdefault('next_page', 1)
    ctx.state.setdefault('created_at', now)
    registry = _load_registry(ctx.port)
    tasks = registry.setdefault('tasks', {})
    entry = tasks.setdefault(ctx.task, {'created_at': ctx.state['created_at']})
    entry['status'] = ctx.state['status']
    _save_registry(ctx.port, registry)


def _save_ctx(ctx):
    """保存当前默认会话或命名任务；任务注册表只存轻量元数据。"""
    if not ctx.task:
        _save_state(ctx.port, ctx.state)
        return
    _ensure_task(ctx)
    ctx.state['updated_at'] = time.time()
    _save_state(ctx.port, ctx.state, ctx.task)
    registry = _load_registry(ctx.port)
    entry = registry.setdefault('tasks', {}).setdefault(
        ctx.task, {'created_at': ctx.state.get('created_at', time.time())})
    entry.update(status=ctx.state.get('status', 'active'), updated_at=ctx.state['updated_at'],
                 pages=len(ctx.state.get('pages') or {}))
    _save_registry(ctx.port, registry)


def _load_ctx_state(ctx, port=None):
    """headless 自动换端口时仍留在同一任务空间。"""
    if port is not None:
        ctx.port = port
    ctx.state = _load_state(ctx.port, ctx.task) if ctx.task else _load_state(ctx.port)
    _ensure_task(ctx)


def _reset_named_task_pages(port):
    """浏览器重启后，所有任务的 target id、pN 和 @n 都不能继续沿用。"""
    registry = _load_registry(port)
    for name in (registry.get('tasks') or {}):
        state = _load_state(port, name)
        for key in ('browser_id', 'tab_id', 'url', 'refs', 'pages', 'headless_port'):
            state.pop(key, None)
        state['headless'] = False
        state['next_page'] = 1
        _save_state(port, state, name)


# ----------------------------------------------------------------输出

def _out(ctx, obj, text):
    """统一出口：--json 时 obj（dict/list），否则 text（人读格式）。"""
    if ctx.json:
        print(json.dumps(obj, ensure_ascii=False))
    elif text:
        print(text)


def _bare_ref_target(cmd):
    """整行是不是「裸引用」？是 → (目标串, 附带的 --json 等开关)。

    只对 @n 开头的行生效：`@1`、`@1 parent`、`@1 >> .price` 都按**字面**拼接回目标串
    （不再当变量解析，省得写 `@1 >> "span"`）；带其它开关（除 --json）就不算裸引用。
    返回 (None, []) 表示交给正常子命令分发。
    """
    body, flags = [], []
    for text in cmd.tokens[1:]:
        if text.startswith('--'):
            if text != '--json':
                return None, []
            flags.append(text)
        else:
            body.append(text)
    target = ' '.join([cmd.tokens[0]] + body)
    try:
        return (target, flags) if _parse_ref_chain(target) else (None, [])
    except _CliError as e:
        if len(body) == 0:
            return None, []      # 形如 @abc：不是引用，交给子命令去报错
        _fail(str(e))


def _echo_ref(ctx, target):
    """单行 @n / @n 链 = 回显目标元素摘要（只读：不动 @n 缓存，同 IPython 看值）。"""
    ele, err = _revive_target(ctx, target)
    if err:
        _fail(err)
    if ele is None:   # @n 复活不了（页面跳转等）：给明确原因
        _fail(f'引用 {target} 不存在（页面跳转后 @n 会失效，重新 find/pick）')
    info = _ele_brief(ele)
    id_part = f" id={info['id']!r}" if info['id'] else ''
    _out(ctx, {'target': target, **info},
         f"{target}  <{info['tag']}>{id_part}  {info['text']}")


def _out_plain(ctx, value):
    """裸变量回显：人读用 str()（@1 / 3 / ['a', 'b']），--json 用原生值。"""
    if ctx.json:
        print(json.dumps(value, ensure_ascii=False))
    else:
        print(value)


def _fail(msg, code=1):
    """统一错误出口：抛给 main 处理，脚本模式才能在错误上补「第 N 行」。"""
    raise _CliError(msg, code)


class _CliError(Exception):
    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


# ----------------------------------------------------------------浏览器与定位

def _ele_brief(ele):
    # iframe/frame/object 查到即被包装成 Frame 对象：摘要取它的 <iframe> 元素本身
    if getattr(ele, '_type', None) == 'Frame':
        ele = ele.frame_ele
    text = (ele.text or '').replace('\n', ' ').strip()
    return {'tag': ele.tag, 'id': ele.attr('id'),
            'text': text[:_TEXT_SNIPPET] + ('…' if len(text) > _TEXT_SNIPPET else '')}


def _snapshot_brief(ele):
    """快照引用摘要：走 JS 读 id，避开同域 Frame 独立 session 的 nodeId 转换问题。"""
    if getattr(ele, '_type', None) == 'Frame':
        ele = ele.frame_ele
    text = (ele.text or '').replace('\n', ' ').strip()
    return {'tag': ele.tag, 'id': ele.run_js('return this.id || null;'),
            'text': text[:_TEXT_SNIPPET] + ('…' if len(text) > _TEXT_SNIPPET else '')}


def _ref_owners(ele):
    """元素所在的 iframe 链：由外到内各层宿主元素的 backendNodeId（顶层元素为 []）。

    跨进程 iframe（真实 Chrome 默认开站点隔离，跨站 iframe 都是）里的节点只属于那个 frame 的
    target：把引用绑在顶层标签页上，下一条 text/input 就会报「不属于本文档」。"""
    hosts = []
    owner = ele.owner
    while getattr(owner, '_type', None) == 'Frame':
        host = owner.frame_ele
        hosts.append(host._backend_id)
        owner = host.owner
    hosts.reverse()
    return hosts


def _save_refs(ctx, eles):
    ctx.state['tab_id'] = ctx.tab.tab_id
    ctx.state['url'] = ctx.tab.url
    ctx.state['refs'] = [{'backend_id': e._backend_id, 'owners': _ref_owners(e), **_ele_brief(e)}
                        for e in eles[:_MAX_REFS]]
    _save_ctx(ctx)


def _revive_ref(ctx, target):
    """@n 引用复活：成功返回 (ele, None)，失败返回 (None, 原因)。"""
    refs = ctx.state.get('refs') or []
    try:
        index = int(target[1:])
    except ValueError:
        index = 0
    if not 1 <= index <= len(refs):
        return None, f'引用 {target} 不存在（当前缓存 {len(refs)} 条，请先 find）'
    ref = refs[index - 1]
    if ctx.state.get('tab_id') != ctx.tab.tab_id:
        return None, '引用属于另一个标签页，请在本页重新 find'
    try:
        page = ctx.tab
        for host_id in ref.get('owners', ()):      # 按存下的链逐层重建 Frame 对象
            page = _as_frame(Element(page, backend_id=host_id))
        ele = Element(page, backend_id=ref['backend_id'])  # 三 id 懒互转，构造零开销
        _ = ele.tag  # 触发一次 describeNode，验证节点还活着
    except BaseError:
        return None, f'引用 {target} 已失效（页面大概跳转过），请重新 find'
    return ele, None


_REF_HEAD = re.compile(r'^@(\d+)')
_CSS_SEG_RE = re.compile(r'^\s*\??\s*css\s*[:=]\s*')
_AXIS_NAMES = ('parent', 'next', 'prev')
_AXIS_RE = re.compile(r'(parent|next|prev)(?![A-Za-z0-9_.\-])')
_FRAME_TAGS = ('iframe', 'frame', 'object')

_MODIFIERS = {'ctrl': Keys.CTRL, 'control': Keys.CTRL, 'alt': Keys.ALT, 'shift': Keys.SHIFT,
              'meta': Keys.META, 'cmd': Keys.META}
_NAMED_KEYS = {'enter': Keys.ENTER, 'return': Keys.RETURN, 'tab': Keys.TAB, 'escape': Keys.ESCAPE,
               'esc': Keys.ESCAPE, 'backspace': Keys.BACKSPACE, 'delete': Keys.DELETE, 'del': Keys.DELETE,
               'space': Keys.SPACE, 'up': Keys.UP, 'down': Keys.DOWN, 'left': Keys.LEFT, 'right': Keys.RIGHT,
               'pageup': Keys.PAGE_UP, 'pagedown': Keys.PAGE_DOWN, 'home': Keys.HOME, 'end': Keys.END,
               'arrowup': Keys.UP, 'arrowdown': Keys.DOWN, 'arrowleft': Keys.LEFT, 'arrowright': Keys.RIGHT}
_NAMED_KEYS.update({f'f{i}': getattr(Keys, f'F{i}') for i in range(1, 13)})


def _consume_parens(s):
    """s 以 '(' 开头 → (括号内文本, 右括号后的下标)；引号里的括号不算。"""
    depth, i, quote = 0, 0, ''
    while i < len(s):
        c = s[i]
        if quote:
            if c == quote:
                quote = ''
        elif c in '"\'':
            quote = c
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return s[1:i], i + 1
        i += 1
    raise _CliError(f'引用链的括号没有闭合：{s!r}')


def _split_chain(target, src=None):
    """按顶层 `>>`（后代）/ `>`（直接子元素）切定位链。

    引号里的 `>`、以及 `css=` 选择器里的单 `>`（CSS 组合符）不算分隔符；
    `>>` 永远是分隔符（CSS 里没有这种写法）。没有分隔符时返回 None。
    src 只用于报错信息（引用链会把自己的完整写法传进来）。
    """
    seps, i, n, quote = [], 0, len(target), None
    while i < n:
        ch = target[i]
        if quote:
            if ch == '\\':
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
        elif ch == '>':
            if i + 1 < n and target[i + 1] == '>':
                seps.append((i, '>>'))
                i += 2
                continue
            seg_start = seps[-1][0] + len(seps[-1][1]) if seps else 0
            if not _CSS_SEG_RE.match(target[seg_start:i]):
                seps.append((i, '>'))
        i += 1
    if not seps:
        return None
    head = target[:seps[0][0]].strip()
    steps = []
    for k, (pos, kind) in enumerate(seps):
        end = seps[k + 1][0] if k + 1 < len(seps) else n
        loc = target[pos + len(kind):end].strip()
        if not loc:
            raise _CliError(f'定位链缺少定位符：{src or target!r}'
                            '（写法：div.card >> .item）')
        steps.append((kind, loc))
    return head, steps


def _parse_ref_chain(target):
    """解析引用定位链，如 `@3 parent >> .price > span` / `@2 next(2)`。

    返回 (ref, steps)，step 为 (kind, arg)：
    - `('>>', 定位符)` 后代查找、`('>', 定位符)` 直接子元素
    - `('parent'|'next'|'prev', None|层数|索引|定位符)`
    不是引用链（如普通 DSL `@data-id` / `#kw`）返回 None。
    方向轴只能紧跟在 `@n` 或上一个方向轴后面；`css=` 子定位符里可以带 `>`。
    """
    m = _REF_HEAD.match(target)
    if not m:
        return None
    ref = m.group(0)
    rest = target[m.end():].lstrip()
    steps = []
    while rest and not rest.startswith('>'):
        am = _AXIS_RE.match(rest)
        if not am:
            raise _CliError(
                f'无法识别的引用步骤：{target!r}'
                '（支持 parent/next/prev，或 >> 后代 / > 直接子元素）')
        axis = am.group(1)
        rest = rest[am.end():].lstrip()
        arg = None
        if rest.startswith('('):
            content, pos = _consume_parens(rest)
            rest = rest[pos:].lstrip()
            content = content.strip()
            if not content:
                raise _CliError(f'{axis}() 的参数不能为空：{target!r}')
            if re.fullmatch(r'-?\d+', content):
                arg = int(content)
                if arg < 1:
                    raise _CliError(f'{axis}() 的参数必须是正整数：{target!r}')
            else:
                arg = content
        steps.append((axis, arg))
    if not rest:
        return ref, steps
    split = _split_chain(rest, target)
    head, tail = split if split else ('', [])
    if head:
        raise _CliError(f'无法识别的引用步骤：{target!r}（方向轴后面不能再接定位符）')
    steps.extend(tail)
    return ref, steps


def _parse_chain(target):
    """@n 链 / 普通定位符开头的链 → (head, steps)；不是链 → None。

    `find '.card >> .buy'`、`text '.card > h3'` 不用先 find 成 @n：链头可以直接写
    定位符（`@n` 仍然支持）。方向轴 parent/next/prev 只支持 @n 开头。
    """
    if _REF_HEAD.match(target):
        return _parse_ref_chain(target)
    parts = _split_chain(target)
    if parts is None:
        return None
    head, steps = parts
    if not head:
        raise _CliError(f'定位链缺少开头的定位符：{target!r}（写法：div.card >> .item）')
    return head, steps


def _ref_step(ele, kind, arg, timeout):
    """沿引用链走一步：>> 后代 / > 子元素 / parent / next / prev。"""
    if kind == '>>':
        return ele.ele(arg, timeout=timeout)
    if kind == '>':
        return ele.child(arg, timeout=timeout)
    method = getattr(ele, kind)
    if arg is None:
        return method(timeout=timeout)
    if isinstance(arg, int) and kind != 'parent':
        return method(index=arg, timeout=timeout)
    return method(arg, timeout=timeout)


def _step_all(eles, kind, arg, timeout):
    """链的一步：对当前所有元素求值，合并结果（去重、保持找到的顺序）。

    多个起点共享同一份超时预算，避免链头匹配到很多容器时等上 N 倍 timeout。
    """
    out, seen = [], set()
    end = time.monotonic() + max(.01, timeout)
    total = len(eles)
    for n, ele in enumerate(eles):
        left = end - time.monotonic()
        if n and left <= 0:
            break
        t = max(.02, left if total == 1 else left / (total - n))
        if kind == '>>':
            got = ele.eles(arg, timeout=t)
        elif kind == '>':
            got = ele.children(arg, timeout=t)
        else:
            got = [_ref_step(ele, kind, arg, t)]
        for got_ele in got or ():
            if isinstance(got_ele, NoneElement):
                continue
            key = getattr(got_ele, '_backend_id', None)
            key = key if key is not None else id(got_ele)
            if key in seen:
                continue
            seen.add(key)
            out.append(got_ele)
    return out


def _as_frame(ele):
    """iframe/frame/object 元素 → Frame 对象（与 find 首次查到时的包装一致）。

    引用复活出来的是普通 Element，`>>` 只能走 this.contentDocument（仅同域）；
    包装成 Frame 后同域、异域（OOPIF）都能进到 frame 文档里查找。"""
    if ele.tag not in _FRAME_TAGS:
        return ele
    return _get_node_by_backend_id(ele.owner, ele._backend_id) or ele


def _chain_elements(ctx, head, steps, timeout, src=None):
    """定位链 → (匹配列表, 错误)；head 是 @n 或普通定位符，每一步都对全部元素求值。"""
    src = src or head
    if _REF_HEAD.fullmatch(head):
        ele, err = _revive_ref(ctx, head)
        if err:
            return [], err
        scope = [ele]
    else:
        try:
            scope = list(ctx.tab.eles(head, timeout=timeout))
        except BaseError as e:
            return [], f'{head}：{e}'
    if not scope:
        return [], None
    if steps and steps[0][0] in ('>>', '>'):
        scope = [_as_frame(e) for e in scope]
    for kind, arg in steps:
        if not scope:
            return [], None
        try:
            scope = _step_all(scope, kind, arg, timeout)
        except BaseError as e:
            return [], f'{src}：{e}'
    return scope, None


def _revive_target(ctx, target):
    """@n / 定位链 → (ele, None)；不是链 → (None, None)；失败 → (None, 原因)。"""
    try:
        chain = _parse_chain(target)
    except _CliError as e:
        return None, str(e)
    if chain is None:
        return None, None
    eles, err = _chain_elements(ctx, chain[0], chain[1], ctx.timeout, target)
    if err:
        return None, err
    if not eles:
        return None, f'未找到：{target}（timeout={ctx.timeout}s）'
    return eles[0], None


def _find_matches(ctx, locator, timeout=None):
    """find 的目标 → (eles, err)；@n / 普通定位符开头都能接 >> / > 定位链。

    timeout 省略时用当前 --timeout（`let ok = exists …` 会传入自己的探测超时）。
    """
    timeout = ctx.timeout if timeout is None else timeout
    try:
        chain = _parse_chain(locator)
    except _CliError as e:
        return [], str(e)
    if chain is None:
        try:
            return list(ctx.tab.eles(locator, timeout=timeout)), None
        except BaseError as e:
            return [], f'{locator}：{e}'
    return _chain_elements(ctx, chain[0], chain[1], timeout, locator)


def _resolve(ctx, target, method):
    """@n（可带方向轴/子定位链）走引用复活，否则按 DSL 定位符查找。"""
    ele, err = _revive_target(ctx, target)
    if err:
        _fail(err)
    if ele is not None:
        return ele
    ele = ctx.tab.ele(target, timeout=ctx.timeout)
    if isinstance(ele, NoneElement):
        _fail(f'未找到：{target!r}（{method}，timeout={ctx.timeout}s）')
    return ele


# ----------------------------------------------------------------子命令

def _page_label(ctx, tab_id):
    for label, owned_id in (ctx.state.get('pages') or {}).items():
        if owned_id == tab_id:
            return label
    return None


def _register_page(ctx, tab):
    """把新建/adopt 的页面纳入当前任务，分配永不复用的 pN。"""
    if not ctx.task:
        return None
    existing = _page_label(ctx, tab.tab_id)
    if existing:
        return existing
    pages = ctx.state.setdefault('pages', {})
    number = ctx.state.get('next_page', 1)
    while f'p{number}' in pages:
        number += 1
    label = f'p{number}'
    pages[label] = tab.tab_id
    ctx.state['next_page'] = number + 1
    return label


def _forget_page(ctx, tab_id):
    label = _page_label(ctx, tab_id)
    if label:
        ctx.state.get('pages', {}).pop(label, None)
    return label


def _resolve_page(ctx, target):
    """pN 只查当前任务拥有的页面；完整/前缀 target id 查浏览器全部标签。"""
    if target and re.fullmatch(r'p\d+', target.lower()):
        if not ctx.task:
            _fail('pN 页面别名只在命名任务空间中可用（先用 --task NAME 或 task use NAME）')
        label = target.lower()
        tab_id = (ctx.state.get('pages') or {}).get(label)
        if not tab_id or tab_id not in ctx.browser.tab_ids:
            _fail(f'当前任务没有有效页面 {label}（pages 查看任务页面）')
        return ctx.browser.get_tab(tab_id), label
    ids = [t for t in ctx.browser.tab_ids if t.startswith(target)] if target else []
    if len(ids) != 1:
        _fail(f'id 前缀 {target!r} 匹配到 {len(ids)} 个标签页，请加长前缀（tabs 查看）')
    tab_id = ids[0]
    return ctx.browser.get_tab(tab_id), _page_label(ctx, tab_id)


def _select_owned_or_none(ctx):
    """release/close/finish 后选择下一个任务页面；没有就明确保持 None。"""
    if not ctx.task:
        return
    for label, tab_id in sorted((ctx.state.get('pages') or {}).items(),
                                key=lambda item: int(item[0][1:])):
        if tab_id in ctx.browser.tab_ids:
            ctx.tab = ctx.browser.get_tab(tab_id)
            ctx.state['tab_id'] = tab_id
            return
    ctx.tab = None
    ctx.state['tab_id'] = None


def cmd_open(ctx, a):
    # 命名任务的第一次 open 自动新建；也不会在 unowned 的当前用户标签里导航。
    owned = ctx.tab is not None and _page_label(ctx, ctx.tab.tab_id)
    create = a.new or ctx.tab is None or (ctx.task and not owned)
    tab = ctx.browser.new_tab(a.url) if create else ctx.tab
    if not create:
        tab.get(a.url)
    ctx.tab = tab
    ctx.state['tab_id'] = tab.tab_id
    ctx.state['refs'] = []
    page = _register_page(ctx, tab)
    _save_ctx(ctx)
    _out(ctx, {'task': ctx.task, 'page': page, 'tab_id': tab.tab_id, 'url': tab.url, 'title': tab.title},
         f"{page + '  ' if page else ''}{tab.tab_id}  {tab.title}\n{tab.url}")


def cmd_tabs(ctx, a):
    tabs = []
    for tid in ctx.browser.tab_ids:
        t = ctx.browser.get_tab(tid)
        row = {'tab_id': tid, 'title': t.title, 'url': t.url}
        if ctx.task:
            row['page'] = _page_label(ctx, tid)
            row['owned'] = bool(row['page'])
        tabs.append(row)
    cur = ctx.state.get('tab_id')
    if ctx.json:
        _out(ctx, tabs, '')
        return
    for t in tabs:
        mark = '*' if t['tab_id'] == cur else ' '
        page = f"{t['page']:<4}" if ctx.task and t.get('page') else ('     ' if ctx.task else '')
        print(f"{mark} {page}{t['tab_id'][:12]}  {t['title'][:30]:<30}  {t['url'][:70]}")


def cmd_pages(ctx, a):
    if not ctx.task:
        _fail('pages 只列命名任务拥有的页面；tabs 可查看浏览器全部标签')
    ids = set(ctx.browser.tab_ids)
    pages = ctx.state.get('pages') or {}
    stale = [label for label, tab_id in pages.items() if tab_id not in ids]
    for label in stale:
        pages.pop(label, None)
    if stale:
        if ctx.state.get('tab_id') not in ids:
            ctx.state['tab_id'] = None
            ctx.tab = None
        _save_ctx(ctx)
    rows = []
    for label, tab_id in sorted(pages.items(), key=lambda item: int(item[0][1:])):
        tab = ctx.browser.get_tab(tab_id)
        rows.append({'page': label, 'tab_id': tab_id, 'title': tab.title, 'url': tab.url,
                     'current': tab_id == ctx.state.get('tab_id')})
    _out(ctx, rows, '') if ctx.json else None
    if not ctx.json:
        if not rows:
            print(f'任务 {ctx.task!r} 还没有页面（open 新建，或 adopt 接管）')
        for row in rows:
            mark = '*' if row['current'] else ' '
            print(f"{mark} {row['page']:<4} {row['tab_id'][:12]}  {row['title'][:30]:<30}  {row['url'][:70]}")


def cmd_tab(ctx, a):
    tab, page = _resolve_page(ctx, a.id)
    tab.activate()
    ctx.tab = tab
    ctx.state['tab_id'] = tab.tab_id
    ctx.state['refs'] = []
    _save_ctx(ctx)
    _out(ctx, {'task': ctx.task, 'page': page, 'tab_id': tab.tab_id, 'url': tab.url, 'title': tab.title},
         f"{page + '  ' if page else ''}{tab.tab_id}  {tab.title}\n{tab.url}")


def cmd_adopt(ctx, a):
    if not ctx.task:
        _fail('adopt 需要命名任务空间（--task NAME 或 task use NAME）')
    if a.id:
        tab, _ = _resolve_page(ctx, a.id)
    else:
        tab = ctx.tab or ctx.browser.latest_tab
    page = _register_page(ctx, tab)
    tab.activate()
    ctx.tab = tab
    ctx.state.update(tab_id=tab.tab_id, refs=[])
    _save_ctx(ctx)
    _out(ctx, {'task': ctx.task, 'page': page, 'tab_id': tab.tab_id,
               'url': tab.url, 'title': tab.title},
         f'已把 {tab.tab_id} 接管为 {page}\n{tab.title}\n{tab.url}')


def cmd_release(ctx, a):
    if not ctx.task:
        _fail('release 需要命名任务空间')
    target = a.id or ctx.state.get('tab_id')
    if not target:
        _fail('当前任务没有可释放的页面')
    tab, page = _resolve_page(ctx, target)
    if not page:
        _fail('只能 release 当前任务拥有的页面（adopt/open 进来的页面）')
    _forget_page(ctx, tab.tab_id)
    if ctx.state.get('tab_id') == tab.tab_id:
        ctx.state['refs'] = []
        _select_owned_or_none(ctx)
    _save_ctx(ctx)
    _out(ctx, {'task': ctx.task, 'released': page, 'tab_id': tab.tab_id, 'closed': False},
         f'已释放 {page}（{tab.tab_id}）；页面保留给用户，未关闭')


def _switch_task(ctx, name):
    ctx.task = _task_name(name)
    _load_ctx_state(ctx)
    _ensure_task(ctx)
    registry = _load_registry(ctx.port)
    registry['current'] = ctx.task
    _save_registry(ctx.port, registry)
    _save_ctx(ctx)
    if ctx.browser is not None:
        tab_id = ctx.state.get('tab_id')
        ctx.tab = ctx.browser.get_tab(tab_id) if tab_id and tab_id in ctx.browser.tab_ids else None


def cmd_task(ctx, a):
    registry = _load_registry(ctx.port)
    if a.action == 'use':
        _switch_task(ctx, a.name)
        _out(ctx, {'task': ctx.task, 'status': ctx.state.get('status', 'active'),
                   'pages': list((ctx.state.get('pages') or {}).keys())},
             f'已切换到任务空间 {ctx.task!r}')
        return
    if a.action == 'default':
        registry['current'] = None
        _save_registry(ctx.port, registry)
        ctx.task = None
        ctx.state = _load_state(ctx.port)
        if ctx.browser is not None:
            ctx.tab = ctx.browser.latest_tab
        _out(ctx, {'task': None}, '已切回默认（非任务空间）会话')
        return
    if a.action == 'show':
        _out(ctx, {'task': ctx.task, 'status': ctx.state.get('status') if ctx.task else None,
                   'pages': list((ctx.state.get('pages') or {}).keys()),
                   'current_tab': ctx.state.get('tab_id')},
             (f"任务：{ctx.task}\n状态：{ctx.state.get('status', 'active')}\n"
              f"页面：{', '.join((ctx.state.get('pages') or {}).keys()) or '（无）'}")
             if ctx.task else '当前是默认（非任务空间）会话')
        return
    rows = []
    for name, entry in (registry.get('tasks') or {}).items():
        state = _load_state(ctx.port, name)
        rows.append({'task': name, 'status': state.get('status', entry.get('status', 'active')),
                     'pages': list((state.get('pages') or {}).keys()),
                     'current': name == registry.get('current')})
    if ctx.json:
        _out(ctx, rows, '')
        return
    if not rows:
        print('还没有任务空间（task use NAME 创建并切换）')
    for row in rows:
        mark = '*' if row['current'] else ' '
        print(f"{mark} {row['task']:<24} {row['status']:<8} "
              f"pages={','.join(row['pages']) or '-'}")


def cmd_handoff(ctx, a):
    if not ctx.task:
        _fail('handoff 需要命名任务空间')
    if ctx.tab is not None:
        ctx.tab.activate()
    ctx.state.update(status='handoff', handoff_at=time.time(), handoff_message=a.message or '')
    _save_ctx(ctx)
    _out(ctx, {'task': ctx.task, 'status': 'handoff', 'page': _page_label(ctx, ctx.state.get('tab_id')),
               'message': a.message or ''},
         f'已把任务 {ctx.task!r} 交给人操作；恢复前需 takeover')


def cmd_takeover(ctx, a):
    if not ctx.task:
        _fail('takeover 需要命名任务空间')
    ctx.state['status'] = 'active'
    ctx.state.pop('handoff_at', None)
    ctx.state.pop('handoff_message', None)
    _save_ctx(ctx)
    _out(ctx, {'task': ctx.task, 'status': 'active'}, f'已取回任务 {ctx.task!r} 的控制权')


def cmd_finish(ctx, a):
    if not ctx.task:
        _fail('finish 只结束命名任务空间；默认会话直接退出即可')
    name = ctx.task
    pages = dict(ctx.state.get('pages') or {})
    valid_ids = set(ctx.browser.tab_ids)
    pages = {label: tab_id for label, tab_id in pages.items() if tab_id in valid_ids}
    keep_ids = set()
    if a.keep_all:
        keep_ids = set(pages.values())
    for target in a.keep or []:
        tab, page = _resolve_page(ctx, target)
        if not page or tab.tab_id not in pages.values():
            _fail(f'--keep 只能保留当前任务页面：{target!r}')
        keep_ids.add(tab.tab_id)

    closed, kept = [], []
    for label, tab_id in sorted(pages.items(), key=lambda item: int(item[0][1:])):
        if tab_id in keep_ids:
            kept.append({'page': label, 'tab_id': tab_id})
            continue
        if len(ctx.browser.tab_ids) <= 1:
            # Browser.close_tabs 的既有保护：最后一个标签会退出浏览器。finish 明确不这么做。
            kept.append({'page': label, 'tab_id': tab_id, 'reason': 'last_tab'})
            continue
        ctx.browser.get_tab(tab_id).close()
        closed.append({'page': label, 'tab_id': tab_id})
    registry = _load_registry(ctx.port)
    (registry.get('tasks') or {}).pop(name, None)
    if registry.get('current') == name:
        registry['current'] = None
    _save_registry(ctx.port, registry)
    _state_file(ctx.port, name).unlink(missing_ok=True)
    ctx.task = None
    ctx.state = _load_state(ctx.port)
    if ctx.browser.tab_ids:
        ctx.tab = ctx.browser.latest_tab
        ctx.state.update(tab_id=ctx.tab.tab_id, refs=[])
        _save_ctx(ctx)
    else:
        ctx.tab = None
    _out(ctx, {'task': name, 'finished': True, 'closed': closed, 'kept': kept},
         f'已结束任务 {name!r}；关闭 {len(closed)} 页，保留 {len(kept)} 页（均已交还用户）')


def _check_command(ctx, fn):
    """任务约束在单命令与 shell/脚本分发层共同执行。"""
    handoff_allowed = {cmd_task, cmd_tabs, cmd_pages, cmd_handoff, cmd_takeover,
                       cmd_release, cmd_finish, cmd_stop, cmd_help, cmd_explain}
    if ctx.task and ctx.state.get('status') == 'handoff' and fn not in handoff_allowed:
        _fail(f'任务 {ctx.task!r} 已 handoff 给人操作；请先 takeover')
    no_tab_allowed = handoff_allowed | {cmd_open, cmd_adopt}
    if ctx.task and ctx.tab is None and fn not in no_tab_allowed:
        _fail(f'任务 {ctx.task!r} 当前没有页面；先 open 新建，或 adopt 接管已有标签')


def cmd_find(ctx, a):
    if a.index is not None and a.all:
        _fail('--index 与 --all 不能同时使用')
    eles, err = _find_matches(ctx, a.locator)
    if err:
        _fail(err)
    if a.index is not None:
        total = len(eles)
        pos = a.index - 1 if a.index > 0 else total + a.index
        if a.index == 0 or not 0 <= pos < total:
            _fail(f'索引 {a.index} 越界：{a.locator!r} 共 {total} 个匹配')
        eles = [eles[pos]]
    elif not a.all:
        eles = eles[:10]
    _save_refs(ctx, eles)
    if ctx.json:
        _out(ctx, [{'ref': f'@{i + 1}', **_ele_brief(e)} for i, e in enumerate(eles)], '')
    elif not eles:
        print(f'未找到：{a.locator!r}')
    else:
        for i, e in enumerate(eles):
            info = _ele_brief(e)
            id_part = f" id={info['id']!r}" if info['id'] else ''
            print(f"@{i + 1:<3}<{info['tag']}>{id_part}  {info['text']}")
        if a.index is None and not a.all and len(eles) == 10:
            print('（仅显示前 10 条，--all 看全部）')


def _collect_popups(ctx, before, timeout):
    """动作后收集新 page target；任务空间内自动登记为 pN，但不擅自切页。"""
    deadline = time.monotonic() + max(0, timeout)
    new_ids = []
    while True:
        new_ids = [tid for tid in ctx.browser.tab_ids if tid not in before]
        if new_ids or time.monotonic() >= deadline:
            break
        time.sleep(.05)
    rows = []
    for tab_id in new_ids:
        try:
            tab = ctx.browser.get_tab(tab_id)
            page = _register_page(ctx, tab)
            rows.append({'page': page, 'tab_id': tab_id, 'url': tab.url, 'title': tab.title})
        except BaseError:
            rows.append({'page': None, 'tab_id': tab_id})
    return rows


def _state_ok(ele, state):
    """A1：attached/visible 的唯一判定入口，wait 与 click --expect 共用。

    attached 只要求还在文档里；visible 走 Element.states.is_visible（祖先隐藏、零尺寸、
    同源 iframe 宿主隐藏都算不可见，屏幕外仍算可见）。
    """
    if state == 'attached':
        return ele.states.is_attached
    return ele.states.is_visible


_WAIT_STATES = ('attached', 'visible')


def _poll_matches(ctx, locator, deadline):
    """在 deadline 之前反复短探测定位符，返回 (eles, err)。

    每一轮只花最多 .1s，剩下的时间留给状态判断与下一次探测；这样多个等待点共享同一个
    总超时预算，而不是每轮内部各等一次完整 timeout。
    """
    remaining = deadline - time.monotonic()
    probe = max(0, min(.1, remaining))
    return _find_matches(ctx, locator, timeout=probe)


def _wait_expect(ctx, locator, timeout, state='visible'):
    """点完之后等 expect 定位符出现**且**达到 state；命中就缓存 @1…，供后续步骤直接点。

    A1 前这里只要求「找到元素」，隐藏的常驻弹窗也会算成功。现在默认要求 visible，
    需要纯 DOM 语义时用 --expect-state attached。
    """
    deadline = time.monotonic() + max(0, timeout)
    while True:
        eles, err = _poll_matches(ctx, locator, deadline)
        if err:
            _fail(err)
        if any(_state_ok(e, state) for e in eles):
            _save_refs(ctx, eles)
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(.05)


def cmd_click(ctx, a):
    before = set(ctx.browser.tab_ids)
    attempts = 0
    fallback = None
    while True:
        attempts += 1
        ele = _resolve(ctx, a.target, 'click')
        ele.click(by_js=a.by_js)
        fallback = ele.click.fallback
        if not a.expect:
            break
        if _wait_expect(ctx, a.expect, ctx.timeout, a.expect_state):
            break
        if attempts > a.retry:
            _fail(f'点击后没有出现预期结果：{a.expect!r}（state={a.expect_state}，'
                  f'clicked {attempts} 次，timeout={ctx.timeout}s）')
        print(f'[WARN] 第 {attempts} 次点击后没有出现 {a.expect!r}'
              f'（state={a.expect_state}），重试', file=sys.stderr)
    popups = _collect_popups(ctx, before, ctx.timeout if a.wait_popup else .15)
    if a.wait_popup and not popups:
        _fail(f'点击后没有出现新标签页（timeout={ctx.timeout}s）')
    dialog = None
    if ctx.tab.states.has_alert:
        alert = ctx.tab._alert
        dialog = {'type': alert.type, 'message': alert.text, 'default': alert.defaultPrompt}
    if popups:
        _save_ctx(ctx)
    result = {'clicked': a.target, 'tab_id': ctx.tab.tab_id, 'url': ctx.tab.url,
              'popups': popups, 'dialog': dialog}
    if fallback:
        result['fallback'] = fallback
    if a.expect:
        result['attempts'] = attempts
        result['expect'] = a.expect
        result['expect_state'] = a.expect_state
    lines = [f'已点击 {a.target}']
    if fallback == 'finish-animations':
        lines[0] += '（目标尺寸为 0，已先结束动画）'
    elif fallback == 'js-click':
        lines[0] += '（目标尺寸为 0，已改用 JS 点击）'
    lines += [f"新标签页：{p.get('page') or '-'}  {p['tab_id']}  {p.get('url', '')}" for p in popups]
    if dialog:
        lines.append(f"对话框：{dialog['type']}  {dialog['message']}（用 dialog --accept/--dismiss 处理）")
    _out(ctx, result, '\n'.join(lines))


def _prepare_drag(ele):
    """拖拽前滚动到可见；尺寸为 0 时复用 click 的「结束动画」兜底。"""
    try:
        ele.scroll.to_see()
        rect = ele.rect.viewport_corners
    except BaseError:
        rect = None
    _ensure_clickable(ele, rect)


def cmd_drag(ctx, a):
    if (a.to is None) == (a.offset is None):
        _fail('drag 需要 <to> 或 --offset X,Y（二选一）')
    if a.duration < 0:
        _fail(f'--duration 不能为负数：{a.duration}')
    src = _resolve(ctx, a.target, 'drag')
    _prepare_drag(src)
    try:
        if a.offset is not None:
            parts = a.offset.split(',')
            if len(parts) != 2:
                _fail(f'--offset 格式应为 X,Y（像素），收到：{a.offset!r}')
            try:
                dx, dy = int(parts[0]), int(parts[1])
            except ValueError:
                _fail(f'--offset 格式应为 X,Y（像素），收到：{a.offset!r}')
            src.drag(dx, dy, duration=a.duration)
            payload = {'drag': a.target, 'offset': [dx, dy], 'duration': a.duration}
            text = f'已拖拽 {a.target} → 位移 {dx},{dy}'
        else:
            dst = _resolve(ctx, a.to, 'drag')
            _prepare_drag(dst)
            src.drag_to(dst, duration=a.duration)
            payload = {'drag': a.target, 'to': a.to, 'duration': a.duration}
            text = f'已拖拽 {a.target} → {a.to}'
    except BaseError as e:
        try:
            src.owner.actions.release()
        except Exception:
            pass
        _fail(f'拖拽失败：{e}')
    _out(ctx, payload, text)


def cmd_download(ctx, a):
    ele = _resolve(ctx, a.target, 'download')
    mission = ele.click.to_download(save_path=a.path, rename=a.rename, suffix=a.suffix,
                                    new_tab=a.new_tab, by_js=a.by_js, timeout=ctx.timeout,
                                    file_exists=a.file_exists)
    if not mission:
        _fail(f'点击后没有捕获到下载（timeout={ctx.timeout}s）')
    path = mission.wait(show=False, timeout=ctx.timeout)
    if not path and mission.state not in ('skipped', 'skip'):
        _fail(f'下载未完成：state={mission.state}（timeout={ctx.timeout}s）')
    _out(ctx, {'id': mission.id, 'name': mission.name, 'state': mission.state,
               'path': str(path) if path else None, 'url': mission.url, 'tab_id': mission.tab_id},
         f'下载{mission.state}：{path or mission.name or mission.url}')


def cmd_upload(ctx, a):
    ele = _resolve(ctx, a.target, 'upload')
    paths = []
    for f in a.files:
        p = Path(f).expanduser()
        if not p.is_file():
            _fail(f'文件不存在：{p.resolve()}')
        paths.append(str(p.resolve()))
    try:
        ele.click.to_upload(paths, by_js=a.by_js)
    except BaseError as e:                 # 比如页面上根本没有 file input
        _fail(f'上传失败：{e}（目标不是文件输入框？可试试 --by-js）')
    _out(ctx, {'upload': a.target, 'files': paths},
         '已上传 → ' + '、'.join(paths))


def cmd_input(ctx, a):
    ele = _resolve(ctx, a.target, 'input')
    ele.input(a.text, clear=True)
    val = ele.property('value') or ''
    _out(ctx, {'input': a.target, 'value': val}, f'已输入 → {val!r}')


def _parse_keys(text):
    """'ctrl+a' → (Keys.CTRL, 'a')；'Enter' → (Keys.ENTER,)；'ctrl++' → (Keys.CTRL, '+')。"""
    parts = re.split(r'(?<!\+)\+', text)      # 末尾的 '+'（如 ctrl++）是加号键本身，不当分隔符
    key = parts.pop()
    if key == '':
        key = '+'
    mods = []
    for part in parts:
        mod = _MODIFIERS.get(part.lower())
        if mod is None:
            _fail(f'未知的修饰键：{part!r}（可用 ctrl / alt / shift / meta）')
        mods.append(mod)
    return (*mods, _NAMED_KEYS.get(key.lower(), key))


def cmd_press(ctx, a):
    """在目标上按键。走真实按键事件（Input.dispatchKeyEvent），不是 insertText：
    页面的 keydown 监听、表单隐式提交、快捷键都收得到。"""
    ele = _resolve(ctx, a.target, 'press')
    modifier, keys = keys_to_typing(_parse_keys(a.keys))
    if not keys:
        _fail(f'没有可按的键：{a.keys!r}')
    if ele.tag == 'body':
        # 页面级按键（录制器在“谁都没焦点”时生成的写法）：焦点可能还在 iframe 里，
        # DOM.focus(body) 拉不回来，先让当前焦点元素失焦
        ele._run_js('if (document.activeElement && document.activeElement !== this) document.activeElement.blur();'
                    'return true;')
    ele._input_focus()
    for key in keys:
        send_key(ele.owner, modifier, '\n' if key == Keys.ENTER else key)
    _out(ctx, {'pressed': a.keys, 'target': a.target}, f'已按下 {a.keys}（{a.target}）')


def cmd_select(ctx, a):
    """下拉框选择：默认按选项文本，--by value 按 option 的 value，--by index 按序号（1 起）。"""
    ele = _resolve(ctx, a.target, 'select')
    if ele.tag != 'select':
        _fail(f'select 只能用于 <select> 元素，目标是 <{ele.tag}>')
    choose = getattr(ele.select, f'by_{a.by}')
    for value in a.values:
        choose(int(value) if a.by == 'index' else value)
    picked = [o.text for o in ele.select.selected_options]
    _out(ctx, {'selected': picked, 'by': a.by}, ' → '.join(picked) if picked else '未选中任何选项')


def cmd_text(ctx, a):
    text = _resolve(ctx, a.target, 'text').text
    _out(ctx, {'text': text}, text or '')


def cmd_attr(ctx, a):
    v = _resolve(ctx, a.target, 'attr').attr(a.name)
    _out(ctx, {'attr': a.name, 'value': v}, '' if v is None else str(v))


def cmd_html(ctx, a):
    html = _resolve(ctx, a.target, 'html').html
    _out(ctx, {'html': html}, html)


def cmd_snapshot(ctx, a):
    """无障碍语义快照；可操作节点接入与 find 相同的 @n 引用缓存。"""
    page, target = ctx.tab, None
    if a.target:
        target = _resolve(ctx, a.target, 'snapshot')
        if getattr(target, '_type', None) != 'Frame' and target.tag in _FRAME_TAGS:
            target = _as_frame(target)         # @n 复活默认是宿主 Element，这里转成 Frame
        if getattr(target, '_type', None) == 'Frame':
            page, target = target, None       # 目标是 Frame：读取 frame 的整个文档
        else:
            page = target.owner               # 子树可能位于同域/跨域 Frame
    try:
        result = page.snapshot(target=target, full=a.full, max_nodes=a.max)
    except (BaseError, ValueError) as e:
        _fail(f'获取语义快照失败：{e}')

    # AX 的 StaticText 常对应文本节点，因此只给明确可操作的 Element 角色分配引用。
    pairs = []
    for node in result['nodes']:
        backend_id = node.get('backend_id')
        if node.get('role') not in ACTIONABLE_ROLES or backend_id is None:
            continue
        try:
            ele = Element(page, backend_id=backend_id)
            if not ele.tag or ele.tag.startswith('#'):
                continue
            if node['role'] == 'link':
                node['href'] = ele.run_js('return this.getAttribute("href");')
            pairs.append((node, _as_frame(ele)))
        except BaseError:
            continue                         # 快照期间节点消失：保留文字，但不发失效引用

    # AX 树是一瞬间的视图，生成摘要时节点可能已消失；逐条跳过失效节点，不能让
    # 一个消失的按钮拖垮整份快照（普通 find 的 _save_refs 则保留原有严格语义）。
    ref_rows, valid_pairs = [], []
    for node, ele in pairs:
        try:
            row = {'backend_id': ele._backend_id, 'owners': _ref_owners(ele), **_snapshot_brief(ele)}
        except BaseError:
            continue
        ref_rows.append(row)
        valid_pairs.append((node, ele))
        if len(ref_rows) >= _MAX_REFS:
            break
    ctx.state['tab_id'] = ctx.tab.tab_id
    ctx.state['url'] = ctx.tab.url
    ctx.state['refs'] = ref_rows
    _save_ctx(ctx)
    for i, (node, _) in enumerate(valid_pairs, 1):
        node['ref'] = f'@{i}'
    result.update({'tab_id': ctx.tab.tab_id, 'url': ctx.tab.url, 'title': ctx.tab.title,
                   'refs': len(ref_rows)})
    if ctx.json:
        _out(ctx, result, '')
        return

    lines = []
    for node in result['nodes']:
        role = node.get('role') or 'unknown'
        name = node.get('name')
        text = json.dumps(str(name), ensure_ascii=False) if name not in (None, '') else ''
        ref = node.get('ref', '')
        extras = []
        if node.get('value') not in (None, ''):
            extras.append('value=' + json.dumps(str(node['value']), ensure_ascii=False))
        if node.get('href') is not None:
            extras.append('href=' + json.dumps(str(node['href']), ensure_ascii=False))
        props = node.get('properties') or {}
        for key in ('checked', 'selected', 'expanded', 'pressed', 'focused', 'disabled',
                    'required', 'readonly', 'level', 'valuemin', 'valuemax'):
            value = props.get(key)
            if value not in (None, False, '') or (key in ('checked', 'selected', 'expanded', 'pressed')
                                                  and value is not None):
                extras.append(f'{key}={json.dumps(value, ensure_ascii=False)}')
        if node.get('description'):
            extras.append('description=' + json.dumps(str(node['description']), ensure_ascii=False))
        suffix = (' ' + ' '.join(extras)) if extras else ''
        lines.append(f"{'  ' * node['depth']}{ref:<5}{role}{(' ' + text) if text else ''}{suffix}")
    if result['truncated']:
        lines.append(f"… 已截断：显示 {result['count']}/{result['total']} 个节点，"
                     f"用 --max 提高上限或给 target 只看子树")
    print('\n'.join(lines) if lines else '（没有可显示的无障碍节点）')


def _wait_selector(ctx, a):
    """轮询 DSL/@n 链，四种状态共用一个总超时（而不是每个阶段各等一次）。

    attached/visible 走与 click --expect 同一个 _state_ok：多匹配时任意一个满足即可。
    hidden 要求**所有**匹配都不可见（避免两个匹配里一个隐藏就立刻返回）；不存在也算满足。
    """
    deadline = time.monotonic() + ctx.timeout
    while True:
        try:
            eles, err = _poll_matches(ctx, a.value, deadline)
            if err:
                # 对已失效的 @n / 定位链而言，hidden/detached 已经成立；定位链语法
                # 错误仍由 _parse_chain 抛出，不会被当成“元素消失”吞掉。
                if a.state in ('hidden', 'detached') and _parse_chain(a.value):
                    return None
                _fail(err)
            if a.state in _WAIT_STATES:
                for ele in eles:
                    if _state_ok(ele, a.state):
                        _save_refs(ctx, eles)
                        return ele
            else:
                if not eles:
                    return None              # hidden / detached：不存在即满足
                # hidden 语义也包含 detached：全都脱离文档时算满足。
                alive = [e for e in eles if e.states.is_attached]
                if not alive or (a.state == 'hidden'
                                 and not any(e.states.is_visible for e in alive)):
                    return None
                # detached 且节点仍连接时继续等。
        except (ElementLostError, ContextLostError):
            if a.state in ('hidden', 'detached'):
                return None
            raise
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _fail(f'等待元素超时：{a.value!r} 未达到 {a.state}（timeout={ctx.timeout}s）')
        time.sleep(min(.05, remaining))


def cmd_wait(ctx, a):
    kind = a.kind
    if kind != 'load' and not a.value:
        _fail(f'wait {kind} 需要一个参数')
    if kind == 'url':
        matched = ctx.tab.wait.url_change(a.value, exclude=a.exclude, exact=a.exact,
                                          timeout=ctx.timeout)
        if not matched:
            _fail(f'等待 URL 超时：{a.value!r}（timeout={ctx.timeout}s）')
        _out(ctx, {'kind': kind, 'url': ctx.tab.url, 'title': ctx.tab.title},
             f'{ctx.tab.url}\n{ctx.tab.title}')
        return
    if kind == 'selector':
        ele = _wait_selector(ctx, a)
        if ele is None:
            _out(ctx, {'kind': kind, 'selector': a.value, 'state': a.state},
                 f'已满足：{a.value} → {a.state}')
            return
        _out(ctx, {'kind': kind, 'selector': a.value, 'state': a.state,
                   'ref': '@1', **_ele_brief(ele)},
             f'已满足：{a.value} → {a.state}（@1）')
        return
    if kind == 'load':
        state = a.value or 'complete'
        if state not in ('interactive', 'complete'):
            _fail('wait load 的状态只能是 interactive 或 complete')
        if not ctx.tab.wait.load_state(state, timeout=ctx.timeout):
            _fail(f'等待加载状态超时：{state}（timeout={ctx.timeout}s）')
        _out(ctx, {'kind': kind, 'state': state, 'url': ctx.tab.url},
             f'已满足：document.readyState={state}')
        return
    value = ctx.tab.wait.function(a.value, timeout=ctx.timeout)
    if value is False:
        _fail(f'等待 JS 条件超时（timeout={ctx.timeout}s）')
    _out(ctx, {'kind': kind, 'result': value}, repr(value))


def cmd_dialog(ctx, a):
    """查看/接受/关闭 JavaScript 对话框；--next 可预置给下一次 click 触发的弹窗。"""
    if a.text is not None and not a.accept:
        _fail('--text 只能和 --accept 一起使用（用于 prompt）')
    if a.next and not (a.accept or a.dismiss):
        _fail('--next 需要同时指定 --accept 或 --dismiss')
    if not (a.accept or a.dismiss):
        if a.next:
            _fail('--next 需要同时指定 --accept 或 --dismiss')
        message = ctx.tab.handle_alert(None, timeout=0)
        if message is False:
            _out(ctx, {'open': False}, '当前没有 JavaScript 对话框')
            return
        alert = ctx.tab._alert
        _out(ctx, {'open': True, 'type': alert.type, 'message': message,
                   'default': alert.defaultPrompt}, str(message))
        return

    alert = ctx.tab._alert
    dialog_type = alert.type if alert.activated else None
    action = 'accept' if a.accept else 'dismiss'
    message = ctx.tab.handle_alert(a.accept, send=a.text, timeout=ctx.timeout, next_one=a.next)
    if message is False and not a.next:
        _fail(f'等待 JavaScript 对话框超时（timeout={ctx.timeout}s）')
    action_cn = '接受' if a.accept else '关闭'
    _out(ctx, {'open': not a.next, 'type': dialog_type, 'message': message,
               'action': action, 'next': a.next},
         f'已预置下一个对话框：{action_cn}' if a.next else f'已{action_cn}对话框：{message}')


# 祖先链在页面侧走一遍 parentElement；稳定 id/class 判定复用 pick/录制器的 locator.js
_PARENTS_JS = r'''
function () {
  var L = window.HbLocator, out = [], n = this, level = 0;
  while (n && n.nodeType === 1) {
    var tag = (n.localName || n.tagName || '').toLowerCase();
    var id = '';
    try { id = (n.id && (!L || L.isStableId(n.id))) ? n.id : ''; }
    catch (e) { id = n.id || ''; }
    var cls = [], raw = n.getAttribute('class') || '';
    raw.split(/\s+/).forEach(function (c) {
      if (!c || cls.indexOf(c) >= 0) return;
      var ok = true;
      try { ok = !L || L.isStableClass(c); } catch (e) {}
      if (ok) cls.push(c);
    });
    out.push({level: level++, tag: tag, id: id, classes: cls});
    if (tag === 'html') break;
    n = n.parentElement;
  }
  return out;
}
'''


def _ensure_locator(ctx):
    """确保当前页有**当前版本**的 HbLocator（稳定 id/class 规则与 pick / 录制器同源）。

    用 locator.js 的指纹比对 window.__hbLocatorVer：页面里残留旧副本（改过文件、
    上一个 hb 进程注入的）也会重装，免得规则更新后旧页面继续用老判断。
    """
    from .picker import _locator_source, locator_fingerprint   # picker 反过来要用 cli 的工具
    try:
        if ctx.tab.run_js(f'return window.__hbLocatorVer === {json.dumps(locator_fingerprint())}'):
            return
    except BaseError:
        pass
    ctx.tab.run_js(_locator_source())


def _selector_of(node):
    """节点 → tag#stable-id.stable-class… 简写（只用于展示，动态 id/class 已滤掉）。"""
    s = node.get('tag') or ''
    if node.get('id'):
        s += '#' + node['id']
    for c in node.get('classes') or []:
        s += '.' + c
    return s


# 最近的共同祖先：在页面侧用 contains() 比较（元素边界用 === / contains，不走 DOM 路径）
_COMMON_JS = r'''
function (other) {
  var a = this, b = other, L = window.HbLocator;
  if (!a || !b || !a.contains || !b.contains) return null;
  function info(el, lv) {
    var tag = (el.localName || el.tagName || '').toLowerCase();
    var id = '';
    try { id = (el.id && (!L || L.isStableId(el.id))) ? el.id : ''; }
    catch (e) { id = el.id || ''; }
    var cls = [], raw = el.getAttribute('class') || '';
    raw.split(/\s+/).forEach(function (c) {
      if (!c || cls.indexOf(c) >= 0) return;
      var ok = true;
      try { ok = !L || L.isStableClass(c); } catch (e) {}
      if (ok) cls.push(c);
    });
    return {level: lv, tag: tag, id: id, classes: cls};
  }
  var n = a, level = 0;
  while (n && n.nodeType === 1) {
    if (n === b || n.contains(b)) break;
    n = n.parentElement;
    level++;
  }
  if (!n) return null;
  var chain = [], m = a, lv = 0;
  while (m && m.nodeType === 1) {
    chain.push(info(m, lv));
    if (m === n) break;
    m = m.parentElement;
    lv++;
  }
  var up_b = -1, k = 0;
  for (var q = b; q && q.nodeType === 1; q = q.parentElement, k++) {
    if (q === n) { up_b = k; break; }
  }
  return {level: level, up_b: up_b, chain: chain, b: info(b, 0)};
}
'''


def _common_data(ctx, ele_a, ele_b):
    """两个元素 → 最近共同祖先的数据（含各自 tag / 稳定 id / 稳定 class 与距离）。

    结果同时缓存成 @1（便于接着 `@1 >> …` 限定范围）。分开成函数是给 `hb pick parent`
    （点两个元素）复用——那条路径没有定位符可传，只拿到两个元素。
    """
    _ensure_locator(ctx)
    try:
        r = ele_a._run_js(_COMMON_JS, ele_b)
    except BaseError as e:
        _fail(f'求共同父元素失败：{e}')
    if not r:
        _fail('两个目标没有共同父元素（是否分属不同文档：shadow DOM / iframe？）')
    chain = r.get('chain') or []
    if not chain:
        _fail('取不到祖先链（元素可能已脱离文档）')
    for node in chain:
        node['selector'] = _selector_of(node)
    r['b']['selector'] = _selector_of(r['b'])
    level, up_b = int(r.get('level') or 0), int(r.get('up_b') or 0)
    lca = ele_a if level == 0 else ele_a.parent(level)
    if isinstance(lca, NoneElement):
        _fail('共同父元素已脱离文档，请重试')
    _save_refs(ctx, [lca])   # 缓存成 @1：接着 click @1 / text "@1 >> .x" 都行
    brief_a, brief_b = _ele_brief(ele_a), _ele_brief(ele_b)
    return {'a': {**chain[0], 'text': brief_a['text']},
            'b': {**r['b'], 'text': brief_b['text']},
            'level': level, 'up': {'a': level, 'b': up_b},
            'chain': chain, 'common': chain[-1]}


def _common_lines(data):
    """共同父元素的人读格式：a → 中间爸爸 → common（带距离）→ b。"""
    chain, level, up_b = data['chain'], data['level'], data['up']['b']
    rows = [('a', chain[0], data['a']['text'])]
    rows += [(f'a({n["level"]})', n, '') for n in chain[1:-1]]
    rows.append(('common', chain[-1], f'← 距 a {level} 层 / 距 b {up_b} 层（已存为 @1）'))
    rows.append(('b', data['b'], data['b']['text']))
    pad = max(len(label) for label, _, _ in rows)
    sep = chr(10)
    return sep.join(f'{label.ljust(pad)}  {node["selector"]}' + (f'  {text}' if text else '')
                    for label, node, text in rows)


def cmd_common(ctx, a):
    """两个目标（定位符 / @n）的最近共同祖先 → 打印并缓存成 @1，便于接着 `@1 >> …`。"""
    data = _common_data(ctx, _resolve(ctx, a.first, 'common'),
                        _resolve(ctx, a.second, 'common'))
    _out(ctx, data, _common_lines(data))


def cmd_parents(ctx, a):
    """目标元素自身 + 所有祖先：只报 tag / 稳定 id / 稳定 class（动态哈希、状态类都滤掉）。"""
    target = a.target or '@1'
    ele, err = _revive_target(ctx, target)
    if err:
        _fail(err)
    if ele is None:
        ele = ctx.tab.ele(target, timeout=ctx.timeout)
        if isinstance(ele, NoneElement):
            _fail(f'未找到：{target!r}（parents，timeout={ctx.timeout}s）')
    _ensure_locator(ctx)
    chain = ele._run_js(_PARENTS_JS) or []
    if not chain:
        _fail(f'{target} 取不到祖先链（可能已脱离文档）')
    for node in chain:
        node['selector'] = _selector_of(node)
    labels = [target] + [f'parent({n["level"]})' for n in chain[1:]]
    pad = max(len(x) for x in labels)
    text = '\n'.join(f'{label.ljust(pad)}  {node["selector"]}'
                     for label, node in zip(labels, chain))
    _out(ctx, chain, text)


def cmd_js(ctx, a):
    r = ctx.tab.run_js(a.code)
    _out(ctx, {'result': r}, repr(r))


_JS_BLOCK_PRELUDE = 'var hb = arguments[0];\n'   # .hb 变量表 → 块内 hb.kw / hb['1'] / hb.argv
_JS_BLOCK_OFFSET = 1                           # 块内第 k 行 = 包后脚本的第 k+1 行（首行是 prelude）
_AWAIT_RE = re.compile(r'(?<![\w$.])await\b')   # 关键字 await（排除 obj.await / foo_await）


def _needs_async(code):
    """块里出现 await → 包成 async function。

    保守：任何 await 都包（含嵌套函数里的），对已合法代码无副作用；
    不包就一直报 ‘await is only valid in async functions’。
    """
    return bool(_AWAIT_RE.search(code))


def _js_is_expr(code):
    """`let x = js "…"` 里，代码是单表达式还是函数体。

    含 `;`、换行，或显式以 return 开头 → 函数体（与围栏块一致）；
    否则按单表达式求值（自动补 return），这样 `let t = js "document.title"` 也能用。
    """
    text = code.strip()
    return not (text.startswith('return') or ';' in text or '\n' in text)


def _run_js_wrapped(ctx, code, env, expr=False, where='js '):
    """把 JS 代码包成函数体执行，注入 hb 变量表并统一错误行号。

    围栏块与 `let x = js` 共用：包装方式、hb 注入、异常映射必须完全一致，
    区别只有 expr（单表达式自动补 return）。
    """
    body = f'return ({code});' if expr else code
    head = 'async function(){' if _needs_async(body) else 'function(){'
    script = head + _JS_BLOCK_PRELUDE + body + '\n}'
    try:
        return ctx.tab.run_js(script, dict(env.variables))
    except JavaScriptError as e:
        desc = e.desc or str(e)
        detail = desc.splitlines()[0] if desc else 'JS 执行出错'
        inner = e.line - _JS_BLOCK_OFFSET if e.line else 0   # 代码内行号（1 起）
        _fail(f'{where}第 {inner} 行：{detail}' if inner >= 1 else detail)


def _exec_js_block(ctx, blk, args, env):
    """```js 围栏块：原文执行，不分词、不插值（${} 是 JS 自己的模板串）。

    - 自己包成函数体再交给库：绕开 run_js 的 is_js_func 启发式（多行代码常以
      function 开头、以 } 结尾），并让库报的行号与块内行号一一对应。
    - 块内出现 await → 包成 async function（包装只加 4-9 个字符、不加行，
      行号映射不变），顶层 await 不再报 SyntaxError。
    - .hb 变量表作为参数传入，块内用 hb.kw、hb['1']、hb.argc、hb.argv 取用。
    - JS 抛异常 → 报「块内第 N 行」（外层再补开栏所在行号）。
    """
    if args.echo:
        print(f'+ {blk.raw}', file=sys.stderr)
    r = _run_js_wrapped(ctx, blk.code, env, where='js 块内')
    _out(ctx, {'result': r}, repr(r))


def cmd_shot(ctx, a):
    p = Path(a.path)
    saved = ctx.tab.get_screenshot(path=str(p.parent), name=p.name, full_page=a.full)
    _out(ctx, {'path': str(saved)}, str(saved))


def cmd_url(ctx, a):
    _out(ctx, {'url': ctx.tab.url, 'title': ctx.tab.title}, f'{ctx.tab.url}\n{ctx.tab.title}')


def cmd_explain(ctx, a):
    print(explain_loc(a.locator))


def cmd_help(ctx, a):
    """`hb help wait` / shell 里 `help wait`：只打印一个子命令的帮助。"""
    if not a.command:
        a.help_root.print_help()
        return
    parser = a.help_parsers.get(a.command)
    if parser is None:
        _fail(f'未知子命令：{a.command!r}（hb help 查看全部）')
    parser.print_help()


def cmd_close(ctx, a):
    if len(ctx.browser.tab_ids) < 2:
        _fail('最后一个标签页不能关闭（会连带退出浏览器）')
    tab_id = ctx.tab.tab_id
    page = _page_label(ctx, tab_id)
    ctx.tab.close()
    _forget_page(ctx, tab_id)
    ctx.state['refs'] = []
    if ctx.task:
        _select_owned_or_none(ctx)
    else:
        ctx.state['tab_id'] = None
    _save_ctx(ctx)
    _out(ctx, {'closed': True, 'page': page, 'tab_id': tab_id},
         f'已关闭 {page + " " if page else ""}{tab_id}')


# ----------------------------------------------------------------高亮
# 用 outline 而非 border：不占布局，不会让页面元素“跳”一下。
# 元素原有的内联 outline 备份在页面侧 WeakMap + Set（window.__hb_hl），
# 所以重复 hl 不覆盖备份、nohl 能写回原状，无目标 nohl 可整页清空。
_HL_ON_JS = '''
const KEY = '__hb_hl';
window[KEY] = window[KEY] || {store: new WeakMap(), all: new Set()};
const reg = window[KEY];
if (!reg.store.has(this)) reg.store.set(this, [this.style.outline, this.style.outlineOffset]);
reg.all.add(this);
this.style.outline = '2px solid ' + %s;
this.style.outlineOffset = '1px';
return true;
'''

_HL_OFF_JS = '''
const KEY = '__hb_hl';
const reg = window[KEY];
if (!reg || !reg.store.has(this)) return false;
const saved = reg.store.get(this);
this.style.outline = saved[0];
this.style.outlineOffset = saved[1];
reg.store.delete(this);
reg.all.delete(this);
return true;
'''

_HL_CLEAR_JS = '''
const KEY = '__hb_hl';
const reg = window[KEY];
if (!reg) return 0;
let n = 0;
for (const el of reg.all) {
    const saved = reg.store.get(el);
    if (saved) {
        el.style.outline = saved[0];
        el.style.outlineOffset = saved[1];
        reg.store.delete(el);
        n++;
    }
}
reg.all.clear();
return n;
'''


def _hl_expand(ctx, a):
    """把 hl/nohl 的目标展开为 [(label, ele)] 与错误说明列表。

    不给目标 → find 缓存的全部引用；--all 时定位符取全部匹配（默认只取首个）；
    解析失败不直接退出，交调用方决定是报错还是忽略（nohl 需要容忍失效引用）。
    """
    targets = list(a.targets)
    if not targets:
        targets = [f'@{i + 1}' for i in range(len(ctx.state.get('refs') or []))]
        if not targets:
            return [], ['没有可用的引用（先 hb find 再 hl，或直接给定位符）']
    pairs, errors = [], []
    for target in targets:
        ele, err = _revive_target(ctx, target)   # @n / @n>>子定位
        if err:
            errors.append(err)
        elif ele is not None:
            pairs.append((target, ele))
        elif a.all:
            eles = ctx.tab.eles(target, timeout=ctx.timeout)
            if not eles:
                errors.append(f'未找到：{target!r}（timeout={ctx.timeout}s）')
            pairs += [(f'{target}#{i + 1}', ele) for i, ele in enumerate(eles)]
        else:
            ele = ctx.tab.ele(target, timeout=ctx.timeout)
            if isinstance(ele, NoneElement):
                errors.append(f'未找到：{target!r}（timeout={ctx.timeout}s）')
            else:
                pairs.append((target, ele))
    return pairs, errors


def _warn(errors):
    for err in errors:
        print(f'警告：{err}', file=sys.stderr)


def cmd_hl(ctx, a):
    pairs, errors = _hl_expand(ctx, a)
    js = _HL_ON_JS % json.dumps(a.color)
    rows = []
    for label, ele in pairs:
        try:
            ele.run_js(js)
            rows.append({'target': label, **_ele_brief(ele)})
        except BaseError as e:  # 找完到高亮之间元素消失等
            errors.append(f'{label} 高亮失败：{e}')
    if not rows:
        _fail('；'.join(errors) if errors else '没有高亮任何元素')
    _warn(errors)
    if ctx.json:
        _out(ctx, {'count': len(rows), 'color': a.color, 'highlighted': rows}, '')
        return
    print(f'已高亮 {len(rows)} 个元素（{a.color}）：')
    for r in rows:
        id_part = f" id={r['id']!r}" if r['id'] else ''
        print(f"  {r['target']}  <{r['tag']}>{id_part}  {r['text']}")


def cmd_nohl(ctx, a):
    cleared, restored, errors = 0, [], []
    if a.targets:  # 指定目标：只取消这些
        pairs, errors = _hl_expand(ctx, a)
        for label, ele in pairs:
            try:
                if ele.run_js(_HL_OFF_JS):
                    restored.append(label)
                    cleared += 1
                else:
                    errors.append(f'{label} 没有 hb 留下的高亮（未改动）')
            except BaseError as e:
                errors.append(f'{label} 取消高亮失败：{e}')
    else:  # 不给目标：清空本页所有 hb 高亮（find 缓存换代后也能清干净）
        try:
            cleared += ctx.tab.run_js(_HL_CLEAR_JS) or 0
        except BaseError as e:
            _fail(f'清空高亮失败：{e}')
    _warn(errors)
    _out(ctx, {'cleared': cleared, 'targets': restored},
         f'已取消 {cleared} 个高亮' if cleared else '没有需要取消的高亮')


# 不需要浏览器连接的子命令（本地即可执行）
_NO_BROWSER = {cmd_explain, cmd_help, cmd_task}  # cmd_stop 也加入（它自己按需接管连接）


def cmd_stop(ctx, a):
    """关闭端口上的浏览器（包括以前 --headless / hbh 起的那只无头实例）。

    会自动接管连接（existing_only），只关这一只，不动其他端口/其他浏览器；
    关完把那端口的状态（无头标记 / 当前标签页 / @n 引用）一并作废。
    """
    if not _debug_alive(ctx.port):
        _out(ctx, {'port': ctx.port, 'stopped': False},
             f'127.0.0.1:{ctx.port} 上没有运行中的浏览器（无需关闭）')
        return
    opts = Options()
    opts.set_local_port(ctx.port)
    opts.existing_only = True          # 只接管、不启动：别为了「关」反而起一只
    try:
        browser = Browser(opts)
    except BaseError as e:
        _fail(f'连接 127.0.0.1:{ctx.port} 失败：{e}')
    headless = bool(browser.is_headless) or bool(ctx.state.get('headless'))
    browser_id = browser.id
    try:
        browser.quit()
    except BaseError as e:
        _fail(f'关闭浏览器失败：{e}')
    # 浏览器已关闭：本端口所有任务的 target id / @n / pN 都一并作废。
    for path in STATE_DIR.glob(f'state_{ctx.port}_task_*.json'):
        path.unlink(missing_ok=True)
    _registry_file(ctx.port).unlink(missing_ok=True)
    ctx.task = None
    ctx.state = _load_state(ctx.port)
    for key in ('headless', 'headless_port', 'browser_id', 'tab_id', 'url', 'refs'):
        ctx.state.pop(key, None)
    _save_ctx(ctx)
    _out(ctx, {'port': ctx.port, 'stopped': True, 'headless': headless,
               'browser_id': browser_id},
         f'已关闭 127.0.0.1:{ctx.port} 上的浏览器'
         f'{"（无头实例）" if headless else ""}；该端口的状态已清空')


# ----------------------------------------------------------------脚本（.hb）

def cmd_pick(ctx, a):
    """点选：默认点一个元素；`pick parent` 共同父元素；`pick anchor` 生成 父 >> 子 定位。"""
    from .picker import pick, pick_anchor, pick_common   # 惰性导入：picker 用 cli 的 find/ref 工具
    if getattr(a, 'anchor', False) or getattr(a, 'mode', None) == 'anchor':
        return pick_anchor(ctx, getattr(a, 'wait', 60))
    if getattr(a, 'mode', None) or getattr(a, 'parent', False):
        return pick_common(ctx, getattr(a, 'wait', 60))
    return pick(ctx, getattr(a, 'wait', 60))


def cmd_run(ctx, a):
    """占位：run 由 _dispatch 特判（要先读 #! 头行才知道连哪个端口）。"""
    _fail('内部错误：run 应由 _dispatch 直接处理')


def cmd_shell(ctx, a):
    """占位：shell 由 _dispatch 特判（要先建连接再进交互循环）。"""
    _fail('内部错误：shell 应由 _dispatch 直接处理')


_NO_BROWSER.add(cmd_stop)   # stop 自己按需 existing_only 接管，不走默认 _connect（否则会起一只）


class _Ctx:
    """一条命令或一段脚本的执行上下文（浏览器连接 + 会话状态）。"""


def _explicit_flags(argv):
    """命令行上显式出现的 --port/--timeout/--headless（用于「CLI 优先于 #! 头行」）。"""
    flags = set()
    for token in argv:
        name = token.split('=', 1)[0]
        if name in ('--port', '--timeout', '--headless', '--task'):
            flags.add(name)
    return flags


def _new_ctx(args, explicit=()):
    ctx = _Ctx()
    ctx.port, ctx.json, ctx.timeout = args.port, args.json, args.timeout
    ctx.headless = getattr(args, 'headless', False)
    ctx.explicit = set(explicit)
    ctx.existing = getattr(args, 'existing', False)
    registry = _load_registry(ctx.port)
    requested_task = getattr(args, 'task', None)
    ctx.task = requested_task or registry.get('current')
    ctx.state = _load_state(ctx.port, ctx.task) if ctx.task else _load_state(ctx.port)
    ctx.base_port = ctx.port      # 用户指定/头行给定的端口，换无头端口时也要记住它
    ctx.browser = ctx.tab = None
    _ensure_task(ctx)
    return ctx


def _debug_alive(port):
    """端口上是否是活着的 CDP 浏览器（判断记住的无头端口能否复用）。"""
    try:
        with Session() as s:
            s.trust_env = False
            r = s.get(f'http://127.0.0.1:{int(port)}/json/version', timeout=1.5,
                      headers={'Connection': 'close'})
            return 'webSocketDebuggerUrl' in r.json()
    except Exception:
        return False


def _connect(ctx):
    """连接浏览器。--headless 遇到有头实例时自动换端口启动一只，绝不重启有头实例。"""
    if ctx.headless:
        saved = ctx.state.get('headless_port')   # 之前为 --headless 记住的端口
        if saved and int(saved) != ctx.port and _debug_alive(saved):
            _load_ctx_state(ctx, int(saved))
    switched = False
    while True:
        opts = Options()
        opts.set_local_port(ctx.port)
        if ctx.existing:
            opts.existing_only = True
        if ctx.headless:
            opts.headless()
        try:
            ctx.browser = Browser(opts)
        except BaseError as e:
            _fail(f'连接 127.0.0.1:{ctx.port} 失败：{e}')
        launched = bool(ctx.browser.command_line)   # 本进程启动的浏览器才有启动参数
        browser_id = ctx.browser.id
        if ctx.state.get('browser_id') not in (None, browser_id):
            # 端口上的浏览器换过了，上一只的「无头/标签页/引用/页面别名」全部作废
            for key in ('headless', 'browser_id', 'tab_id', 'refs', 'pages'):
                ctx.state.pop(key, None)
            if ctx.task:
                ctx.state['next_page'] = 1
                _ensure_task(ctx)
        known_headless = bool(ctx.state.get('headless')) or ctx.browser.is_headless
        if launched:
            ctx.state.update(headless=bool(ctx.headless), browser_id=browser_id)
            if ctx.headless:
                ctx.state['headless_port'] = ctx.port
            _save_ctx(ctx)
            break
        if not ctx.headless or known_headless:
            if ctx.browser.is_headless and not ctx.state.get('headless'):
                ctx.state.update(headless=True, browser_id=browser_id)
                _save_ctx(ctx)
            break
        # --headless 但端口上是有头实例（或无头状态未知）：换端口，不动它
        if ctx.existing:
            _fail(f'127.0.0.1:{ctx.port} 上不是可确认的无头浏览器'
                  f'（--headless --existing 只接管、不启动）')
        if switched:
            _fail(f'127.0.0.1:{ctx.port} 上已有有头浏览器，换端口后仍未能启动无头实例')
        old = ctx.port
        switched = True
        _close(ctx)
        new = _free_port_hint(old)
        if new is None:
            _fail('没有可用端口启动无头实例')
        base_state = ctx.state if ctx.port == ctx.base_port else _load_state(ctx.base_port, ctx.task)
        base_state['headless_port'] = new
        _save_state(ctx.base_port, base_state, ctx.task)
        print(f'提示：127.0.0.1:{old} 上已有浏览器且未确认是无头实例，'
              f'--headless 改用 {new} 启动无头实例（已记住，后续 --headless 自动复用）',
              file=sys.stderr)
        _load_ctx_state(ctx, new)
    tab_id = ctx.state.get('tab_id')
    if ctx.task:
        # 新任务不偷偷接管用户当前标签：先 open（自动新建）或显式 adopt。
        ctx.tab = ctx.browser.get_tab(tab_id) if tab_id and tab_id in ctx.browser.tab_ids else None
    else:
        ctx.tab = (ctx.browser.get_tab(tab_id) if tab_id and tab_id in ctx.browser.tab_ids
                   else ctx.browser.latest_tab)


def _switch_headful(ctx):
    """把端口上的无头实例换成本地有头实例：关闭无头那只 → 有头启动 → 恢复页面。

    返回恢复的标签页数。@n 引用作废（换了浏览器），状态文件里一并清掉。
    注意：这会重启本端口的浏览器，与「接管语义」相反——只由 hb shell 的
    「默认要看得见的窗口」流程 / headful 元命令显式调用，别在普通命令里偷偷用。
    """
    if ctx.existing:
        _fail('--existing 模式不会启动新的有头实例（去掉 --existing 再试）')
    if ctx.browser is None:
        _fail('当前没有连接浏览器')
    cur_id = ctx.state.get('tab_id')
    pages = []
    try:
        for tid in ctx.browser.tab_ids:
            try:
                url = ctx.browser.get_tab(tid).url
            except BaseError:
                continue
            if not url or url == 'about:blank' or url.startswith('chrome'):
                continue
            pages.append((url, tid))
        if cur_id:   # 当前标签页排第一，切换后默认落在它上面
            pages.sort(key=lambda item: item[1] != cur_id)
    except BaseError:
        pages = []
    try:
        ctx.browser.quit()
    except BaseError as e:
        _fail(f'关闭无头实例失败：{e}')
    ctx.browser = None
    _reset_named_task_pages(ctx.port)
    _load_ctx_state(ctx)
    for key in ('headless', 'headless_port', 'browser_id', 'tab_id', 'url', 'refs'):
        ctx.state.pop(key, None)
    _save_ctx(ctx)
    for _ in range(50):                  # Browser.close 是异步的：等端口真的空出来
        if not _debug_alive(ctx.port):
            break
        time.sleep(0.2)
    ctx.headless = False
    _connect(ctx)                         # 端口空了 → 有头模式启动（会弹窗）
    restored = 0
    for i, (url, _tid) in enumerate(pages[:10]):
        try:
            if i == 0:
                ctx.tab.get(url)
            else:
                ctx.browser.new_tab(url)
            restored += 1
        except BaseError:
            continue
    ctx.state['refs'] = []
    if restored:
        ctx.state['tab_id'] = ctx.tab.tab_id
        ctx.state['url'] = ctx.tab.url
        _register_page(ctx, ctx.tab)          # 当前任务恢复后的首页重新获得 p1
    _save_ctx(ctx)
    return restored


def _free_port_hint(port, tries=20):
    """给 --headless 换端口时找一个可能可用的端口。"""
    for candidate in range(port + 1, min(port + 1 + tries, 65536)):
        if not port_is_using('127.0.0.1', candidate):
            return candidate
    return None


def _close(ctx):
    if ctx.browser is not None:
        ctx.browser._stop()  # 只断开连接，不动浏览器（接管语义）
        ctx.browser = None


def _apply_header(ap, script, ctx, name):
    """#! 头行：连接前选项；端口变了，状态文件也跟着换。

    命令行上显式给的 --port/--timeout 优先（脚本可复用，不绑死本机端口）。
    """
    tokens = script.header
    if not tokens:
        return
    try:
        head = ap.parse_args(tokens)
    except SystemExit:
        _fail(f'{name}：#! 行只接受全局选项（如 --port 9222 --timeout 3）')
    if getattr(head, 'fn', None) is not None:
        _fail(f'{name}：#! 行只接受全局选项，不能写子命令')
    if '--port' in tokens and '--port' not in ctx.explicit:
        ctx.port = head.port
        ctx.base_port = ctx.port
        _load_ctx_state(ctx)
    if '--task' in tokens and '--task' not in ctx.explicit:
        ctx.task = head.task
        _load_ctx_state(ctx)
    if '--timeout' in tokens and '--timeout' not in ctx.explicit:
        ctx.timeout = head.timeout
    if '--headless' in tokens and '--headless' not in ctx.explicit:
        ctx.headless = True
    if '--json' in tokens:
        ctx.json = True
    if '--existing' in tokens:
        ctx.existing = True


def _sleep_seconds(tokens):
    if len(tokens) < 2:
        raise ScriptError('sleep 需要秒数，如：sleep 1.5')
    try:
        return max(0.0, float(tokens[1]))
    except ValueError:
        raise ScriptError(f'sleep 秒数不合法：{tokens[1]!r}') from None


def _sticky_options(ctx, tokens, ns):
    """纯全局选项行（如 `--timeout 2`）→ 改脚本后续行的默认值。"""
    if '--json' in tokens:
        ctx.json = True
    if '--timeout' in tokens:
        ctx.timeout = ns.timeout
    if '--port' in tokens and ns.port != ctx.port:
        _fail(f'端口只能在 #! 头行或 hb 命令行指定（已连接 {ctx.port}）')
    if '--headless' in tokens and not ctx.headless:
        _fail('无头模式只能在 #! 头行或 hb 命令行指定（连接已建立）')
    if '--task' in tokens:
        _fail('任务空间请用 task use NAME 切换；--task 只用于启动参数或 #! 头行')


# ----------------------------------------------------------------脚本解释器（遍历 hbscript 的 AST）

class _ScriptEnv:
    """一段脚本的执行状态：变量、失败计数、日志门槛、嵌套 run 信息。"""

    def __init__(self, script_args=None):
        # 顶层脚本也有 argc/argv（空表）：否则可复用脚本没法先判断「有没有传参」
        # （argv 只在 run 子脚本里定义的话，if argc == 0 会报变量未定义）
        p = list(script_args or [])
        self.variables = {str(k): v for k, v in enumerate(p, 1)}
        self.variables['argc'] = len(p)
        self.variables['argv'] = p
        self.failures = 0
        self.log_level = LOG_LEVELS['info']
        self.name = ''                  # 当前脚本名（报错定位；嵌套 run 时切换）
        self.base_dir = Path.cwd()      # 嵌套 run 的相对路径解析基准
        self.depth = 0                  # run 嵌套层数（防循环调用）
        self.retry_depth = 0            # retry 块嵌套层数（块内失败不立即 abort）


class _AbortScript(Exception):
    """某行失败且未开 -c 时，用它展开递归执行栈。"""


class _AttemptFailed(Exception):
    """retry 块里的语句失败：先交给 _exec_retry 决定重试还是最终放弃。"""

    def __init__(self, error):
        super().__init__(str(error))
        self.error = error


def _emit_log(env, level, msg):
    """日志统一出口：走 stderr（stdout 留给数据）；error = 软断言，记失败但继续。"""
    if LOG_LEVELS[level] >= env.log_level:
        print(f'[{level.upper()}] {msg}', file=sys.stderr)
    if level == 'error':
        env.failures += 1


def _render_line(cmd, variables):
    """命令行 → 字符串 argv：命令名只做 ${} 插值；参数按类型系统取值（裸标识符 = 变量）。"""
    quoted = cmd.quoted or [False] * len(cmd.tokens)
    head = interpolate([cmd.tokens[0]], variables)[0]
    args = []
    for i, (text, q) in enumerate(zip(cmd.tokens[1:], quoted[1:]), 1):
        # 子动作是语法关键字，不是变量；其后的任务名/URL/定位符仍按原规则取值。
        keyword = ((head == 'wait' and i == 1 and text in ('url', 'selector', 'load', 'js'))
                   or (head == 'task' and i == 1 and text in ('list', 'use', 'show', 'default'))
                   or (head == 'wait' and i == 2 and cmd.tokens[1] == 'load'
                       and text in ('interactive', 'complete')))
        v = text if keyword and not q else value_of(text, q, variables, strict=True)
        args.append(v if isinstance(v, str) else str(v))
    return [head] + args


def _bi_let(ctx, env, cmd):
    quoted = cmd.quoted or [False] * len(cmd.tokens)
    tokens, qv = cmd.tokens[1:], quoted[1:]
    pos = 2 if len(tokens) > 1 and tokens[1] == '=' else 1
    if len(tokens) > pos and tokens[pos] == 'exists':
        _let_exists(ctx, env, tokens[0], tokens[pos + 1:])
        return
    if len(tokens) > pos and tokens[pos] == 'js':
        _let_js(ctx, env, tokens[0], tokens[pos + 1:])
        return
    if len(tokens) > pos and tokens[pos] == 'count':
        _let_count(ctx, env, tokens[0], tokens[pos + 1:])
        return
    if len(tokens) > pos and tokens[pos] == 'newest_tab':
        _let_newest_tab(ctx, env, tokens[0], tokens[pos + 1:])
        return
    if len(tokens) > pos and tokens[pos] == 'current_tab':
        _let_current_tab(ctx, env, tokens[0], tokens[pos + 1:])
        return
    name, value = parse_let(tokens, qv, env.variables)
    env.variables[name] = value   # 值保留类型（数字/字符串/列表/变量引用）


def _let_exists(ctx, env, name, args):
    """`let ok = exists "<定位符>" [超时]`：把「元素存在与否」存成布尔变量。

    定位符与 find 同规（DSL / @n 引用链 / css=…），可 ${} 插值；超时省略时用
    当前 --timeout，探测用 `exists "#x" 0`（只查一次，不等待）。
    真实错误（@n 失效、定位符非法）照常报错，不会被当成「不存在」。
    命中时顺带把匹配结果缓存成 @1/@2…（顺序同 find），所以 `if ok: click @1` 可用；
    未命中不动已有引用（exists 是探测，不是 find，不替上一次查找“清场”）。
    """
    if not name.isidentifier():
        raise ScriptError(f'变量名不合法：{name!r}（字母/数字/下划线，且不以数字开头）')
    if not args:
        raise ScriptError('exists 需要定位符：let ok = exists "#kw"')
    if len(args) > 2:
        raise ScriptError('exists 用法：let ok = exists "定位符" [超时秒数]')
    locator = interpolate([args[0]], env.variables)[0]
    timeout = ctx.timeout
    if len(args) == 2:
        raw = interpolate([args[1]], env.variables)[0]
        try:
            timeout = float(raw)
        except ValueError:
            raise ScriptError(f'exists 超时秒数不合法：{raw!r}') from None
    eles, err = _find_matches(ctx, locator, timeout)
    if err:
        _fail(err)
    if eles:
        _save_refs(ctx, eles)   # 命中 → @1/@2… 就是这次的结果（接着 click @1 能用）
    env.variables[name] = bool(eles)


def _check_let_name(name):
    if not name.isidentifier():
        raise ScriptError(f'变量名不合法：{name!r}（字母/数字/下划线，且不以数字开头）')
    return name


def _let_js(ctx, env, name, args):
    """`let x = js "<code>"`：执行 JS 并把返回值按原生类型存进变量。

    与 ```js 围栏块的区别只有一点：这里代码里的 ${} 会按 .hb 变量插值
    （围栏块是原文，不插值，交给 JS 自己的模板串）。
    """
    _check_let_name(name)
    if not args:
        raise ScriptError('js 需要代码：let x = js "return document.title"')
    if len(args) > 1:
        raise ScriptError('js 代码请用引号包成一个参数：let x = js "return document.title"')
    code = interpolate([args[0]], env.variables)[0]
    value = _run_js_wrapped(ctx, code, env, expr=_js_is_expr(code), where='js ')
    env.variables[name] = value
    _out(ctx, {'let': name, 'value': value}, repr(value))


def _let_count(ctx, env, name, args):
    """`let n = count "<locator>" [超时]`：匹配个数（等到至少一个，超时返回 0）。"""
    _check_let_name(name)
    if not args:
        raise ScriptError('count 需要定位符：let n = count ".el-table__row"')
    if len(args) > 2:
        raise ScriptError('count 用法：let n = count "定位符" [超时秒数]')
    locator = interpolate([args[0]], env.variables)[0]
    timeout = ctx.timeout
    if len(args) == 2:
        raw = interpolate([args[1]], env.variables)[0]
        try:
            timeout = float(raw)
        except ValueError:
            raise ScriptError(f'count 超时秒数不合法：{raw!r}') from None
    eles, err = _find_matches(ctx, locator, timeout)
    if err:
        _fail(err)
    if eles:
        _save_refs(ctx, eles)   # 与 exists 一致：命中后 @1/@2… 就是这次结果
    env.variables[name] = len(eles)


def _let_newest_tab(ctx, env, name, args):
    """`let t = newest_tab`：最近新建的标签页 target id（与 latest_tab 同序）。"""
    _check_let_name(name)
    if args:
        raise ScriptError('newest_tab 不带参数：let t = newest_tab')
    ids = list(ctx.browser.tab_ids)
    if not ids:
        raise ScriptError('当前没有标签页')
    env.variables[name] = ids[0]


def _let_current_tab(ctx, env, name, args):
    """`let t = current_tab`：当前标签页 id（切走/close 后能 tab ${t} 回来）。"""
    _check_let_name(name)
    if args:
        raise ScriptError('current_tab 不带参数：let t = current_tab')
    if ctx.tab is None:
        raise ScriptError('当前没有标签页')
    env.variables[name] = ctx.tab.tab_id


def _bi_sleep(ctx, env, cmd):
    time.sleep(_sleep_seconds(_render_line(cmd, env.variables)))


def _bi_echo(ctx, env, cmd):
    print(' '.join(interpolate(cmd.tokens[1:], env.variables)),
          file=sys.stderr if ctx.json else sys.stdout)


def _bi_log(ctx, env, cmd):
    _emit_log(env, cmd.tokens[0], ' '.join(interpolate(cmd.tokens[1:], env.variables)))


def _bi_loglevel(ctx, env, cmd):
    tokens = interpolate(cmd.tokens, env.variables)
    if len(tokens) != 2 or tokens[1] not in LOG_LEVELS:
        raise ScriptError(f'loglevel 需要级别名：{"/".join(LOG_LEVELS)}（默认 info）')
    env.log_level = LOG_LEVELS[tokens[1]]


# 脚本内建命令表：新增内建命令在这里登记即可，不动解释器本体
_BUILTINS = {'let': _bi_let, 'set': _bi_let, 'sleep': _bi_sleep, 'echo': _bi_echo,
             'loglevel': _bi_loglevel,
             'debug': _bi_log, 'info': _bi_log, 'warn': _bi_log, 'error': _bi_log}


def _restore_var(variables, name, saved):
    """循环结束后还原被占用的变量（内层循环不污染外层）。"""
    if saved is None:
        variables.pop(name, None)
    else:
        variables[name] = saved


def _exec_stmts(ctx, ap, stmts, args, env):
    for stmt in stmts:
        _exec_stmt(ctx, ap, stmt, args, env)


def _where(env):
    """错误定位前缀：知道脚本名就带上（嵌套 run 时尤其需要）。"""
    return f'{env.name} ' if env.name else ''


def _exec_stmt(ctx, ap, stmt, args, env):
    try:
        _dispatch_stmt(ctx, ap, stmt, args, env)
    except (ScriptError, _CliError, BaseError, SystemExit) as e:
        # BaseError：库内错误（JS 抛异常、元素丢失等）不刷 traceback
        # SystemExit：argparse 参数错误（usage 已由 argparse 打印）
        if env.retry_depth and not isinstance(e, SystemExit):
            raise _AttemptFailed(e) from None   # 交给外层 retry；中间失败不计数、不打印
        env.failures += 1
        detail = '命令行参数不正确' if isinstance(e, SystemExit) else str(e)
        print(f'错误（{_where(env)}第 {stmt.lineno} 行）：{detail}', file=sys.stderr)
        if not args.keep_going:
            raise _AbortScript from None


def _dispatch_stmt(ctx, ap, stmt, args, env):
    if isinstance(stmt, If):
        for expr, body in stmt.branches:
            if eval_expr(expr, env.variables):
                _exec_stmts(ctx, ap, body, args, env)
                return
        _exec_stmts(ctx, ap, stmt.else_body, args, env)
        return
    if isinstance(stmt, Loop):
        count = _loop_count(stmt, env)
        saved = env.variables.get('i')
        try:
            for k in range(1, count + 1):
                env.variables['i'] = k   # 计数是数字类型（可参与 assert i > 0）
                _exec_stmts(ctx, ap, stmt.body, args, env)
        finally:
            _restore_var(env.variables, 'i', saved)
        return
    if isinstance(stmt, For):
        _exec_for(ctx, ap, stmt, args, env)
        return
    if isinstance(stmt, Retry):
        _exec_retry(ctx, ap, stmt, args, env)
        return
    if isinstance(stmt, Assert):
        if not eval_expr(stmt.expr, env.variables):
            msg = ' '.join(interpolate(stmt.msg, env.variables))
            text = f'断言失败：{stmt.cond}' + (f'（{msg}）' if msg else '')
            print(f'[ASSERT] {_where(env)}第 {stmt.lineno} 行：{text}', file=sys.stderr)
            env.failures += 1   # 断言失败 = 记失败、继续跑，收集全部问题
        return
    if isinstance(stmt, JsBlock):
        _exec_js_block(ctx, stmt, args, env)
        return
    _exec_command(ctx, ap, stmt, args, env)


def _loop_count(stmt, env):
    raw = value_of(stmt.count[0], False, env.variables, strict=True)   # loop rounds: 认裸变量名
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        raise ScriptError(f'loop 次数不是整数：{raw!r}（变量未定义？）') from None


def _exec_retry(ctx, ap, stmt, args, env):
    """retry N: 块：失败就整块从头重跑；中间失败不累计 env.failures。"""
    raw = value_of(stmt.count[0], False, env.variables, strict=True)
    try:
        total = max(0, int(raw))
    except (TypeError, ValueError):
        raise ScriptError(f'retry 次数不是整数：{raw!r}（变量未定义？）') from None
    for attempt in range(1, total + 1):
        env.retry_depth += 1
        try:
            _exec_stmts(ctx, ap, stmt.body, args, env)
            if attempt > 1:
                _emit_log(env, 'info', f'retry 第 {attempt} 次成功')
            return
        except _AttemptFailed as e:
            if attempt >= total:
                raise e.error from None   # 次数用尽：交给外层 _exec_stmt 记一次失败
            _emit_log(env, 'warn',
                      f'retry 第 {attempt}/{total} 次：{str(e.error).splitlines()[0]}')
        finally:
            env.retry_depth -= 1
    # total == 0：与 loop 0 一致，不执行块


def _exec_for(ctx, ap, stmt, args, env):
    node = stmt.iterable
    if isinstance(node, ListLit):
        items = [value_of(lit.text, lit.quoted, env.variables, strict=True)
                 for lit in node.items]
    else:
        v = value_of(node.text, node.quoted, env.variables, strict=True)
        if isinstance(v, str) and v.startswith('range(') and v.endswith(')'):
            inner = v[6:-1].strip()
            try:
                items = list(range(max(0, int(inner))))
            except ValueError:
                raise ScriptError(f'range() 的参数不是整数：{inner!r}（变量未定义？）') from None
        elif isinstance(v, list):
            items = v
        else:
            raise ScriptError('for 需要列表（["a", "b"]）、range(N) 或列表变量')
    saved_name = env.variables.get(stmt.name)
    saved_i = env.variables.get('i')
    try:
        for k, item in enumerate(items, 1):
            env.variables[stmt.name] = item
            if stmt.name != 'i':   # for i in range(N)：i 是取值本身，不再当计数器
                env.variables['i'] = k
            _exec_stmts(ctx, ap, stmt.body, args, env)
    finally:
        _restore_var(env.variables, stmt.name, saved_name)
        _restore_var(env.variables, 'i', saved_i)


_MAX_RUN_DEPTH = 16   # run 嵌套上限：超过基本是脚本循环调用了


def _exec_nested_run(ctx, ap, cmd, args, env):
    """`run 子脚本.hb 参数…`：同进程执行另一个 .hb 脚本。

    - 参数按类型系统取值（数字/字符串/列表都保留类型），子脚本里用
      ${1}/${2}…（位置参数）、${argc}（个数）、${argv}（列表，可 for）取用。
    - 变量隔离：子脚本只看到参数，结束后父变量原样恢复；
      日志门槛与失败计数全局共享（@n 引用/当前标签页同进程天然共享）。
    - 相对路径相对调用脚本所在目录解析。
    """
    quoted = cmd.quoted or [False] * len(cmd.tokens)
    argv = [value_of(t, q, env.variables, strict=True)
            for t, q in zip(cmd.tokens[1:], quoted[1:])]
    if not argv or not isinstance(argv[0], str):
        raise ScriptError('run 需要脚本路径，如：run lib/login.hb "张三" 3')
    if env.depth >= _MAX_RUN_DEPTH:
        raise ScriptError(f'run 嵌套超过 {_MAX_RUN_DEPTH} 层（是不是循环调用了？）')
    p = Path(argv[0])
    if not p.is_absolute():
        p = env.base_dir / p
    try:
        text = p.read_text(encoding='utf-8-sig')
    except OSError as e:
        raise ScriptError(f'读取脚本失败：{e}') from None
    try:
        sub = parse_script(text)
    except ScriptError as e:
        raise ScriptError(f'{p.name}：{e}') from None
    # 子环境：变量换成参数表，脚本名与路径基准切换，结束后恢复
    saved = (env.variables, env.name, env.base_dir)
    child = {'argv': argv[1:], 'argc': len(argv) - 1}
    for k, v in enumerate(argv[1:], 1):
        child[str(k)] = v
    env.variables, env.name, env.base_dir = child, p.name, p.parent
    env.depth += 1
    try:
        _exec_stmts(ctx, ap, sub.commands, args, env)
    finally:
        env.variables, env.name, env.base_dir = saved
        env.depth -= 1


def _exec_command(ctx, ap, cmd, args, env):
    """平铺语句：内建命令 → 查表分发（拿原始 tokens + 引号标记）；其余走 hb 子命令。"""
    if args.echo:
        print(f'+ {cmd.raw}', file=sys.stderr)
    if cmd.tokens[0] == 'run':   # 嵌套 run 特判：需要 ap/args/env，不走内建表
        _exec_nested_run(ctx, ap, cmd, args, env)
        return
    builtin = _BUILTINS.get(cmd.tokens[0])
    if builtin is not None:
        builtin(ctx, env, cmd)
        return
    # 单行裸 @n / @n 链 = 回显目标（IPython 习惯）：敲 @1、@1 parent、@1 >> .price 都能看
    if cmd.tokens[0].startswith('@'):
        target, flags = _bare_ref_target(cmd)
        if target is not None:
            saved_json = ctx.json
            ctx.json = ctx.json or '--json' in flags
            try:
                _echo_ref(ctx, target)
            finally:
                ctx.json = saved_json
            return
    # 单行裸变量 = 回显它的值：let x = @1 之后敲 x 就能看到 @1
    if len(cmd.tokens) == 1 and cmd.tokens[0].isidentifier() and cmd.tokens[0] in env.variables:
        value = env.variables[cmd.tokens[0]]
        _out_plain(ctx, value)
        return
    tokens = _render_line(cmd, env.variables)   # 子命令参数渲染成字符串 argv
    sub = ap.parse_args(tokens)
    fn = getattr(sub, 'fn', None)
    if fn is None:  # 只有全局选项的行（"--json" / "--timeout 2"）
        _sticky_options(ctx, tokens, sub)
        return
    _check_command(ctx, fn)
    saved = (ctx.json, ctx.timeout)
    try:
        # 行内 --json/--timeout 只作用于本行，不污染后续行
        if '--json' in tokens:
            ctx.json = True
        if '--timeout' in tokens:
            ctx.timeout = sub.timeout
        if '--port' in tokens and sub.port != ctx.port:
            _fail(f'端口只能在 #! 头行或 hb 命令行指定（已连接 {ctx.port}）')
        if '--headless' in tokens and not ctx.headless:
            _fail('无头模式只能在 #! 头行或 hb 命令行指定（连接已建立）')
        fn(ctx, sub)
    finally:
        ctx.json, ctx.timeout = saved


def _exec_script(ctx, ap, script, args, script_args=None):
    """遍历 AST 执行；错误带行号，默认遇错即停（-c 继续），结尾汇总失败条数。"""
    env = _ScriptEnv(script_args)
    if script.path:   # 文件脚本：记录名字与目录（嵌套 run 的相对路径基准）
        p = Path(script.path).resolve()
        env.name, env.base_dir = p.name, p.parent
    aborted = False
    try:
        _exec_stmts(ctx, ap, script.commands, args, env)
    except _AbortScript:
        aborted = True   # 遇错即停：错误行已报过，不再打总结行
    if env.failures and not aborted:
        print(f'脚本结束：{env.failures} 条命令失败', file=sys.stderr)
        return 1
    return 1 if env.failures else 0


def _run_source(ap, args, name, text, explicit=(), script_args=None):
    """跑一段脚本源码（来自文件 / stdin / -e 参数）。"""
    try:
        script = parse_script(text)
    except ScriptError as e:
        _fail(f'{name}：{e}')
    if name not in ('stdin', '<-e>'):
        script.path = name   # 记录路径：报错带脚本名 + 嵌套 run 相对路径基准
    ctx = _new_ctx(args, explicit)
    _apply_header(ap, script, ctx, name)
    try:
        _connect(ctx)
        return _exec_script(ctx, ap, script, args, script_args)
    finally:
        _close(ctx)


def _run_script(ap, args, explicit=()):
    # `hb run x.hb 参数…`：位置参数进顶层 ${1}/${2}…/argc/argv（与嵌套 run 同语义）
    script_args = list(getattr(args, 'script_args', None) or [])
    if args.file == '-':
        return _run_source(ap, args, 'stdin', sys.stdin.read(), explicit, script_args)
    try:
        text = Path(args.file).read_text(encoding='utf-8-sig')
    except OSError as e:
        _fail(f'读取脚本失败：{e}')
    return _run_source(ap, args, args.file, text, explicit, script_args)


# ----------------------------------------------------------------入口

def _build_parser():
    ap = argparse.ArgumentParser(
        prog='hb', description='happybrowser 命令行：快速驱动浏览器（人工/AI 通用）',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='定位用 DSL（? 可省略）："#kw" / "button && text*=登录" / "@id=x"；'
               'hb explain <loc> 查看解析。\n'
               '多匹配：find <loc> --all / --index 3；在某个匹配里继续找用 @2 >> .price'
               '（后代）或 @2 > .price（直接子元素）；\n'
               '方向：@2 parent（父）、@2 next / @2 prev（兄弟），可带参数 parent(2)、next(.btn)，'
               '再继续接 >> / > 定位链。\n'
               '脚本：hb run flow.hb（或 hb flow.hb）一次进程跑完多行命令；'
               'hb run - 从 stdin 读；hb -e "<代码>" 把代码当参数（可重复 -e 拼多行）。\n'
               'JS：.hb 里多行/含引号的 JS 用 ```js 围栏块（原文、不插值，变量走 hb.name）；'
               'hb js "<code>" 仍可单行执行。\n'
               '无头：hb --headless …（不占窗口；端口上有有头实例时自动换端口起无头，不动它）。')
    ap.add_argument('--version', action='version', version=f'hb {__version__}')
    ap.add_argument('-e', '--eval', metavar='CODE', action='append', default=None,
                    help='直接执行代码（多行用真实换行；可重复 -e 依次拼接；'
                         '代码以 - 开头时用 --eval=CODE）')
    ap.add_argument('-c', '--continue', dest='keep_going', action='store_true',
                    help='脚本/eval 模式：某行失败后继续执行后续行（默认遇错即停）')
    ap.add_argument('--echo', action='store_true', help='脚本/eval 模式：逐行回显命令到 stderr')
    ap.add_argument('--port', type=int, default=9222, help='调试端口（默认 9222）')
    ap.add_argument('--timeout', type=float, default=5, help='查找/等待超时秒数（默认 5）')
    ap.add_argument('--task', metavar='NAME', default=None,
                    help='选择/创建命名任务空间（不修改 task use 设置的默认空间）')
    # 全局选项同时注册到主命令与所有子命令（放前放后都行）：
    # 子命令层用 SUPPRESS default，未出现时不覆盖主命令层的值
    common = argparse.ArgumentParser(add_help=False)
    for flag, kw, help_ in (
            ('--json', {'action': 'store_true'}, '输出 JSON（AI 友好）'),
            ('--existing', {'action': 'store_true'}, '只接管已运行的浏览器，不启动'),
            ('--headless', {'action': 'store_true'}, '无头模式（不占窗口；仅影响新启动的浏览器）')):
        ap.add_argument(flag, **kw, help=help_)
        common.add_argument(flag, default=argparse.SUPPRESS, **kw, help=help_)
    for flag, kw, help_ in (
            ('--port', {'type': int}, '调试端口'),
            ('--timeout', {'type': float}, '查找/等待超时秒数'),
            ('--task', {'metavar': 'NAME'}, '命名任务空间')):
        common.add_argument(flag, default=argparse.SUPPRESS, **kw, help=help_)
    # 不给子命令时不报错，而是打印帮助后以 0 退出（人工/AI 都友好）
    sub = ap.add_subparsers(dest='cmd')

    p = sub.add_parser('open', help='打开/导航页面', parents=[common])
    p.add_argument('url')
    p.add_argument('--new', action='store_true', help='新开标签页')
    p.set_defaults(fn=cmd_open)

    sub.add_parser('tabs', help='列出标签页', parents=[common]).set_defaults(fn=cmd_tabs)

    p = sub.add_parser('tab', help='切换标签页（id 前缀；任务内也接受 p1）', parents=[common])
    p.add_argument('id')
    p.set_defaults(fn=cmd_tab)

    sub.add_parser('pages', help='列出当前任务拥有的页面（pN）', parents=[common]).set_defaults(fn=cmd_pages)

    p = sub.add_parser('adopt', help='把已有标签接管进当前任务并分配 pN', parents=[common])
    p.add_argument('id', nargs='?', default=None, help='标签 id 前缀；省略则取当前标签')
    p.set_defaults(fn=cmd_adopt)

    p = sub.add_parser('release', help='把任务页面还给用户（不关闭）', parents=[common])
    p.add_argument('id', nargs='?', default=None, help='pN 或标签 id 前缀；省略则取当前页')
    p.set_defaults(fn=cmd_release)

    p = sub.add_parser('task', help='任务空间：list / use NAME / show / default（本地操作）', parents=[common])
    p.add_argument('action', nargs='?', choices=('list', 'use', 'show', 'default'), default='show')
    p.add_argument('name', nargs='?', default=None)
    p.set_defaults(fn=cmd_task)

    p = sub.add_parser('handoff', help='把当前任务交给人操作；恢复需 takeover', parents=[common])
    p.add_argument('message', nargs='?', default=None, help='给人看的说明')
    p.set_defaults(fn=cmd_handoff)

    sub.add_parser('takeover', help='取回当前任务控制权', parents=[common]).set_defaults(fn=cmd_takeover)

    p = sub.add_parser('finish', help='结束当前任务：关闭其页面，或用 --keep 保留结果页', parents=[common])
    p.add_argument('--keep', action='append', default=[], metavar='PAGE',
                   help='保留 pN/标签 id，可重复；保留页会交还用户')
    p.add_argument('--keep-all', action='store_true', help='保留全部任务页面')
    p.set_defaults(fn=cmd_finish)

    p = sub.add_parser('find', help='查找元素，输出 @n 引用', parents=[common])
    p.add_argument('locator', help='DSL 定位符 / @n，都可接 >> 后代、> 直接子元素；'
                                   '方向轴 parent/next/prev 需 @n 开头')
    p.add_argument('--all', action='store_true', help='不止前 10 条')
    p.add_argument('--index', type=int, default=None, metavar='N',
                   help='只取第 N 个匹配（1 起，负数从末尾算），结果重新编号为 @1')
    p.set_defaults(fn=cmd_find)

    p = sub.add_parser('snapshot', help='无障碍语义快照；可操作节点存为 @n 引用', parents=[common])
    p.add_argument('target', nargs='?', default=None,
                   help='可选子树：定位符/@n；目标是 iframe 时读取整个 frame 文档')
    p.add_argument('--full', action='store_true', help='保留所有未忽略角色（默认省略 generic 等纯布局节点）')
    p.add_argument('--max', type=int, default=200, metavar='N', help='最多输出 N 个节点（默认 200）')
    p.set_defaults(fn=cmd_snapshot)

    for name, help_ in (('click', '点击'), ('input', '输入文本（先清空）'), ('text', '读文本'),
                        ('attr', '读属性'), ('html', '读 outerHTML')):
        p = sub.add_parser(name, help=help_, parents=[common])
        p.add_argument('target', help='定位符或 @n 引用')
        if name == 'input':
            p.add_argument('text', help='要输入的文本')
        elif name == 'attr':
            p.add_argument('name', help='属性名')
        elif name == 'click':
            p.add_argument('--by-js', action='store_true',
                           help='用 JS click（默认真实鼠标；目标尺寸为 0 时会自动兜底）')
            p.add_argument('--wait-popup', action='store_true',
                           help='等待新标签页；回执包含 popups，但不自动切换')
            p.add_argument('--expect', default=None, metavar='LOCATOR',
                           help='点完等这个定位符达到 --expect-state 才算成功（配合 --retry）')
            p.add_argument('--expect-state', choices=_WAIT_STATES, default='visible',
                           help='--expect 要求的状态：visible（默认，隐藏弹窗不算）/ attached（仅 DOM 存在）')
            p.add_argument('--retry', type=int, default=0, metavar='N',
                           help='--expect 没出现时重新点击 N 次（默认 0）')
        p.set_defaults(fn=globals()[f'cmd_{name}'])

    p = sub.add_parser('download', help='点击触发下载并等待完成（复用 DownloadMission）', parents=[common])
    p.add_argument('target', help='定位符或 @n 引用')
    p.add_argument('--path', default=None, help='保存目录（默认浏览器下载目录）')
    p.add_argument('--rename', default=None, help='保存文件名')
    p.add_argument('--suffix', default=None, help='配合 --rename 指定后缀')
    p.add_argument('--new-tab', action='store_true', help='下载发生在新标签时也能捕获')
    p.add_argument('--by-js', action='store_true', help='用 JS click 触发')
    p.add_argument('--file-exists', choices=('rename', 'overwrite', 'skip'), default=None,
                   help='目标文件已存在时的策略')
    p.set_defaults(fn=cmd_download)

    p = sub.add_parser('drag', parents=[common],
                       help='拖拽：把 from 拖到 to，或用 --offset 做相对位移')
    p.add_argument('target', help='被拖拽的元素（定位符或 @n）')
    p.add_argument('to', nargs='?', default=None, help='拖到哪个元素（定位符或 @n）')
    p.add_argument('--offset', default=None, metavar='X,Y', help='相对位移（像素），与 to 二选一')
    p.add_argument('--duration', type=float, default=.5, help='拖动时长秒数（默认 0.5）')
    p.set_defaults(fn=cmd_drag)

    p = sub.add_parser('upload', parents=[common],
                       help='上传文件：给「文件输入框」或「点击后弹选择框的区域」塞入文件',
                       description='上传本地文件：目标可以是 input[type=file]，'
                                   '也可以是「点了会弹出文件选择框」的区域。',
                       epilog='已知限制：一次可以传多个文件，但只对允许 multiple 的控件有效；'
                              '远端/虚拟机里的浏览器（CDP 在别的机器上）传的是本机路径。')
    p.add_argument('target', help='定位符或 @n 引用（input[type=file] 或点击区域）')
    p.add_argument('files', nargs='+', help='一个或多个本地文件路径（相对当前目录；~ 会展开）')
    p.add_argument('--by-js', action='store_true', help='用 JS 触发点击（默认真实鼠标）')
    p.set_defaults(fn=cmd_upload)

    p = sub.add_parser('parents', parents=[common],
                       help='祖先链：目标自身 + 所有父级，只报 tag / 稳定 id / 稳定 class（省略目标 = @1）')
    p.add_argument('target', nargs='?', default=None, help='定位符或 @n 引用（默认 @1，即最近一次 find/pick）')
    p.set_defaults(fn=cmd_parents)

    p = sub.add_parser('common', parents=[common],
                       help='两个目标（定位符 / @n）的最近共同父元素；结果存成 @1')
    p.add_argument('first', help='第一个目标：定位符或 @n 引用（取首个匹配）')
    p.add_argument('second', help='第二个目标：定位符或 @n 引用（取首个匹配）')
    p.set_defaults(fn=cmd_common)

    p = sub.add_parser('press', help='按键：Enter / Tab / Escape / ArrowDown / ctrl+a …', parents=[common])
    p.add_argument('target', help='定位符或 @n 引用（按键前先聚焦它；页面级快捷键用 body）')
    p.add_argument('keys', help='键名，组合键用 + 连接：Enter、shift+Tab、ctrl+a')
    p.set_defaults(fn=cmd_press)

    p = sub.add_parser('select', help='下拉框选择（默认按选项文本）', parents=[common])
    p.add_argument('target', help='定位符或 @n 引用（须是 select 元素）')
    p.add_argument('values', nargs='+', help='选项文本；--by value 时是 option 的 value，'
                                             '--by index 时是序号（1 起）；多选框可给多个')
    p.add_argument('--by', choices=('text', 'value', 'index'), default='text', help='按什么匹配选项')
    p.set_defaults(fn=cmd_select)

    p = sub.add_parser('js', help='在当前页执行 JS（.hb 里多行代码用 ```js 围栏块，免引号）', parents=[common])
    p.add_argument('code')
    p.set_defaults(fn=cmd_js)

    p = sub.add_parser('wait', help='显式等待：url / selector / load / js（超时用 --timeout）', parents=[common])
    p.add_argument('kind', choices=('url', 'selector', 'load', 'js'))
    p.add_argument('value', nargs='?', default=None,
                   help='url=包含/相等的 URL；selector=定位符；load=interactive|complete；js=JS 函数体')
    p.add_argument('--state', choices=('attached', 'visible', 'hidden', 'detached'), default='visible',
                   help='selector 的等待状态（默认 visible）')
    p.add_argument('--exact', action='store_true', help='url 完整相等（默认包含即可）')
    p.add_argument('--exclude', action='store_true', help='url 不包含/不等于目标时才算满足')
    p.set_defaults(fn=cmd_wait)

    p = sub.add_parser('shot', help='截图（默认 hb_shot.png）', parents=[common])
    p.add_argument('path', nargs='?', default='hb_shot.png')
    p.add_argument('--full', action='store_true', help='整页截图')
    p.set_defaults(fn=cmd_shot)

    sub.add_parser('url', help='当前页 url/标题', parents=[common]).set_defaults(fn=cmd_url)

    p = sub.add_parser('dialog', help='查看/接受/关闭 JavaScript 对话框（alert/confirm/prompt）', parents=[common])
    action = p.add_mutually_exclusive_group()
    action.add_argument('--accept', action='store_true', help='接受；prompt 可配合 --text')
    action.add_argument('--dismiss', action='store_true', help='取消/关闭')
    p.add_argument('--text', default=None, help='接受 prompt 时输入的文本')
    p.add_argument('--next', action='store_true', help='不处理当前弹窗，预置处理下一个弹窗')
    p.set_defaults(fn=cmd_dialog)

    p = sub.add_parser('hl', help='高亮元素（outline，不占布局）', parents=[common])
    p.add_argument('targets', nargs='*',
                   help='定位符或 @n 引用（省略则高亮 find 缓存的全部引用）')
    p.add_argument('--all', action='store_true', help='定位符匹配的全部元素（默认只首个）')
    p.add_argument('--color', default='red', help='颜色（默认 red）')
    p.set_defaults(fn=cmd_hl)

    p = sub.add_parser('nohl', help='取消高亮（省略目标则清空本页全部）', parents=[common])
    p.add_argument('targets', nargs='*',
                   help='定位符或 @n 引用（省略则清空当前页所有 hb 高亮）')
    p.add_argument('--all', action='store_true', help='定位符匹配的全部元素（默认只首个）')
    p.set_defaults(fn=cmd_nohl)

    p = sub.add_parser('explain', help='DSL 调试（无需浏览器）', parents=[common])
    p.add_argument('locator')
    p.set_defaults(fn=cmd_explain)

    p = sub.add_parser('help', help='查看全部或某个子命令帮助：hb help wait（无需浏览器）')
    p.add_argument('command', nargs='?', default=None)
    p.set_defaults(fn=cmd_help)

    sub.add_parser('close', help='关闭当前标签页', parents=[common]).set_defaults(fn=cmd_close)

    sub.add_parser('stop', help='关闭端口上的浏览器（含 --headless 起的无头实例）',
                   parents=[common]).set_defaults(fn=cmd_stop)

    p = sub.add_parser('pick', help='在浏览器里点选元素：高亮边框 + 滚轮选父级 + 属性面板，'
                                    '输出多种 .hb 定位写法并存为 @1；'
                                    '`pick anchor` 生成 父 >> 子 定位；`pick parent` 取共同父元素',
                       parents=[common])
    p.add_argument('mode', nargs='?', default=None, choices=('parent', 'common', 'lca', 'anchor'),
                   help='anchor：点父节点 + 子节点（顺序不限）→ 生成 父 >> 子 定位（子存 @1）；'
                        'parent/common/lca：两次点击 → 最近共同父元素（存 @1）')
    p.add_argument('--anchor', action='store_true',
                   help='同 pick anchor（hb shell / .hb 里裸词会被当变量，用这个不用加引号）')
    p.add_argument('--parent', action='store_true',
                   help='同 pick parent（hb shell / .hb 里裸词会被当变量，用这个不用加引号）')
    p.add_argument('--wait', type=float, default=60,
                   help='等待点选的秒数（默认 60；Esc 取消）')
    p.set_defaults(fn=cmd_pick)

    p = sub.add_parser('run', help='执行 .hb 脚本（单进程跑完，共用一次连接）', parents=[common])
    p.add_argument('file', help='脚本路径；- 表示从 stdin 读')
    p.add_argument('script_args', nargs='*',
                   help='传给脚本的参数 → 脚本里用 ${1}/${2}…、${argc}、${argv} 取用')
    # 与主命令同名选项：子命令层用 SUPPRESS，避免覆盖放在 run 之前的 -c/--echo
    p.add_argument('-c', '--continue', dest='keep_going', action='store_true',
                   default=argparse.SUPPRESS,
                   help='某行失败后继续执行后续行（默认遇错即停）')
    p.add_argument('--echo', action='store_true', default=argparse.SUPPRESS,
                   help='逐行回显命令到 stderr')
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser('shell', help='交互 shell（IPython 风格：单进程长连接，变量/@n 引用跨输入保留；'
                                    '可预加载 .hb（同 ipython -i）；无头实例会问是否换成本地有头窗口）',
                       parents=[common])
    p.add_argument('file', nargs='?', default=None,
                   help='预加载脚本（同 ipython -i）：先执行它，顶层变量/@n 引用保留，再进交互')
    p.add_argument('script_args', nargs='*',
                   help='传给预加载脚本的参数 → 脚本里用 ${1}/${2}…、${argc}、${argv} 取用')
    p.set_defaults(fn=cmd_shell)

    sub.choices['help'].set_defaults(help_root=ap, help_parsers=dict(sub.choices))
    ap.hb_subcommands = set(sub.choices)
    return ap


def _maybe_shorthand(ap, argv):
    """hb flow.hb → hb run flow.hb（没写子命令、参数里带 .hb 文件时）。"""
    if not argv or argv[0] in ('-h', '--help', '--version'):
        return argv
    if any(a in ('-e', '--eval') or a.startswith('--eval=') for a in argv):
        return argv   # -e 后面是代码，可能碰巧提到 .hb，不当文件处理
    names = getattr(ap, 'hb_subcommands', set())
    if any(a in names for a in argv):
        return argv
    if any(a.lower().endswith('.hb') for a in argv):
        return ['run', *argv]
    return argv


def _dispatch(ap, argv):
    args = ap.parse_args(argv)
    explicit = _explicit_flags(argv)
    if args.eval:
        if getattr(args, 'fn', None) is not None:
            _fail('-e 不能和子命令同时使用（把命令写进 -e 的代码里）')
        return _run_source(ap, args, '<-e>', '\n'.join(args.eval), explicit)
    if getattr(args, 'fn', None) is None:  # hb / hb --json / hb --port 9223 …
        ap.print_help()
        return 0
    if args.fn is cmd_run:
        return _run_script(ap, args, explicit)
    if args.fn is cmd_shell:
        from .repl import run_shell
        return run_shell(ap, args, explicit)
    ctx = _new_ctx(args, explicit)
    needs_browser = args.fn not in _NO_BROWSER
    try:
        if needs_browser:
            _connect(ctx)
        _check_command(ctx, args.fn)
        args.fn(ctx, args)
    finally:
        if needs_browser:
            _close(ctx)
    return 0


def main(argv=None):
    # Windows 控制台默认 gbk，中文/特殊字符输出统一 utf-8 + 宽松替换
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    ap = _build_parser()
    argv = _maybe_shorthand(ap, list(sys.argv[1:] if argv is None else argv))
    try:
        return _dispatch(ap, argv)
    except _CliError as e:
        print(f'错误：{e}', file=sys.stderr)
        return e.code
    except BaseError as e:   # 库内错误统一成一行，AI/测试脚本好解析
        print(f'错误：{e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
