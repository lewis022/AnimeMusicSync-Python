# AnimeMusicSync · Mac 桌面预览版

适用于 Apple 芯片 Mac。本版可按季度收集动画歌曲资料、匹配 Apple Music 中国大陆目录、预览结果并导出 Excel。不会创建或修改歌单。Windows 独立版尚未验收。

## 开始使用

1. 打开磁盘映像，把 AnimeMusicSync 拖入“应用程序”。运行前请先核对随附的 SHA-256 和签名。此测试构建使用本地临时签名，未获 Apple Developer ID 签名或公证。macOS 可能阻止启动，请勿关闭系统安全保护。
2. 进入“账号管理”，用专用 Chrome 窗口登录已订阅 Apple Music 的国区账号。仅在苹果页面完成登录和双重认证。成功后窗口会关闭，程序会核对地区。在线匹配需要已安装 Google Chrome。打开报告和导出无需登录。
3. 进入“季度预览”，选择年份和 1、4、7、10 月，点击“生成季度预览”。首次查询可能需要十几分钟或更长时间。运行期间请保持程序打开，不要同时切换账号或开启多个副本。
4. 查看预选、未匹配和存疑的用途。点击“导出 Excel”保存。歌曲表按动画和用途排列，同一录音可能用于多个场景。概览单独统计去重录音数量。

## 数据和限制

- 公开资料取自 AniList、しょぼいカレンダー、Oto Atlas、Anime Music Ranking 和 Anime Song Info。2021 年春季附带人工核查过的公开别名、日期和发行资料。不同季度的覆盖可能差异很大。预选可能漏收或误选，未逐首试听。
- 仅访问国区目录。音乐登录适配器使用 applemusic-mcp 0.23.0。授权和专用 Chrome 会话留在本机的 `~/Library/Application Support/AnimeMusicSync/PY02`，本机文件权限保护不等于加密。关闭程序会保留授权。退出账号会移除本程序的本地用户授权和专用浏览会话。不会撤销其他网页播放器的授权。
- 公开来源缓存、国区目录缓存和季度报告保存在 `~/Library/Application Support/AnimeMusicSync/Seasons`。退出账号后保留。这些文件不要当作诊断包上传。需要协助时请只提供程序主动导出的脱敏诊断。
- 使用“打开季度报告”时选择包含 py03 和 py04 的季度目录。遇到限流或来源暂停，请先停止访问。确认服务恢复后，关闭程序并移走 Seasons/raw/STOP（如存在），再手动重试。需要重新收集时可先备份再移走 Seasons 文件夹。不要移动 PY02。
- 只读预览不保证整季完整。曾在开发环境用源码创建测试歌单，独立包回读成功。这个版本没有把写入、更新、移除或删除操作开放到桌面菜单。

## 从源码构建

开发者在本目录安装 uv 后运行 `uv run check.py` 和 `uv run packaging/build.py --release`。在 Mac 用 `.cache/py08/dist/AnimeMusicSync.app/Contents/MacOS/AnimeMusicSync --smoke` 检查窗口和账号菜单。离线测试不接入真实账号，工作区专属验收数据不随源码包分发。

项目使用 MIT 许可。依赖许可见应用包 Contents/Resources/licenses，Playwright 与 Node 附带的声明保留在原路径。GitHub Verified 标识适用于签名提交或标签，磁盘映像需另行核验文件签名。
