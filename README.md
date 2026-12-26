# AnimeMusicSync Python

输入季度，自动收集日本动画片头曲（OP）和片尾曲（ED），匹配 Apple Music 目录。确认一次后，程序把可确定的歌曲加入季度歌单，回读歌单，再生成可搜索的 HTML 核对表。

**[下载最新版本](https://github.com/lewis022/AnimeMusicSync-Python/releases/latest)** · [反馈问题](https://github.com/lewis022/AnimeMusicSync-Python/issues) · [MIT 许可](LICENSE)

## 同步到 Apple Music

准备 [Python 3.11 或更高版本](https://www.python.org/downloads/)、可使用云端资料库的 Apple Music 账号和网络连接。下载 Release 中的 `AnimeMusicSync-Python-v…zip`，完整解压，在能看到 `run.py` 的文件夹打开终端。

### 1. 首次安装和登录

**macOS**　在 Safari 登录自己的 Apple Music 网页版，按授权工具的提示操作。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/applemusic-mcp login
```

**Windows PowerShell**　使用 Chrome 完成授权。

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt "applemusic-mcp[browser]==0.23.0"
.venv\Scripts\applemusic-mcp.exe login --chrome
```

Linux 可使用 macOS 的命令路径，安装时追加 `"applemusic-mcp[browser]==0.23.0"` 并使用 `login --chrome`。登录工具的要求见 [applemusic-mcp](https://pypi.org/project/applemusic-mcp/0.23.0/)。只在自己的设备上授权，不要分享令牌或登录文件。

### 2. 每次只运行一条命令

| 系统 | 命令 |
| --- | --- |
| macOS / Linux | `.venv/bin/python run.py --apple` |
| Windows | `.venv\Scripts\python.exe run.py --apple` |

输入 `2021春` 后，程序先生成季度清单，再按账号所在地区检索。默认歌单名为 **2021 年春季动画 OP ED**。如果自己的歌单名不同，运行时加上 `--playlist "我的歌单名"`，注意填写完整名称。

- 同名歌单只有一个时，保留原曲目和顺序，仅追加缺少的目录 ID。没有同名歌单时会提示新建。重名冲突时停止。
- 预览会显示地区、歌单、曲目、专辑和目录 ID。请确认当前登录账号及目标，在终端输入 **YES** 提交本次清单。直接回车取消，非交互运行不会提交。
- 歌名与艺人必须匹配，并检查可播放标识、ISRC 和时长。只检查搜索结果前 25 条，短于 100 秒、疑似伴奏或多版本冲突的候选会跳过。自动匹配仍可能误判。

### 3. 查看导入结果

打开自动弹出的 **apple-music.html**。可按作品、歌手或状态筛选，点击目录 ID 核对录音。示例路径为 `reports/blind/2021-spring/apple-music.html`。

| 状态 | 含义 |
| --- | --- |
| 已回读核实 | 目标歌单中的目录 ID 和顺序与预期完全一致 |
| 已在歌单 / 重复匹配 | 已有的 ID 或本批重复项，无需再加入 |
| 多版待核 / 未找到可靠匹配 | 没有自动加入，请自行核对 |
| 待核实 | 未能确认最终结果，先检查 Apple Music，勿重复提交 |

如果 Apple Music 返回限流，请停止运行，稍后再试。写入超时或回读不一致时，程序保留本地操作记录。使用相同账号和歌单名再次运行会先核对上次操作，未确认前不会再次提交。不要删除用户主目录下的 `.animemusicsync` 或更换设备重发。该目录和 `reports` 可能包含个人歌单信息，请勿公开。

本版使用独立的本地 MCP 进程和 Apple Music 公开 API。已进行模拟歌单验收，真实账号写入和跨平台登录仍待验证。

## 只想生成歌曲清单

只需 Python 标准库，无需登录。使用 `--collect-only` 可明确关闭音乐服务。未安装同步组件时普通运行也会只生成清单。

1. 到上面的下载页，在 **Assets** 里下载名称以 `AnimeMusicSync-Python-v` 开头的 ZIP，完整解压。
2. 打开解压后的文件夹，找到 `run.py`。如果电脑还没有 Python，先从 [Python 官网](https://www.python.org/downloads/) 安装。
3. 在这个文件夹里打开终端，按系统选择一行命令。

| 系统 | 如何打开终端 | 运行命令 |
| --- | --- | --- |
| Windows 11 | 在文件夹空白处右键，选择“在终端中打开” | `py run.py --collect-only` |
| macOS | 在访达中右键点击解压后的文件夹，选择“服务”里的“新建位于文件夹位置的终端窗口” | `python3 run.py --collect-only` |
| Linux | 在文件夹里右键，选择“在终端中打开” | `python3 run.py --collect-only` |

4. 看到“想查哪一季？”后，输入 **2021春**，按回车。首次运行需要联网，可能要等几分钟。生成后会自动打开本地网页。
5. 在搜索框输入 `86`，试试切换 OP 和 ED。下面是这一季的结果示例。

| 作品 | 用途 | 歌名 | 演唱 |
| --- | --- | --- | --- |
| 86-エイティシックス- | OP | 3分29秒 | ヒトリエ |
| 86-エイティシックス- | ED | Avid | SawanoHiroyuki[nZk]:mizuki |

## 换一个季度

重新运行并输入年份和季节，例如 `2025冬`、`2024春`、`2022夏`、`2023秋`。冬、春、夏、秋分别从 1、4、7、10 月开始。

也可以直接在命令里指定季度。加上 `--open` 会打开结果网页，省略时只生成文件。Windows 用户将 `python3` 换成 `py`。

```sh
python3 run.py 2025-winter --collect-only --open
```

英文季节名依次为 `winter`、`spring`、`summer`、`fall`。

## 到哪里找结果

以 2021 春为例，打开 `reports/blind/2021-spring/`。下次看同一份清单，直接双击网页就行。

| 文件 | 适合做什么 |
| --- | --- |
| `index.html` | 搜索和筛选，点击来源编号核对原始资料 |
| `songs.csv` | 在 Excel 中查看去重后的歌曲 |
| `season.csv` | 按动画和集数查看用途，包含歌手待确认的曲目 |
| `exceptions.csv` | 查看缺项、跨季归属和未收录原因 |
| `songs.json` | 将歌曲清单交给其他程序处理 |

## 常见问题

**提示找不到 run.py？** 请先解压整个 ZIP，确认终端当前文件夹里能看到 `run.py` 和 `scripts`。Windows 若找不到 `py`，可以试试 `python run.py --collect-only`。

**为什么歌曲数比用途数少？** 同一首歌可能在不同集数分别用作 OP 和 ED。歌曲表按歌名和演唱组合去重，用途表分别保留。连续半年番通常归首播季。

**为什么会缺歌？** 程序交叉核对 Oto Atlas、日本节目日历、Anime Music Ranking 和アニしま。网站资料可能不全或共享来源。单一来源和待确认的记录需要进一步核实，正在播出的季度还可能新增歌曲。

**重新运行为什么没有更新？** 程序会复用 `data/blind/` 下的季度缓存。限流时会停止请求该站并保留状态，请勿连续重试。等来源恢复后，如需重新采集，可将发行包解压到新文件夹运行，原结果会保留。

代码采用 [MIT 许可](LICENSE)。第三方资料的权利归相应权利人所有。
