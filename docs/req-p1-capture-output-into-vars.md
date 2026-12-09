# P1 开发需求：把命令/JS 的结果接进 `.hb` 变量（`let x = js` / `count` / `newest_tab`）

> 状态：待开发　｜　优先级：P1　｜　依赖：无（与 P0 可并行）
> 来源：`F:\Study\happybrowser\project\xm-mysql\` 转换时，「拿不到输出」逼出的各种 hack
> 落地后收益：删掉 `lib/` 里「打 DOM 标记再回查」的绕法；预览/新建标签页能自己收尾；脚本能按页面状态分支

---

## 0. 开发前必读

- `README.md`「`.hb` 脚本」一节（尤其是 `let`、`exists`、```js 围栏块 的语义）
- `src/happybrowser/hbscript.py`：`parse_let()`(314)、`truthy()`(291)、`value_of()`(258)
- `src/happybrowser/cli.py`：`_bi_let()`(1966)、`_let_exists()`(1977)、`_BUILTINS`(2029)、
  `_exec_js_block()`(约 1430)、`_render_line()`(约 1940)
- 单测桩已经现成：`tests/test_hbscript_exec.py` 的 `_Ctx` / `_Tab`（`run_js` 可预设返回值、`eles` 可预设匹配）

---

## 1. 背景：为什么需要（真实证据）

`.hb` 现在**只能输出、不能取值**：`js`、`tabs`、`click --wait-popup` 的结果都只打印到 stdout，
脚本里拿不到。由此产生了三类别扭的绕法（都在 `project/xm-mysql/`）：

### 1.1 拿不到 JS 返回值 → 只能往 DOM 上打标记

```hb
# lib/find_card.hb（现状）
```js
const name = String((hb && hb['1']) || '');
const title = [...document.querySelectorAll('.title-wrap-content')].find(el => el.textContent.trim() === name);
const card = title.closest('.survey-card-context');
card.setAttribute('data-hb-card', '1');          // ← 只能靠属性把结果“传”给下一行
return name;
```
```hb
find '@data-hb-card="1"'                          ← 再把标记翻译成 @1
```

同样的套路在 `lib/mark.hb`、`lib/menu_mark.hb`、`lib/card_menu.hb`、`lib/select.hb` 里重复了 5 次。

### 1.2 拿不到「新标签页 id」→ 收不了尾

`project/xm-mysql/lib/project_preview.hb`（对应 Python `porject_preview`）：
Python 是 `tab.browser.get_tab(new_tab).close()`；`.hb` 只能打印 `tabs` 让人自己看。

```hb
click @1 --wait-popup --timeout 20     # 回执里有 popup id，但脚本拿不到
tabs                                    # 只能打印
```

`project/xm-mysql/ticket.hb` 干脆改成「在当前标签页导航到固定路由 `/issue/create`」绕过这个问题
——能跑，但和 Python 用例的语义（新开标签页）不一致。

### 1.3 拿不到「匹配数量」→ 不能按页面状态分支

`exists` 只回答「有没有」，要「有几个」就只能一处处写 `exists`（`project.hb` 里清理残留就是
「一个名字只清一次」，因为没法 `while 还有就删`）。

---

## 2. 需求 A：`let <name> = js "<code>"`

### 2.1 语义（与 ```js 围栏块保持完全一致）

```hb
let title = js "return document.title"
let n = js "return document.querySelectorAll('.el-table__row').length"
let ids = js "return [...document.querySelectorAll('[data-tab]')].map(e => e.dataset.tab)"
let info = js "return {url: location.href, n: document.querySelectorAll('.row').length}"
```

- 代码里的 `${name}` **照常做 `.hb` 插值**（和 `hb js "…"` 一致；注意：这与 ```js 围栏块不同，
  围栏块是原文不插值 —— 要在文档里写清楚这个区别）。
- 变量表以 `hb` 对象注入：`hb.name` / `hb['1']` / `hb.argv`（复用 `_JS_BLOCK_PRELUDE`）。
- 代码含 `;` 或以 `return` 开头 → 当**函数体**（同围栏块）；单表达式 → `as_expr=True` 求值。
- 返回值按 **JSON 原生类型**存进变量：`str / int / float / bool / None(list/dict)`。
- JS 抛异常 → 该行失败，报错带「第 N 行」并保留库的原始描述（同 `_exec_js_block`）。
- 顺手：`let x = js` 也把结果照旧打印一行回执（人读 `repr(value)`），别让调试变哑。

### 2.2 实现指引

在 `_bi_let()`（cli.py:1966）里照 `exists` 的写法加一个分支：

```python
def _bi_let(ctx, env, cmd):
    ...
    if len(tokens) > pos and tokens[pos] == 'exists':
        _let_exists(ctx, env, tokens[0], tokens[pos + 1:]); return
    if len(tokens) > pos and tokens[pos] == 'js':          # 新增
        _let_js(ctx, env, tokens[0], tokens[pos + 1:], quoted); return
    if len(tokens) > pos and tokens[pos] == 'count':       # 新增（需求 B）
        _let_count(ctx, env, tokens[0], tokens[pos + 1:]); return
```

`_let_js` 建议直接复用 `_exec_js_block` 的包装逻辑（把「编译成 script 字符串 + 调 `run_js`」
抽成一个小函数，两处共用，避免两条路径行为漂移）。

### 2.3 类型系统要跟上

- `truthy()`（hbscript.py:291）已支持 list，**要补 dict**（空 dict 为假），否则
  `if info:` 会把 `{}` 判成真。
- `${x}` 插值（`interpolate()`，hbscript.py:302）目前对非 str 用 `str(v)`：
  dict/list 渲染成 Python repr 可接受，但请在文档注明「插值只用于日志/定位符，别指望 JSON 格式」。
- `for x in ids:` 已支持列表变量（`_exec_for` 分支），不用改；`assert n == 3` 里数字类型天然可用。

---

## 3. 需求 B：`let <name> = count "<locator>" [超时]`

```hb
let rows = count '.el-table__row' 2         # 等最多 2 秒，返回匹配个数
let n = count '@data-hb-dialog="1" >> button' 0   # 0 = 只查一次
```

- 定位符规则与 `find` 完全一致（DSL / `@n` 链 / `css=`），可 `${}` 插值。
- 语义：**等到至少一个匹配**再返回个数；超时返回 0（不报错，与 `exists` 一致）。
- 顺带缓存 `@1…@n`（与 `exists` 一致），便于 `if rows: click @1`。
- 返回 int 类型（`assert rows == 0` 可以直接写）。

实现：`_let_count` 复用 `_find_matches(ctx, locator, timeout)`（cli.py:557），
`_save_refs(ctx, eles)` 后 `env.variables[name] = len(eles)`。

> 附带价值：`project.hb` 的「清理同名残留」可以写成
> `let n = count '.title-wrap-content && text="${name}"' 1` + `loop n:` 真循环删干净，
> 而不是现在「只清一次」的妥协。

---

## 4. 需求 C：`let <name> = newest_tab`

```hb
click 'text*="预览问卷"' --wait-popup
let preview = newest_tab
tab ${preview}
close
echo 预览页已关闭
```

- 返回**最近新建**标签页的 target id（`ctx.browser.tab_ids[0]`：库里 `latest_tab` 用的就是下标 0，
  已确认为「最新」）。
- 与 `--wait-popup` 配合使用最顺：点击 → 新标签出现 → 取 id → `tab` → 操作 → `close`。
- 可选加分项（同文档一起做）：`let tabs_all = tabs` → 返回**标签页 id 列表**（顺序同上），
  配合 `for t in tabs_all:` 可批量处理。
- 可选加分项：`close [目标]` 支持直接传 id 前缀（现在只能先 `tab` 再 `close`）。

实现位置：`_BUILTINS` 之外，`_bi_let` 里再加一个分支即可（`newest_tab` / `tabs` 关键字），
或做成独立内建 `_bi_let` 的特例；注意 `ctx.browser` 在 `run` 子脚本里同样可用（同进程）。

---

## 5. 测试要求

### 5.1 解释器单测（`tests/test_hbscript_exec.py`，用现成 `_Ctx`/`_Tab` 桩）

- `let t = js "return document.title"` → `_Tab(result='标题')` → 断言变量是 `'标题'`，
  且 `run_js` 收到的脚本里含 `var hb = arguments[0];`；
- JS 返回数字/列表/dict → 变量类型正确（`assert n == 3`、`for x in ids:` 能跑、`if info:` 空 dict 为假）；
- JS 抛 `JavaScriptError` → 退出码 1，stderr 含「第 N 行」；
- `${}` 插值生效（`let sel = "a"` + `let n = js "return document.querySelectorAll('${sel}').length"`）；
- `let n = count "#x" 0`：`_Tab(matches={'#x': [1,2,3]})` → `n == 3`；空匹配 → 0；`queries` 里能看到超时参数；
- `let t = newest_tab` 用桩 `browser` 返回 `['id1','id2']` → 变量是 `'id1'`。

### 5.2 解析/帮助测试（`tests/test_hbscript.py` / `tests/test_cli_units.py`）

- 语法错误提示：`let = js "x"`（缺变量名）、`let x = js`（缺代码）、`let x = count`（缺定位符）；
- `hb help` 与 README 的命令表一致。

### 5.3 集成（真实浏览器，`tests/test_find_integration.py` 或新文件）

- `open` 一个本地页面 → `let n = count 'p'`；`let s = js "return document.title"`；
- 点击 `target=_blank` 链接 → `let t = newest_tab` → `tab ${t}` → `close`（覆盖 1.2 的场景）。

---

## 6. 文档要求

- `README.md`「`.hb` 脚本」小节：`let x = js "…"`、`let n = count "…"`、`let t = newest_tab`
  三个例子 + **「`js` 里的 `${}` 会插值，围栏块不插值」** 这句区别说明；
- `examples/demo.hb` 里补一段（并保证 `hb run examples/demo.hb` 仍可跑）；
- `docs/shell.md`：shell 里同样可用（`let` 在 shell 与脚本共用变量表）。

---

## 7. 验收标准

- [ ] 三个能力都能在 `.hb` 里用，且 `hb shell` 里同样可用；
- [ ] 类型正确（`assert n == 3` / `for` / `if` 空 dict 为假）；
- [ ] `let x = js` 与 ```js 围栏块的行为差异只有「是否插值」，别的（异常行号、hb 注入）完全一致；
- [ ] `uv run pytest tests/ -q` 全绿；
- [ ] `.hb` 侧善后（建议同 PR 或紧随其后）：
      - `lib/mark.hb` / `lib/menu_mark.hb` 的「打标记再查」改成 `let i = js …` + `count`；
      - `lib/project_preview.hb` 改为 `--wait-popup` + `newest_tab` + `tab` + `close`（与 Python 语义一致）；
      - `project/xm-mysql/README.md` 的「已知差距」删掉第 4 条（新标签页 id）。

## 8. 风险 / 兼容

- `let` 是高频命令，新增分支要保持「原有 `let`/`exists` 行为 100% 不变」，别改 `parse_let` 的默认路径；
- dict 类型只用于 JS 返回值，**不要让 `assert`/`if` 的表达式语法去支持 dict 字面量**（超出本需求）；
- `${}` 插值会把 dict 渲染成 Python repr，注意文档措辞（仅用于日志/定位符）。