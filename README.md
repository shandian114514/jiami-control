# 嘉米智控 (JiaMi Control)

米家设备桌面控制端 · 第三方非官方工具 · 作者：闪电 (Lightning)

> PySide6 + qfluentwidgets，Windows 10/11 x64。
> 扫码登录、设备开关、温湿度读数、空调抽湿、摄像头窗口、手动场景、全局快捷键。
> Token 只存 Windows 凭据管理器（keyring），日志自动脱敏，不落明文。

## 功能

- 米家 App 扫码登录，登录态存 Windows Credential Manager
- 设备列表 / 房间 / 场景 / 类型页 / 设备墙
- 开关、亮度、色温、目标温度、窗帘开合
- 温湿度、功率、能耗读数
- 摄像头窗口、手动场景、定时任务、全局热键
- 桌面浮窗（设备、时钟、便签、骰子、计数器等）
- 全屏游戏自动隐藏，退出后恢复
- 应用锁、托盘、开机启动（可选）

## 运行

```powershell
pip install -r requirements.txt
python main.py
```

要求 Python ≥ 3.10，Windows 10 1809+ / Windows 11，64 位。

首次运行弹出二维码，用米家 App 扫码。凭据写入 Windows 凭据管理器，服务名 `JiaMiControl`。

## 构建

```powershell
pip install pyinstaller
pyinstaller --noconfirm JiaMiControl.spec
pyinstaller --noconfirm JiaMiControlSetup.spec
```

产物在 `dist/`。安装器默认安装到 `%LOCALAPPDATA%\Programs\嘉米智控`，创建桌面/开始菜单快捷方式；开机启动默认关闭。

## 卸载

运行 `卸载嘉米智控.exe`。卸载会清除 Windows 凭据管理器里的米家登录 token，设备配置和本地记录保留在 `%LOCALAPPDATA%\JiaMiControl`。

## 测试

```powershell
$env:QT_QPA_PLATFORM='offscreen'
python tests_control_fixtures.py
python tests_ui_fixtures.py
```

测试只使用伪设备/伪场景，不向真实设备、路由或网关下发控制。

## 许可证

本项目以 **GNU GPL-3.0** 发布，见 `LICENSE`。

依赖：

- PySide6 / Qt：LGPL-3.0
- qfluentwidgets：GPL-3.0

因为 qfluentwidgets 是 GPL-3.0，闭源分发前必须单独确认授权；本仓库按 GPL-3.0 开源发布。

## 免责声明

本软件是第三方、非官方工具，与小米/米家及其关联公司无隶属、代理或授权关系。

仅用于控制你本人所有或已获得明确授权的设备；请勿用于违法、侵入、干扰他人设备或任何危险用途。使用风险由使用者自行承担。
