# 验收结果 · 纯 Python 季度采集

**新季度能够全程自动出稿。旧季的证据选择只能部分自动化。** 本次 43 项离线测试通过，断网重跑输出一致。未访问 Apple Music。

## 2021 年春季，未人工修正

[可搜索清单](reports/blind/2021-spring/index.html) · [去重歌曲 CSV](reports/blind/2021-spring/songs.csv) · [包含未署名记录的总表](reports/blind/2021-spring/season.csv) · [逐行盲测](reports/blind/2021-spring/holdout.csv)

用年份、季度启动。程序先[锁定代码及标准](data/blind/2021-spring/lock.json)，以日本播出日历和 Oto Atlas 生成 [169 条用途首稿](data/blind/2021-spring/draft.json)。之后读取 Anime Music Ranking 和 Anishima。运行过程没有使用 AI、旧季度的作品别名或人工裁定，也没有手动补曲。

| 对照标准 | 命中 | 占两张季表全部 203 行 |
|---|---:|---:|
| 作品、OP 或 ED、曲名匹配 | 160 | 78.8% |
| 再要求歌手署名匹配 | 146 | 71.9% |

分母包含跨季、重复和未定位条目。此数衡量首稿与两张表的一致程度，无法估算全季召回率或录音准确率。自动合并后，69 部作品有明确署名，得到 **172 首歌曲、185 条用途**，其中 49 条仅一处来源。另有 3 项缺歌手。共 726 行输入均有去向。[独立复算](reports/probe/2021-spring-check.json)

## 上轮人工查证的 59 条

[逐条对照](reports/probe/compare.csv)中，旧结论只用于最后比对。遇到多种信号时优先列出异名候选。

- 28 条有明确用途补证。其中 15 条程序自行定位，8 条使用上轮网址，5 条使用本次另找的网址。
- 9 条提示异名，与上轮涉及合并的 9 条逐条对应。没有自动改动录音版本。
- 4 条提示电视版、OVA 或插曲范围冲突。另有 18 条无法独立确认。

## 上轮仅有一个来源的 49 条

[复核明细](reports/probe/single.csv)中 21 条增加跨站用途资料，28 条仍为单源。10 条来自 [ABEMA 季度目录](https://times.abema.tv/articles/-/10088308)，逐集匹配了《超普通县千叶传说》的角色版和其他演唱版。4 条来自程序自行查找的百科，7 条依赖指定网址。只增加出处，曲目和顺序保持不变。

| 复核版 | 歌曲 | 原单源 | 现单源 |
|---|---:|---:|---:|
| [2024 冬](reports/probe/2024-winter/index.html) | 188 | 20 | 5 |
| [2025 冬](reports/probe/2025-winter/index.html) | 176 | 6 | 5 |
| [2022 夏](reports/probe/2022-summer/index.html) | 187 | 23 | 18 |

[待办](TODO.md) · [目标](GOAL.md) · [复验命令](docs/SOURCE_LIST.md) · [上轮验收](reports/probe/baseline/DONE.md)
