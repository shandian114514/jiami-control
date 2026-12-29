# 嘉米智控 AI 开发交接

> 本文件给接手开发的另一个 AI。先读完再改代码；所有路径均相对仓库根目录。

## 项目是什么

- 名称：嘉米智控（JiaMi Control），Windows 桌面端米家设备控制工具
- 仓库：https://github.com/shandian114514/jiami-control
- 本地仓库：`C:\Users\admin\Documents\deepseek-harness\default-workspace\jiami-control-repo`
- 当前分支：`master`；远端 main 与本地一致
- 当前版本：**1.2.1**（exe 文件版本 `1.2.1.0`，tag `v1.2.1`）
- 最新 Release：https://github.com/shandian114514/jiami-control/releases/tag/v1.2.1
- 安装包：`JiaMiControl-1.2.1-x64.zip`，SHA-256：
  `c3c914a605e9f4c08578d5d7e1f72450cd1a63983fea385d5b479ec0f0843c85`
- 技术：Python 3.12 + PySide6 + PySide6-Fluent-Widgets（qfluentwidgets）+ mijiaAPI 5.0.0；PyInstaller 打包
- 平台：仅 Windows x64（Windows 10 1809+ / 11）
- 许可证：GPL-3.0，非小米/米家官方项目

当前 HEAD 应以 `git log -1` 为准。本文件新增后会产生一个 docs 提交，不代表 App 版本变化。

## 用户约定 / 红线（重要）

- 用户非常反感“等时间/啥都不干”和“讲四五遍还没修好”。要依据日志/复现定位根因，不能靠猜。
- **不能未经用户明确同意就发布新版本**（之前擅自把 1.2 版本号提交，被用户叫停后已撤销）。
  用户说“找几个小时再发”时，先持续审计，到用户指定时间/再次确认才发布。
- 版本号规则：大更新升第二位（1.2 → 1.3）；小更新加第三位（1.2 → 1.2.1）。
- 每次修 bug 都要补回归 / 性能验证，三套测试全过再提交。
- 不要删除用户文件，不要动 `Documents/Desktop/Downloads/Videos` 等个人目录。
- 不要打印或写入 token/密码；凭据在 Windows 凭据管理器，不要读出来。
- 用户说“不行/没修好”时优先相信用户现场；找证据，不要辩解。

## 本机可直接操作的文件路径（Windows）

- 源码仓库（直接编辑/测试）：
  `C:\Users\admin\Documents\deepseek-harness\default-workspace\jiami-control-repo`
- 当前安装的 exe：
  `C:\Users\admin\AppData\Local\Programs\嘉米智控\嘉米智控.exe`
  （版本 1.2.1.0）
- 构建好的 1.2.1 安装 zip：
  `...\jiami-control-repo\dist\JiaMiControl-1.2.1-x64.zip`
- README/Release 演示截图（虚构演示数据）：
  `...\jiami-control-repo\docs\screenshots\`（dashboard/devices/types/widget.png）
- 用户数据/日志（运行中生成；改这些前先备份）：
  `C:\Users\admin\AppData\Local\JiaMiControl\`
  其中 `app.log`、`config.json`、`layout.json`、`events.json`。
- **旧版实机截图 + 实机视频归档（用户提到的压缩包，保留原样）**：
  `C:\Users\admin\Desktop\嘉米智控-说明版与实机版.zip`
  23,687,768 字节，SHA-256
  `66641302e62f04588369b84c7d96cbb5cef72560c3b822dee309f67f54f6acbb`
  内容：39 张 PNG + 12 个 MP4；`图片对照/` 下 13 组
  `01-总览、02-房间、03-场景、04-类型、05-工具、06-设备、07-个性化、08-关于、09-定时任务、10-命令台、11-场景详情、12-设备卡、13-桌面空调卡片`，
  每组有 `实机版.png / 说明版.png / 对照版.png`；`实机视频-横屏/` 是 12 个实机录制视频。
  这是旧版真实界面截图/视频，不要和 docs/screenshots 的虚构演示图混用。
- 其它相关旧包（存在但不要随意覆盖）：`C:\Users\admin\Desktop\人与物资料\嘉米智控-安装包-签名版.zip`、
  `C:\Users\admin\Desktop\人与物资料\嘉米智控-宣传片-交接包.zip`。

## 运行与环境

本机 Python（当前环境）：

```powershell
$py='C:\Users\admin\.dsh\dsh-runtimes\dsh-next-primary-runtime\dependencies\python\python.exe'
```

离屏测试环境：

```powershell
$env:QT_QPA_PLATFORM='offscreen'
$env:PYTHONIOENCODING='utf-8'
```

三套测试（必须串行跑，**不要并发**：测试会快照/恢复真实 config，曾发现并发写竞态）：

```powershell
& $py tests_ui_regressions.py
& $py tests_ui_fixtures.py
& $py tests_control_fixtures.py
```

最近一次稳定性结果：

- UI regression 连续 20 轮、UI fixtures 10 轮、control fixtures 10 轮全通过
- 2026-12-26 长时间巡测 35 轮全 exit=0
- 1.1.7 时实测稳定空闲 CPU 约 5.2%（最初约 28.1%）；1.2 没重新跑完整 CPU 基准，不要虚构

## 运行 / 打包 / 发布

源码运行：

```powershell
python app_grid.py
```

打包（顺序重要；setup spec 使用 `payload\`）：

```powershell
& $py -m PyInstaller --noconfirm JiaMiControl.spec
# 把 dist\嘉米智控\* 复制到 payload\
& $py -m PyInstaller --noconfirm JiaMiControlSetup.spec
```

`dist\JiaMiControl-Setup\` 用 `tar -a -c -f ..\JiaMiControl-<ver>-x64.zip .` 打包。

发布：改版本号 → 测三套 → commit → tag `v<ver>` → push 到 `origin HEAD:main` + tag →
GitHub API 创建 Release → 上传 zip asset → 安装到
`%LOCALAPPDATA%\Programs\嘉米智控\嘉米智控.exe` 并验证 FileVersion、哈希、启动响应。

版本号必须同时改：

- `about_dialog.py` 的 `APP_VERSION`（字符串，如 `"1.2"`）
- `installer.py` 的 `APP_VER`
- `version_info.txt` 的 `filevers/prodvers/FileVersion/ProductVersion`（四段，如 `1.2.0.0`）
- `CHANGELOG.md` 顶部新增版本段

## 模块地图

- `app_grid.py`：核心 `App` 类。登录、`_on_values` / `_apply_view`、设备/联动/场景/定时控制、
  worker signal 接入、挂件刷新、工具页状态、窗口与托盘、更新日志等。最大、改动最需谨慎。
- `grid_ui.py`：`MainWindow`、`GridPage`（设备页）、筛选头部、`CursorGlow`、`FlowLight`、
  `AmbientAura`、房间/场景卡、拖拽等。重绘/动画/性能问题多在这里。
- `dashboard_page.py`：总览页。`DashboardPage`、`TempCard`、`HumidityCard`、`EnergyCard`、
  `StatCard`、`ActivityCard`、`DeviceWallCard`、`TrendCard`、`EventsCard`。每张卡有同值缓存。
- `desktop_widget.py`：桌面挂件 `DesktopWidget`（球/条/展开面板/二级详情）和 `WidgetManager`。
  重点逻辑：`_expand_to`、`_finish_collapse/_finish_expand`、`mousePressEvent`、光标越界 watchdog、
  5 秒 edge idle、拖拽；**动画中断的 `_expanding` 残留会同时导致截断+鼠标移开不收**（已修，勿回归）。
- `type_page.py`：类型总览 `TypePage` / `TypeCard`。按分类计数签名缓存，不能每次刷新重建。
- `tools_page.py`：工具页 `ToolsPage`；`set_status` 有完整签名缓存（含调色板）。
- `observation.py`：观测模式 `ObservationOverlay`。
- `worker.py`：`DataService` 后台轮询/刷新/信号；设备列表 `_devices_fp` 排序指纹去重。
- `device_spec.py` / `device_catalog.py` / `control.py`：设备能力解析、分类与匹配缓存、控制下发。
- `api.py`：配置加载/保存（`load_cfg/save_cfg`、`_default_cfg`、`_normalize_cfg`）、米家接口封装。
- `scheduler.py`：定时任务 `ScheduleDialog`、`ScheduleService`。
- `scene_store.py` / `scene_detail.py`：本地场景存储与场景详情 / 执行。
- `record_log.py`：本机操作事件（最多240条，原子写 `events.json`）。
- `app_lock.py`：PBKDF2 密码锁对话框/哈希（不存明文）。
- `layout_store.py` / `link_group.py` / `minigame.py` / `personalize_dialog.py` / 其它页面。
- `main.py` / `main_window.py` / `shell.py`：入口/旧窗口壳，部分可能不是当前主要启动路径。
- `tests_ui_regressions.py` / `tests_ui_fixtures.py` / `tests_control_fixtures.py`：主测试。
- `docs/screenshots/`：README/Release 演示截图（虚构设备数据）；`README.md`、`CHANGELOG.md`。
- `assets/`：图标、logo、引导演示、第三方许可证；不要乱动。
- `JiaMiControl.spec` / `JiaMiControlSetup.spec`：PyInstaller 配置。

## 数据流

1. `worker.DataService` 每 10s 刷新 → 发 values/devices 信号
2. `App._on_values` → `App._apply_view` → `MainWindow.apply_devices` → `GridPage` 各卡
3. 同时更新 `DashboardPage.set_data`、`_update_tools`、`_update_env_chip`、`_refresh_widget`
4. 用户点击卡/挂件 → `App` 的 toggle/command 方法 → `control` 层 → 乐观 UI/最近写入保护 → worker 回读
5. 控制后最近写入保护 `_recent_writes` 防轮询旧值把 UI 弹回；别名键（`on/on-2`、`target-position/position` 等）要一致。

## 最近（1.2 / 1.2.1）已修的坑（不要让它们回归）

- 展开动画 220ms 中途点击设备：旧 `mousePressEvent` 只 `_anim.stop()`，窗口停在约 755×79（3 个 tile 宽）
  且 `_expanding=True` 残留，`leaveEvent`/`_maybe_collapse` 全部 return → 鼠标移开永不收。
  现在中断时 `setGeometry(endValue)` 到 884×84 并 `_finish_expand()`。
- 鼠标移开应回 **54px 小球**，再 5 秒空闲才成边缘条（`_maybe_collapse` 用 `to_ball=True`，
  收完 `_finish_collapse` 只 `_start_edge_idle()`，不立即 `_after_collapse_edge()` 吸附）。
- `TypePage.set_devices` 旧版每 10s 重建所有 TypeCard + `scrollBar.setValue(0)` → 已用分类签名缓存；
  新增分类/数量/主题变化仍重建。
- `ToolsPage.set_status` 每 8s 重设全部控件 → 全参数+调色板签名缓存。
- `TrendCard/EventsCard/DeviceWallCard.set_events` 事件列表没变也 `update()` → repr 签名缓存。
- `StatCard/ActivityCard/HumidityCard/EnergyCard` 同值早退缓存。
- `TempCard.set_value` 曾先替换 `_sensors` 后因平均温度相同直接 return → 平均温度不变但传感器明细变化
  不重绘。现在 `_sensors_changed` 时也 `update()`。
- `_view_devs` 视图缓存 key 曾是 `id(self._devs)` → 改为完整设备内容 repr，防 list id 复用/原地状态变化。
- `GridPage.set_env_status` / `set_room_label` / `set_type_filter` 同值签名（房间/类型共享状态，
  防 `类型→房间→同类型` 串缓存）；`set_status` 调色板全量签名。
- 开机自启（`_autostart_command/_autostart_enabled`）：frozen exe 只写带引号 exe，不附脚本路径；
  读取需匹配当前 exe 前缀，旧路径残留不再误显示“已开启”。
- `leaveEvent` 漏发兜底：展开时 200ms `_cursor_watch_timer` → 移出启动收起。
- 每次展开重置 `_page=0`；每次展开日志 `挂件展开 items=N page=.. PAGE=.. tiles=..`。
- 1.2.1：FlowLight 原来 120ms 一帧（约8fps）+固定相位0.035，看起来一顿一顿；
  现在按 `time.monotonic()` 真实时间推进、约60fps（16ms），一次扫约3秒；
  非前台自动降120ms低频，隐藏/最小化停表；仍需保留窄光带纹理缓存+新旧光带局部刷新。
- 工具页原来的“0 条规则 / N 条规则”已统一为“定时任务”，别再改回旧叫法。
- 设备数、挂件 items 数量变化有诊断日志；如再遇 3/4 跳变先读
  `%LOCALAPPDATA%\JiaMiControl\app.log` 的 `挂件展开 items=` / `挂件设备数变化`。

## 性能修复概览（已做）

- FlowLight 20fps 全宽常驻重绘 → 切页/调窗事件触发，约3秒后停表，缓存纹理只刷窄带；
  隐藏/最小化/未激活不重绘。
- CursorGlow 静止不重绘；隐藏页面停 `_watch_w`；Dashboard 隐藏停 tick。
- 总览 tick 1.6s→3.2s；`set_motion(False)` 停 tick。
- `DataService` 设备列表按 did 排序指纹去重；`device_catalog.match` 缓存；房间计数同值跳过；
  类型页/工具页/事件卡/数值卡同值跳过；切页跳过重区 `grab()` 交叉淡入；启动等待设备到达避免误弹管理窗。

## 已知风险 / 未完成

- 网络依赖米家云端 API；网络波动/限流/接口变更可能让部分设备状态/控制不可用；不要把网络错误当代码崩溃。
- 真机设备控制在自动测试中不会执行（无真实账号/设备）；只有 fixture 模拟。
- 1.2/1.2.1 未重新做稳定空闲 CPU 基准，不要把 1.1.7 的 5.2% 当作当前版本的已验证数据。
- snapshot 生成的 demo 截图无真实设备名；`docs/screenshots/` 和 README/Release 的图片/下载链接已上 main。
- 1.1.12 的挂件根因修复后 24 小时日志看到 5 次 `items=6 tiles=5`，未再复现 3/4；不代表所有用户场景都已覆盖。
- 大型 `app_grid.py` 里有不少历史补丁式条件和 `try/except`，改动要小步、先测试；不要随便全局重构。

## 给接手 AI 的建议顺序

1. 读 `README.md`、`CHANGELOG.md` 最近两节、本文件。
2. 跑三套测试，确认基线。
3. 改前搜索是否已有签名缓存/最近写入/计时器守卫，避免“优化”把正确行为弄坏。
4. 修完：加回归 → 三套测试 → 必要时压测 → 用户同意后才发版本。
