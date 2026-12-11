# `hb shell` 使用手册（IPython 风格交互 shell）

`hb shell` 是 `hb` 的交互模式：**一次 CDP 连接**里反复执行 `.hb` 语句，
`let` 变量、`@n` 引用、当前标签页都跨输入保留——像 IPython 之于 Python 脚本。
适合探索式调试、写脚本前先一条条试、演示给同事看。

- 实现：`src/happybrowser/repl.py`（stdlib only，无额外依赖）
- 语义：与 `.hb` 脚本**完全一致**（同一套解析器、同一个类型系统），只是执行单元由「文件」变成「你敲的一行」
- 目录：本页；相关 [`../README.md`](../README.md)、[`design.md`](design.md)、[`migration.md`](migration.md)

---

## 1. 启动与退出

```bat
hb shell                      & rem 默认要「看得见的窗口」：接到的实例若是不是无头就完事
hb --headless shell           & rem 明确要无头（不弹窗，也不会问）
hb --port 9333 shell          & rem 指定调试端口
hb --timeout 5 shell          & rem 查找超时秒数
hb stop                       & rem 关闭 9222 上的浏览器（含以前 --headless 起的无头实例）
hb stop --port 9240           & rem 关其他端口的
hb shell < flow.txt           & rem 非 TTY：管道喂入，EOF 时最后一块照常执行
```

启动横幅（有头/无头会直接标出来）：

```
hb shell（happybrowser 0.2.1）：已连接 127.0.0.1:9222
当前标签页：Example Domain（https://example.com/）
输入 exit 或 Ctrl+D/Z 退出；help 查看命令；if/loop/for/```js 多行输入，空行结束块。
hb [1]>
```

### 1.1 默认有头：接到无头实例时会问一句

如果 9222 上本来是只无头实例（以前 `hb --headless` / `hbh` 起的），启动时会先问：

```
检测到 127.0.0.1:9222 是无头实例（看不到窗口）。切换成本地有头窗口并恢复页面？[Y/n]
```

- **直接回车（或 `y`）= 切**：关掉那只无头实例 → 同端口**有头**启动一只（弹窗）→
  把原来打开的页面（最多 10 个）重新打开、当前标签页排第一。`@n` 引用随之失效，需重新 `find`。
- 输 `n` = 保持无头（相当于以前的行为），之后随时可用元命令 `headful` 补切。
- `hb --headless shell` 是明确表态，**不问不切**；管道/非 TTY 也不问（只提醒一行）。

已经在 shell 里了才想起要窗口？不用退出，直接敲元命令：

```
hb [1]> headful
已切换为有头窗口（恢复 1 个标签页）；@n 引用已失效，请重新 find
```

### 1.2 怎么关那只无头实例（普通用户版）

```bat
hb stop                & rem 关 9222 上的那只（无头/有头都行），并清空该端口状态
hb stop --port 9240    & rem 关指定端口上的
```

- 只动**那一个端口**上的浏览器，其他浏览器、其他 hb 实例一概不碰；
- 端口上本来就没浏览器时只打印一句，退出码 0（不会为了「关」反而起一只）；
- 关不掉的极端情况（外部进程占着）就用 `taskkill`，或用 shell 里的 `stop` 元命令（关完自动退出 shell）。

关掉后想再有头地重开：

```bat
hb open https://www.baidu.com   & rem 端口空着 → 有头模式启动，会弹窗
hb shell                        & rem 这次横幅不再带「无头实例」
```

不想动那只无头实例也行：换个 fresh 端口 `hb --port 9224 open …` → `hb --port 9224 shell`。

- 提示符 `hb [N]>` 里的 `N` 是**已执行单元序号**（不含空行/报错丢弃的输入）。
- 退出：`exit`、`quit`、`:q`、`exit()`、`quit()`，或 `Ctrl+D` / `Ctrl+Z`。
- 上下键翻历史（跨 session）、`hist` 看历史，见第 9 节。
- 退出**只断开连接、不动浏览器**（与 `hb` 的接管语义一致）。

## 2. 一行 = 一条子命令

shell 里不需要再写 `hb`。所有 `hb` 子命令原样可用（`open` / `find` / `snapshot` /
`click` / `input` / `text` / `attr` / `html` / `press` / `select` / `js` / `wait` / `shot` /
`url` / `dialog` / `tabs` / `tab` / `pages` / `adopt` / `release` / `task` / `handoff` /
`takeover` / `finish` / `download` / `upload` / `hl` / `nohl` / `pick` / `explain` / `close` / `run`），另有 `.hb` 内建语句
（`let` / `set` / `sleep` / `echo` / `debug` / `info` / `warn` / `error` / `loglevel` /
`assert` / `if` / `elif` / `else` / `loop` / `for` / `retry` / js 围栏块）和 shell 元命令（见第 8 节）。

```
hb [1]> open example.com
hb [2]> find "text*=Example"
hb [3]> text "@1"
hb [4]> find "a"
hb [5]> text "@2 >> .price"          # 引用链：@2 里继续找
hb [6]> click "@1 parent button"
hb [7]> shot
```

写法要点（与脚本一致）：

| 情况 | 写法 | 说明 |
| --- | --- | --- |
| 含空格的定位符 | `find "a && .lnk"` | `"…"` / `'…'` 包住 |
| 裸词是变量 | `find p` → 变量 `p` | 未定义直接报错 |
| 字面量 | `find "p"`、`input @1 "你好"` | 必须加引号 |
| 含 `: / . # @` 的裸词 | `open https://…`、`find #kw`、`text @1` | 不可能当变量名，自动当字符串 |
| 行首注释 | `# 说明文字` | 行内注释写「空格 `#` 空格」 |

## 3. 变量与类型

```
hb [1]> let kw = "你好 世界"
hb [2]> let n = 3
hb [3]> let list = ["a", "b"]
hb [4]> let alias = n                  # 值是变量引用（保留原类型）
hb [5]> vars
kw = '你好 世界'
n = 3
list = ['a', 'b']
alias = 3
argc = 0
argv = []
```

- `let`（别名 `set`）只接受**一个**值：数字 `3` / `3.14`、引号字符串、列表 `["a", "b"]`、
  变量引用（裸标识符）。不做算术，`let m = n + 1` 会报错。
- 也可以把命令/JS 的结果接进变量：
  - `let title = js "return document.title"`：代码里的 `${}` 会按 `.hb` 变量插值
    （```js 围栏块相反，原文不插值）；返回值保留 JSON 原生类型。
  - `let n = count ".el-table__row" 2`：等最多 2 秒，返回匹配个数（超时 0），
    命中时同样缓存 `@1…`。
  - `let t = newest_tab`：最近新建标签页的 id，常见写法
    `click … --wait-popup` → `let t = newest_tab` → `tab ${t}` → `close`。
  - `let back = current_tab`：当前页 id，切走/`close` 后 `tab ${back}` 回到原页。
- `retry N:` 块：块内任一步失败就整块从头重跑（中间失败不累计失败数）；次数用尽才记 1 次。
  shell 的单行输入支持内联形式 `retry 3: run lib/xxx.hb "参数"`；多行块请写进 `.hb`。
- 命令参数里用 `${name}` 插值；整体只有 `${n}` 一个 token 时保留类型，否则拼成字符串。
  未定义的 `${x}` 原样保留。
- 变量的**消息部分**（`echo` / 日志 / `assert` 的消息）是自由文本，不用加引号，`${}` 照常插值。
- 类型敏感：`3 == "3"` 为假。

## 4. 引用 `@n`

- `find` 的结果按 `@1/@2…` 编号，存在共享上下文里，**跨输入保留**。
- `--all` 列全部，`--index N` 只取第 N 个并重编号为 `@1`（负数从末尾算）。
- 引用按 backendNodeId 复活，**页面跳转后失效**（会明确报错）：重新 `find` 即可。
- 引用可以继续接链 / 方向轴：`@2 >> .price`（后代）、`@2 > .price`（直接子）、
  `@2 parent`、`@2 next(.btn)`、`@2 prev`，以及多级 `@2 >> .body > .price`。
- **链头也可以直接写定位符**，不用先 `find` 成 `@n`：`find '.card >> .buy'`、
  `text '#c2 > h3'`、`click '@data-testid="x" >> button'`；`find` 有多个链头时取并集，
  `text/click/attr` 这类单目标命令取第一个。方向轴 `parent/next/prev` 仍需 `@n` 开头。
- 链里的 `>` 是分隔符，所以 DSL 属性值里带 `>` 要加引号（`@title="a > b"`）；
  `css=` 选择器里的 `>` 是 CSS 组合符，不会被当分隔符：`find 'css=div.card > h3'` 仍是纯 CSS。
- `@n` 指向 iframe 时，`>>` / `>` 进入那个 frame 的文档里找（同域/跨域都行）。
- 引用可以存进变量：`let x = @1`（值是字符串 `"@1"`）——之后 `click x`、`text x` 直接当目标，
  引用链写 `find "${x} >> .price"`；**单行敲变量名**（`x`）就回显它的值，像 IPython 一样看结果：

```
hb [6]> find ".item"
hb [7]> let first = @1
hb [8]> first
@1
hb [9]> text first
第一件商品
hb [10]> @1
@1  <li> id='r1'  第一件商品          # 裸引用直接看（@1 parent / @1 >> .price 也行，只读不改 @n）
```

## 5. 多行输入：缩进块

`if` / `elif` / `else` / `loop` / `for`（**冒号结尾**且同行无内容）进入续行模式，
提示符变成 `   ...> `；**空行结束块并执行**（IPython 惯例）。

```
hb [1]> let role = "guest"
hb [2]> if role == "admin":
   ...>     warn 管理员登录
   ...> elif role in ["guest", "tester"]:
   ...>     info 普通用户
   ...> else:
   ...>     error 未知角色
   ...>

hb [3]> loop 3:
   ...>     debug 第 ${i} 次轮询
   ...>     text "@${i} >> .title"
   ...>

hb [4]> for x in ["苹果", "香蕉"]:
   ...>     info 处理 ${x}
   ...>

hb [5]> for i in range(3):
   ...>     debug 下标 ${i}
   ...>
```

- `elif` / `else` 必须在**空行之前**补上（空行一到就执行整个单元）。
- 冒号后同行有内容 = 单行内联块，**回车即执行**、不进续行：
  `hb [6]> if role: debug 角色非空`
- 缩进用空格；Tab 按 4 列算。条件表达式里运算符两侧留空格（`a == "b"`，别写 `a=="b"`）。
- `loop N:` 的 `${i}` 从 **1** 起；`for i in range(N)` 的 `i` 是 0 起的取值本身。
  出了块循环变量自动还原（内层循环不污染外层）。

常用运算符（`if` / `elif` / `assert` / `loop` 头共用）：`== != < <= > >=`、
`in` / `not in`（子串或列表成员）、`and` / `or` / `not`、括号、列表字面量、
布尔 `true` / `false`（同名变量优先）。

## 6. 多行 JS：js 围栏块

同时含 `'` `"` 或跨行的 JS，用 Markdown 风格围栏，整段**原文**执行——不分词、不插值。
以闭栏行结束（不需要空行）。

````
hb [1]> ```js
   ...> const q = document.querySelector('#kw');
   ...> q.value = hb.kw;                 // .hb 变量以 hb 对象注入：hb.kw / hb['1'] / hb.argv
   ...> if (!q.value) throw new Error('没输入');
   ...> return q.value + ' / ' + document.title;   // return 的值回显
   ...> ```
'happybrowser / Example Domain'
````

- 开栏：缩进 + **三个以上**反引号 + `js`（或 `javascript`）；闭栏：单独一行反引号，
  数量不少于开栏。JS 里要输出一行 ` ``` ` 就用更长的开栏（`````）。
- 围栏内 `#` `'` `"` `${}` 全是 JS 原文（`${}` 是 JS 模板串，`.hb` 不插值）；
  **空行不会提前收块**，管道喂入时也不用担心空行。
- 围栏块可以放进 `if:` / `loop:` 等缩进块里（缩进随块，内容自动剥掉开栏缩进）；
  此时闭栏后仍**在块模式**，还要一个空行才执行整个块。
- 忘了闭栏 / 标记不是 `js` / 块内没代码 → 报错（带行号）。
- 单行短探针仍是 `js "return document.title"`（引号形式会做 `${}` 插值）。

### 6.1 语义快照、显式等待与弹窗

AI 或人工探索页面时，先 `snapshot` 通常比猜 CSS 更直接。它输出 Accessibility 角色、
名称、值和状态；可操作节点自动成为 `@n`，与 `find` 的引用完全通用：

```
hb [1]> snapshot
hb [2]> click @3
hb [3]> snapshot "#result"             # 只看子树
hb [4]> snapshot "#frm"                # 进入同域/跨域 frame
hb [5]> snapshot --max 100 --json      # 限制节点数 / 结构化输出
```

每次 `snapshot` 都会换代 `@n` 缓存。默认省略 generic 等纯布局角色，`--full` 保留全部
未忽略角色；默认最多 200 个节点，大页面建议给子树目标或调 `--max`。

显式等待可避免在 shell 和脚本里反复试固定 `sleep`：

```
hb [6]> wait url "/dashboard"
hb [7]> wait selector "#result"                  # 默认 visible
hb [8]> wait selector "#old" --state detached   # 另有 attached/hidden
hb [9]> wait load                                # complete；也可 wait load interactive
hb [10]> wait js "return window.appReady === true"
```

等待使用当前 `--timeout`；selector 成功后结果存为 `@1`。URL 默认按“包含”匹配，可加
`--exact` / `--exclude`。JS 与 `js` 命令一样写函数体，返回真值即完成。

`--state visible` 与 `click --expect` 用的是同一套可见性判定：自身或祖先 `display:none`、
`opacity:0`、`content-visibility:hidden`、自身 `visibility:hidden`、零宽/零高、以及隐藏的
同源 iframe 宿主都算**不可见**；屏幕外但布局正常仍算可见。`visible`/`attached` 多匹配时
任意一个满足即可，`hidden` 要求所有匹配都不可见。

`dialog` 无参数查看当前 JavaScript 对话框，`--accept` / `--dismiss` 处理，prompt 可用
`--accept --text "内容"`。若下一条命令会触发弹窗，先 `dialog --accept --next` 再操作。
模态弹窗可能阻塞另一个新进程的 CDP 初始化，优先留在当前 shell/脚本里处理。

`click` 的 JSON 回执会包含 `popups` 和 `dialog`；`click "#open" --wait-popup` 会显式等待
新标签，但不会自动切过去。

```
hb [11]> click "#open" --expect "#dlg" --retry 3
hb [12]> click "#open" --expect "#dlg" --expect-state attached
```

`--expect` 默认只接受**可见**的目标（隐藏的常驻弹窗不再算成功）；确实只关心 DOM 时
加 `--expect-state attached`。失败回执包含 expect、`state=`、点击次数与 timeout。
`--retry N` 表示没等到就重新解析目标再点，总尝试次数是 N+1。
`download "#dl" --path . --rename "data.txt"` 封装点击下载、
捕获 DownloadMission 与等待完成，文件冲突可加 `--file-exists rename|overwrite|skip`。
`upload "#f" a.xlsx b.xlsx` 给文件输入框或「点击后弹选择框的区域」塞入本地文件
（`--by-js` 用 JS 触发；多文件只对允许 `multiple` 的控件有效）。`click` 默认真实鼠标，
目标尺寸为 0 时会先结束动画再点，仍不行才退化成 JS 点击（JSON 回执带 `fallback`）。

### 6.2 任务空间与人机交接

```
hb [1]> task use "research"          # 创建并设为后续默认任务
hb [2]> open https://example.com     # 新任务第一次 open 自动新建 p1
hb [3]> open https://a.com --new     # p2
hb [4]> pages                        # 本任务页面；tabs 则是浏览器全部标签
hb [5]> tab p1
hb [6]> snapshot                     # 当前任务的独立 @n 引用
hb [7]> task use "other"            # 切到另一任务；切回后 research 的 pN/@n 仍在
hb [8]> task use "research"
```

`hb shell --task research` 或 `hb --task research shell` 可直接从指定空间启动。`task use`
是 sticky 选择；命令行一次性 `hb --task other …` 不改变它。`task default` 回默认会话。
shell 的 `let` 变量在所有任务间共享，只有当前标签、pN 和 @n 按任务隔离。

已有用户标签用 `adopt <id前缀>` 显式接管并分配 pN；`release p1` 只交还、不关闭。
`handoff "请完成登录"` 后，当前任务的普通浏览器命令会被拒绝并提示 `takeover`，shell
本身不会退出。这是协作式控制标记，不是 CDP 安全边界。

`finish` 关闭任务仍拥有的页面并删除空间；`finish --keep p2`（可重复）或 `--keep-all`
保留结果页并交还用户。即使只剩最后一个标签也不会关闭浏览器。想保留 adopt 来的用户页，
请先 release 或 finish 时显式 keep。`stop` 元命令仍会关闭本端口浏览器并清掉全部任务。

## 7. 错误、中断与容错

- 每个单元以 `keep_going=True` 执行：**语法错 / 运行错都只打印，shell 继续**。
  报错带行号；块语句里的行号是单元内的相对行号。
- `Ctrl+C`：
  - 在续行中输入 → 打印「（已取消当前输入）」，丢弃这半个单元；
  - 正在执行 → 只中断当前命令，shell 仍在运行。
- 断言不成立：打 `[ASSERT]`、记一次失败、继续执行——**不会**退出 shell（也不影响下一次单元）。
- 日志默认门槛 `info`；`loglevel debug` 打开调试输出。日志都走 stderr，stdout 只留数据。

## 8. 元命令

| 命令 | 作用 |
| --- | --- |
| `exit` / `quit` / `:q` / `exit()` / `quit()` | 断开连接退出 |
| `Ctrl+D` / `Ctrl+Z` | 同上 |
| `help` / `?` | 打印 `hb` 全部子命令帮助 |
| `help <子命令>` | 只看一个命令帮助，如 `help wait` / `help snapshot` |
| `vars` | 查看当前 `.hb` 变量表（含 `argc` / `argv`） |
| `reconnect` | 浏览器重启过后重连（`@n` 引用会失效，需重新 `find`） |
| `headful`（别名 `head`） | 把当前无头实例换成本地有头窗口（重启本端口浏览器、恢复页面，`@n` 作废） |
| `stop` | 关掉本端口的浏览器并退出 shell（别人/别的端口不碰） |
| `hist` / `hist N` / `hist all` / `hist clear` | 看/清空历史命令（跨 session，见第 9 节） |

元命令只在**顶格**、且**不在续行模式**时生效（续行里的 `exit` 算块内容，与 IPython 一致）。

## 9. 历史记录

**上下键翻历史**，跨 session（关掉 shell 再开，历史还在）：

- Linux/macOS 走标准库 `readline`（另带 `Ctrl+R` 反向搜索）；
- Windows 的 CPython 没有 `readline` 模块，shell 用 `msvcrt` 自己实现了一套行编辑：
  方向键 / Home / End / Backspace / Delete / `Ctrl+A/E/U/K/W`，中文按 2 列宽重画；
- 翻历史前正在敲的那半行会被存住，Down 回到「新输入」时原样还原，不会丢。

历史**一行一条**（不是一整个块一条，与 bash 一致）：`if x:` 翻出来照样进续行模式，
块里的缩进行也在历史里，能单独翻出来。

```
hb [7]> hist
    1  open https://example.com
    2  find "#kw"
    3  input @1 "关键词"
    4  click "button && text*=搜索"
    5  if 1 == 1:
    6      echo 相等
    7  hist
hb [8]> hist 20          # 只看最近 20 条
hb [9]> hist all         # 全看（默认只列最近 100 条）
hb [10]> hist clear      # 清空（内存 + 文件）
```

- 落盘在 `~/.happybrowser/shell_history`，上限 **1000 条**（超了自动裁掉最旧的）；
  每敲一行就追写，shell 被强杀也不丢。
- 环境变量：`HB_HISTORY_FILE=路径` 换历史文件（不同环境分开存），
  `HB_NO_HISTORY=1` 不落盘（只在内存里，退出即忘）。
- 管道 / 重定向（非 TTY）不启用行编辑，照旧走 `input()`；`hist` 依然可用。
- 已知局限：一行超过终端宽度会换行，此时重画只在最后一行生效，超长命令的显示可能有点歪
  （回车后的执行结果不受影响）。

## 10. 非 TTY 与批量

```bat
type flow.txt | hb shell
hb shell < flow.txt
echo "open example.com" | hb --headless shell
```

`flow.txt` 里就写第 2～6 节的这些行（块照旧用空行收尾）。EOF 时缓冲区里收齐的最后一块
会**照常执行**（不需要额外补空行）。批量场景注意：**控制台/管道编码**可能把中文改写成 `??`
（PowerShell 常见），这是管道编码问题，不是 shell 的 bug——改用 UTF-8 文件重定向最稳。

## 11. 常见坑

1. **裸标识符一律是变量**：`find p` 找的是变量 `p`；字面量要加引号
   （`find "p"`、`attr @1 "id"`、`input @1 "你好"`、`let t = "你 好"`）。
   例外：`true` / `false` 是布尔字面量（同名变量优先）。
2. **`if`/`assert` 里不要混字符串和裸词**：`assert kw in "@1"` 里的 `"@1"` 只是字符串；
   想比较引用内容就先用 `text "@1"` 读到变量或字面量再比。
3. **`let` 不做算术**：`let m = n + 1` 报错；需要计算请写 `.hb` 脚本或走 JS 围栏。
4. **块必须用空行收尾**；忘了空行就会一直等在 `...>`（此时空行或 `Ctrl+C` 脱身）。
5. **`elif`/`else` 要写在空行前**，空行之后是新单元。
6. **页面跳转后 `@n` 失效**——重新 `find` 或 `snapshot`；`reconnect` 之后同理。懒得写定位就 `pick` 点一下。
7. **复杂逻辑别硬塞**：函数、文本处理、数据结构请写 `.hb` 脚本，shell 里用
   `run lib/login.hb "张三" 3` 调（子脚本变量隔离，通过 `${1}` / `${argc}` / `${argv}` 取参）。
   要先判元素在不在再决定调哪个脚本：`let ok = exists "#login-btn" 0` → `if not ok:` 里 `run …`
   （`exists` 的定位符同 `find`，`0` 表示只查一次不等待；省略则用当前 `--timeout`；
   命中时 @1 就是它的结果，`if ok: click @1` 可用）。
8. **`--port` / `--timeout` 是启动参数**：给 `hb shell` 本身，不是 shell 里的一条命令。

## 12. 完整示例会话

### 12.1 百度搜索并抓结果

```
hb [1]> open www.baidu.com
hb [2]> find "#kw"
hb [3]> hl
hb [4]> let kw = "happybrowser"
hb [5]> input @1 "${kw}"
hb [6]> press @1 "Enter"
hb [7]> sleep 2
hb [8]> find "h3 a" --all
hb [9]> loop 3:
   ...>     text "@${i}"
   ...>
hb [10]> ```js
   ...> return [...document.querySelectorAll('h3 a')].map(a => a.textContent.trim()).slice(0, 3);
   ...> ```
```

### 12.2 先探后固化

```
hb [1]> open https://example.com/login
hb [2]> find "#username"
hb [3]> attr @1 "placeholder"
hb [4]> input @1 "tester"
hb [5]> find "#password"
hb [6]> input @1 "secret"
hb [7]> find "button && text*=登录"
hb [8]> hl
hb [9]> click "@1"
hb [10]> url
```

确认无误后，把这几行（去掉 `hb [n]>` 与 `...>`）粘进 `login.hb`，`hb run login.hb` 即得可复用脚本：

```hb
open https://example.com/login
find "#username"
input @1 "tester"
find "#password"
input @1 "secret"
click "button && text*=登录"
```

### 12.3 调试分支与断言

```
hb [1]> let role = "guest"
hb [2]> if role == "admin":
   ...>     warn 管理员登录
   ...> elif role in ["guest", "tester"]:
   ...>     info 普通用户
   ...> else:
   ...>     error 未知角色
   ...>
[INFO] 普通用户

hb [3]> assert role in ["admin", "guest", "tester"] 角色取值合法
hb [4]> loglevel debug
hb [5]> debug 现在能看到 debug 日志了
[DEBUG] 现在能看到 debug 日志了
hb [6]> vars
```

### 12.4 浏览器重启后恢复

```
hb [1]> url
错误：连接 127.0.0.1:9222 失败：…
hb [2]> reconnect
已重连 127.0.0.1:9222
hb [3]> tabs
hb [4]> tab 3F2A          # 切回目标标签（id 前缀）
hb [5]> find "#kw"        # @n 全部失效，重新 find
```

## 13. 与脚本 / 单条命令的关系

| 用法 | 进程 / 连接 | 状态保留 | 适用 |
| --- | --- | --- | --- |
| `hb <子命令>` | 每条命令一个进程 | 只靠落盘状态（`~/.happybrowser/state_{port}.json`） | 一次性动作、AI/程序调用 |
| `hb run x.hb` | 一个进程、一次连接 | 脚本内变量/引用共享，跑完即弃 | 可复用的固定流程、CI |
| `hb shell` | 一个进程、一次连接，**常驻** | 变量/引用/标签页跨输入保留 | 探索调试、交互演示 |
| `hb shell x.hb …` | 同上，先跑一遍 x.hb | 脚本里的变量/引用**留在 shell** | 先把「打开→登录」跑完，再慢慢试 |

三者共用同一套解析器与类型系统，**shell 里跑通的单元可以直接搬进 `.hb` 脚本**。

### 13.1 预加载脚本：`hb shell x.hb`（同 `ipython -i`）

`hb shell flow.hb [参数…]` 会先把 `flow.hb` 执行一遍，再进交互——脚本里的变量、`@1` 引用、
当前标签页全部保留，适合「固定前戏 + 现场探索」：

```
$ hb shell flow.hb 张三
已预加载 flow.hb：变量 2 个，引用 6 条（敲 vars / 变量名 / @1 直接看）
hb [1]> vars
who = '张三'
n = 3
argc = 1
argv = ['张三']
hb [2]> @1
@1  <p>  …
```

- 参数按类型系统取值，脚本里用 `${1}/${2}…`、`${argc}`、`${argv}` 取。
- 脚本的 `#!` 头行照常生效（`--port` / `--timeout` / `--headless`）。
- 脚本中途出错会**停下来**但照样进 shell（同 `ipython -i`），出错前的变量/引用都还在；
  预加载的失败计数不带进 shell。
- `run lib/x.hb` 的相对路径在预加载脚本里按脚本所在目录解析；回到交互后按当前目录（同平时）。

## 14. 点选元素：`pick`（拿多种定位写法）

不想猜定位符时：在 shell 里敲 `pick`，然后用鼠标在浏览器里点目标元素——候选定位符按质量
列出来，每条都用 hb 自己的 `find` 复核过；点中的元素顺便存成 `@1`：

```
hb [1]> pick
点选模式：请在浏览器里点击目标元素（Esc 取消，最多等 60 秒）…
点选：button「搜索」  （候选 7 条，复核通过 7 条）
   1. find '@data-testid="go"'                      [属性/文本] 唯一
   2. find "button" --index 1                       [序号] 第 1/2 个
   3. find 'button && @type="submit"'               [type] 唯一
   4. find "button && .btn" --index 1               [序号] 第 1/2 个（.hb 里写 --index 1）
   5. find ".btn && .primary"                       [class] 唯一
   6. find 'button && owntext*="搜索"'                [自身文本] 唯一
   7. find 'button && text*="搜索"'                   [文本] 唯一
已把点选的元素存为 @1：click @1 / text @1 / input @1 "…" 直接可用
hb [2]> click @1
已点击 @1
```

- 候选来源是 `extension/lib/locator.js`，**与录制器同一套算法**（稳定 id/属性/class、
  文本片段、序号、父级锚点），所以手点出来的定位符和录制脚本风格一致。
- 点选时鼠标下的元素会画**红色边框**（另配一个尺寸角标），右下角浮层列出它可用于
  定位的属性：稳定 `id` / `class`、`data-testid` 等测试钩子、`name` / `placeholder` /
  `aria-*` / `role` / `type` / `title` / `alt` / `href` / `value` 等，以及一条祖先路径。
  **动态 id/class**（`#app-17283`、`.css-1x2y3z` 这类每次渲染都会变的）不列出，只在
  底部折叠成一行「已忽略动态：…」。
- **滚轮 ↑ = 选父级，滚轮 ↓ = 回到子级**（`↑` / `↓` 键同样可以），右下角显示当前
  第几层；选定后左键点一下就取这一层，不用精确点到它。指针移出当前高亮元素后自动
  恢复跟随鼠标。滚轮只用来换层级，不会滚动页面。
- 高亮层是独立的覆盖层（shadow root），**不改页面元素的任何样式**；页面自己重绘、
  或者元素本来没有可见背景，边框也照样贴合它的真实边界。
- 「唯一 / 第 n/m 个」是按 hb 的 `find` 语义**实际跑一遍**得到的结论，`--index` 该写几它算好；
  标 `×` 的是复核没命中（比如落在 shadow DOM 里），别直接粘。
- 点中的元素 = `@1`（`hl @1` 可以再确认一次）；页面跳转后失效，重新 `pick`。
- 点选期间页面跳转（`click` 刚触发跳转就 `pick`、或点选时自己点到了链接）不会卡死：
  监听会跟着新文档自动补装上，继续点就行；跳转把监听冲掉的瞬间最多有一拍延迟。
- 同款元素会多给一条 `find … --all` + `loop N:` 的批量写法。
- **`pick anchor`：点「父节点 + 它里面的子节点」，生成 `父 >> 子`**，目标永远是子元素（存 `@1`）。
  两次点击**顺序不限**，自动判断谁包含谁；两个元素没有包含关系（兄弟）会报错——
  要最近共同父元素用 `pick parent`。父节点自己唯一时是一行：

  ```
  hb [3]> pick anchor
  点选模式：请依次点击两个元素（一个父节点 + 它里面的子节点，顺序不限）…
  已点选：form#login-form「搜索」  ⊃  input#kw「搜索关键词」
  点选：form#login-form「搜索」  ⊃  input#kw「搜索关键词」  （锚点内候选 1 条）
    锚点：#login-form    [唯一]
     1. find "#login-form >> #kw"  [锚点+目标] 父节点内唯一
  已把目标（子元素）存为 @1：click @1 / text @1 直接可用
  ```

  父节点自己也需要序号时输出两行（逐行执行，最后一行才把子元素存成 `@1`）：
  `find 'div && .box' --index 1` → `find '@1 >> input && .field'`。
  `hb shell` 里写 `pick --anchor`（裸词 `anchor` 会被当变量）。
- 非 TTY / 脚本里也能用：`pick` 会阻塞等人点（`--wait` 秒数），`--json` 出结构化结果。
  管道/自动化环境里建议直接用 `-e` + 定位符，别依赖人工点。
- 局限：只支持本文档 light DOM（shadow DOM 里拿不到可靠定位符；iframe 里的元素当前监听不到，
  先 `find "iframe"` 再操作，或用 `@1 >> …` 链）。无头实例上会提示“看不到窗口”。

## 15. 故障排查

| 现象 | 原因 / 处理 |
| --- | --- |
| `连接 127.0.0.1:9222 失败：…` | 端口被占/浏览器异常；换 `--port` 或先 `hb open …`，无头用 `--headless` |
| 一直停留在 `...>` | 块没写空行、或围栏没闭栏：补空行 / 补 ` ``` ` / `Ctrl+C` |
| `变量未定义：x（字面字符串请加引号："x"）` | 裸标识符被当变量；字面量加引号 |
| `引用 @1 已失效（页面大概跳转过），请重新 find` | 重新 `find`；`reconnect` 后同理 |
| `loglevel 需要级别名：…` | 只能用 `debug` / `info` / `warn` / `error` |
| 中文变 `??` | 管道编码问题（PowerShell 常见），改用 UTF-8 文件重定向 |
| 上下键不出历史 | 只在 TTY 下启用行编辑；管道里没有（`hist` 照旧可用）。真控制台还不行就试 `HB_HISTORY_FILE` 指个可写路径 |
| `pick` 一直等不到点击 | 无头实例看不到窗口 / 点在 iframe 里 / 链接在新标签页里打开了（提示会打出新标签页 id，`hb tab <id>` 切过去再 `pick`）；先切有头（`headful`）再点，或加 `--wait` |
| `pick` 的候选全标 `×` | 元素在 shadow DOM 里；`pick` 已把它存成 `@1`，直接 `click @1`，或从近的普通祖先定位 |
| 连上了但**没有浏览器窗口**弹出 | 9222 上本来就是一只无头实例。启动时会问「切换成本地有头窗口？[Y/n]」（回车即切）；非 TTY 不问，用 `headful` 补切或 `hb stop` 关掉 |