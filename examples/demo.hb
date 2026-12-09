#! hb --headless --timeout 5
# ============================================================
# demo.hb — .hb 脚本语言完整示例（测试 / 巡检风格）
#
# 运行：
#   hb run examples/demo.hb          遇错即停
#   hb run examples/demo.hb -c       失败也继续，结尾汇总失败条数
#   hb run examples/demo.hb --echo   逐行回显到 stderr（看执行到哪了）
# ============================================================

loglevel debug                        # 日志门槛降到 debug（默认 info）

# ---------- 1. 变量 ----------
let site = https://example.com       # 含 :// 的裸词不可能是变量名，自动当字符串
let want_title = "Example Domain"    # 字符串必须加引号
let rounds = 2                        # 数字类型：rounds 是 2，不是 "2"

info 开始巡检 ${site}                  # 命令参数里取变量用 ${name}

# ---------- 2. 浏览器子命令：每行 = 一条 hb 子命令 ----------
open ${site}
find "p"                              # 找不到会打「未找到」（不中断，但引用为空）
hl @1                                 # 高亮确认找到的是它（@1 引用）
text @1                               # 读文本，结果走 stdout
nohl @1                               # 取消高亮
js "return document.title"           # 单行 JS：引号包裹（短探针够用）

# ---------- 2b. ```js 围栏块：多行 JS 原文，不用跟引号较劲 ----------
# 块内不分词、不插值：# ' " ${} 全部照 JS 原样写；.hb 变量以 hb 对象注入（hb.kw / hb['1']）
```js
const p = document.querySelector('p');   // # 不是 .hb 注释
if (!p) throw new Error('没找到 <p>');   // throw 即本行失败（报「块内第 N 行」）
const title = document.title;
return `${title} / ${p.textContent.trim()}`;   // ${} 是 JS 模板串，.hb 不插值
```

# ---------- 3. 断言：不成立 → 打 [ASSERT]、记一次失败、继续跑 ----------
# 表达式里：裸标识符 = 变量（未定义会报错）；字符串字面量加引号；数字直接写
assert want_title == "Example Domain" 标题不符合预期
assert "example" in site 站点地址异常                   # in / not in 是子串判断
assert rounds > 0 轮次应为正数                         # 类型敏感：3 ≠ "3"
# assert 1 == 2 取消注释试试：失败但不中断，最后退出码为 1

# ---------- 4. 分支：if / elif / else（冒号 + 缩进，同 Python） ----------
if rounds > 2:
    info 多轮巡检模式
elif rounds == 2:
    info 双轮巡检模式
else:
    warn 单轮巡检模式

if site == https://example.com: debug 冒号后同行内联也可以   # 含 :// 的裸词不可能是变量，自动当字符串

# ---------- 4b. 判断元素是否存在 ----------
# find 找不到只打「未找到」不报错，所以条件判断用 exists（定位符同 find）
let has_svg = exists "svg" 0          # 0 = 只查一次；省略秒数则用 --timeout
# 命中时 @1 就是它的结果：if has_svg: hl @1（未命中不动已有引用）
if not has_svg:
    debug 页面没有 svg，可以 run fallback.hb 之类的兜底脚本
else:
    info 页面有 svg

# ---------- 5. 循环 ----------
loop rounds:                          # 固定次数（次数也可以是变量），${i} 是 1 起的计数
    info 第 ${i} 轮复查
    find "p"
    assert i > 0

for sel in ["p", "svg"]:              # 遍历列表（Python 风格）
    info 检查元素 ${sel}
    find "${sel}"

for k in range(2):                    # range(N)：k 取 0..N-1
    debug range 轮次 ${k}

# ---------- 5b. retry 块：整块失败就从头重跑 ----------
# 中间失败不累计；次数用尽才记 1 次失败。这里用 JS 计数器模拟「第一次故意失败」。
retry 2:
    ```js
    window.__retryDemo = (window.__retryDemo || 0) + 1;
    if (window.__retryDemo < 2) throw new Error('演示：第一次故意失败');
    return '第二次成功';
    ```

# ---------- 6. 嵌套块 ----------
loop 2:
    for sel in ["p", "svg"]:
        if i == 1:
            debug 第 ${i} 轮只看一眼 ${sel}
        else:
            info 第 ${i} 轮复查 ${sel}
            find "${sel}"

# ---------- 7. 日志分级 + error 记失败 ----------
let role = "guest"
if not role == "admin":
    warn 当前是访客身份（仅巡检只读内容）
# error 这行取消注释会记一次失败（退出码 1），但脚本继续跑完

sleep 0.5
echo 巡检结束，全部通过
