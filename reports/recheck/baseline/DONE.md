# 已完成 · 季度歌曲清单

| 季度 | 已知歌手的作品数 | 去重歌曲 | OP/ED 用途 | 多源用途 | 待补歌手 |
|---|---:|---:|---:|---:|---:|
| [2024 冬](../../../reports/sources/2024-winter/index.html) | 83 | 186 | 204 | 152 | 4 |
| [2025 冬](../../../reports/sources/2025-winter/index.html) | 78 | 187 | 199 | 149 | 1 |

[2024 冬季度总表](../../../reports/sources/2024-winter/season.csv) · [去重歌曲](../../../reports/sources/2024-winter/songs.csv) · [结构化清单](../../../reports/sources/2024-winter/songs.json) · [验收记录](../../../reports/sources/2024-winter/acceptance.json)

**本轮结果**　独立采集、交叉核对、补漏和季度归属已经连通。2024 冬总表 208 行，204 条有歌手，其中 78 条来自三份当季歌曲表以外的资料。去重只按歌名与艺人组合，兼任 OP、ED 的保留两种用途。2024 冬 1,263 条、2025 冬 1,234 条输入全部能查到去向。覆盖仍有待核部分。

**自验**　22 项标准库测试通过。模拟空目录采集、断网重放、表格与网页行数、集号、同曲不同演唱、跨季归属均已检查。保留补充资料并拿掉 Oto Atlas 后，其他资料能对上 128 行中的 115 行。分母包含电影等排除项，不能据此估算整季完整率。

本轮没有访问音乐平台或修改其代码。[目标](GOAL.md) · [待办](TODO.md) · [实现与复验说明](docs/SOURCE_LIST.md)

## 之前的开发记录

### 单曲模拟通过

选用 BUMP OF CHICKEN 的《Sleep Walking Orchestra》，国区 ID 为 1719242915。Python 从本地缓存找到唯一录音，通过真实 MCP 标准输入输出连接启动独立服务。歌单和响应由本地 SQLite 模拟。

| 检查 | 结果 |
|---|---|
| 写前 → 模拟加入 → 回读 | 0 首 → 1 首 → ID 和顺序一致 |
| 重复调用 | 仅读回，仍为 1 首 |
| 超时、错序、限流 | 停止并保留记录，不重复提交 |
| 项目离线回归 | 51 项通过 |
| 单曲模拟期间的 Apple 请求、真实写入、费用 | 均为零 |

[模拟记录](../../../reports/python-one-song-demo.json) · [单曲代码](scripts/one_song.py) · [回归测试](scripts/test_one_song.py)

### 旧版季度预览

| 季度 | 当前候选 | 匹配用途 | 状态 |
|---|---:|---:|---|
| [2024 冬](../../../reports/python-2024-winter-partial.html) | 85 首 | 103 条 | 首稿严格命中 0/13，修正后 13/13 |
| [2025 冬](../../../reports/python-2025-winter-partial.html) | 20 首 | 24 条 | 158 部分集分页完成，无独立命中率 |

两份都是中途报告。2024 冬有 84 个 ISRC 与旧版 146 首候选相同，其中 74 首 ID 与时长也相同。先前复查的 91 首之后增加了分集补漏与角色翻唱筛查，当前 85 首尚未整批联网复验。复测用到[动画官网曲序](https://bangbravern.com/music?t=soundtrack)和[发行资料](data/python/2024-winter-releases.json)补正两首译名。小样本不能证明整季覆盖。

[目标](GOAL.md) · [待办](TODO.md)


