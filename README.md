# AnimeMusicSync Python

使用 Python 标准库采集日本季度动画的片头曲和片尾曲，核对作品、演唱者、分集用途和季度归属，输出可搜索的 HTML 清单及 CSV、JSON 资料。独立运行，无需 Skill、AI 服务或音乐平台账号。

## 先看清单

| 季度 | 去重歌曲 | 用途 | 单源用途 |
|---|---:|---:|---:|
| [2021 春 · 自动首测](reports/blind/2021-spring/songs.csv) | 172 | 185 | 49 |
| [2022 夏](reports/probe/2022-summer/songs.csv) | 187 | 199 | 18 |
| [2024 冬](reports/probe/2024-winter/songs.csv) | 188 | 206 | 5 |
| [2025 冬](reports/probe/2025-winter/songs.csv) | 176 | 188 | 5 |

下载后用浏览器打开对应目录的 index.html，可搜索和筛选。2021 春的初稿与两张留作对照的季表有 160/203 行匹配作品、用途和歌名。其余三个季度含已选取的补充证据。所有季度仍有覆盖缺口。

## 本地复验

使用 Python 3.11 或更高版本，在项目根目录运行。已缓存样本可以离线复算。

```sh
python3 -S scripts/source_blind.py 2021-spring
python3 -S scripts/source_benchmark.py
python3 -S -m unittest discover -s scripts -p 'test_source*.py'
```

要采集新季度，将第一条命令中的参数改为年份与 winter、spring、summer 或 fall 组成的季度名。首次需要联网。结果位于 reports/blind 下对应的季度目录。遇到限流会停止访问该站。代码指纹变化时程序会保护已冻结的首测结果。

[验收记录](DONE.md) · [未解决问题](TODO.md) · [完整运行说明](docs/SOURCE_LIST.md) · [开发目标](GOAL.md)

## 资料与许可

代码采用 [MIT 许可](LICENSE)。data 和 reports 包含第三方公开元数据及来源链接，第三方资料的权利归相应权利人所有。仓库不包含音频、登录凭据或个人歌单。
