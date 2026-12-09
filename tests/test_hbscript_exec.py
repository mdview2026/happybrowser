# -*- coding: utf-8 -*-
"""`.hb` 解释器单测（无浏览器）：只用内建命令（let/echo/sleep/log/assert/if/loop/for）与 ```js 围栏块
（tab 用桩记录 run_js 收到的脚本），ap 传 None（不会走到 argparse 分发）。"""
import pytest

from happybrowser import cli
from happybrowser.cli import _exec_script
from happybrowser.errors import JavaScriptError
from happybrowser.hbscript import parse_script


@pytest.fixture(autouse=True)
def _no_state_file(monkeypatch):
    """exists 命中会 _save_refs（真实环境写端口状态文件）——单测里换成内存桩。"""
    monkeypatch.setattr(cli, '_save_refs', lambda ctx, eles: None)


class _Ctx:
    json = False
    timeout = 5          # 与 hb 命令行 --timeout 默认值一致（exists 省略秒数时用它）

    def __init__(self, tab=None, browser=None):
        self.tab = tab
        self.browser = browser


class _Tab:
    """tab 桩：记录 run_js 收到的 (脚本, 参数)，可预设返回值 / 抛出的 JS 错误。

    matches 模拟 find/eles：{定位符: [元素…]}，查询记录进 queries（含 timeout）。
    """

    def __init__(self, result=None, error=None, matches=None, fail_times=0):
        self.calls = []
        self.result, self.error = result, error
        self.matches = dict(matches or {})
        self.queries = []
        self.fail_times = fail_times

    def eles(self, locator, timeout=None):
        self.queries.append((locator, timeout))
        return list(self.matches.get(locator, []))

    def run_js(self, script, *args, timeout=None):
        self.calls.append((script, args))
        if self.fail_times > 0:
            self.fail_times -= 1
            raise JavaScriptError('第一次失败', desc='第一次失败', line=1)
        if self.error is not None:
            raise self.error
        return self.result


class _Args:
    def __init__(self, keep_going=False):
        self.echo = False
        self.keep_going = keep_going


def run(capsys, text, keep_going=False, path=None, tab=None, echo=False, browser=None):
    """执行脚本源码 → (退出码, stdout 行列表, stderr 文本)；path 提供脚本路径（嵌套 run 基准）。"""
    script = parse_script(text)
    if path is not None:
        script.path = str(path)
    args = _Args(keep_going)
    args.echo = echo
    code = _exec_script(_Ctx(tab, browser), None, script, args)
    cap = capsys.readouterr()
    return code, cap.out.strip().splitlines(), cap.err


def test_loop_counter_and_restore(capsys):
    code, out, _ = run(capsys, 'let i = "外层"\n'
                               'loop 3:\n'
                               '    echo 第 ${i} 次\n'
                               'echo ${i}\n')
    assert code == 0
    assert out == ['第 1 次', '第 2 次', '第 3 次', '外层']


def test_loop_count_from_variable_and_zero(capsys):
    code, out, _ = run(capsys, 'let n = 2\n'
                               'loop ${n}:\n'
                               '    echo tick\n'
                               'loop 0:\n'
                               '    echo never\n')
    assert code == 0
    assert out == ['tick', 'tick']


def test_for_items_and_range(capsys):
    code, out, _ = run(capsys, 'for x in ["苹果", "香蕉"]:\n'
                               '    echo ${i}-${x}\n'
                               'for k in range(3):\n'
                               '    echo k=${k}\n'
                               'echo 之后 ${x}\n')
    assert code == 0
    assert out == ['1-苹果', '2-香蕉', 'k=0', 'k=1', 'k=2', '之后 ${x}']


def test_for_list_variable(capsys):
    """for 也可以遍历 let 定义的列表变量。"""
    code, out, err = run(capsys, 'let items = ["a", "b"]\n'
                                 'for x in items:\n'
                                 '    echo ${x}\n'
                                 'for y in "abc":\n'      # 字符串不是可遍历值
                                 '    echo ${y}\n')
    assert code == 1
    assert out == ['a', 'b']
    assert 'for 需要列表' in err


def test_for_i_in_range_keeps_range_value(capsys):
    """循环变量就叫 i 时，i 取 range 的值（0 起），不被计数器覆盖。"""
    code, out, _ = run(capsys, 'for i in range(3):\n'
                               '    echo i=${i}\n')
    assert code == 0
    assert out == ['i=0', 'i=1', 'i=2']


def test_nested_loops(capsys):
    code, out, _ = run(capsys, 'loop 2:\n'
                               '    loop 2:\n'
                               '        echo 内 ${i}\n'
                               '    echo 外 ${i}\n')
    assert code == 0
    assert out == ['内 1', '内 2', '外 1', '内 1', '内 2', '外 2']


def test_if_elif_else(capsys):
    code, out, _ = run(capsys, 'let n = 5\n'
                               'if ${n} == 1:\n'
                               '    echo one\n'
                               'elif ${n} == 2:\n'
                               '    echo two\n'
                               'elif ${n} > 3:\n'
                               '    echo big\n'
                               'else:\n'
                               '    echo other\n')
    assert code == 0
    assert out == ['big']


def test_if_inline_and_logic_ops(capsys):
    code, out, _ = run(capsys, 'let a = 1\n'
                               'let b = 2\n'
                               'if ${a} == 1 and ${b} == 2: echo 都对\n'
                               'if ${a} == 9 or not ${b} == 2: echo 不会出\n'
                               'if ${a} == 9:\n'
                               '    echo 也不会出\n')
    assert code == 0
    assert out == ['都对']


def test_log_levels_and_loglevel(capsys):
    code, _, err = run(capsys, 'debug 隐藏的\n'
                               'info 信息\n'
                               'warn 警告\n'
                               'loglevel debug\n'
                               'debug 现在能看见\n')
    assert code == 0
    assert '隐藏的' not in err
    assert '[INFO] 信息' in err and '[WARN] 警告' in err and '[DEBUG] 现在能看见' in err


def test_error_log_counts_failure_but_continues(capsys):
    code, out, err = run(capsys, 'error 出了点问题\n'
                                 'echo 继续跑\n')
    assert code == 1
    assert out == ['继续跑']
    assert '[ERROR] 出了点问题' in err and '1 条命令失败' in err


def test_assert_pass_and_fail(capsys):
    code, out, err = run(capsys, 'let n = 3\n'
                                 'assert ${n} == 3 数量应为 3\n'
                                 'assert ${n} > 10 数量太小\n'
                                 'assert ${n} < 10\n'
                                 'echo 跑完\n')
    assert code == 1
    assert out == ['跑完']
    assert err.count('[ASSERT]') == 1                       # 只有一条断言失败
    assert '断言失败：${n} > 10（数量太小）' in err
    assert '第 3 行' in err and '1 条命令失败' in err


def test_assert_inline_in_if(capsys):
    code, _, err = run(capsys, 'let ok = 0\n'
                               'if not ${ok}: assert ${ok} ok 应为真\n')
    assert code == 1
    assert 'ok 应为真' in err


def test_failing_line_stops_by_default(capsys):
    code, out, err = run(capsys, 'echo before\n'
                                 'sleep abc\n'
                                 'echo after\n')
    assert code == 1
    assert out == ['before']
    assert '第 2 行' in err


def test_failing_line_inside_block_respects_keep_going(capsys):
    code, out, err = run(capsys, 'loop 2:\n'
                                 '    sleep abc\n'
                                 '    echo 第 ${i} 轮\n'
                                 'echo done\n', keep_going=True)
    assert code == 1
    assert out == ['第 1 轮', '第 2 轮', 'done']
    assert '2 条命令失败' in err
    code, out, _ = run(capsys, 'loop 2:\n'
                               '    sleep abc\n'
                               '    echo 第 ${i} 次\n')
    assert code == 1
    assert out == []                                        # 默认遇错即停，第一轮就中止


def test_loop_count_error_with_lineno(capsys):
    code, _, err = run(capsys, 'loop ${未定义}:\n'
                               '    echo x\n')
    assert code == 1
    assert '第 1 行' in err and '不是整数' in err


def test_bare_variable_in_conditions_and_loop_heads(capsys):
    """裸标识符一律是变量引用；字面字符串必须加引号。"""
    code, out, _ = run(capsys, 'let rounds = 2\n'
                               'let role = "guest"\n'
                               'loop rounds:\n'                        # 裸变量做次数
                               '    echo 第 ${i} 轮\n'
                               'if role == "guest": echo 访客\n'        # 裸变量 == 字符串字面量
                               'if not role == "admin": echo 不是管理员\n'
                               'assert rounds > 1 轮次太少\n'           # 裸变量断言（数字类型）
                               'for x in ["苹果", "香蕉"]:\n'
                               '    echo ${x}\n')
    assert code == 0
    assert out == ['第 1 轮', '第 2 轮', '访客', '不是管理员', '苹果', '香蕉']


def test_bare_identifier_arg_is_variable(capsys):
    """命令参数里裸标识符同样是变量：未定义报错。"""
    code, _, err = run(capsys, 'sleep abc\n')   # abc 不是变量 → 变量未定义（不再是 sleep 的参数错）
    assert code == 1
    assert '变量未定义：abc' in err


def test_types_in_let_and_assert(capsys):
    """let 保留类型；数字与字符串不相等；整体 ${} 插值保留类型。"""
    code, _, err = run(capsys, 'let n = 3\n'
                               'assert n == 3\n'
                               'assert not n == "3" 数字不应等于字符串\n'
                               'let s = "3"\n'
                               'assert s == "3"\n'
                               'assert s != n 类型应区分\n'
                               'let m = ${n}\n'                         # 整体 ${} 拷贝类型
                               'assert m == 3\n'
                               'let t = 第 ${n} 次\n'                   # 多 token 不再隐式拼接
                               )
    assert code == 1


def test_undefined_variable_in_condition_is_error(capsys):
    """表达式里的裸标识符未定义 → 明确报错（抓拼写错误）。"""
    code, _, err = run(capsys, 'let n = 1\n'
                               'if typo == 1: echo 不会出\n')
    assert code == 1
    assert '变量未定义：typo' in err and '第 2 行' in err


# ----------------------------------------------------------------嵌套 run

def test_run_nested_basic(capsys, tmp_path):
    sub = tmp_path / 'sub.hb'
    sub.write_text('echo 收到 ${1} 和 ${2}\n', encoding='utf-8')
    code, out, _ = run(capsys, f'run "{sub}" "苹果" "香蕉"')
    assert code == 0 and out == ['收到 苹果 和 香蕉']


def test_run_args_typed_and_argv(capsys, tmp_path):
    sub = tmp_path / 'sub.hb'
    sub.write_text('''
assert argc == 2 参数个数
assert ${1} == 3 数字参数保留类型
for a in argv:
    echo ${a}
''', encoding='utf-8')
    code, out, err = run(capsys, f'run "{sub}" 3 "文本"')
    assert code == 0, err
    assert out == ['3', '文本']


def test_run_variables_isolated(capsys, tmp_path):
    sub = tmp_path / 'sub.hb'
    sub.write_text('let x = "子变量"\necho ${x}\n', encoding='utf-8')
    code, out, err = run(capsys, f'''
let x = "父变量"
run "{sub}"
echo ${{x}}
''')
    assert code == 0, err
    assert out == ['子变量', '父变量']   # 子脚本改动不泄漏回父脚本


def test_run_parent_vars_not_visible(capsys, tmp_path):
    sub = tmp_path / 'sub.hb'
    sub.write_text('echo ${only_parent}\n', encoding='utf-8')
    code, out, _ = run(capsys, f'let only_parent = "父变量"\nrun "{sub}"')
    # 子脚本看不到父变量，${} 未定义原样保留
    assert code == 0 and out == ['${only_parent}']


def test_run_relative_to_calling_script(capsys, tmp_path):
    (tmp_path / 'lib').mkdir()
    (tmp_path / 'lib' / 'util.hb').write_text('echo 来自 lib\n', encoding='utf-8')
    main = tmp_path / 'main.hb'
    code, out, err = run(capsys, 'run lib/util.hb', path=main)
    assert code == 0, err
    assert out == ['来自 lib']


def test_run_nested_depth(capsys, tmp_path):
    sub = tmp_path / 'self.hb'
    sub.write_text('run self.hb\n', encoding='utf-8')
    code, _, err = run(capsys, 'run self.hb', path=tmp_path / 'self.hb')
    assert code == 1
    assert '嵌套超过' in err


def test_run_missing_file(capsys):
    code, _, err = run(capsys, 'run nowhere/ghost.hb')
    assert code == 1
    assert '读取脚本失败' in err


def test_run_error_reports_script_name(capsys, tmp_path):
    sub = tmp_path / 'bad.hb'
    sub.write_text('let x = nope\n', encoding='utf-8')   # nope 未定义 → 报错
    code, _, err = run(capsys, f'run "{sub}"')
    assert code == 1
    assert 'bad.hb' in err and '第 1 行' in err and '变量未定义' in err


def test_run_abort_stops_parent(capsys, tmp_path):
    sub = tmp_path / 'bad.hb'
    sub.write_text('let x = nope\n', encoding='utf-8')
    code, out, err = run(capsys, f'run "{sub}"\necho 不该执行\n')
    assert code == 1 and out == []   # 子脚本出错，默认整个脚本即停
    assert 'bad.hb' in err


def test_run_keep_going_collects(capsys, tmp_path):
    sub = tmp_path / 'bad.hb'
    sub.write_text('assert 1 == 2 错了\necho 子脚本继续\n', encoding='utf-8')
    code, out, err = run(capsys, f'run "{sub}"\necho 父脚本继续\n', keep_going=True)
    assert code == 1   # 有失败
    assert out == ['子脚本继续', '父脚本继续']   # -c 下子脚本内外都继续跑
    assert '[ASSERT] bad.hb 第 1 行' in err
    assert '1 条命令失败' in err


def test_bool_literals(capsys):
    """true/false 是布尔字面量；同名变量优先（向后兼容）。"""
    code, out, err = run(capsys, 'let on = true\n'
                                 'let off = false\n'
                                 'assert on\n'
                                 'assert not off\n'
                                 'if on and not off:\n'
                                 '    echo 布尔字面量可用\n'
                                 'let true = "覆盖"\n'
                                 'echo ${true}\n')
    assert code == 0, err
    assert out == ['布尔字面量可用', '覆盖']


# ---------------------------------------------------------------- ```js 围栏块

def test_js_block_verbatim_and_vars_injected(capsys):
    """围栏内不插值（${i} 原样是 JS 模板串）；.hb 变量表作为参数传入，结果照常输出。"""
    tab = _Tab(result='r1')
    code, out, err = run(capsys, 'let kw = "世界"\n'
                                 'loop 2:\n'
                                 '    ```js\n'
                                 '    const q = document.querySelector("#kw");\n'
                                 '    q.value = `${i}` + hb.kw;   // # 不是注释\n'
                                 '    ```\n'
                                 '    echo 第 ${i} 次\n'
                                 '```javascript\nreturn hb.argc\n```\n', tab=tab)
    assert code == 0, err
    assert out == ["'r1'", '第 1 次', "'r1'", '第 2 次', "'r1'"]   # 非 --json 时回显 repr
    script, args = tab.calls[0]
    assert script == ('function(){var hb = arguments[0];\n'
                      'const q = document.querySelector("#kw");\n'
                      'q.value = `${i}` + hb.kw;   // # 不是注释\n}')   # 原文 + 函数体包装
    assert args == ({'kw': '世界', 'argc': 0, 'argv': [], 'i': 1},)
    assert tab.calls[2][1] == ({'kw': '世界', 'argc': 0, 'argv': []},)   # 出了循环 i 已还原


def test_js_block_echo(capsys):
    tab = _Tab(result=None)
    code, _, err = run(capsys, '```js\nreturn 1\nreturn 2\n```\n', tab=tab, echo=True)
    assert code == 0, err
    assert '+ js ```…```（2 行）' in err


def test_js_block_error_reports_inner_line(capsys, tmp_path):
    """JS 抛异常：报开栏行号 + 块内行号，只回显异常描述（不刷整段脚本）；默认即停。"""
    err = JavaScriptError('ReferenceError: nope is not defined     at <anonymous>:3:9 | js: …',
                          desc='ReferenceError: nope is not defined\n    at <anonymous>:3:9', line=3, column=9)
    p = tmp_path / 'x.hb'
    code, out, err_text = run(capsys, '```js\nconst a = 1;\nreturn nope;\n```\necho after\n',
                              tab=_Tab(error=err), path=p)
    assert code == 1 and out == []
    assert 'x.hb 第 1 行' in err_text
    assert 'js 块内第 2 行：ReferenceError: nope is not defined' in err_text
    assert 'at <anonymous>' not in err_text and 'const a' not in err_text
    # 库拿不到行号时只报描述；-c 继续跑后续行
    code, out, err_text = run(capsys, '```js\nthrow new Error("boom")\n```\necho after\n',
                              tab=_Tab(error=JavaScriptError('Error: boom | js: …', desc='Error: boom')),
                              keep_going=True)
    assert code == 1 and out == ['after']
    assert '第 1 行）：Error: boom' in err_text and '1 条命令失败' in err_text
    # 库的 JavaScriptError 不带位置 / 描述时也兼容（只回显原消息）
    code, _, err_text = run(capsys, '```js\nx\n```\n', tab=_Tab(error=JavaScriptError('SyntaxError: Unexpected token | js: x')))
    assert code == 1 and '第 1 行）：SyntaxError: Unexpected token' in err_text


def test_js_block_top_level_await_wrapped_async(capsys):
    """块里有 await → 包成 async function（否则顶层 await 直接 SyntaxError）。

    包装只加 'async '，首行 prelude 与行数不变 → 报错行号映射不受影响。
    """
    tab = _Tab(result='ok')
    code, out, err = run(capsys, '```js\nconst r = await fetch("/x")\nreturn r.ok\n```\n', tab=tab)
    assert code == 0, err
    script, _ = tab.calls[0]
    assert script == ('async function(){var hb = arguments[0];\n'
                      'const r = await fetch("/x")\nreturn r.ok\n}')
    # 没有 await 的块保持普通 function(){}（不白送 microtask）
    tab2 = _Tab(result='ok')
    run(capsys, '```js\nreturn 1\n```\n', tab=tab2)
    assert tab2.calls[0][0].startswith('function(){')


def test_exists_true_branch_skips_script(capsys, tmp_path):
    """`let ok = exists …` 为真 → if 分支不进（不 run 子脚本）。"""
    sub = tmp_path / 'login.hb'
    sub.write_text('echo 走了登录脚本\n', encoding='utf-8')
    tab = _Tab(matches={'div && .login-btn': [object()]})
    code, out, err = run(capsys, f'''
let 已登录 = exists "div && .login-btn" 0
if 已登录:
    echo 已登录，跳过
else:
    run "{sub}"
''', tab=tab)
    assert code == 0, err
    assert out == ['已登录，跳过']
    assert tab.queries == [('div && .login-btn', 0.0)]


def test_exists_false_calls_script(capsys, tmp_path):
    """元素不存在 → 变量为 false → run 别一个 .hb。"""
    sub = tmp_path / 'login.hb'
    sub.write_text('echo 走了登录脚本\n', encoding='utf-8')
    tab = _Tab()
    code, out, err = run(capsys, f'''
let 已登录 = exists "div && .login-btn" 0
if 已登录:
    echo 已登录，跳过
else:
    info 未登录，去登录
    run "{sub}"
''', tab=tab)
    assert code == 0, err
    assert out == ['走了登录脚本']
    assert '未登录，去登录' in err


def test_exists_locator_interpolation_and_default_timeout(capsys):
    """定位符可 ${} 插值；省略秒数时用当前 --timeout（ctx.timeout 默认 5）。"""
    tab = _Tab(matches={'#kw': [object()]})
    code, out, err = run(capsys, 'let sel = "#kw"\n'
                                 'let ok = exists "${sel}"\n'
                                 'if ok: echo 有 ${sel}\n', tab=tab)
    assert code == 0, err
    assert out == ['有 #kw']
    assert tab.queries == [('#kw', 5)]


def test_exists_real_error_is_not_false(capsys):
    """真实错误（定位符非法）照常报错，不会被当成「不存在」。"""
    from happybrowser.errors import LocatorError

    class _BadTab(_Tab):
        def eles(self, locator, timeout=None):
            raise LocatorError('非法定位符：div[')

    code, out, err = run(capsys, 'let ok = exists "div[" 0\nif ok: echo yes\n', tab=_BadTab())
    assert code == 1 and out == []
    assert '非法定位符' in err


def test_exists_bad_syntax(capsys):
    code, _, err = run(capsys, 'let ok = exists\n', tab=_Tab())
    assert code == 1 and 'exists 需要定位符' in err
    code, _, err = run(capsys, 'let ok = exists "#a" 1 2\n', tab=_Tab())
    assert code == 1 and 'exists 用法' in err
    code, _, err = run(capsys, 'let ok = exists "#a" abc\n', tab=_Tab())
    assert code == 1 and '超时秒数不合法' in err


def test_exists_hit_caches_refs(capsys, monkeypatch):
    """命中 → 匹配结果缓存成 @1…（顺序同 find），if 里直接 click @1。"""
    saved = []
    monkeypatch.setattr(cli, '_save_refs', lambda ctx, eles: saved.append(list(eles)))
    first, second = object(), object()
    tab = _Tab(matches={'li && .row': [first, second]})
    code, out, err = run(capsys, 'let ok = exists "li && .row" 0\n'
                                 'if ok: echo 命中\n', tab=tab)
    assert code == 0, err
    assert out == ['命中']
    assert saved == [[first, second]]


def test_exists_miss_keeps_prev_refs(capsys, monkeypatch):
    """未命中不动已有引用（exists 是探测；清引用是 find/pick/open 的事）。"""
    calls = []
    monkeypatch.setattr(cli, '_save_refs', lambda ctx, eles: calls.append(list(eles)))
    code, out, err = run(capsys, 'let ok = exists "#nope" 0\n'
                                 'if not ok: echo 没找到\n', tab=_Tab())
    assert code == 0, err
    assert out == ['没找到']
    assert calls == []


def test_bare_variable_line_prints_value(capsys):
    """单行裸变量 = 回显值（IPython 习惯）；let x = @1 后敲 x 就能看到 @1。"""
    code, out, err = run(capsys, 'let x = @1\n'
                                 'x\n'
                                 'let n = 3\n'
                                 'n\n'
                                 'let items = ["a", "b"]\n'
                                 'items\n'
                                 'let ok = false\n'
                                 'ok\n'
                                 'echo ${x}\n', tab=_Tab())
    assert code == 0, err
    assert out == ['@1', '3', "['a', 'b']", 'False', '@1']


def test_stored_ref_usable_as_command_arg():
    """变量里存 @1 之后，可以当目标（click x → click @1），也能 ${x} 拼引用链。"""
    from happybrowser.cli import _render_line

    click = parse_script("click x" + chr(10)).commands[0]
    assert _render_line(click, {'x': '@1'}) == ['click', '@1']
    find = parse_script('text "${x} >> .price"' + chr(10)).commands[0]
    assert _render_line(find, {'x': '@1'}) == ['text', '@1 >> .price']



def test_bare_ref_lines_recognized():
    """单行 @n / @n 链是「回显目标」，其余以 @ 开头的定位符仍走正常子命令分发。"""
    from happybrowser.cli import _bare_ref_target

    def parse(line):
        return _bare_ref_target(parse_script(line + chr(10)).commands[0])

    assert parse('@1') == ('@1', [])
    assert parse('@1 parent(2)') == ('@1 parent(2)', [])
    assert parse('@1 >> .price') == ('@1 >> .price', [])   # 链里的裸词按字面拼接
    assert parse('@1 --json') == ('@1', ['--json'])
    assert parse('@data-testid=foo') == (None, [])          # 定位符，不是引用
    assert parse('@1 --timeout 2') == (None, [])            # 带别的开关 → 交给子命令


# ---------------------------------------------------------------- P1: let = js / count / newest_tab
class _Browser:
    def __init__(self, tab_ids=('id1', 'id2')):
        self.tab_ids = list(tab_ids)


def test_let_js_returns_value_and_injects_hb(capsys):
    tab = _Tab(result='标题')
    code, out, err = run(capsys, '''let t = js "return document.title"
echo ${t}
''', tab=tab)
    assert code == 0, err
    assert out == ["'标题'", '标题']
    script, args = tab.calls[0]
    assert 'var hb = arguments[0];' in script
    assert args[0]['argc'] == 0 and args[0]['argv'] == []


def test_let_js_expression_auto_return(capsys):
    tab = _Tab(result=3)
    code, out, err = run(capsys, '''let n = js "document.querySelectorAll('p').length"
assert ${n} == 3
''', tab=tab)
    assert code == 0, err
    assert "return (document.querySelectorAll('p').length);" in tab.calls[0][0]


def test_let_js_number_and_list_types(capsys):
    tab = _Tab(result=3)
    code, out, err = run(capsys, '''let n = js "return 3"
assert ${n} == 3
''', tab=tab)
    assert code == 0, err
    tab = _Tab(result=['a', 'b'])
    code, out, err = run(capsys, '''let ids = js "return ['a', 'b']"
for x in ids:
    echo ${x}
''', tab=tab)
    assert code == 0, err
    assert out == ["['a', 'b']", 'a', 'b']


def test_let_js_empty_dict_is_falsy(capsys):
    tab = _Tab(result={})
    code, out, err = run(capsys, '''let info = js "return {}"
if info:
    echo yes
else:
    echo no
''', tab=tab)
    assert code == 0, err
    assert out == ['{}', 'no']


def test_let_js_interpolates_hb_variables(capsys):
    tab = _Tab(result=2)
    code, out, err = run(capsys, '''let sel = "a"
let n = js "return document.querySelectorAll('${sel}').length"
echo ${n}
''', tab=tab)
    assert code == 0, err
    assert "querySelectorAll('a')" in tab.calls[0][0]
    assert out == ['2', '2']


def test_let_js_error_has_line(capsys):
    err_obj = JavaScriptError('boom', desc='boom', line=2)
    tab = _Tab(error=err_obj)
    code, out, e = run(capsys, 'let x = js "return 1"\n', tab=tab)
    assert code == 1
    assert '第 1 行' in e and 'boom' in e


def test_let_count(capsys):
    tab = _Tab(matches={'#x': [1, 2, 3]})
    code, out, err = run(capsys, '''let n = count "#x" 0
assert ${n} == 3
''', tab=tab)
    assert code == 0, err
    assert tab.queries == [('#x', 0.0)]
    tab = _Tab()
    code, out, err = run(capsys, '''let n = count "#none" 0
assert ${n} == 0
''', tab=tab)
    assert code == 0, err


def test_let_current_tab(capsys):
    tab = _Tab()
    tab.tab_id = 'cur1'
    code, out, err = run(capsys, '''let t = current_tab
echo ${t}
''', tab=tab)
    assert code == 0, err
    assert out == ['cur1']


def test_let_newest_tab(capsys):
    tab = _Tab()
    code, out, err = run(capsys, 'let t = newest_tab\necho ${t}\n', tab=tab,
                         browser=_Browser(['id1', 'id2']))
    assert code == 0, err
    assert out == ['id1']


@pytest.mark.parametrize('script, needle', [
    ('let = js "x"\n', '变量名不合法'),
    ('let x = js\n', 'js 需要代码'),
    ('let x = count\n', 'count 需要定位符'),
    ('let x = count "#x" 1 2\n', 'count 用法'),
    ('let x = newest_tab extra\n', 'newest_tab 不带参数'),
    ('let x = current_tab extra\n', 'current_tab 不带参数'),
])
def test_let_p1_bad_args(capsys, script, needle):
    code, out, err = run(capsys, script, tab=_Tab())
    assert code == 1
    assert needle in err


# ---------------------------------------------------------------- P2: retry 块
SUB = '```js\nreturn 1;\n```\n'


def test_retry_succeeds_after_failure(capsys, tmp_path):
    sub = tmp_path / 'flaky.hb'
    sub.write_text(SUB, encoding='utf-8')
    tab = _Tab(result=1, fail_times=1)
    code, out, err = run(capsys, f'''retry 3:
    run "{sub}"
''', tab=tab)
    assert code == 0, err
    assert '[WARN] retry 第 1/3 次' in err


def test_retry_exhausted_counts_one_failure(capsys, tmp_path):
    sub = tmp_path / 'always_fail.hb'
    sub.write_text(SUB, encoding='utf-8')
    tab = _Tab(result=1, fail_times=3)
    code, out, err = run(capsys, f'''retry 3:
    run "{sub}"
''', tab=tab)
    assert code == 1
    assert err.count('错误（') == 1
    assert '第一次失败' in err


def test_retry_inline(capsys, tmp_path):
    sub = tmp_path / 'flaky.hb'
    sub.write_text(SUB, encoding='utf-8')
    tab = _Tab(result=1, fail_times=1)
    code, out, err = run(capsys, f'retry 2: run "{sub}"\n', tab=tab)
    assert code == 0, err
