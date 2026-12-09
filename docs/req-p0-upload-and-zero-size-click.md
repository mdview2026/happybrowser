# P0 开发需求：`hb upload` 子命令 + 零尺寸元素点击兜底

> 状态：待开发　｜　优先级：P0（最高）　｜　依赖：无
> 来源：`F:\Study\happybrowser\project\xm-mysql\`（Python 自动化用例转 `.hb`）落地时暴露的两个硬缺口
> 落地后收益：`project/xm-mysql/txt_ana.hb` 从「跑不通」变「可跑」；`project.hb` 的图片选择题可上传；
> `lib/` 下 5 个纯 JS 兜底脚本可以删掉一半，脚本可读性明显提升

---

## 0. 开发前必读

- `README.md` 的「`.hb` 脚本」「任务空间」「AI 观察与显式等待」三节
- `docs/shell.md`（shell 与脚本共用同一套子命令）
- `src/happybrowser/cli.py`（子命令表在 `build_parser()`，约 2280 行起）
- 跑测试：`uv run pytest tests/test_cli_units.py tests/test_action_units.py -q`

约定（全仓库一致，请照抄风格）：

- 子命令都要 `parents=[common]`（这样 `--json` / `--timeout` 放前放后都行）；
- 输出走 `_out(ctx, obj, text)`：`--json` 给结构化 dict，否则给人读的一行中文；
- 失败走 `_fail('中文原因')`，不要 `raise RuntimeError`；
- **库里不写站点相关的逻辑**（不出现 Element UI 的类名、testid 等），只做通用能力。

---

## 1. 背景：为什么需要（真实证据）

### 1.1 上传：`.hb` 完全做不到

`project/xm-mysql/txt_ana.hb`（对应 Python `test_06_txt_ana.py`）两步都要「上传本地文件」：

| 步骤 | 需要上传的文件 |
|---|---|
| 建数据源 | `project/xm-mysql/input/测试_餐饮点评数据.xlsx` |
| 建模型（批量上传关键词） | `project/xm-mysql/input/文本分析模型话题关键词导入模板.xlsx` |

DrissionPage 侧一行就够：`ele.click.to_upload(path)`。happybrowser **库里已经实现了**这套
（`_units/clicker.py:181 to_upload()` → `_units/setter.py:179 upload_files()` →
`_pages/base.py:214 _onFileChooserOpened()` 拦截 `Page.fileChooserOpened`），
但**命令行没有暴露**，`.hb` 里因此无解：浏览器侧 JS 也不能给 `input[type=file]` 赋值。
目前只能在脚本里写 `error 需要上传 …`，整条用例卡死。

### 1.2 零尺寸元素：真实鼠标 100% 点空

这套站点的 Element Plus popper 经常卡在入场动画首帧：

```
popper.className = "el-popper ... el-zoom-in-top-enter-from el-zoom-in-top-enter-active"
getComputedStyle(popper).opacity = 0
li.getBoundingClientRect().height = 0      ← 关键：几何尺寸为 0
```

现象：`hb click '<下拉项>'` 回执「已点击」，但页面毫无反应（鼠标点在 0 高度盒子的边界上）。
这不是偶发——只要 popper 处于该状态就必然失败。当前用的是「JS 摘掉 `el-zoom-in-*-enter-*` 类再点」
这种站点专用 hack，分别写在 `lib/menu.hb`、`lib/menu_mark.hb`、`lib/card_menu.hb`、
`lib/select.hb`、`lib/mark.hb` 里，既不好读也不好维护。

> 注意：**不能简单改成 JS click**。`el-select` 的选项必须收到真实鼠标事件才会把值写回表单，
> 纯 JS `click()` 会「看起来选中了但表单还是空的」（已在 `project/xm-mysql/account.hb` 上验证）。
> 所以正确顺序是：先让元素**恢复真实几何**（完成动画），再走真实鼠标；实在不行再退化成 JS click。

---

## 2. 需求 A：新增 `hb upload` 子命令

### 2.1 CLI 规格

```bat
hb upload <target> <file> [<file> ...] [--by-js] [--json]
```

| 参数 | 说明 |
|---|---|
| `target` | 定位符或 `@n`（同 click）。可以是 `input[type=file]`，也可以是「点了会弹出文件选择框」的区域（例：`#uploader`） |
| `file...` | 一个或多个本地文件路径（**相对当前工作目录**解析；`~` 要展开；多文件用于允许传多个的控件） |
| `--by-js` | 用 JS 触发点击（对应 `click.to_upload(by_js=True)`）。默认真实鼠标 |
| `--timeout` | 沿用全局 `--timeout`：等待文件输入框就绪的时间 |

回执：

```json
{"upload": "#uploader", "files": ["F:\\...\\测试_餐饮点评数据.xlsx"]}
```

人读：`已上传 → F:\...\测试_餐饮点评数据.xlsx`

### 2.2 实现指引

1. `cli.py` `build_parser()` 里，紧挨着 `download` 注册（约 2388 行）：

```python
p = sub.add_parser('upload', help='上传文件：给「文件输入框」或「点击后弹选择框的区域」塞入文件',
                   parents=[common])
p.add_argument('target', help='定位符或 @n 引用（input[type=file] 或点击区域）')
p.add_argument('files', nargs='+', help='一个或多个本地文件路径')
p.add_argument('--by-js', action='store_true', help='用 JS 触发点击（默认真实鼠标）')
p.set_defaults(fn=cmd_upload)
```

2. 实现函数（照 `cmd_download` 的结构写，`cli.py:962` 附近）：

```python
def cmd_upload(ctx, a):
    ele = _resolve(ctx, a.target, 'upload')
    paths = []
    for f in a.files:
        p = Path(f).expanduser()
        if not p.is_file():
            _fail(f'文件不存在：{p}')
        paths.append(str(p.resolve()))
    try:
        ele.click.to_upload(paths, by_js=a.by_js)
    except BaseError as e:                 # 比如页面上根本没有 file input
        _fail(f'上传失败：{e}（目标不是文件输入框？可试试 --by-js）')
    _out(ctx, {'upload': a.target, 'files': paths},
         '已上传 → ' + '、'.join(paths))
```

3. 边界与报错文案（统一中文）：

| 情况 | 文案 |
|---|---|
| 文件不存在 | `文件不存在：<绝对路径>` |
| 目标不是 file input、也没有文件选择框 | `上传失败：<库错误原文>（目标不是文件输入框？可试试 --by-js）` |
| 路径是目录 | 同上「文件不存在」（`is_file()` 已挡） |

4. 已知限制写进 `hb help upload`：一次可以传多个文件，但**只对允许 `multiple` 的控件有效**；
   远端/虚拟机里的浏览器（CDP 在别的机器上）传的是**本机**路径，需要在文档里点明。

### 2.3 `.hb` 里的用法（落地后要改的调用点）

```hb
# txt_ana.hb：建数据源
click 'text*="创建数据源"'
sleep 2
```js
// 新版页面是 cascader，选「上传本地文件」
const node = [...document.querySelectorAll('.el-cascader-node')].find(n => n.textContent.trim() === '上传本地文件');
if (!node) throw new Error('没有「上传本地文件」入口');
node.click();
return 'ok';
```
sleep 2
upload '#uploader' "input/测试_餐饮点评数据.xlsx"     ← 新增
click 'text*="下一步"'
```

```hb
# project.hb / lib/project_edit.hb：图片选择题上传 3 张图
upload 'css=.upload-wrapper' "static/img/1.png" "static/img/2.png" "static/img/3.png"
```

---

## 3. 需求 B：点击前的「零尺寸兜底」（通用，不含站点知识）

### 3.1 行为规格（对 `click` / `download` 生效，其它命令复用同一段逻辑）

点目标之前：

1. 取视口坐标矩形（现有逻辑：`scroll.to_see()` → `rect.viewport_corners`）。
2. **若宽或高 ≤ 0**：
   a. 在页面里对目标执行
      `this.getAnimations({subtree: true}).forEach(a => { try { a.finish() } catch (e) {} })`，
      等 50~100ms，重新量矩形；
   b. 矩形恢复（宽高 > 0）→ 照旧走真实鼠标点击；
   c. 仍然 0 → 退化成 JS click（等价 `by_js=True`），并在回执里标注。
3. `--json` 回执加一个可选字段：`"fallback": "finish-animations" | "js-click"`（没兜底时不出现）。
4. 人读回执追加一行提示，例如：
   `已点击 @1（目标尺寸为 0，已先结束动画）`
   `已点击 @1（目标尺寸为 0，已改用 JS 点击）`

`getAnimations()` 是标准 Web Animations API，**通用**，不涉及任何站点类名；
它能把「卡在首帧的 CSS transition」直接推到终态，正好治本。

### 3.2 实现指引

- 位置：`src/happybrowser/_units/clicker.py` 的 `left()`（26 行起），在拿到 `rect` 之后、
  `_click(x, y)` 之前插入兜底；抽成模块内小函数 `_ensure_clickable(ele, rect) -> (rect, fallback)`，
  供 `to_download()` 等复用。
- 注意 `rect` 目前从 `self._ele.rect.viewport_corners` 拿，格式 `(x1, y1, x2, y2)`；
  判断用 `x2 - x1 <= 0 or y2 - y1 <= 0`。
- 顺手把 `--by-js` 暴露到 `hb click`（现在只有库层有）：`p.add_argument('--by-js', ...)`，
  透传 `ele.click(by_js=True)`；调试时能手动验证「真实鼠标 vs JS」。
- `press` 不受影响（走焦点+键盘事件，不用坐标）；`select` 只对原生 `<select>` 生效。

### 3.3 不要做的事

- 不要在库里 `classList.remove('el-zoom-in-top-enter-from')` —— 那是站点/组件知识。
- 不要默认全部改 JS click：会破坏 `el-select` 这类需要真实鼠标事件写入表单的组件。

---

## 4. 测试要求

### 4.1 单元/回执测试（不需要浏览器就用现有 fake 结构）

- `tests/test_cli_units.py`：
  - `hb upload` 的 argparse：缺参数/未知参数报错；`--by-js` 生效；`--json` 回执字段；
  - 文件不存在时退出码 1，stderr 含 `文件不存在：`。
- `tests/test_action_units.py`（Clicker 层）：
  - 用 fake element 让 `left()` 量到 0 尺寸 → 断言 ①先尝试 finish 动画 ②仍 0 时走 JS 路径；
  - 正常尺寸时**不**触发任何 fallback（防止把正常点击也降级）。

### 4.2 集成测试（真实浏览器，放 `tests/test_action_integration.py`）

本地 `data:`/`file://` 页面即可，不要依赖外网站点：

1. 上传：页面放 `<input type="file" id="f">` + 一个 `#area`（点击弹选择框），
   `hb upload '#f' <tmpfile>` 后 `js "return document.querySelector('#f').files[0].name"` 断言文件名；
   `#area` 同理（覆盖 `Page.fileChooserOpened` 拦截路径）。
2. 零尺寸：页面放一个 `transform: scaleY(0)`（或 `height:0; overflow:hidden`）+ 点击回调改 `document.title` 的元素，
   断言兜底后回调确实被触发（这是本次需求的核心回归点）。

### 4.3 手工验收（真实站点，可选但建议）

```bat
hb run project/xm-mysql/txt_ana.hb        :: 上传两步能过，流程推进到「建分析项目」
hb run project/xm-mysql/project.hb        :: 图片选择题的上传步骤不再 warn
```

---

## 5. 文档要求

- `README.md` 命令表加两行：

```
hb upload "#f" a.xlsx b.xlsx          & rem 上传文件（input[type=file] 或点击区域；--by-js 用 JS 触发）
hb click "@1" --by-js                 & rem JS 点击（默认真实鼠标；目标尺寸为 0 时会自动兜底）
```

- `README.md` 的「`.hb` 脚本」段落里补一句：脚本里同样可以直接写 `upload`。
- `docs/shell.md` 若有子命令清单，同步补上。
- `docs/migration.md` 的「下载/上传」行从「click.to_download/to_upload」补一句「CLI 已有 `hb upload`」。

---

## 6. 验收标准（Definition of Done）

- [ ] `hb upload --help` 有中文帮助，含多文件与 `--by-js` 说明；
- [ ] 单文件、多文件、`input[type=file]`、点击区域（`#uploader` 这类）四种情况都通过；
- [ ] 文件不存在 → 退出码 1 + 中文报错，不抛 traceback；
- [ ] 零尺寸元素：`hb click` 能成功触发回调，回执里能看到 `fallback`；
- [ ] 正常元素点击行为**字节级不变**（无 fallback、无额外 JS 调用）；
- [ ] `uv run pytest tests/ -q` 全绿（含新增用例）；
- [ ] `.hb` 侧改动：`txt_ana.hb` 上传两步写实、`lib/project_edit.hb` 图片上传写实；
      并在 `project/xm-mysql/README.md` 的「已知差距」删掉第 1 条。

## 7. 风险 / 兼容

- `upload` 会影响 `Page.setInterceptFileChooserDialog` 的开启状态，**用完要保证**
  `setter.upload_files` 的 `_upload_list` 被清空（库里已有处理），否则后续点击可能被误拦截 —— 请在测试里覆盖「上传一次后再普通 click」。
- 零尺寸兜底会多一次 JS 调用（仅异常情况），对性能无影响；请务必加日志/回执字段，避免「悄悄降级」难以排查。
- 远端浏览器场景：路径是本机的，文档写清楚，不做额外处理。