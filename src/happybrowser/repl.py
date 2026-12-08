# -*- coding: utf-8 -*-
"""hb shell：IPython 风格的 .hb 交互 shell。

- 一次 CDP 连接、一个常驻 _ScriptEnv：变量（let）、@n 引用、当前标签页跨输入保留，
  不必像逐条 `hb` 命令那样反复起进程。
- 提示符 `hb [N]>`（N 是已执行的单元序号）；续行提示符 `...>`。
- 单行命令回车即执行；块语句（if/elif/else/loop/for 以冒号结尾）与 ```js 围栏块
  进入续行模式：块语句以空行结束（同 IPython 惯例，空行后可再加 elif/else），
  围栏块以闭栏行结束。块内嵌套的围栏块里的空行算 JS 原文，不会提前结束块。
- 元命令：exit/quit（退出，Ctrl+D/Z 同效）、help（全部子命令帮助）、
  vars（查看当前 .hb 变量表）、reconnect（浏览器重启后重连）、hist（看历史命令）。
- 行历史：一行一条，持久化到 ~/.happybrowser/shell_history（跨 session），上限 1000 条。
  上下键翻历史：Linux/macOS 走标准库 readline；Windows 没有 readline，用
  `_lineedit.Editor`（msvcrt）自绘同样的体验。环境变量 HB_HISTORY_FILE 可改历史文件，
  HB_NO_HISTORY=1 关闭持久化。
"""
import argparse
import os
import re
import sys
from pathlib import Path

from . import cli, _lineedit
from .hbscript import ScriptError, parse_script

_HISTORY_FILE = cli.STATE_DIR / 'shell_history'
_HISTORY_SIZE = 1000
_HISTORY_TAIL = 100          # hist 默认只列最后 100 条

_BLOCK_HEAD_RE = re.compile(r'^(if|elif|else|loop|for)\b.*:$')   # 冒号结尾的块语句头
_FENCE_RE = re.compile(r'^(`{3,})(.*)$')                          # 围栏行：≥3 个反引号开头
_JS_TAGS = ('js', 'javascript')


def _fence_open(stripped):
    """strip 后的整行是 ```js 开栏 → 反引号数；否则 0。"""
    m = _FENCE_RE.match(stripped)
    if m and m.group(2).strip().lower() in _JS_TAGS:
        return len(m.group(1))
    return 0


def _is_fence_close(stripped, ticks):
    """闭栏行：单独一行反引号，数量不少于开栏。"""
    m = _FENCE_RE.match(stripped)
    return bool(m) and not m.group(2).strip() and len(m.group(1)) >= ticks


def _meta_command(stripped):
    """整行（strip 后）→ 元命令名；不是元命令返回 None。"""
    low = stripped.lower()
    if low in ('exit', 'exit()', 'quit', 'quit()', ':q'):
        return 'exit'
    if low in ('help', '?'):
        return 'help'
    if low == 'vars':
        return 'vars'
    if low == 'reconnect':
        return 'reconnect'
    if low in ('headful', 'head', 'show'):
        return 'headful'
    if low == 'stop':
        return 'stop'
    return None


class _CellReader:
    """把逐行输入组装成可执行单元（cell）：单行立即交付，块语句/围栏块收齐再交付。"""

    def __init__(self):
        self.buffer = []
        self.fence_ticks = 0      # >0 表示在 ```js 围栏里（空行也是 JS 原文）
        self.block_mode = False   # 在缩进块里（空行结束并执行，IPython 惯例）

    def reset(self):
        self.buffer, self.fence_ticks, self.block_mode = [], 0, False

    def feed(self, line):
        """喂一行 → 完整单元的文本；没收齐返回 None。"""
        stripped = line.expandtabs(4).strip()
        if not self.buffer:
            if not stripped:
                return None                       # 顶格空行忽略
            self.buffer = [line]
            ticks = _fence_open(stripped)
            if ticks:
                self.fence_ticks = ticks
                return None
            if _BLOCK_HEAD_RE.match(stripped):    # 块语句头：进入续行模式
                self.block_mode = True
                return None
            return self._take()                   # 单行命令立即交付
        if self.fence_ticks:
            self.buffer.append(line)
            if _is_fence_close(stripped, self.fence_ticks):
                self.fence_ticks = 0
                if not self.block_mode:           # 顶格围栏：闭栏即交付
                    return self._take()
            return None
        # 缩进块续行模式
        if not stripped:
            return self._take()                   # 空行结束块
        self.buffer.append(line)
        ticks = _fence_open(stripped)             # 块内嵌套围栏
        if ticks:
            self.fence_ticks = ticks
        return None

    def _take(self):
        text = '\n'.join(self.buffer)
        self.reset()
        return text


def _is_headless(ctx):
    """当前连接是不是无头实例（探测结果或 state 里的记录，任一为真）。"""
    return bool(getattr(ctx.browser, 'is_headless', False)) or bool(ctx.state.get('headless'))


def _switch_headful(ctx):
    """无头 → 有头（关掉无头那只、有头重启、恢复页面）；失败时尽量把连接救回来。"""
    try:
        restored = cli._switch_headful(ctx)
    except cli._CliError as e:
        print(f'切换失败：{e}', file=sys.stderr)
        if ctx.browser is None:            # 关掉了但没起来：重新接上（真起不来就让异常冒出去）
            cli._connect(ctx)
        return False
    print(f'已切换为有头窗口（恢复 {restored} 个标签页）；@n 引用已失效，请重新 find')
    return True


def _offer_headful(ctx):
    """shell 启动时：接到的却是无头实例 → 问一句（默认切），让「默认有头」。"""
    if not sys.stdin.isatty():             # 管道喂入：不弹问、不动浏览器
        print('提示：这只是无头实例（看不到窗口）；非交互环境不自动切换，'
              '需要时手动 hb stop 后 hb open 起有头的。', file=sys.stderr)
        return False
    try:
        ans = input(f'检测到 127.0.0.1:{ctx.port} 是无头实例（看不到窗口）。'
                    '切换成本地有头窗口并恢复页面？[Y/n] ')
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    if ans.strip().lower() not in ('', 'y', 'yes'):
        print('保持无头实例（随时输入 headful 切换，或 stop 关掉浏览器并退出）')
        return False
    return _switch_headful(ctx)


def _read_preload(path):
    """读预加载脚本（shell 的 ipython -i 位置参数）。语法/读取错误直接退出，不静默。"""
    try:
        text = Path(path).read_text(encoding='utf-8-sig')
    except OSError as e:
        cli._fail(f'预加载脚本读取失败：{e}')
    try:
        script = parse_script(text)
    except ScriptError as e:
        cli._fail(f'{path}：{e}')
    script.path = path
    return script


def _run_preload(ctx, ap, exec_args, env, script):
    """在 shell 自己的 env 里跑预加载脚本：变量 / @n 留下，出错即停（同 ipython -i）后进交互。"""
    path = Path(script.path)
    name = path.name
    saved = (env.name, env.base_dir)
    env.name, env.base_dir = name, path.resolve().parent
    args = argparse.Namespace(keep_going=False, echo=exec_args.echo)   # 出错就停，好定位
    try:
        cli._exec_stmts(ctx, ap, script.commands, args, env)
    except cli._AbortScript:
        print(f'（预加载 {name} 中途出错，已停下来进 shell；出错前执行的变量/引用都还在）',
              file=sys.stderr)
    finally:
        failed, env.failures = env.failures, 0     # 预加载的失败不污染 shell 的计数
        env.name, env.base_dir = saved
    if failed:
        print(f'（预加载里有 {failed} 条失败：断言/error）', file=sys.stderr)
    refs = len(ctx.state.get('refs') or [])
    variables = [k for k in env.variables
                 if k not in ('argc', 'argv') and not k.isdigit()]
    print(f'已预加载 {name}：变量 {len(variables)} 个，引用 {refs} 条'
          f'（敲 vars / 变量名 / @1 直接看）')


def _exec_cell(ctx, ap, exec_args, env, text):
    """执行一个单元：语法错/运行错都打印后继续，绝不打断 shell（keep_going 恒真）。"""
    try:
        script = parse_script(text)
    except ScriptError as e:
        print(f'错误：{e}', file=sys.stderr)
        return
    env.failures = 0
    try:
        cli._exec_stmts(ctx, ap, script.commands, exec_args, env)
    except cli._AbortScript:                      # keep_going=True 时不会到这儿，兜底
        pass
    except KeyboardInterrupt:
        print('（已中断执行，shell 仍在运行）', file=sys.stderr)


def _history_path():
    """历史文件路径：HB_NO_HISTORY=1 只留在内存里（None）；HB_HISTORY_FILE 可换位置。"""
    if os.environ.get('HB_NO_HISTORY'):
        return None
    override = os.environ.get('HB_HISTORY_FILE')
    if override:
        return Path(override)
    return _HISTORY_FILE


def _load_history():
    """读历史（一行一条，最新在末尾）。文件过大时顺手裁到 _HISTORY_SIZE。"""
    path = _history_path()
    if path is None:
        return []
    try:
        raw = path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return []
    lines = [ln.rstrip() for ln in raw if ln.strip()]
    if len(lines) > _HISTORY_SIZE:
        lines = lines[-_HISTORY_SIZE:]
        try:
            path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        except OSError:
            pass
    return lines


def _append_history(history, line):
    """记一条历史：去空行、连续重复只留一条，并立刻追写文件（进程被杀也不丢）。

    一行一条（不是一整个块一条）：与 bash 一致，上下键翻出来的是当时敲的那行，
    块语句头（`if x:`）翻出来照样会进续行模式。
    """
    line = line.rstrip()
    if not line.strip():
        return False
    if history and history[-1] == line:
        return False
    history.append(line)
    del history[:-_HISTORY_SIZE]
    path = _history_path()
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a', encoding='utf-8') as f:
                f.write(line + '\n')
        except OSError:
            pass
    return True


def _history_command(stripped, history):
    """shell 元命令 `hist` / `hist N` / `hist all` / `hist clear`。处理了就返回 True。"""
    parts = stripped.split()
    if not parts or parts[0].lower() not in ('hist', 'history'):
        return False
    args = parts[1:]
    if args and args[0].lower() in ('clear', 'reset', '-c'):
        history.clear()
        path = _history_path()
        if path is not None:
            try:
                path.unlink()
            except OSError:
                pass
        print('历史已清空')
        return True
    if not history:
        print('（还没有历史命令）')
        return True
    limit = _HISTORY_TAIL
    if args:
        want = args[0].lower()
        if want in ('all', '-a', '0'):
            limit = len(history)
        else:
            try:
                limit = max(1, int(want))
            except ValueError:
                print('用法：hist [条数] / hist all / hist clear', file=sys.stderr)
                return True
    shown = history[-limit:]
    base = len(history) - len(shown)
    for n, line in enumerate(shown, base + 1):
        print(f'{n:>5}  {line}')
    if base:
        print(f'（共 {len(history)} 条，只显示最后 {len(shown)} 条；hist all 看全部）')
    return True


def _init_readline(history):
    """POSIX（或装了 pyreadline3）：把历史灌给 readline，上下键/Ctrl+R 直接可用。

    历史文件由 hb 自己管（_load_history/_append_history），不用 readline 的读写，
    这样 `hist` 和上下键看到的是同一份。"""
    try:
        import readline
    except ImportError:
        return None
    try:
        readline.set_history_length(_HISTORY_SIZE)
        for line in history:
            readline.add_history(line)
    except Exception:            # 残缺的 readline 实现：宁可不启用
        return None
    return readline


def _read_line(prompt, editor=None):
    """有自绘编辑器就用它（Windows），否则退回 input()（readline 会接管上下键）。"""
    return editor.read(prompt) if editor is not None else input(prompt)


def run_shell(ap, args, explicit=()):
    """hb shell 入口：连接一次浏览器，然后循环「读单元 → 执行」直到退出。

    `hb shell flow.hb` 像 `ipython -i flow.py`：先执行脚本（同一个 env，变量 / @n 引用
    都留在 shell 里），再进交互。`#!` 头行的 --port/--timeout/--headless 照常生效。
    """
    ctx = cli._new_ctx(args, explicit)
    preload = _read_preload(args.file) if getattr(args, 'file', None) else None
    if preload is not None:
        cli._apply_header(ap, preload, ctx, args.file)   # 先应用 #! 头行，再按它连接
    cli._connect(ctx)
    explicit_headless = bool(getattr(args, 'headless', False))
    if _is_headless(ctx) and not explicit_headless:   # 默认要「看得见的窗口」：先问一句
        _offer_headful(ctx)
    history = _load_history()
    readline = _init_readline(history)
    editor = None if readline is not None or not _lineedit.usable() else _lineedit.Editor(history)
    env = cli._ScriptEnv(getattr(args, 'script_args', None))
    exec_args = argparse.Namespace(keep_going=True, echo=getattr(args, 'echo', False))
    if ctx.tab is None:
        tab_desc = '（无标签页）'
    else:
        try:
            tab_desc = f'{ctx.tab.title}（{ctx.tab.url}）'
        except cli.BaseError:
            tab_desc = '（读取当前标签页失败）'
    headless = _is_headless(ctx)
    mode = '（无头实例，看不到窗口）' if headless else ''
    print(f'hb shell（happybrowser {cli.__version__}）：已连接 127.0.0.1:{ctx.port}{mode}')
    print(f'当前标签页：{tab_desc}')
    if ctx.task:
        print(f"当前任务：{ctx.task}（{ctx.state.get('status', 'active')}；"
              f"页面 {', '.join((ctx.state.get('pages') or {}).keys()) or '无'}）")
    if headless:
        print('提示：想要看得见的窗口就输入 headful（自动换成本地有头实例）；'
              '输入 stop 可关掉这只浏览器并退出 shell。')
    print('输入 exit 或 Ctrl+D/Z 退出；help 查看命令；方向键上下翻历史，hist 看历史；'
          'if/loop/for/```js 多行输入，空行结束块。')
    if preload is not None:
        _run_preload(ctx, ap, exec_args, env, preload)
    reader = _CellReader()
    count = 0
    try:
        while True:
            prompt = ('   ...> ' if reader.buffer else
                      f"hb:{ctx.task} [{count + 1}]> " if ctx.task else f'hb [{count + 1}]> ')
            try:
                line = _read_line(prompt, editor)
            except EOFError:
                print()
                if reader.buffer:               # 管道喂入的脚本：EOF 收走最后半个单元
                    count += 1
                    _exec_cell(ctx, ap, exec_args, env, reader._take())
                break
            except KeyboardInterrupt:
                print(file=sys.stderr)
                if reader.buffer:                 # 续行中取消：丢弃半个单元
                    print('（已取消当前输入）', file=sys.stderr)
                    reader.reset()
                continue
            _append_history(history, line)
            meta = None
            if not reader.buffer:
                stripped = line.expandtabs(4).strip()
                meta = _meta_command(stripped)
                if meta is None and _history_command(stripped, history):
                    continue
            if meta == 'exit':
                break
            if meta == 'help':
                ap.print_help()
                continue
            if meta == 'vars':
                for name, value in env.variables.items():
                    if name.isdigit():       # ${1}/${2} 位置参数：只看 argv 就够了
                        continue
                    print(f'{name} = {value!r}')
                continue
            if meta == 'reconnect':
                cli._close(ctx)
                try:
                    cli._connect(ctx)
                    print(f'已重连 127.0.0.1:{ctx.port}')
                except cli._CliError as e:
                    print(f'重连失败：{e}', file=sys.stderr)
                continue
            if meta == 'headful':
                if ctx.browser is None:
                    print('当前没有连接浏览器')
                    continue
                if not _is_headless(ctx):
                    print('现在已经是本地有头窗口了（本端口上就在你看得见的浏览器里）')
                    continue
                try:
                    _switch_headful(ctx)
                except cli._CliError as e:
                    print(f'切换失败：{e}', file=sys.stderr)
                continue
            if meta == 'stop':
                if ctx.browser is None:
                    print('当前没有连接浏览器')
                    continue
                try:
                    cli.cmd_stop(ctx, None)   # 关掉浏览器（不动其他端口）
                except cli._CliError as e:
                    print(f'关闭失败：{e}', file=sys.stderr)
                    continue
                ctx.browser = None           # 已关掉：finally 里不再去断它
                break
            cell = reader.feed(line)
            if cell is None:
                continue
            count += 1
            _exec_cell(ctx, ap, exec_args, env, cell)
    finally:
        cli._close(ctx)
    return 0
