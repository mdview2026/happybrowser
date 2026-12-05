# -*- coding: utf-8 -*-
"""hb shell 的单行编辑器（Windows 用 msvcrt 自绘；标准库没有 readline 时的替代品）。

POSIX 上 `readline` 现成，行编辑/历史/`Ctrl+R` 都归它；**Windows 的 CPython 没有 readline
模块**，`input()` 连上下键都没有，所以这里用 msvcrt 自己实现一个够用的版本：

- 可打印字符（含中文）插入、Left/Right/Home/End、Backspace/Delete、Ctrl+A/E/U/K/W；
- Up/Down 翻历史（历史表由调用方持有、最新在末尾）：翻之前没提交的那行会先存住，
  Down 回到「新输入」时原样还原，不会丢正在敲的命令；
- Enter 提交、Ctrl+C 抛 KeyboardInterrupt、Ctrl+D / Ctrl+Z 在空行抛 EOFError；
- 重画优先用 VT 转义（启动时开 ENABLE_VIRTUAL_TERMINAL_PROCESSING，Win10+ 都有），
  拿不到就退化成 `\\b` + 空格覆盖。

已知局限：一行渲染宽度超过终端列数时会换行，此时「擦尾巴」只对最后一行生效，
超长命令的显示可能有点歪（回车后的执行结果不受影响）。
"""
import os
import sys
import unicodedata


def display_width(text):
    """显示宽度：东亚宽字符（中文/全角）算 2 列，用于重画时光标回退几位。"""
    width = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1
    return width


def usable():
    """只有真控制台才自绘行编辑；管道/重定向一律退回 input()（否则会把转义码写进文件）。"""
    if os.name != 'nt':
        return False
    try:
        return bool(sys.stdin.isatty() and sys.stdout.isatty())
    except (AttributeError, ValueError):
        return False


def _enable_vt():
    """让 conhost 认 ANSI 转义（Win10+）；失败返回 False，调用方退化成 \\b。"""
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)          # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        if mode.value & 0x0004:                      # 已经开着
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def _getch():
    """读一个键：功能键/方向键是两字节，前缀有 0x00（F 键）和 0xE0（方向键等）两种，
    这里统一成 `'\x00' + 扫描码`，读键的代码只认一种。"""
    import msvcrt
    ch = msvcrt.getwch()
    if ch in ('\x00', '\xe0'):
        return '\x00' + msvcrt.getwch()
    return ch


class Editor:
    """带历史的最小行编辑器；`history` 是列表（最新在末尾），由调用方持有并落盘。"""

    def __init__(self, history=None):
        self.history = history if history is not None else []
        self._vt = _enable_vt()
        self._rendered = 0            # 上一次渲染的显示宽度：擦尾巴时要补这么多空格

    # ----------------------------------------------------------------对外
    def read(self, prompt=''):
        """读一行（不含换行）。Ctrl+C → KeyboardInterrupt；Ctrl+D/Z（空行）→ EOFError。"""
        buf, pos = '', 0
        hist = self.history
        cursor = len(hist)            # len(hist) = 「正在敲的新行」
        stash = ''                    # 翻历史前没提交的行
        self._render(prompt, buf, pos)
        while True:
            key = _getch()

            if key in ('\r', '\n'):
                sys.stdout.write('\n')
                sys.stdout.flush()
                self._rendered = 0
                return buf

            if key == '\x03':                       # Ctrl+C
                sys.stdout.write('^C')
                sys.stdout.flush()
                raise KeyboardInterrupt

            if key in ('\x04', '\x1a'):             # Ctrl+D / Ctrl+Z
                if not buf:
                    raise EOFError
                if pos < len(buf):                  # 非空行：等价 Delete
                    buf = buf[:pos] + buf[pos + 1:]
                    self._render(prompt, buf, pos)
                continue

            if key in ('\x08', '\x7f'):             # Backspace
                if pos:
                    buf = buf[:pos - 1] + buf[pos:]
                    pos -= 1
                    self._render(prompt, buf, pos)
                continue

            if key == '\x00S':                      # Delete
                if pos < len(buf):
                    buf = buf[:pos] + buf[pos + 1:]
                    self._render(prompt, buf, pos)
                continue

            if key == '\x00K':                      # Left
                if pos:
                    pos -= 1
                    self._render(prompt, buf, pos)
                continue

            if key == '\x00M':                      # Right
                if pos < len(buf):
                    pos += 1
                    self._render(prompt, buf, pos)
                continue

            if key == '\x00G':                      # Home
                pos = 0
                self._render(prompt, buf, pos)
                continue

            if key == '\x00O':                      # End
                pos = len(buf)
                self._render(prompt, buf, pos)
                continue

            if key == '\x00H':                      # Up：往旧的方向翻
                if cursor > 0:
                    if cursor == len(hist):
                        stash = buf
                    cursor -= 1
                    buf = hist[cursor]
                    pos = len(buf)
                    self._render(prompt, buf, pos)
                continue

            if key == '\x00P':                      # Down：往新/未提交的方向翻
                if cursor < len(hist):
                    cursor += 1
                    buf = hist[cursor] if cursor < len(hist) else stash
                    pos = len(buf)
                    self._render(prompt, buf, pos)
                continue

            if key == '\x01':                       # Ctrl+A
                pos = 0
                self._render(prompt, buf, pos)
                continue

            if key == '\x05':                       # Ctrl+E
                pos = len(buf)
                self._render(prompt, buf, pos)
                continue

            if key == '\x15':                       # Ctrl+U：删到行首
                buf = buf[pos:]
                pos = 0
                self._render(prompt, buf, pos)
                continue

            if key == '\x0b':                       # Ctrl+K：删到行尾
                buf = buf[:pos]
                self._render(prompt, buf, pos)
                continue

            if key == '\x17':                       # Ctrl+W：删掉光标前一个词
                head = buf[:pos].rstrip()
                cut = head[:-1].rfind(' ') + 1 if ' ' in head[:-1] else 0
                if not head:
                    continue
                buf = buf[:cut] + buf[pos:]
                pos = cut
                self._render(prompt, buf, pos)
                continue

            if len(key) == 1 and key != '\x1b' and key.isprintable():
                buf = buf[:pos] + key + buf[pos:]
                pos += 1
                self._render(prompt, buf, pos)
            # 其余（Esc / Tab / F1… / Insert）：忽略

    # ----------------------------------------------------------------渲染
    def _render(self, prompt, buf, pos):
        """整行重画：回到行首 → 写 prompt+内容 → 擦掉旧尾巴 → 光标退回 pos。"""
        text = prompt + buf
        width = display_width(text)
        tail = display_width(buf[pos:])              # 光标右边还有几列
        out = '\r' + text
        if self._vt:
            out += '\x1b[K'                          # 擦掉本行剩余旧内容
            if tail:
                out += f'\x1b[{tail}D'
        else:
            pad = max(0, self._rendered - width)     # 旧内容比新的长：用空格盖掉
            out += ' ' * pad + '\b' * (pad + tail)
        sys.stdout.write(out)
        sys.stdout.flush()
        self._rendered = width