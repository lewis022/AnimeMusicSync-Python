# AnimeMusicSync · 桌面版

适用于 Apple 芯片 Mac 和 Windows x64 测试环境。本版可按季度收集动画歌曲资料、匹配 Apple Music 中国大陆目录、导出 Excel，并在你确认后创建不公开歌单。Windows 真实账号验收尚未完成。

## 开始使用

- **Windows x64 测试版**　从 GitHub Releases 的 Windows 预发布页下载 `AnimeMusicSync-Windows-x64.exe`，核对 SHA-256 后双击运行。首次启动需要解包，请稍候。无需安装 Python、Git 或 Excel。在线登录需要安装 Google Chrome。此文件没有 Windows Authenticode 签名，可能触发 SmartScreen 提示。请保留系统安全保护。
- **Mac**　打开磁盘映像，把 AnimeMusicSync 拖入“应用程序”。运行前请先核对随附的 SHA-256 和签名。此测试构建使用本地临时签名，未获 Apple Developer ID 签名或公证。macOS 可能阻止启动，请勿关闭系统安全保护。
1. 进入“账号管理”，用专用 Chrome 窗口登录已订阅 Apple Music 的国区账号。仅在苹果页面完成登录和双重认证。成功后窗口会关闭，程序会核对地区。在线匹配需要已安装 Google Chrome。打开报告和导出无需登录。
2. 进入“季度预览”，选择年份和 1、4、7、10 月，点击“生成季度预览”。首次查询可能需要十几分钟或更长时间。运行期间请保持程序打开，不要同时切换账号或开启多个副本。
3. 查看预选、未匹配和存疑的用途。点击“导出 Excel”保存。歌曲表按动画和用途排列，同一录音可能用于多个场景。概览单独统计去重录音数量。

4. 点击“创建 Apple Music 歌单…”。核对去重后的预选曲序、名称和位置。默认选择已有的 anime_song 文件夹，找不到时默认保存到资料库顶层。同名文件夹不供选择。点击“确认创建…”并在弹窗中同意后才会提交，无需先导出 Excel。
5. 等待程序核对名称、位置、公开状态及逐首曲序。结果不明时请保留原登录和原报告，使用原名称、原位置点击“只读核对”。不要换名重试。遇到同名歌单会停止，不会更新或删除任何现有歌单或资料库歌曲。

## 对比已有歌单并追加新歌

加载季度预览后点击“对比已有歌单…”，选择 Apple Music 中的目标，再点击“只读对比”。程序会核对国区目录和歌单曲序，按录音编号区分新增、同录音不同发行版本、疑似替换及仅原单有的歌曲。允许追加时，“追加位”显示保留原顺序并追加到末尾的位置，“新版”显示预览中的位置。仅原单有的曲目可能是手动添加的。重复录音、账号变化或目录缺失会停止对比。

仅允许追加纯新增曲目。原有录音须保持预览中的相对顺序，或与本机上次追加后核实的歌单及曲序完全一致。核对表中曲目、歌单名称和编号，再在弹窗中确认。程序会重新核对账号与曲序，只向目标歌单提交一次，随后逐首回读。不会替换、删除或重新排序。追加后再对比，如果曲目已齐，顺序和季度预览不同也无需操作。

若提示结果未核实，请等待同步，再选同一歌单点击“只读对比”。不要重新提交或换设备重试。遇到限流请先停止访问。

## Windows 新电脑验证

先登录并点击“检查本应用登录及国区文件夹”，关闭程序后再打开并重复检查。可选择季度生成预览、导出 Excel 并打开创建窗口查看曲序。验证至此可直接关闭窗口。只有明确同意最终弹窗才会新建歌单。不同电脑不共享本机提交记录，切勿重复创建已在其他电脑提交的歌单。

## 数据和限制

下文路径以 Mac 为例。Windows 将 `~/Library/Application Support/AnimeMusicSync` 替换为 `%LOCALAPPDATA%\AnimeMusicSync`。Windows 使用本应用专属的凭据管理器条目。凭据写入失败时，登录组件可能回退到本机 PY02 文件夹中的未加密文件。请保护本机账号及目录。

- 公开资料取自 AniList、しょぼいカレンダー、Oto Atlas、Anime Music Ranking 和 Anime Song Info。2021 年春季附带人工核查过的公开别名、日期和发行资料。不同季度的覆盖可能差异很大。预选可能漏收或误选，未逐首试听。
- 仅访问国区目录。音乐登录适配器使用 applemusic-mcp 0.23.0。授权和专用 Chrome 会话留在本机的 `~/Library/Application Support/AnimeMusicSync/PY02`，本机文件权限保护不等于加密。关闭程序会保留授权。退出账号会移除本程序的本地用户授权和专用浏览会话。不会撤销其他网页播放器的授权。
- 公开来源缓存、国区目录缓存和季度报告保存在 `~/Library/Application Support/AnimeMusicSync/Seasons`。退出账号后保留。这些文件不要当作诊断包上传。需要协助时请只提供程序主动导出的脱敏诊断。
- 使用“打开季度报告”时选择包含 py03 和 py04 的季度目录。遇到限流或来源暂停，请先停止访问。确认服务恢复后，关闭程序并移走 Seasons/raw/STOP（如存在），再手动重试。需要重新收集时可先备份再移走 Seasons 文件夹。不要移动 PY02。
- 创建记录保存在本机 `~/Library/Application Support/AnimeMusicSync/Deliveries`，包含歌单名称、曲目和资料库标识。请勿分享或删除。防重发记录按本机登录会话和歌单名区分。重登、更换设备或清除数据后，请先在 Apple Music 核实上一次结果。
- 追加记录保存在本机 `~/Library/Application Support/AnimeMusicSync/Appends`，含目标歌单标识、名称、写前曲序、追加清单和回读结果。请勿分享或删除。上一次结果未核实时，本机阻止继续向该歌单提交。

## 从源码构建

开发者在本目录安装 uv 后运行 `uv run check.py` 和 `uv run packaging/build.py --release`。Windows x64 构建会生成 `.cache/py08/dist/AnimeMusicSync.exe`。GitHub Actions 的 Windows EXE 工作流会自动测试并上传构建附件。在 Mac 用 `.cache/py08/dist/AnimeMusicSync.app/Contents/MacOS/AnimeMusicSync --smoke` 检查窗口和账号菜单。离线测试不接入真实账号，工作区专属验收数据不随源码包分发。

项目使用 MIT 许可。依赖许可见应用包 Contents/Resources/licenses，Playwright 与 Node 附带的声明保留在原路径。GitHub Verified 标识适用于签名提交或标签，磁盘映像需另行核验文件签名。
