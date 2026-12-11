# happybrowser 后续开发计划（交接版）

> 用途：交给后续开发者 / AI 按阶段实施。
> 来源：xm-mysql Python 用例迁移为 `.hb` 后的实际卡点，以及对当前代码的静态核验。
> 本文是**后续计划**，不是完成报告。旧 P0/P1/P2 需求见 `docs/req-index.md`。
>
> 进度：A1 已完成（见文末「实施记录」）。其余编号尚未开始。

## 0. 交接摘要

下一阶段不要继续堆普通点击命令，重点解决：

1. **确定性**：可见性判定、失效引用、异步等待、失败现场。
2. **自定义组件**：虚拟列表扫描、自定义下拉/树、选择结果校验。
3. **CLI 能力暴露**：会话、监听、交互、下载。
4. **真实用例闭环**：account/ticket 必须保存、验证、清理，不能只做到“填了表单”。

默认从 **A1：统一可见性语义**开始（已完成），下一项是 **A2：stale `@n` 的重试契约**。
不要直接从 `select-tree` 开始：它依赖可靠可见性和虚拟列表能力，否则容易继续制造假成功。

### 推荐交付顺序

| 顺序 | 编号 | 任务 | 主要依赖 |
|---|---|---|---|
| 1 | A1 | 统一可见性语义，修复 `click --expect` 假成功（✅ 已完成） | 无 |
| 2 | A2 | 明确并实现 stale `@n` 的重试契约 | A1 可复用等待逻辑 |
| 3 | A3 | 脚本失败现场与 `--trace` | 无，可与 A1/A2 并行 |
| 4 | A4 | 同进程 listen/console CLI | 无；A3 可复用收集器 |
| 5 | B1 | 容器内虚拟列表 `scroll-until` | A1 |
| 6 | B2 | 通用自定义下拉/树选择 | A1、B1；建议有 A4 |
| 7 | B3 | account 完整闭环；ticket 分项闭环 | B2，但 ticket 不只有 B2 |
| 8 | C1 | upload 成功语义修复 + `--drop` | 无，可提前作为独立小任务 |
| 9 | C2 | cookies/storage/headers/UA/window-size CLI | 无 |
| 10 | D1 | hover/check/click 扩展/scroll/元素截图/save | A1 |
| 11 | D2 | 非点击下载等待与当前会话任务管理 | A4 的同进程设计经验 |
| 12 | E1 | pick 的 shadow DOM / iframe | 独立，较复杂 |
| 13 | E2 | 按组件类型扩展 xm-mysql 覆盖 | 前置组件能力按需提供 |

每个编号应独立提交、独立回归，不要一次性完成整份计划。

---

## 1. 当前基线（先读，避免重复开发）

### 1.1 已有能力

当前工作区已经存在旧 P0/P1/P2 的实现：

- `hb upload`、点击零尺寸兜底、`click --by-js`；
- `let x = js`、`let n = count`、`let t = newest_tab`；
- `click --expect/--retry`、`retry N:`、`hb drag`。

主要入口：

- `src/happybrowser/cli.py`
  - `_save_refs()` / `_revive_ref()` / `_resolve()`
  - `_wait_expect()` / `cmd_click()`
  - `_wait_selector()` / `cmd_wait()`
  - `cmd_upload()` / `cmd_download()` / `cmd_drag()`
  - `_build_parser()` / `_dispatch_stmt()`
- `src/happybrowser/_units/clicker.py`
  - `_ensure_clickable()` / `Clicker.left()` / `Clicker.to_upload()`
- `src/happybrowser/_units/actions.py`
  - `Actions.drag_in()`
- `src/happybrowser/_units/states.py`
  - `ElementStates.is_displayed` / `has_rect` / `is_clickable`
- `src/happybrowser/hbscript.py`
  - `Retry`、脚本 AST 与解析器。

本次核验运行过：

```bat
uv run pytest tests/test_cli_units.py tests/test_action_units.py tests/test_hbscript.py tests/test_hbscript_exec.py -q
```

结果：**189 passed**。这不是 xm-mysql 真实站点的端到端通过证明。

### 1.2 xm-mysql 状态

`project/xm-mysql/README.md` 列出了 9 个 Python 文件到 `.hb` 的映射：

- 6 个标记为跑通；
- `account.hb`、`ticket.hb` 为部分覆盖；
- `survey.hb` 为尽力版/启发式作答。

“一个文件对应一个 `.hb`”只表示文件级迁移，不表示行为完全等价。

完整用例的最低闭环应是：

```text
操作 → 保存/提交 → 页面或接口验证 → 查询结果验证 → 清理测试数据
```

不能只凭“命令没有抛错”判定成功。

### 1.3 工作区注意事项

- 当前仓库可能有尚未提交的旧 P0/P1/P2 与其他改动。开始工作前必须执行并阅读：

  ```bat
  git status --short
  git diff --stat
  git diff
  ```

- 不要覆盖、回滚或格式化无关改动。
- `docs/req-p0-*.md`、`req-p1-*.md`、`req-p2-*.md` 的头部仍可能写“待开发”，属于历史文档状态未收尾，不代表代码不存在。
- `dist/` 不应被默认当作最新实现；是否重新构建/发布由用户另行要求。
- 源 Python 用例中有些函数只是“尝试操作”，没有强断言。不能把旧 Python 文件未报错当作当前站点行为正确的基准。

---

## 2. 全阶段共同约束

### 2.1 架构约束

1. `src/happybrowser/` 不得出现 xm-mysql、Element Plus、具体 testid 等站点知识。
2. 通用算法放库/CLI；站点适配只放 `project/xm-mysql/lib/`。
3. 优先复用公开 Element/Tab API；确需 CDP 时集中封装，不把 CDP 细节散落到脚本。
4. 不改变既有命令的默认行为，除非该行为本身就是本计划要修复的假成功；此类变化必须写迁移说明和回归测试。
5. 不得通过文本/id 猜测并点击另一个“看起来相似”的元素来掩盖 stale。
6. 所有“成功”回执必须区分：
   - 事件已发送；
   - 组件已接受；
   - 页面已更新；
   - 服务端已完成。
   不要把前一种说成后一种。
7. 不用新增固定 `sleep` 代替条件等待。确需等待渲染帧时，必须有轮询条件与总超时。

### 2.2 测试约束

- 通用功能必须用本地 `data:`、`file://` 或测试 HTTP 服务做集成测试，不依赖 xm-mysql。
- 真实 xm-mysql 验收不是普通单元测试的替代品，也不是每次开发的默认前置条件。
- xm-mysql 会创建/修改/删除真实测试数据；未经用户明确要求，不主动跑完整站点用例。
- 新功能至少覆盖：正常路径、超时、隐藏/失效/异步变化、错误回执、原功能回归。
- CLI 参数测试、库单元测试、真实 Chromium 集成测试按现有测试风格分别添加。

### 2.3 AI/网页监听类命令的共同限制

Listener、Console、DownloadManager 的队列和回调都是**进程内状态**：

- 独立执行一次 `hb listen start` 后进程退出，监听不会留给下一条 `hb`。
- 独立执行 `hb console --tail` 不能天然读取从未收集过的历史 console。
- DownloadManager 也不是 Chrome 下载中心的历史数据库。

相关命令必须明确支持 `.hb` / `hb shell` 的同进程流程，并在帮助中说明限制，不能制造跨进程持久监听已存在的假象。

---

# A. 确定性与可观测性

## A1. 统一可见性语义，修复 `--expect` 假成功

**状态：✅ 已完成**。实现与测试证据见文末「实施记录 · A1」；后续编号不要重复实现。

### 问题

当前 `_wait_expect()` 只要 `_find_matches()` 返回元素就成功，隐藏弹窗也会命中。

同时，现有 `ElementStates.is_displayed` 主要检查元素自身样式，`has_rect` 也不等价于“宽高大于 0”。直接组合这两个属性仍不够可靠。

### 目标行为

```bat
hb click "#open" --expect "#dlg"                         & rem 默认要求 visible
hb click "#open" --expect "#dlg" --expect-state attached & rem 仅要求 DOM 匹配
```

建议同步修正 `wait selector --state visible`，让 wait/expect 共用同一套语义，而不是分别实现。

### 可见性定义

visible 至少要求：

1. 元素仍连接到文档；
2. 元素及影响它的祖先不因 `display:none` / `visibility:hidden` / `hidden` 等隐藏；
3. `getClientRects()` 非空；
4. 实际布局宽、高均大于 0；
5. 对 `opacity:0`、`content-visibility` 等给出一致且有测试的定义。

注意：

- **屏幕外不等于隐藏**，不要把 viewport 相交作为 visible 的必要条件；
- visible 不等于 clickable，被遮挡/禁用属于另一层状态；
- 多匹配时只要任意一个匹配满足状态即可；不要只检查第一个；
- 保留 `attached` 的纯 DOM 语义。

### 实现建议

- 优先抽一个共享的“元素是否满足 attached/visible”辅助函数，供 `_wait_expect()` 与 `_wait_selector()` 使用。
- 如修改库层 `is_displayed`，需评估对 clicker、既有脚本和性能的影响；不要无意改变普通 click 的零尺寸兜底路径。
- 等待必须使用一个总超时预算，避免每轮内部 find 再各等一次完整 timeout。

### 必测场景

- 元素自身 `display:none`；
- 父元素隐藏；
- 零宽/零高；
- 第一个匹配隐藏、第二个可见；
- 元素在视口外但有正常布局；
- attached 模式对隐藏元素成功、visible 模式失败；
- 第一次点击无效、第二次出现可见结果，`attempts` 正确；
- 超时后错误仍包含 expect、次数和 timeout。

### 验收

- 隐藏常驻 `#dlg` 不再让 `click --expect` 假成功；
- `wait selector` 与 expect 对同一元素给出一致结果；
- 现有 click/retry 测试全绿。

---

## A2. stale `@n` 的自动恢复与重试契约

### 问题

`cmd_click()` 虽会重新 `_resolve()`，但目标若仍是失效的 `@1`，重试没有新信息。

当前引用缓存只保存 backend id、iframe owners 和摘要，**没有可靠原始定位符**，无法天然“按定位源重找”。

### 先定义契约，再写代码

必须区分：

1. 普通定位符目标：可以重新查找；
2. 有安全、可重放来源的 `@n`：可以恢复；
3. 多匹配中的第 N 项、语义快照节点、仅 backend id 的引用：重找可能指向另一项，不得静默猜测；
4. 页面已导航/上下文已销毁：原目标是否仍有意义需要明确失败或交由外层 `retry` 块重建。

### 推荐实施范围

第一步只做安全子集：

- 给引用增加可选的来源元数据，而不是用 tag/id/text 临时拼选择器；
- 仅当来源能稳定、唯一地重放时自动恢复；
- 无来源或来源不唯一时，保留明确错误，并提示：

  ```hb
  retry 3:
      find '稳定定位符'
      click @1 --expect '结果'
  ```

- 普通 locator 目标在 stale/context-lost 时可按既有 retry 预算重查；
- 如果新增 `--retry-on-stale`，必须说明它是否允许索引定位、链式定位，不能只加参数而不定义语义。

### 必测场景

- 普通 locator 在点击前重渲染，重试后找到新节点；
- 唯一来源的 `@n` 重渲染后恢复；
- 多匹配第 N 项不会被悄悄换成另一项；
- `@1 >> child` 的根节点失效；
- 无来源旧状态文件仍可读，并给出可理解错误；
- expect 查找刷新 `@n` 缓存后，不破坏目标恢复信息；
- 重试次数、日志和最终原始错误符合约定。

### 验收

- stale 不再绕过 retry 直接 abort（限契约声明可恢复的情况）；
- 无法安全恢复时明确失败，绝不点击猜测目标；
- README 写清推荐写法和限制。

---

## A3. 失败现场与 `--trace`

### 目标

为 `.hb` / `hb -e` 提供失败现场，默认失败时保存，成功步骤不强制全部落盘：

```bat
hb run flow.hb --trace artifacts/run-001
```

建议目录至少包含：

```text
trace/
  run.json                 # 命令、退出码、起止时间、浏览器/页面信息
  console.jsonl            # 从脚本启动开始收集
  line_0001/
    command.txt
    error.txt
    page.url.txt
    screenshot.png         # 能获取时
    page.html              # 能获取时
```

具体结构可调整，但必须能按脚本行号定位。

### 实现要求

- console 必须在脚本开始时启动，失败后再 start 没意义；
- 保存现场是 best-effort，截图/HTML/console 失败不得覆盖原始错误；
- 保留原退出码、行号、失败计数和 `-c` 行为；
- 默认不保存网络响应 body、cookie、Authorization 等敏感内容；
- trace 路径、每个失败现场位置要在 stderr 明确输出；
- 浏览器断开时仍要保留 error/meta，不保证 screenshot/html 一定存在；
- 如增加 `--trace-all`，与仅失败保存分开定义，不默认产生大量文件。

### 必测场景

- 本地页面第 N 行点击失败，目录名/元数据能定位 N；
- JS 抛错、元素未找到、断言失败分别验证；
- 截图故意失败时原错误不被覆盖；
- `-c` 多行失败能分别归档；
- console 中有失败前产生的信息；
- 成功脚本行为及退出码不变。

---

## A4. 同进程 listen/console CLI

### 目标形态

建议采用有生命周期的命令，而不是一个看似能跨进程工作的 `hb listen`：

```hb
listen start "api/submit"
click "#submit"
listen wait --status 200 --timeout 10 --json
listen stop

console start
js "console.error('boom'); return true"
console tail 50
console stop
```

最终语法可小幅调整，但必须保持以下语义：

- start 先安装监听，再执行动作；
- wait 使用同一个 Tab/Listener 实例；
- stop/clear 的行为明确；
- console tail 只读已收集消息；
- 独立进程调用时，帮助中明确说明状态不会留给下一条命令。

### 输出要求

- JSON 使用稳定、可序列化的数据，不直接打印 Python 对象 repr；
- 默认限制 body/消息大小；
- 网络 body 和敏感头默认不输出，若提供 `--include-body` 必须明确风险；
- `listen wait --status` 要在总超时内过滤目标包，不是只检查队首一个包后就失败；
- timeout 返回统一中文错误和退出码 1。

### 必测场景

- 同一 `.hb` 中 start → click/fetch → wait 成功；
- status 不匹配直到超时；
- 目标包前存在其他包；
- console start 前/后的消息边界；
- tail N、stop、clear；
- 页面导航后的监听行为有定义；
- 页面级 `tab.listen` 可用；不要依赖已知有 Chrome 限制的 browser.listen 路径。

---

# B. 虚拟列表与自定义组件

## B1. 容器内 `scroll-until`

### 目标

通用能力不是“对页面一直滚”，而是：

> 在指定滚动容器内反复查找目标；未渲染时滚动并等待列表刷新，直到目标出现、无法继续滚动或超时。

建议形式：

```bat
hb scroll-until "#list-viewport" 'text="目标"' --step 400
```

成功后保存目标为 `@1`。可增加方向/最大滚动次数，但timeout与无进展检测必须存在。

### 实现要求

- 第一次先查，不无条件滚动；
- 每轮使用 A1 的 visible 语义；
- 每轮共享剩余 timeout；
- 等待异步列表刷新，不采用固定长 sleep；
- 检测 scrollTop/scrollHeight 是否还有进展；
- 容器本身失效时明确报错；
- 不假设目标已经存在于 DOM；
- 默认只在容器内查找，避免命中其它隐藏弹层；
- 是否自动回滚到原位置要有定义，默认不建议隐式回滚。

### 必测场景

做一个真正只渲染窗口项的本地虚拟列表，而不是把所有 `li` 都放进 DOM：

- 目标初始可见；
- 滚动数次后渲染；
- 滚动触发异步刷新；
- 目标不存在；
- 到底仍不存在；
- 列表重渲染导致旧引用失效；
- 同名项/隐藏同名项；
- 超时与最大次数不会死循环。

---

## B2. 通用自定义下拉/树选择

### 定位目标

本任务交付的是**可配置、可验证的组件操作原语**，不是承诺无需配置即可识别所有网站组件。

可先提供树选择，再复用底层策略到自定义 option 列表：

```text
select-tree <trigger> <节点文本>
  [--popup LOCATOR] [--item LOCATOR]
  [--search-input LOCATOR --search-text TEXT]
  [--container LOCATOR]
  [--commit auto|click|keyboard]
  [--expect LOCATOR]
```

参数名可调整，但要区分 trigger、popup、item、search input、scroll container，不能全用一个 target 猜。

### 通用策略

1. 真实点击或按键展开 trigger；
2. 等待指定 popup，默认要求 visible；
3. 可选输入过滤词，并等待候选集发生刷新；
4. 只考虑可见、未禁用项；
5. 已渲染项中精确匹配优先，再考虑明确的包含匹配；
6. 未出现时调用 B1，在容器内滚动查找；
7. 树节点需要展开时，展开状态和匹配路径必须有明确策略；
8. 使用真实 mouse click 或 ArrowDown/Enter/Space 提交；
9. 用 `--expect`、公开状态或明确的结果读取器验证组件已接受；
10. 失败保留 A3 现场，不用 JS `click()` 静默伪装成功。

### 不应该做的事

- 不在核心代码写 `.group-tree-select`、`.el-select` 等站点类名；
- 不把原生 `select` 与任意 div 组件混成无法预测的一条路径；
- 不默认假定组件内部值就是 `input.value`；
- 不只验证弹层关闭，弹层关闭不代表值已提交；
- 不以“派发 click 没有异常”作为选择成功。

### 本地组件测试矩阵

至少建立：

- 普通自定义 option 列表；
- 虚拟 option 列表；
- 可搜索、异步过滤列表；
- 单层树；
- 需要展开的树；
- 键盘提交和鼠标提交；
- JS click 只触发外观、不写组件状态的反例；
- 选择后 trigger 文本/公开 value/ARIA 状态变化；
- 重渲染与超时。

---

## B3. account / ticket 真实闭环

### account 验收

`project/xm-mysql/account.hb` 只有满足以下条件才能从“部分”改为“完整”：

1. 清理残留账号；
2. 新增账号并填写所有必填字段；
3. 绑定组织、选择角色；
4. 点击保存；
5. 等待保存成功，而非固定 sleep；
6. 搜索并断言账号存在，必要时检查组织/角色；
7. 删除测试账号并验证清理；
8. 删除“跳过绑定组织/不保存”的 warn；
9. 失败时有 trace 可诊断。

站点适配可放 `project/xm-mysql/lib/`，核心仍保持通用。

### ticket 必须拆成独立验收项

不要因为 account 的树选择成功，就把 ticket 标为完成。

分别验证：

- [ ] 工单处理人选择并保存；
- [ ] 创建后列表/详情能查到处理人；
- [ ] 规则执行条件添加并保存；
- [ ] 规则执行任务抽屉完成并保存；
- [ ] 流程开启并确认；
- [ ] 规则状态/列表/详情验证；
- [ ] 测试工单和规则清理。

这些步骤可能分别需要组合选择器、条件编辑器、抽屉嵌套和流程状态等待。每完成一项只勾一项。

### Python 基线要求

- 可以阅读源 Python 了解流程，但不能照搬其弱断言。
- 若旧 Python 与当前页面结构不一致，以当前真实 DOM 和实际手工流程为准。
- 未经用户要求，不直接执行真实站点全流程。

---

# C. 上传与会话 CLI

## C1. upload 成功语义 + 拖拽上传

### 先修现有假成功

`Clicker.to_upload()` 当前没有检查 `wait.upload_paths_inputted()` 的布尔结果。需要先保证：

- chooser 未被消费、等待超时 → 上传命令失败；
- 文件选择框拦截状态被清理；
- 失败后下一次普通 click 不被误拦截；
- 回执不再把“点击过上传区域”直接说成“文件已上传”。

### 再增加 drop

```bat
hb upload "#dropzone" a.xlsx --drop
```

实现可复用 `Actions.drag_in(files=...)`，但需验证并必要时补全 dragEnter/dragOver/drop 序列。

要求：

- `--drop` 与 `--by-js` 的互斥/组合关系明确；
- 文件路径校验沿用现有 CLI；
- 本地测试组件真正从 drop 事件读取文件；
- 没有 drop 监听时不得报告服务端上传成功；
- 人读回执优先写“已投放文件/已发送 drop”，服务端完成由后续 expect/listen 验证；
- 可结合 `click --expect` 的思路提供上传后置条件，但不要默认发明通用“上传完成”规则。

必测：单文件、多文件、无监听、事件异常、超时、drop 后组件收到正确文件名、上传后普通点击正常。

---

## C2. cookies/storage/headers/UA/window-size

库层已有，可按小步分别暴露：

```text
hb cookies [--json]
hb cookies --set name=value [--domain ...]
hb storage local|session [--set k=v] [--get k]
hb headers '<json>'
hb ua '<User-Agent>'
hb window-size 1440x900
```

### 特别说明：viewport

`tab.set.window.size()` 是窗口尺寸，不等于 `Emulation.setDeviceMetricsOverride` 的页面 viewport/设备模拟。

因此：

- `window-size` 可以直接包装已有能力；
- 若要 `hb viewport 1440x900`，需单独实现设备指标覆盖、持久作用域、清除/恢复和 headless 测试；
- 不要把 window-size 改名 viewport 后宣称等价。

### 测试与安全

- cookie domain/path/expires、当前 URL 推导；
- local/session 隔离；
- headers 与 UA 在请求/navigator 中实际生效；
- JSON 输出可解析；
- trace/log 不主动回显敏感 cookie/header；
- 新启动与接管浏览器时的作用域写清楚。

---

# D. 交互与下载补齐

## D1. 常用交互 CLI

可分批实现：

```text
hb hover '@1'
hb check '@1'
hb uncheck '@1'
hb click '@1' --right
hb click '@1' --middle
hb click '@1' --at 10,20
hb click '@1' --count 2
hb scroll down 500
hb scroll to '#bottom'
hb shot out.png --element '@1'
hb save page.pdf --type pdf
```

### 兼容性要求

- 当前 `shot` 第一个位置参数是文件路径，不能直接把 `hb shot '@1'` 改解释成元素截图；建议使用显式 `--element`。
- `middle()` 库默认可能等待新 tab，CLI 必须定义是否等待，避免普通中键点击误报。
- `--right/--middle/--by-js/--at/--count` 的互斥组合要有参数测试。
- check/uncheck 要验证最终状态，不只发事件。
- scroll 要支持元素容器与页面的明确区别。
- save 按扩展名推断与 `--type` 冲突时明确报错。

---

## D2. 非点击下载与当前会话任务

保留现有：

```text
hb download <target>
```

建议另设管理命令，避免与 target 为 `wait/list` 的歧义：

```text
hb downloads wait
hb downloads done
hb downloads list
```

语义：

- wait 必须先武装，再在同进程触发下载；
- done 等当前会话活动任务结束；
- list 只列当前 DownloadManager 知道的任务，不是 Chrome 历史下载中心；
- 独立进程退出后的任务队列不假装仍存在；
- timeout/cancel/file-exists 行为沿用并明确输出。

测试：自动下载、非点击触发、多个任务、完成/取消/超时、重名策略、进程内 list/done。

---

# E. picker 与覆盖扩展

## E1. pick 的 shadow DOM / iframe

当前限制已在 `picker.py` 和 README 明确记录，并已有部分提示。按风险分两步：

### 第一步：诊断完善

- 能识别事件路径经过 shadow root；
- 能识别目标位于 iframe；
- 给出“先在 host/frame 内操作”的可执行提示；
- 无法生成定位符时不得输出未经验证的 CSS。

### 第二步：真实支持

- open shadow root：需要显式 host → shadow 作用域链，不能用普通 CSS 假装穿透；
- closed shadow root 不承诺支持；
- iframe：同域与 OOPIF 分别设计，OOPIF 不能只靠 `contentDocument`；
- 生成的定位链必须重新用 hb 查找验证；
- `@n` 引用要保留完整 owners/host 链；
- 页面跳转、嵌套 frame、frame 重渲染均需测试。

这项工作量较大，不应和自定义组件阶段混在一个提交。

---

## E2. 按组件类型扩展 xm-mysql 覆盖

不要只按页面逐个堆脚本。建议顺序：

1. 自定义树/下拉；
2. 虚拟列表；
3. 拖拽/滑块；
4. 富文本/文件上传；
5. 弹窗/抽屉嵌套；
6. iframe/shadow DOM（若实际模块使用）。

每类先建立本地通用 fixture，再迁移真实模块。候选模块包括联系人、小程序、开放平台、模板库、工单记录及更多项目/问卷配置项；实际优先级由用户按业务价值指定。

每新增真实模块都必须记录：

- 覆盖了哪些源用例；
- 哪些步骤只是启发式操作；
- 保存/接口/列表断言是什么；
- 清理策略是什么；
- 尚未覆盖哪些组件；
- 是否真实运行过，不能只写“理论支持”。

---

## 3. 文档与发布收尾

每完成一个编号：

1. 更新 `README.md` 命令表和限制；
2. 若 shell/脚本可用，同步 `docs/shell.md`；
3. 库 API 变化同步 `docs/migration.md`；
4. 添加/更新测试；
5. 在本计划中标记完成，并写实际验证命令；
6. 若改变默认语义，写迁移说明；
7. 不把“代码已写”标成“xm-mysql 已跑通”。

发布不是默认任务。只有用户要求时才构建 `dist/`、 bump version 或执行发布流程。

---

## 4. 每次接手的标准流程

```bat
git status --short
git diff --stat
uv run pytest tests/test_cli_units.py tests/test_action_units.py tests/test_hbscript.py tests/test_hbscript_exec.py -q
```

然后：

1. 阅读本计划对应编号及相关源码/测试；
2. 只选一个小编号，确认不在当前未提交改动中重复实现；
3. 先补能复现问题的测试；
4. 实现最小通用能力；
5. 跑相关测试，再跑更大范围：

   ```bat
   uv run pytest tests/ -q
   uv run ruff check
   ```

6. 更新文档与计划状态；
7. 汇报变更、证据、未运行项和下一步。

### 默认下一项任务提示词（A2）

> 从 `docs/development-plan.md` 的 A2 开始（A1 已完成，先读文末「实施记录」避免重复实现）。
> 先读 `cmd_click()` / `_resolve()` / `_revive_ref()` / `_save_refs()` 与现有引用测试，写清「哪些来源可以安全重放」
> 的契约后再改代码：给引用增加可选来源元数据（不要用 tag/id/text 临时拼选择器），只在来源能稳定唯一重放时
> 才自动恢复；多匹配第 N 项、语义快照节点、只有 backend id 的旧引用必须明确失败，绝不点击猜测目标。
> 复用 A1 的 `_poll_matches()` / `_state_ok()` 等待逻辑，不要新增固定 sleep。完成后运行相关测试、全套 pytest
> 和 ruff，更新 README/docs 与本计划的实施记录，并报告未执行的真实站点验收。

---

## 5. 完成汇报模板

```text
任务编号：A1 / A2 / ...
变更文件：
- ...

行为变化：
- 修改前：
- 修改后：
- 默认行为是否变化：

测试证据：
- 命令：
- 结果：
- 新增测试场景：

真实 xm-mysql：
- 未运行 / 已运行（具体文件与结果）

仍有限制：
- ...

建议下一项：
- ...
```

不要用“应该可以”“理论上支持”替代测试证据。

---

## 6. 实施记录

### A1（✅ 已完成）

任务编号：A1 / 统一可见性语义，修复 `click --expect` 假成功

变更文件：
- `src/happybrowser/_units/states.py`：新增 `ElementStates.is_visible`（`_VISIBLE_JS`）与
  `ElementStates.is_attached`；`is_displayed` 保持原语义不动。
- `src/happybrowser/cli.py`：新增 `_state_ok()` / `_poll_matches()`；`_wait_expect()` 改为
  「命中且满足 state」并按总超时轮询；`_wait_selector()` 复用同一判定；`click` 新增
  `--expect-state attached|visible`（默认 visible），JSON 回执带 `expect_state`。
- `tests/test_visibility_units.py`（新增）：fake 元素单测，固定多匹配、总预算、错误透传。
- `tests/test_visibility_integration.py`（新增）：本地 HTTP 夹具 + 真实 Chromium + `hb.exe`。
- `README.md` / `docs/shell.md` / `docs/design.md` / `docs/migration.md`：命令与语义说明。

visible 判定（`_VISIBLE_JS`）：
1. 仍在文档里（`isConnected`）；
2. 自身及祖先没有 `display:none` / `opacity:0` / `content-visibility:hidden`
   （这三者作用于整棵子树，逐层向上查；跨 shadow root 时从 host 继续）；
3. 自身计算 `visibility` 不是 `hidden/collapse`（可继承、也可被子元素覆盖，所以只看自己）；
4. `getClientRects()` 非空且实际宽、高都 > 0；
5. 同源 iframe 递归检查宿主（跨域拿不到 `frameElement`，按可见处理）。
屏幕外不算隐藏。`attached` 只要求 `isConnected`。

行为变化：
- 修改前：`click --expect "#dlg"` 只要定位符能匹配到元素就成功，隐藏弹窗也算；`wait selector
  --state visible` 只看元素自身 style，祖先隐藏、零尺寸、`opacity:0` 都算可见。
- 修改后：默认要求真的可见；`visible/attached` 多匹配任意一个满足即可，`hidden` 要求全部
  匹配不可见（多匹配行为变严）；`wait selector` 与 `click --expect` 完全共用 `_state_ok()`。
- 默认行为是否变化：**是**，`click --expect` 默认从「匹配」收紧为 visible；需要旧语义时加
  `--expect-state attached`。已在 `docs/migration.md` 写迁移说明。
- `is_displayed` 未变 → clicker 零尺寸兜底（`_ensure_clickable`）路径不受影响。

测试证据：
- `uv run pytest tests/test_visibility_units.py tests/test_visibility_integration.py -q`
  → 26 passed
- `uv run pytest tests/ -q` → 809 passed
- `uv run ruff check <改动的 py 文件>` → All checks passed（全仓仍有 1 个既存问题：
  `src/happybrowser/_core/browser.py:390` PLW1510，非本次引入，未改动无关代码）
- 新增测试场景：
  - 自身 `display:none`、祖先 `display:none`、`visibility:hidden`（含子元素 `visibility:visible`
    反例）、零宽/零高、自身与祖先 `opacity:0`、祖先 `content-visibility:hidden`、屏幕外正常布局、
    第一个匹配隐藏第二个可见；
  - `--expect-state attached` 对隐藏/零尺寸/`content-visibility` 子树成功，默认 visible 失败；
  - `--retry` 后 JSON `attempts == 2`；重试耗尽时 stderr 含 expect、`state=`、`clicked N 次`、`timeout=`；
  - `wait selector` 的 visible/attached/hidden/detached 与 expect 结果一致，hidden 会等状态变化；
  - 库层：`is_visible`/`is_attached` 在 `ElementLostError` 时返回 False，`is_displayed` 语义未变。

真实 xm-mysql：**未运行**（本次全部用本地 `data:`/本地 HTTP 夹具验证，未触碰真实站点数据）。

仍有限制：
- visible 不检查是否被遮挡、`pointer-events:none`、disabled —— 那是 clickable 层（`is_clickable`）。
- 跨域 iframe 宿主隐藏无法从 frame 内判定（`frameElement` 为 null），按可见处理；
  需要时在父页面先 `wait selector <iframe>` 断言宿主。
- `opacity:0` 判为不可见是明确选择（与 Playwright 默认不同，但与截图/人眼一致）。
- 祖先 `content-visibility:auto` 的跳过子树靠 `getClientRects()`/尺寸间接判定，未读取 skipped 状态。
- 每次状态判定一次 JS 往返；等待循环内对全部匹配依次判定（短探针 0.1s 一轮），匹配数很大时
  成本是 O(匹配数 × 轮数)，后续可加“只查前 N 个可见候选”的开关。
- `@n` 的 stale 恢复属于 A2，未在本次实现。

建议下一项：
- A2（stale `@n` 重试契约），可复用 `_poll_matches()` / `_state_ok()` 的等待与判定逻辑。
