# P2 开发需求：`retry` 块 / `click --expect` 重试 / `hb drag`

> 状态：待开发　｜　优先级：P2　｜　依赖：建议排在 P0 之后（P0 会让重试需求变小）
> 来源：`F:\Study\happybrowser\project\xm-mysql\` 转换时，「点一下没生效就整脚本 abort」逼出来的手写重试
> 落地后收益：`project_delete.hb`/`card_menu.hb` 里的手写重试循环全部删除；`survey.hb` 两个拖拽题型可补上

---

## 0. 开发前必读

- `src/happybrowser/hbscript.py`：`_BLOCK_HEADS`(91)、`_split_head`(614)、`_normalize_head`(625)、
  `class _Parser`(634) 的 `parse_stmt/parse_loop/parse_for`，AST 节点定义在 102 行以下
- `src/happybrowser/cli.py`：`_dispatch_stmt()`(2065)、`_exec_stmt()`(2052)、
  `_AbortScript`、`cmd_click()`(941)、`_resolve()`(575)
- `src/happybrowser/_elements/element.py`：`drag()`(307)、`drag_to()`(312)
- 单测：`tests/test_hbscript.py`（解析）、`tests/test_hbscript_exec.py`（执行，有 `_Ctx`/`_Tab` 桩）、
  `tests/test_action_units.py`（动作层）

---

## 1. 背景：为什么需要（真实证据）

### 1.1 一次「点空」= 整个脚本 abort

`.hb` 默认遇错即停（`-c` 只是**继续下一条**，不是**重试本条**）。而 Element Plus 的下拉/弹窗
点击偶发不生效（详见 P0 文档 1.2），于是我们在 JS 里手写了重试：

```js
// lib/card_menu.hb（现状）
for (let attempt = 1; attempt <= 3; attempt++) {
  const target = attempt === 1 ? item : findItem();
  if (!target) break;
  target.click();
  for (let w = 0; w < 20; w++) {           // 每次最多等 2 秒看结果
    await tick(100);
    if (done()) return target.textContent.trim() + '（第 ' + attempt + ' 次点击）';
  }
}
throw new Error('点了「' + want + '」但没出现预期结果（' + expect + '）');
```

```js
// lib/project_delete.hb（现状）：确认框按钮的同样问题
for (let attempt = 1; attempt <= 5; attempt++) { … if (!d) return '已删除'; … btn.click(); }
```

这类重试**属于脚本层语义**，不该每个辅助脚本各写一遍 JS。

### 1.2 「期望结果」判定也只能塞进 JS

`card_menu.hb` 现在要传第三个参数（`dialog` / `popup` / `none`）并在 JS 里判定
「弹窗是否出现」，因为 `.hb` 没有「点完等某个定位符出现，不出现就再点」这种原语。
有了 `--expect` 就变成一行：

```hb
click '@data-hb-mark="1"' --expect '@data-hb-dialog="1"'
```

### 1.3 拖拽完全缺失

`project/xm-mysql/survey.hb`（对应 `test_05_survey.py`）里有两类题只能拖：

| 题型 | Python 写法 | 现状 |
|---|---|---|
| 游标打分 | `thunk.drag_to(slider)` | 跳过（脚本里注明） |
| 拖拽分类 | `opt.drag_to(classify_categories[i])` | 跳过 |

库里 `Element.drag_to()/drag()` 都已实现，只差 CLI 暴露。

---

## 2. 需求 A（推荐先做）：`click --expect "<locator>" [--retry N]`

### 2.1 语义

```bat
hb click "@1" --expect '@data-hb-dialog="1"'                & rem 点完等弹窗出现（最多 --timeout 秒）
hb click "@1" --expect "@data-hb-dialog=1 >> button" --retry 3
```

1. 解析目标 → 点击（走 P0 的零尺寸兜底）。
2. 轮询 `expect` 定位符（**默认总超时 = `--timeout`**），命中即成功。
3. 未命中且还有重试次数 → **重新 `_resolve` 目标**（`@n` 可能已因重渲染失效，必须重新解析）
   再点一次；每次重试打一条 `warn` 日志，说明「第 k 次点击未出现预期，重试」。
4. 次数用尽 → `_fail`，文案要带诊断信息：
   `点击后没有出现预期结果：<locator>（clicked 3 次，timeout 5s）`
5. `--json` 回执加 `{"attempts": 3, "expect": "<locator>"}`。
6. `--expect` 省略时行为**与现在完全一致**（不改变既有脚本）。

### 2.2 实现指引

`cmd_click()`（cli.py:941）改成：

```python
def cmd_click(ctx, a):
    before = set(ctx.browser.tab_ids)
    attempts, ok = 0, True
    while True:
        attempts += 1
        _resolve(ctx, a.target, 'click').click(by_js=a.by_js)
        if not a.expect:
            break
        if _wait_expect(ctx, a.expect):      # 新增小函数：轮询 _find_matches，命中即 _save_refs
            break
        if attempts > a.retry:
            ok = False
            break
        print(f'[WARN] 第 {attempts} 次点击后没有出现 {a.expect!r}，重试', file=sys.stderr)
    if not ok:
        _fail(f'点击后没有出现预期结果：{a.expect!r}（clicked {attempts} 次，timeout={ctx.timeout}s）')
    …（原有 popups/dialog 收集逻辑保持不变）
```

`_wait_expect` 直接复用 `_wait_selector`（cli.py:1128）的思路：短探测 + 总超时预算，
命中时 `_save_refs`（这样后面可以直接 `click "@1 >> button"`）。

> 为什么优先做这个而不是通用 `retry`：xm-mysql 里 90% 的抖动都是「点一下没生效」，
> 且判定条件天然就是「某个定位符出现」。这条能覆盖绝大部分场景，实现只有 ~30 行。

---

## 3. 需求 B：`retry N:` 块（结构性重试）

### 3.1 语法与语义

```hb
retry 3:
    run lib/card_more.hb "编辑问卷测试"
    run lib/menu.hb "删除项目"
    run lib/dialog.hb
```

- 语法：`retry <次数>:` + 缩进块（与 `loop` 完全同形；次数可以是变量）。也支持同行内联
  `retry 3: info 重试一次`（与 `if`/`loop` 的内联一致）。
- 语义：执行块；若块内**任意语句抛错**（`_CliError` / `BaseError` / `ScriptError`），
  且还有次数 → 打一条 `warn` 日志后**整块从头重跑**；次数用尽 → 把最后一次的错误原样抛出
  （由 `_exec_stmt` 记失败，行为与普通语句一致）。
- **不累计失败数**：中间尝试失败不算 `env.failures`，只有最终放弃才记一次。
- **没有回滚**：整块从头重跑，所以块内步骤必须可重复（文档要写明；示例里的「打开菜单→点项」
  天然可重复）。
- 嵌套上限：`retry` 嵌套最多 3 层（超过就是脚本写错了，报 `ScriptError`）。
- 与 `-c` 的交互：`retry` 内部捕获错误自己处理；次数用尽后照常按 `-c` 规则处理。
- 日志：每次重试 `[WARN] retry 第 k/N 次：<错误首行>`，最终成功时 `[INFO] retry 第 k 次成功`。

### 3.2 实现指引

1. `hbscript.py`：
   - AST 加 `@dataclass class Retry: lineno; count: list[str]; body: list`（照 `Loop` 抄）；
   - `_BLOCK_HEADS` 加 `'retry'`；
   - `_Parser.parse_stmt()` 里 `if head == 'retry': return self.parse_retry(indent, tokens)`，
     照 `parse_loop()`（717）写：`count, inline = _split_head(...)`，次数必须是一个 token。
2. `cli.py`：
   - `_dispatch_stmt()` 加 `if isinstance(stmt, Retry): return _exec_retry(ctx, ap, stmt, args, env)`；
   - `_exec_retry` 用 `for attempt in range(1, n+1)` + `try/except (ScriptError, _CliError, BaseError)`，
     **只捕获这三类**，`_AbortScript` 与 `SystemExit` 让它继续向上抛（不要吞掉 Ctrl-C/参数错误）；
   - 复用 `_loop_count` 的取值方式（支持变量）。

---

## 4. 需求 C：`hb drag`

### 4.1 CLI 规格

```bat
hb drag <from> <to> [--duration 0.5]      & rem 把 from 拖到 to（元素或 @n，都会先解析成元素）
hb drag <target> --offset 120,0           & rem 从 target 拖出相对位移
```

- 两个目标都支持定位符 / `@n` 链（与 click 同规），`--duration` 默认 0.5 秒。
- `--offset X,Y` 与 `<to>` 二选一，同时给 → 参数错误。
- 回执：`{"drag": "<from>", "to": "<to>" | "offset": [120, 0], "duration": 0.5}` / 人读 `已拖拽 …`。

### 4.2 实现指引

```python
def cmd_drag(ctx, a):
    src = _resolve(ctx, a.target, 'drag')
    if a.offset:
        try:
            dx, dy = (int(v) for v in a.offset.split(','))
        except ValueError:
            _fail(f'--offset 格式应为 X,Y（像素），收到：{a.offset!r}')
        src.drag(dx, dy, duration=a.duration)
    else:
        dst = _resolve(ctx, a.to, 'drag')       # 注意：drag_to() 不接受定位符字符串
        src.drag_to(dst, duration=a.duration)
    _out(ctx, {...}, f'已拖拽 {a.target} → {a.to or a.offset}')
```

注意点：

- `Element.drag_to()` 只接受**元素**或 `(x, y)` 坐标（`element.py:312` 会 raise），
  所以 CLI 里必须先 `_resolve` 成元素；
- 拖拽前同样要做 P0 的零尺寸兜底（否则滑块/拖拽项可能量不到矩形）；
- 拖拽是「按下 → 移动 → 松开」，失败时中间状态可能残留 `hold`，
  请在异常路径里 `actions.release()`（库里 `drag_to` 内部已链式 release，但异常时不保证）。

### 4.3 落地后要补的用例

```hb
# survey.hb：游标打分（Python 是 thunk.drag_to(slider)）
drag 'css=.q-box >> css=.thunk' 'css=.q-box >> css=.slider'
# survey.hb：拖拽分类（Python 是 opt.drag_to(classify_categories[i])）
drag 'css=.q-classify-option >> css=.q-option-input' 'css=.q-classify-category-list'
```

---

## 5. 测试要求

### 5.1 解析单测（`tests/test_hbscript.py`）

- `retry 3:` + 缩进块 → AST 节点正确；`retry x:` 变量形式；
- 错误提示：`retry:`（缺次数）/`retry 3`（缺冒号）/ 同行内联 / 嵌套 > 3 层报错。

### 5.2 执行单测（`tests/test_hbscript_exec.py`，用 `_Ctx`/`_Tab` 桩）

- 块内「第一次失败、第二次成功」的桩 → 脚本退出码 0，stderr 有一条 `[WARN] retry`；
- 三次都失败 → 退出码 1，且 `env.failures == 1`（不是 3）；
- `retry` 里包 `run` 子脚本失败 → 同样重试；
- `hb -c` 与 `retry` 叠加时的行为符合上文 §3.1 的约定。

### 5.3 CLI 单测（`tests/test_cli_units.py`）

- `--expect` / `--retry` / `--offset` / `--duration` 的参数校验与帮助文本；
- `--offset` 格式错误 → 中文报错退出码 1；
- `drag` 同时给 `to` 和 `--offset` → 报错。

### 5.4 集成（真实浏览器 + 本地页面）

- 页面放一个「第一次点击无效、第二次才打开弹窗」的按钮（用计数器实现）→
  `hb click '#btn' --expect '#dlg' --retry 3` 必须成功，且回执 `attempts == 2`；
- 页面放 `div#src` 与 `div#dst`（`draggable` 或 mousedown/mousemove 回调）→
  `hb drag '#src' '#dst'` 后断言回调记录到坐标变化；
- `--offset` 版本同理。

---

## 6. 文档要求

- `README.md` 命令表加：`hb drag`、`hb click "@1" --expect "#dlg" --retry 3`；
- `README.md`「`.hb` 脚本」小节加 `retry 3:` 的语法说明（与 `loop` 并列，写明「整块从头重跑、
  不累计失败数」两条语义）；
- `examples/demo.hb` 补 `retry` 示例并保证可跑；
- `docs/shell.md`：shell 里也能用（`retry` 作为语句块在 shell 的单行输入里如何表现，请明确：
  建议外壳只支持「一行内联」形式，或干脆提示用 `.hb`）。

---

## 7. 验收标准

- [ ] `click --expect` 在「第一次点空、第二次成功」的页面上确实成功，`attempts` 正确；
- [ ] `--expect` 缺省时 `click` 行为与现在完全一致；
- [ ] `retry 3:` 中间失败不计入 `env.failures`，最终失败只计 1 次；
- [ ] `hb drag` 两种形态（目标元素 / `--offset`）都可用，`--duration` 生效；
- [ ] `uv run pytest tests/ -q` 全绿（含新增用例）；
- [ ] `.hb` 侧善后：删掉 `lib/card_menu.hb`、`lib/project_delete.hb` 里的手写重试循环
      （改用 `--expect`/`retry`），并补上 `survey.hb` 的两个拖拽题型。

## 8. 风险 / 兼容

- `retry` 会掩盖真实错误（比如定位符写错也重试 3 次）——所以每次重试必须打 `[WARN]`，
  且最终错误文案要保留最后一次的原文；
- 「没有回滚」是最容易踩的坑：文档与示例都要强调块内步骤必须幂等；
- `drag` 的中间态（`actions.hold`）在异常时要 release，否则后续命令的鼠标状态会脏；
- 三个能力都不要影响既有脚本：`click` 的默认路径、`drag` 是新增子命令、`retry` 是新关键字。