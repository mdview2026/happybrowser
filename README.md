# happybrowser

精简浏览器自动化库：仅 Chromium（CDP 直连），仅 `?` / `Q` 查询语法。

## 定位语法（唯一语法）

`ele()` / `eles()` 默认按 `?` DSL 解析（前缀可省略），也可传 `Q` 构造器对象：

```python
from happybrowser import Browser, Q, explain_loc

tab = Browser().latest_tab
tab.ele('#kw')                                   # ? 可省略
tab.ele('input && type=filter && !id=ad')
tab.ele('a && href/="/item/\\d+\\.html$"')       # 正则 hybrid 匹配
tab.ele(Q('a', href__startswith='https://') & ~Q.id('ad'))
tab.ele('css=div.item > a:first-child')          # 显式 CSS 旁路（组合符/:has/@n 等 DSL 写不出的）

print(explain_loc('a && .btn'))                  # 调试：AST / 执行策略 / 下推 XPath
```

纯标签查询走 XPath 直下推，hybrid 查询用安全超集预筛 + 本地 AST 精筛；
页面级 `DOM.performSearch` 穿 shadow DOM，元素级以 `document.evaluate` 求值。

### 显式 CSS 旁路（`css=`）

DSL 不认 `#a .b` 这种连续简写（要写 `#a && .b`），但组合符、`:has()`、`:nth-child()`
这类确实是 DSL 表达不了的：需要时用 **`css=<选择器>` 显式前缀**，选择器原样交给浏览器：

```python
Tab.ele('css=ul#list > li:nth-child(2)')
tab.ele('#wrap').eles('css=li.row')       # 元素内：this.querySelectorAll（只看子元素）
sr.ele('css=.inner > button')             # ShadowRoot 内
tab.ele('@1 >> css=li:nth-child(3)')      # 引用链里也能用
```

- 执行：页级/ShadowRoot `querySelectorAll`，元素级 `this.querySelectorAll`；
  只有方向轴（`next('css=…')`）这类必须逐元素判断的地方才回退 `this.matches()`。
- 与 DSL 一致的局限：**不穿 open shadow**（DSL 也不穿，都要经 `host.shadow_root`）；
  元素内查找不含元素自身。
- 非法选择器会得到真实报错（`'div[' is not a valid selector`），**不会**静默降级成文本搜索。

## 能力总览

| 域 | 内容 |
|---|---|
| 查找 | 页面/元素/ShadowRoot/Frame 四级查找，相对定位（parent/next/east…），负 index |
| 页面 | Tab/BrowserContext 管理、导航、加载状态机、alert、cookie/storage/缓存 |
| 任务 | 命名任务空间、pN 永久页面别名、adopt/release、handoff/takeover、finish --keep |
| 观察 | 页面/元素截图、Accessibility 语义快照（角色/名称/值/状态，可接 @n 引用）、Frame 子树 |
| 等待 | URL（包含/精确/排除）、元素 attached/visible/hidden/detached、readyState、JS 条件 |
| 交互 | 点击（随机探测/定点/多击/新 tab/下载/上传）、输入（CJK/组合键）、下拉、勾选、拖拽、动作链、滚动 |
| 监听 | `tab.listen.*`（wait/steps/wait_silent，HTTP/WebSocket/SSE 包）、`tab.console.*` |
| 采集 | 截图（页面全页/裁剪、元素）、保存 mhtml/pdf、`ele.src()`/`ele.save()`（含 blob/data:） |
| 下载 | `click.to_download()` / `wait.download_begin()` / `downloads_done()`，重名 rename/overwrite/skip |
| Frame | iframe/frame/object 自动包装为 Frame 对象，同域/异域（OOPIF）统一 API |
| 其他 | 录屏（五模式）、权限设置、headers/UA/窗口控制、init script、代理认证 |

```python
# 网络监听（ai_studio 模式）
tab.listen.start('MakerSuiteService/UpdatePrompt')
for packet in tab.listen.steps(timeout=30):
    print(packet.url, packet.response.body)

# 下载
mission = tab.ele('#dl').click.to_download(save_path='./out')
mission.wait(timeout=30)

# Frame（iframe/frame/object 查到即自动包装为 Frame 对象）
frame = tab.ele('iframe')
frame.ele('#inside').text
```

### 多 target 宿主应用：挑「当前正在显示」的那个标签页

WebView2 嵌浏览器的桌面应用（多标签阅读器、Electron 应用……）里，**每个标签页都是一个
独立 page target**。非活动那个仍然能连、能发命令，但渲染器被挂起/限流 —— 每条 CDP 要等
~5 秒，「看着能用，实际慢到不可用」：开个新标签、`Ctrl+Tab` 切过去，脚本里下一步就卡住。

`Browser.active_tab()` 就是干这个的：优先标题命中宿主窗口标题的 target，再按 CDP 往返
延迟筛，`probe_timeout` 内没应答的当作被挂起。

```python
b = Browser.attach('127.0.0.1:9333')                 # WebView2 的调试口
tab = b.active_tab(title_hint=win32gui.GetWindowText(hwnd))
assert tab.responsive()                              # 想单独探一下也行
```

配合「动作前先确认」的用法：开新标签 / 切标签之后重新取一次 active tab，就不会再撞上
5 秒限流（切过去的瞬间 `/json` 里的标题已经变了，比等一条慢命令更快发现）。

## 命令行 hb（人工 / AI 通用）

`hb.bat`（仓库根）或 PATH 上的 `hb` 命令——独立进程、状态落盘（`~/.happybrowser/state_{port}.json`），
默认接管 9222 上已运行的浏览器，绝不重启/清空它：

```bat
hb open https://example.com          & rem 打开页面（--new 新开标签页）
hb open www.baidu.com                & rem 缺协议自动补：裸域名 → https，localhost/IP → http
hb find "#kw"                        & rem DSL 定位，输出 @1/@2… 引用
hb find ".card >> .buy"              & rem 链头可直接写定位符：>> 后代、> 直接子元素
hb find ".item" --all               & rem 返回全部匹配（默认只列前 10 条）
hb find ".item" --index 3           & rem 只取第 3 个匹配并编号 @1；--index -1 取最后一个
hb snapshot                          & rem 语义快照；按钮/输入框/链接等直接获得 @n
hb snapshot "#c1"                   & rem 只看一个子树；目标是 iframe 时读整个 frame
hb wait selector "#ok"             & rem 等元素可见；--state attached/hidden/detached
hb wait url "/success"             & rem 等 URL；另有 wait load / wait js
hb dialog --accept                  & rem 接受 alert/confirm/prompt；--dismiss 关闭
hb help wait                         & rem 只看一个命令的完整帮助（无需连接浏览器）
hb text "@2 >> .price"              & rem 在第 2 个匹配里继续找：>> 后代，> 直接子元素
hb text "#c2 > h3"                 & rem 同理，链头直接写定位符：等价于先 find "#c2" 再 @1 > h3
hb attr "@2 parent" id              & rem 方向轴：parent / next / prev（可 parent(2)、next(.btn)）
hb parents "@1"                     & rem 祖先链：自身+所有父级，只报 tag / 稳定 id / 稳定 class
                                    & rem 省略目标 = @1；动态哈希 class、状态类（active）、生成式 id（el-id-9964-9140）自动滤掉
hb common "@1" "@2"                 & rem 两个目标的最近共同父元素（LCA），结果存成 @1
                                    & rem 例：hb common "owntext*=项目名称" "owntext*=文件夹"（纯文本用 owntext*= 最准）
hb click "@1"                        & rem 按引用点击；JSON 回执带 popups/dialog
hb click "#open" --wait-popup        & rem 等新标签，回执给它分配 pN（任务内），不自动切页
hb download "#dl" --path .          & rem 点击下载并等待完成；支持 --rename / --file-exists
hb upload "#f" a.xlsx b.xlsx        & rem 上传文件（input[type=file] 或点击区域；--by-js 用 JS 触发）
hb click "@1" --by-js               & rem JS 点击（默认真实鼠标；目标尺寸为 0 时会自动兜底）
hb click "#btn" --expect "#dlg" --retry 3   & rem 点完等预期元素**可见**；没出现就重新解析目标再点
hb click "#btn" --expect "#dlg" --expect-state attached  & rem 只要求进 DOM（隐藏也算）
hb drag "#src" "#dst" --duration 0.5       & rem 拖拽到目标元素（真实鼠标按下→移动→松开）
hb drag "#src" --offset 120,0              & rem 相对位移版
hb input "@1" "关键词"               & rem 清空后输入
hb press "@1" Enter                  & rem 按键：Enter / Tab / Escape / ArrowDown / ctrl+a（发真实按键事件）
hb select "#city" "上海" --by value    & rem 下拉框选择：默认按选项文本，--by value / --by index
hb text "#result"                    & rem 读文本；attr/html/js/shot/url/tabs 同理
hb find "a && .lnk" --json           & rem --json 放前放后都行，输出结构化结果（AI 友好）
hb hl                                & rem 高亮 find 缓存的全部 @n（看清到底匹配了哪些）
hb hl "@1" --color blue             & rem 高亮单个；也可直接 hb hl "#kw"，--all 取全部匹配
hb nohl                              & rem 取消本页所有 hb 高亮（给目标则只取消那几条）
hb explain "a && .btn"               & rem DSL 调试：AST / 执行策略 / 下推 XPath（无需浏览器）
hb run flow.hb                       & rem 执行 .hb 脚本（单进程）；等价简写 hb flow.hb
hb shell                             & rem IPython 风格交互 shell：单进程长连接，变量/@n 跨输入保留
hb stop                              & rem 关闭端口上的浏览器（含以前 --headless 起的无头实例）
hb pick                              & rem 在浏览器里点一下元素 → 多种定位写法，并存为 @1
                                     & rem （红框高亮 / 滚轮选父级 / 右下角属性面板）
hb pick anchor                       & rem 先点父节点、再点子节点（顺序不限）→ find '父 >> 子'，子存 @1
hb -e "find #kw" -e "input @1 'haha'"   & rem 代码直接当参数（AI 常用，不落盘；字符串加引号）
hb --headless open https://a.com     & rem 无头模式：不占窗口
hbh open https://a.com               & rem 等价 hb --headless（仓库根 hbh.bat）
hb                                   & rem 不带参数 → 打印帮助（退出码 0）
```

引用按 backendNodeId 复活，页面跳转后失效（会明确报错，重新 find 即可）。
定位链的**链头可以直接写定位符**，不必先 `find` 成 `@n`：`find '.card >> .buy'`、
`click '@data-testid="x" >> button'`、`text '#list > li'`。`>>` 是后代、`>` 是直接子元素，
支持多级（`'.card >> .body > .price'`）；`find` 的多个链头会取并集（文档序），
`text/click/attr/…` 这类单目标命令取第一个。
`@n` 后面同样可以接链；也可以先用方向轴移动：`@2 parent`（父元素）、
`@2 next` / `@2 prev`（兄弟元素），带参数表示层数/序号/定位符（`parent(2)`、`next(2)`、`next(.btn)`），
再继续接 `>>` / `>`；链式结果同样可直接作为 click/input/text/hl 的目标。
**方向轴 parent/next/prev 只支持 `@n` 开头**（链头是普通定位符时用 `>>` / `>`）。
`>` 在链里是分隔符，所以 DSL 属性值里带 `>` 要加引号（`@title="a > b"`）；
`css=` 选择器里的 `>` 是 CSS 组合符，不会被当分隔符（`find 'css=div.card > h3'` 仍是纯 CSS）。
`@n` 或链头指向 iframe 时，`>>` / `>` 会进入那个 frame 的文档里找（同域、跨域都行，引用复活时
自动包装成 Frame 对象）；在 frame 里找到的引用，后续 text / input / press 照常可用。
高亮用 `outline`（不占布局、不挤动页面），元素原有的内联 outline 会先备份在页面侧，
`hb nohl` 原样还原；典型用法是 `hb find …` → `hb hl` → `hb shot` 截图确认。
`hb --help` 看全部子命令。

### 无头模式（不占活动窗口）

```bat
hb --headless open https://example.com   & rem 无头运行，不弹窗、不抢焦点
hb --headless -e "find #kw" -e "input @1 'haha'"
hb stop                                  & rem 关掉 9222 上的浏览器（含无头实例）

hbh open https://example.com             & rem 仓库根 hbh.bat = hb --headless
hbh -e "find #kw" -e "input @1 'haha'"
hbh run flow.hb
```

- 端口上还没有浏览器 → 直接在该端口启动无头实例。
- 端口上已有**有头**实例（或无法确认是无头）→ 自动在附近空闲端口启动无头实例，
  并把选择记进 state；之后带 `--headless` 的命令自动复用，原有实例完全不受影响
  （绝不重启/接管）。首次切换会打印一行提示，告诉实际用的是哪个端口。
- hb 启动的实例会把「无头/有头 + browserId」写进 `~/.happybrowser/state_{port}.json`，
  后续命令不必靠 UA 猜；外部启动且改写 UA 的无头实例可能识别不出，会自动另起一只。
- `--headless --existing` 只接管已有的无头实例，不会启动新的。
- 脚本头行同样支持：`#! hb --headless --port 9222`。

### 任务空间：`--task` / `pN` / `handoff`

一个用户目标可以对应一个命名任务空间。每个空间有独立的当前标签、`@n` 引用和 `pN`
页面别名；同一端口的默认会话仍保持原有行为。无需守护进程，状态落在
`~/.happybrowser/` 下，逐条 `hb`、`.hb` 与 `hb shell` 都能共享。

```bat
hb --task research open https://example.com   & rem 第一次 open 自动新建 p1，不导航用户当前标签
hb --task research open https://a.com --new  & rem p2
hb --task research pages                     & rem 只列本任务页面；tabs 仍列浏览器全部标签
hb --task research tab p1                    & rem 用稳定别名切页，不必复制 CDP target id
hb --task research snapshot                  & rem @n 也是任务独立的
hb --task research release p1                & rem 还给用户，不关闭；pN 此后不复用
```

- `--task NAME` 是**一次性选择/创建**；`hb task use "NAME"` 才把后续普通 `hb` 命令
  切换到该空间。`task list` 列表、`task show` 看当前、`task default` 回默认会话。
- 新任务不会偷偷接管用户当前标签；第一次 `open` 自动新建，或用
  `hb --task NAME adopt <标签id前缀>` 显式接管。`adopt` 省略 id 时取当前标签。
- `release` 只解除所有权；`close` 才关闭当前页。`finish` 默认关闭任务仍拥有的页面，
  `--keep p2`（可重复）或 `--keep-all` 留下结果页并交还用户。即使只剩最后一个标签，
  `finish` 也会保留它，绝不连带退出浏览器。不再想由任务关闭的用户页应先 `release`。
- `handoff "请完成登录"` 激活当前页并把空间标为人工控制；该空间的浏览器命令会提示
  先 `takeover`，不会偷偷继续操作。`task show/pages/tabs/release/finish/stop` 仍可用。
  这是协作式所有权，不是防止其他程序直连 CDP 的安全沙箱。
- `hb stop` 关闭端口浏览器时会同时清理该端口全部任务状态；shell 的 `headful`
  重启浏览器后，所有旧 pN/@n 也会失效。

在 shell 里可直接 `task use "research"`、`pages`、`handoff`、`takeover`、`finish`。
切换任务会切换当前页与 @n 引用；shell 的 `let` 变量仍是整个 shell 共享的。
脚本头也可写 `#! hb --task research --port 9222`。

### `.hb` 脚本：一次进程跑完全部命令

单条命令是一个独立进程，连续调用时「起 Python + 连 CDP」的开销会累积。
把命令去掉 `hb` 按行写进 `.hb` 文件，`hb run`（或直接 `hb xxx.hb`）会在
**同一进程、同一次 CDP 连接**里顺序执行，快得多：

```hb
#! hb --port 9222 --timeout 5    ← 可选头行：连接参数（也可省略，用命令行参数）
# chat.hb：找输入框 → 高亮确认 → 输入 → 发送 → 读回显
open https://example.com/chat
find "#chat-textarea"
hl
let text = "你好，世界"
input @1 "${text}"
click "button && text*=发送"
text "#last-message"
```

脚本里同样可以直接写 `upload`（`upload "#f" a.xlsx b.xlsx`），无需额外包装。

脚本语言向 Python 靠拢（冒号 + 缩进块、类型化值），够写一般的巡检/测试脚本：

```hb
# test.hb：日志 + 断言 + 分支 + 循环
loglevel debug                  ← 日志门槛：debug/info/warn/error（默认 info）
open https://example.com/login
let user = "tester"
find "#username"
input @1 "${user}"              ← 命令参数里取变量用 ${name}
click "button && text*=登录"
sleep 1

info 登录流程已提交               ← 日志走 stderr；error 会记一次失败（退出码 1）
assert user == "tester"         ← 断言失败：打 [ASSERT]、记失败、继续跑完
                                ←   裸标识符 = 变量；字符串字面量必须加引号

loop 3:                         ← 固定次数循环，${i} 是 1 起的计数
    debug 第 ${i} 次轮询
for x in ["苹果", "香蕉"]:       ← 遍历列表（也可 for i in range(N):）
    info 处理 ${x}

if user == "tester":            ← 条件：and/or/not、==/!=/</>、in/not in、括号、列表
    info 用户符合预期
else:
    error 用户变量为空
if user: debug 单行内联也可以

retry 3:                        ← 整块失败就从头上重跑（最多 3 次）
    run lib/menu_mark.hb "删除项目"
    run lib/confirm.hb "确定"
    ← 中间失败不累计；次数用尽才记 1 次失败（也可写 retry 3: 单行内联）
```

JS 不用再跟引号较劲：多行、或同时含 `'` `"` 的代码写成 ```js 围栏块（Markdown 风格），
整段**原文**执行——不分词、不插值，`#` `"` `'` `${}` 全部照 JS 原样写：

````hb
```js                             ← 开栏：缩进 + 三个以上反引号 + js
const q = document.querySelector('#kw');    // # ' " ${} 都是字面
q.value = hb.kw;                             // .hb 变量以 hb 对象注入：hb.kw / hb['1'] / hb.argv
if (!q.value) throw new Error('没输入');     // throw 即本行失败（报「块内第 N 行」）
return q.value;                               // return 的值回显
```                             ← 闭栏：单独一行 ```（反引号数不少于开栏）
````

- 围栏块是一条语句，可以放进 `if:` / `loop:` 等缩进块里（缩进随块，内容自动剥掉开栏的缩进）；
  块内 `${…}` 是 JS 自己的模板串，不会被 `.hb` 插值（循环变量 `i` 也不会串进去）。
- 标记不是 `js`、块里没代码、忘了闭栏，都在解析期报错（带开栏行号）；JS 里要输出一行 ``` 时用更长的开栏（````）。
- 单行短探针仍可写 `js "return document.title"`（引号形式照旧做 `${}` 插值）。
- 想把结果接进变量：`let x = js "…"`（代码里的 `${}` 会插值，这一点与围栏块相反）、
  `let n = count ".el-table__row" 2`（等最多 2 秒，返回匹配个数）、`let t = newest_tab`
  （最近新建标签页的 id，配合 `click … --wait-popup` / `tab ${t}` / `close` 收尾）、
  `let back = current_tab`（当前页 id，切走/close 之后 `tab ${back}` 能回来）。

```bat
hb run chat.hb          & rem 等价：hb chat.hb
hb run chat.hb -c       & rem 某行失败也继续，结尾汇总失败条数
hb run chat.hb --echo   & rem 逐行回显到 stderr（看执行到哪了）
type script.hb | hb run -   & rem 从 stdin 读脚本
```

完整可运行示例（变量/日志/断言/分支/循环/```js 围栏块全覆盖）：[`examples/demo.hb`](examples/demo.hb)。

AI / 程序调用不必落盘：代码可以直接作为参数传，`-e` 可重复（按顺序用换行拼接）：

```bat
hb -e "open https://example.com" -e "find #chat-textarea" -e "input @1 'haha'"
hb --json -e "open https://example.com" -e "find .lnk"   & rem 每行一条 JSON
```

用 subprocess / argv 数组调用时直接传真实换行即可（`hb -e "open …\nfind …"`）。
`-c` / `--echo` 对 `-e` 同样有效（`hb -c -e "…"`）；代码本身以 `-` 开头时
用 `--eval=CODE` 形式。

### AI 观察与显式等待：`snapshot` / `wait`

`snapshot` 走 Chrome Accessibility 树，输出角色、可读名称、值、链接 href 和状态；
按钮、链接、输入框等可操作节点会直接缓存成现有 `@n`，不需要再抄一遍定位符：

```text
hb [1]> snapshot
RootWebArea "登录"
  heading "欢迎"
  @1   textbox "账号"
  @2   textbox "密码"
  @3   button "登录"
```

实际输出中可操作节点左侧会带 `@1`、`@2`…，接着即可 `click @3` / `input @1 "张三"`。
`--json` 返回完整 `nodes/count/total/truncated/refs`；每次快照会像 `find` 一样换代 `@n`。

```bat
hb snapshot --max 100               & rem 默认最多 200 个节点，防止大页面刷屏
hb snapshot "#result"               & rem 只看定位符/@n 对应的子树
hb snapshot "#frm"                  & rem iframe/frame 自动进入；同域和 OOPIF 都支持
hb snapshot --full                  & rem 默认省略 generic 等布局角色；--full 保留全部未忽略角色
```

核心库对应 `tab.snapshot()`、`ele.snapshot()`、`frame.snapshot()`，返回结构化字典。
跨 Frame 的引用仍使用同一套 `@n`，后续 `click/input/text` 不必关心 OOPIF 细节。

`wait` 把常用的固定 `sleep` 换成条件等待，超时统一用全局/行内 `--timeout`（默认 5 秒）：

```bat
hb wait url "/dashboard"                       & rem URL 包含；--exact 完整相等，--exclude 反向
hb wait selector "#result"                     & rem 默认 visible
hb wait selector "#result" --state attached    & rem 只要求在 DOM 中
hb wait selector "#old" --state hidden         & rem 也可 detached
hb wait load                                   & rem document.readyState=complete
hb wait load interactive
hb wait js "return window.appReady === true"   & rem 反复执行，直到 JS 返回真值
```

元素等待命中后会把匹配缓存为 `@1`，可直接接 `text @1`。核心库对应
`tab.wait.url_change(..., exact=True)`、`tab.wait.load_state()`、`tab.wait.function()`。

`click --expect` 与 `wait selector --state visible/attached` 共用同一套判定
（`_state_ok()` → `Element.states.is_visible` / `.is_attached`），不再各自实现：

- **visible** 要求：仍在文档中；元素自身或祖先不是 `display:none`、`opacity:0`、
  `content-visibility:hidden`；自身 `visibility` 不是 `hidden/collapse`；`getClientRects()` 非空
  且布局宽、高都 > 0；同源 iframe 宿主被隐藏时，frame 内的元素也不算可见。
- **屏幕外不算隐藏**：元素在视口外但布局正常仍是 visible（visible ≠ clickable）。
- **多匹配**：`visible`/`attached` 只要任意一个匹配满足就算成功（不再只看第一个）；
  `hidden` 要求所有匹配都不可见，元素不存在也算满足。
- `is_displayed` 保持旧语义（只看自身样式），clicker 的零尺寸兜底路径不受影响；
  需要完整可见性时用 `states.is_visible`。

JavaScript 对话框用 `dialog` 查看/处理：无参数只读；`--accept` 接受，`--dismiss` 取消，
`--accept --text "内容"` 填 prompt；`--accept --next` 可预置处理下一次操作触发的弹窗。
模态弹窗会阻塞新 CDP 会话的初始化，因此建议在同一个 `hb -e`、`.hb` 或 `hb shell`
连接里触发并处理，例如：

```hb
dialog --accept --next
click "#delete"
```

### `hb pick`：点一下元素，拿到多种定位写法

写定位符最烦的是猜：`#id` 会不会变、文本够不够唯一、该不该用 `--index`。`hb pick`
让你**在浏览器里直接点**，它把候选定位符按质量列出来，并且每条都拿 hb 自己的 `find`
复核过（只留真能命中的）：

```bat
hb pick                & rem 默认最多等 60 秒；Esc 取消
hb pick --wait 120     & rem 等多一点
hb pick --json         & rem 结构化输出（AI 友好）
```

```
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
```

- 候选来源：`extension/lib/locator.js`——**和录制器同一套算法**（稳定 id/属性/class、
  文本片段、序号、父级锚点），所以你录制出来的脚本和手点出来的定位符风格一致。
- 点选时鼠标下的元素画**红色边框**，右下角浮层列出可用于定位的属性（稳定 `id`/`class`、
  `data-testid` 等测试钩子、`name`/`placeholder`/`aria-*`/`role`/`type`/`title`/`href` 等）
  和一条祖先路径；`#app-17283`、`.css-1x2y3z` 这类**动态 id/class** 不列出，只折叠成
  一行「已忽略动态：…」。
- **滚轮 ↑/↓（或 ↑/↓ 键）沿父级链上下走**，右下角显示第几层；选好父级后点一下页面
  就取这一层，不用精确点到它。高亮是独立覆盖层，不改页面元素的任何样式。
- 复核：每条候选都真的走一遍 hb 的 `find`，报「唯一 / 第 n/m 个 / 找不到」，
  `--index` 该写几由它算好；找不到的（×）会标出来，别直接粘。
- 点中的元素直接成为 `@1`，接着 `click @1` / `text @1` / `input @1 "…"` 就能用。
- **`hb pick parent`**：等两次点击（第 1 个 = A，第 2 个 = B），直接给出两者的**最近共同父元素**
  （和 `hb common` 同一套算法，结果同样存成 `@1`）；已点中的元素会留蓝色虚线，方便确认点了谁；
  同一个元素点了两次就返回它自己。`common` / `lca` 是同一模式的别名。
  在 `hb shell` / `.hb` 脚本里裸词会被当成变量（`pick parent` 报「变量未定义」），
  写 **`pick "parent"`** 或 **`pick --parent`**。
- **`hb pick anchor`**：点两个元素（一个父节点 + 它里面的子元素），**顺序不限**，自动识
  别谁包含谁，生成 `父定位符 >> 子定位符` 的写法，**目标永远是子元素**（存成 `@1`）：
  ```bat
  hb pick anchor        & rem 父节点唯一时一行搞定：find '#login-form >> #kw'
  hb pick --anchor      & rem 同上；hb shell / .hb 里裸词是变量，用这个免加引号
  ```
  父节点自己也需要序号时给两行（逐行执行，最后一行才把子元素存成 `@1`）：
  `find 'div && .box' --index 1` → `find '@1 >> input && .field'`。子元素在父节点里认不出
  （同类太多）时会退回整页定位并明确说明。没有包含关系（两个兄弟）会报错，
  要最近共同父元素用 `pick parent`。
- 同款元素会额外给一条 `find … --all`（配合 `loop N:` 批量抓）。
- 局限：只支持本文档 light DOM 里的元素（shadow DOM 拿不到可靠定位符；iframe 里的元素
  当前监听不到——先 `find "iframe"` 再操作，或用 `@1 >> …` 链）。

### `hb shell`：IPython 风格交互 shell

逐条 `hb` 调用每次都要起进程、重连浏览器；`hb shell` 在**一次 CDP 连接**里反复执行，
`let` 变量、`@n` 引用、当前标签页都跨输入保留——像 IPython 之于 Python 脚本：

```
hb [1]> open example.com
hb [2]> find "text*=Example"
hb [3]> text "@1"
hb [4]> if argc == 0:
   ...>     echo 没有参数
   ...>
```

- 单行命令回车即执行；`if/elif/else/loop/for`（冒号结尾）与 ```js 围栏块进入续行模式
  （提示符变成 `...>`）：块语句以**空行**结束（同 IPython 惯例，结束前还可以再加 elif/else），
  围栏块以闭栏行结束；块里嵌套围栏时，围栏内的空行算 JS 原文，不会提前收块。
- 每条命令报错只打印、不退出 shell；`Ctrl+C` 丢弃正在输入的半个块，丢不了 shell。
- 预加载脚本（同 `ipython -i`）：`hb shell flow.hb [参数…]` —— 先把脚本跑一遍（变量、`@n` 引用、
  当前标签页都留在 shell 里，脚本的 `#!` 头行照常生效），再进交互；脚本中途出错会停下来但照样
  进 shell（出错前的状态保留，方便接着调）。参数在脚本里用 `${1}/${argc}/${argv}` 取。
- 元命令：`exit`/`quit`（退出，`Ctrl+D/Z` 同效）、`help`（全部子命令帮助）、
  `vars`（查看当前 .hb 变量表）、`reconnect`（浏览器重启后重连）、`hist`（历史命令）、
  `headful`（把无头实例换成本地有头窗口，恢复页面）、`stop`（关掉本端口浏览器并退出）。
- 默认要「看得见的窗口」：接到的实例若是无头（以前 `hb --headless` 起的），启动时会问
  `切换成本地有头窗口并恢复页面？[Y/n]`，回车即切；`hb --headless shell` 不问不切，
  非 TTY（管道）也不问。无头实例想关：`hb stop`（只关该端口，不动别的浏览器）。
- 行历史：上下键翻历史、跨 session（Windows 用 msvcrt 自绘行编辑，Linux/macOS 走 readline）；
  `hist` / `hist N` / `hist all` / `hist clear` 查看或清空；落盘 `~/.happybrowser/shell_history`，上限 1000 条。
- 非 TTY 用法：`hb shell < flow.txt` 也能跑（EOF 时缓冲区里收齐的最后一块照常执行）。
- 横幅会标「有头/无头」：接到的实例本来是无头的（以前 `hb --headless` 起的）就明说，
  免得以为「浏览器没打开」；启动时还有一次 [Y/n] 切换询问（上面那条）。
  切换细节与关闭方式见 [`docs/shell.md`](docs/shell.md) 第 1 节。
- 完整手册（用法、坑、整段示例会话、故障排查）：[`docs/shell.md`](docs/shell.md)。

- 每行 = 一条子命令（等同在该行前面加 `hb `）；`"…"` / `'…'` 包住含空格的定位符。
- `#` 在行首是注释；行内注释写成「空格 `#` 空格」，所以 `find #kw` 仍是定位符。
- 变量：`let 变量 = 值` 定义；命令参数里用 `${变量}` 插值（未定义的 `${x}` 原样保留）。
  值有类型：数字 `3` / `3.14`、字符串（**必须**引号包裹 `"…"`）、列表 `["a", "b"]`、
  变量引用（裸标识符，未定义报错）；另有 `sleep 秒`、`echo 文本`。
- 引用也能存变量：`let x = @1`（值是字符串 `"@1"`）→ 之后 `click x` / `text x` 直接当目标，
  引用链写 `find "${x} >> .price"`；**单行裸变量**（如 `x`）回显它的值（`--json` 时输出原生值），
  等价于 `echo ${x}`，`hb shell` 里像 IPython 一样看结果。**单行裸引用**（`@1`、`@1 parent`、
  `@1 >> .price`）同样回显目标摘要（只读，不改 `@n` 缓存，链里的裸词按字面拼接）。
- 裸词规则全语言统一：裸标识符一律是变量（`find a` → 取变量 a，未定义报错）；
  `true` / `false` 例外（布尔字面量，同名变量优先）；
  含 `: / . # @` 等字符的裸词不可能是变量名，自动当字符串（`find #kw`、`open https://…` 不受影响）；
  所以 `find "p"`、`attr @1 "id"`、`input @1 "你好"` 这类字面量参数要加引号。
- 日志：`debug/info/warn/error 消息`（走 stderr，`error` 记一次失败但不中断），
  `loglevel debug|info|warn|error` 调门槛（默认 info，debug 先藏起来）。
- 断言：`assert 条件 [消息…]`——不成立打 `[ASSERT]`、记一次失败、继续跑完（收集全部问题）。
- 分支/循环：`if 条件:` / `elif 条件:` / `else:`、`loop N:`、`for x in ["a", "b"]:`、
  `for i in range(N):`，一律冒号 + 缩进块（Tab 按 4 列算）；条件里运算符两侧留空格。
  循环内 `${i}` 是 1 起的计数（`for i in range(N)` 例外：`i` 是取值本身，0 起），出了块自动还原。
- 表达式（if/elif/assert/loop 头）：比较 `== != < <= > >=`、`in/not in`（子串或列表成员）、
  `and/or/not`、括号；布尔字面量 `true` / `false`（同名变量优先）；比较类型敏感（`3 == "3"` 为假）。
- 例外：echo/日志/assert 的**消息部分**是自由文本，不用加引号，`${}` 插值照常。
- 嵌套执行：`run 子脚本.hb 参数…`——同进程执行另一个 `.hb` 脚本；参数按类型系统取值
  （`run lib/login.hb "张三" 3`），子脚本用 `${1}`/`${2}`…（位置参数）、`${argc}`（个数）、
  `${argv}`（列表，可 `for a in argv:`）取用；子脚本**变量隔离**（互不可见、互不影响），
  日志门槛与失败计数全局共享；相对路径相对**调用脚本所在目录**解析；嵌套上限 16 层防循环调用。
- 判存在：`let ok = exists "<定位符>" [超时秒数]`——定位符与 `find` 同规（DSL / `@n` 链 / `css=`），
  可 `${}` 插值；结果存成布尔变量，于是「元素不存在就调别的脚本」写起来就是
  `if not ok: run lib/login.hb`。省略秒数时用当前 `--timeout`，`exists "#x" 0` 只查一次（不等待）。
  命中时顺带把匹配结果缓存成 `@1`/`@2`…（顺序同 `find`），所以 `if ok: click @1` 直接可用；
  未命中不动原有引用（清引用是 `find`/`pick`/`open` 的事）。
  `find` 本身找不到只打「未找到」、不报错，所以判断存在性请用 `exists`。
- 默认遇错即停并报「第 N 行」（退出码 1）；`@1/@2` 引用、当前标签页在脚本内自然共享。
- 命令行显式给的 `--port` / `--timeout` 优先于 `#!` 头行（脚本可复用时不用改文件）。
  更复杂的逻辑（函数、文本处理、数据结构）请直接用 Python 调 happybrowser 库。

## 浏览器扩展：录制器（`extension/`）

Chrome 扩展，录下你在页面上的操作，生成能直接 `hb run` 的 `.hb` 脚本：点工具栏按钮（或 `Alt+Shift+R`）
开始 / 停止，侧边栏里看步骤、换定位符、抓取内容，保存成 `.hb`。

- **定位符**：`#id` / `@data-testid` / `@name` 优先，其次稳定的 class、`placeholder` / `aria-label`、标签文字；
  自动生成的 class（`css-1q2w3e`、`sc-…`）、状态类（`active`、`disabled`）、自动编号/生成式 id 不用
  （纯数字、`ui-id-3`、`ember342`，以及 `el-id-9964-9140`、`id-2024-01` 这类多段数字尾巴）。
- **父级锚点**：目标自己认不出来（一排相同的按钮）时，自动挑一个认得出的祖先当锚点：
  `find "@data-id=42"` → `click "@1 >> button && .del"`；实在没有特征的才退到 `find … --index n`。
  侧边栏里可以换成备选方案。
- **抓取内容**：`Alt+Shift+C` 点选元素，抓文本 / 属性 / HTML；「全部同类」生成 `find … --all` + `loop` 循环。
- **iframe**：iframe 里的操作生成 `find "<iframe>"` → `find "@1 >> …"` 链，同域 / 跨域都能回放。

```hb
# hb 录制脚本 · 示例站
open "https://example.com/"
find "#kw"  # 1. 输入 input#kw「搜索」 = "关键词"
input @1 "关键词"
press @1 "Enter"  # 2. 在 input#kw 上按 Enter
find "@data-id=42"  # 3. 点击 button「删除」
click "@1 >> button && .del"
find "tr && .row" --all  # 4. 抓取全部同类（12 项）：td「标题」
loop 12:
    text "@${i} >> td && .title"  # td「标题」
```

加载方式：`chrome://extensions` → 开发者模式 → 「加载已解压的扩展程序」→ 选 `extension/`。
详见 [`extension/README.md`](extension/README.md)；测试 `pytest tests/test_recorder.py`
（真实 Chromium：定位方案逐个用 hb 验证、录制后回放比对页面日志）。

## 安装与开发

```bash
pip install happybrowser   # PyPI（Python >= 3.9；运行依赖仅 websocket-client + requests）
```

开发：

```bash
uv sync                # 安装开发环境
uv run pytest          # 全套测试（含真实浏览器集成，自动端口 + headless）
uv run ruff check      # lint（fork 风格基线已配置忽略项）
```

状态：M1-M6 全部完成。迁移指南 `docs/migration.md`；设计 `docs/design.md`；
`hb shell` 手册 `docs/shell.md`。
编辑器：`.hb` 脚本的 Sublime Text 语法高亮见 `editors/sublime/hb.sublime-syntax`
（复制到 `Packages/User` 目录即生效）。

## License

本项目包含改造自 [DrissionPage](https://DrissionPage.cn)（© g1879）的源码，并遵循其许可：
**仅限个人学习与合法非盈利用途，商用需上游授权**。完整条款见 [LICENSE](LICENSE)。
