# happybrowser 需求索引（由 xm-mysql 用例转换得出）

> 旧 P0/P1/P2 已在当前工作区实现；后续开发统一从
> [development-plan.md](development-plan.md) 接手。下列三份文档保留作原始需求与实现背景。

这三份需求都来自把 `E:\Study\crawler\project\xm-mysql\` 的 DrissionPage 用例转成
`F:\Study\happybrowser\project\xm-mysql\` 下 `.hb` 脚本时的实测卡点。
每份文档都是**可直接开工**的：有 CLI 规格、实现位置（文件:行号）、测试要求、文档要求、验收清单。

| 文档 | 内容 | 优先级 | 解锁什么 |
|---|---|---|---|
| [req-p0-upload-and-zero-size-click.md](req-p0-upload-and-zero-size-click.md) | `hb upload` 子命令；点击前「零尺寸兜底」（`getAnimations().finish()` → 再不行 JS click） | **P0** | `txt_ana.hb` 从跑不通变可跑；图片题可上传；`lib/` 里 5 个 JS 兜底脚本能删一半 |
| [req-p1-capture-output-into-vars.md](req-p1-capture-output-into-vars.md) | `let x = js "…"` / `let n = count "…"` / `let t = newest_tab` | P1 | 预览/新建标签页能自己收尾；脚本能按页面状态分支；删掉「打 DOM 标记再回查」的绕法 |
| [req-p2-retry-and-drag.md](req-p2-retry-and-drag.md) | `click --expect/--retry`、`retry N:` 块、`hb drag` | P2 | 偶发点空不再整脚本 abort；答题端两个拖拽题型可补 |

建议顺序：**P0 → P1 → P2**（P0 会把 P2 的重试需求削掉一大半）。

## 验收基线（改完后用来回归）

```bat
hb run project/xm-mysql/project.hb        :: 当前已端到端通过，改动后必须仍然通过（约 6 分钟）
hb run project/xm-mysql/role.hb
hb run project/xm-mysql/account.hb
hb run project/xm-mysql/ticket.hb
```

现状与本轮已知差距见 `project/xm-mysql/README.md`（每个模块的状态表 + 「已知差距」章节）。
站点：`https://www.xm-mysql.bestcem.com`（登录后跳 `idy.xm-mysql.bestcem.com`）。