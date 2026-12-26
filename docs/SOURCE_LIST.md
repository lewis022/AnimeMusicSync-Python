# 纯 Python 季度清单

本阶段只处理公开动画元数据。标准库入口为 [source_list.py](../scripts/source_list.py)。本次 2024 冬和 2025 冬已完成采集及导出，可在断网环境重放。目录 data/sources 仅含来源缓存和补证配置。输出位于 reports/sources/年份-季度。

## 复验方式

在项目根目录执行以下离线命令。季度号按冬、春、夏、秋依次为 1 至 4。

```sh
python3 -S scripts/source_list.py 2024 1
python3 -S scripts/source_list.py 2025 1
python3 -S scripts/source_accept.py
python3 -S -m unittest discover -s scripts -p test_source_list.py
```

新季度使用同一入口加 --collect。它按缺项采集并保存分页断点，遇到 429 停止。来源不足时保留空缺，不向其他音乐服务发出请求。下一季尚无资料时，半年番后半段不能视为已验。已有缓存不会自动刷新。

## 证据与边界

- 本次在线获取两季与相邻春季的 Oto Atlas、Anime Music Ranking、アニしま，结合しょぼいカレンダー节目表、AniList 和 MyAnimeList。复用项目内原始播出和署名缓存，另补特别篇。Jikan 连接超时，AnimeThemes 服务未返回可用数据，未作成功来源。
- 程序用作品标识、角色、歌名、集号归并证据。别名、人工核实的官方曲序与特别篇规则见各季 evidence.json。部分资料共享上游，来源数只说明有多份记录。作品名称前缀与同曲的自动映射仍可能误配。
- 有完整播出日期时按日本时间比对。缺少原始档期时，日历补表选择集号最高的频道作线索。长篇历史重播和特殊集数需要独立核验。常规半年番以 18–30 集、跨度 125–205 天初筛，已知分割番单独裁定。
- [季度总表](../reports/sources/2024-winter/season.csv)保留缺歌手的已知曲名。songs.json 保留多种用途和来源。works.csv 记录排查范围，exceptions.csv 记录跨季、待核与排除项。技术验收检查来源行、用途和表格，无法证明所有作品的每一集均已取证。
- [分集官网](https://4th.chofutsu.com/music/)补入 13 个 ED 标题。[《月光下的异世界之旅》第一集](https://tsukimichi.com/news/293/)和[第 20 集署名](https://myanimelist.net/anime/49889)按演唱拆分。[朝日电视台](https://www.tv-asahi.co.jp/doraemon/news/0589/)明确说明电影主題歌也用于电视版 ED，因此保留。

## 逐条复核与新季验收

最新交付在 reports/recheck，原始报告在 reports/sources。下列命令在项目根目录执行，不需要账户、音乐服务或第三方包。

```sh
python3 -S scripts/source_list.py 2022 3
python3 -S scripts/source_recheck.py
python3 -S scripts/source_recheck.py 2022-summer
python3 -S scripts/source_summary.py
python3 -S -m unittest discover -s scripts -p 'test_source*.py'
```

新季先运行 source_list.py YEAR Q --collect，再运行 source_recheck.py YEAR-season --collect。后者取分集注释与百科候选。资料缺失会保持待核。single-first.json 为首次复核清单，输入变化时停止以免套用旧条目。仅首次联网加 --collect。发生排期 429 时写 schedule-stop.json 并停止该来源，已有作品信息和其他资料仍可使用。主范围未齐时不出稿。

episode_switches、check_versions 和 ignore_reruns 为新季 evidence.json 中的选项。启用换位前应先用 source_recheck.notes(period) 生成 usage-notes.json。2022 夏使用这三个选项，旧季保留原输入。在日历分集注释中只取明确改作 ED 的记录，限对应作品、标题和范围。节目表按 Flag 的 0x08 排除重播。对调歌手与歌名须另两站一致，旧版异唱须有明确不相交集号。同一作品、同一标题也可能属于游戏、OVA 或别的角色版本，需另核。

review.json 保存人工取证、别名、移出及补入依据。data/sources/review 中的发行署名和管弦乐曲目资料经过选取。自动匹配仅使用已有证据，不能从作曲署名推导人声。新季 cold.json 保存未补人工别名和独立署名前的首稿。source_summary.py 按作品、用途、规范化歌名对照首稿，delta.csv 不衡量演唱版本差异。

## 无 AI 首测与旧季证据复查

项目根目录用标准库复验。

```sh
python3 -S scripts/source_blind.py 2021-spring
python3 -S scripts/source_benchmark.py
python3 -S -m unittest discover -s scripts -p 'test_source*.py'
```

第一条使用 data/blind 下单独的季度目录。全新季度首次运行需要网络，指定 YYYY-spring 等季度即可。源码指纹改变时拒绝覆盖旧版。按周从[日本节目日历](https://docs.cal.syoboi.jp/spec/db.php/)提取有效集号，排除[重播标志](https://docs.cal.syoboi.jp/spec/proginfo-flag/)，按播出月、节目分类和日历署名建表。范围不依赖原项目的 AniList、MAL 或人工别名。先写 draft.json，再取两张保留表。评分使用同一作品映射、用途和规范化全曲名，歌手另计。保留表内同一歌重复出现也分别计行。未定位作品不视为命中。blind.json 记录缺源，空或受限页不重新访问。

第二条专用于本次三季的基准对照。source_probe.py 从旧表读取目标字段和既有网页地址，source_directory.py 从预先选取的目录提取栏目、分集和署名，source_judge.py 选择证据，source_pairs.py 只对原始来源行做异名候选提示。source_benchmark.py 最后才拿旧判定核对。可加 --collect 获取尚未缓存的资料。域名受限后跳过同站后续任务。网址的选择和节目资料的可用性仍制约全自动判断。没有把人工网址归入自主发现。reports/probe/compare.csv 为互斥分类，prior.csv 为单独评估用途的中间表，异名与用途可能同时命中。新季盲测不调用这些旧表。
