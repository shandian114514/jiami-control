# 嘉米智控 (JiaMi Control)

Windows 桌面端米家设备控制工具。第三方、非官方项目，不隶属于小米/米家，也未获得其授权或背书。

- 平台：Windows 10 1809+ / Windows 11，64 位 x64
- 技术：Python 3.12 + PySide6 + qfluentwidgets
- 许可证：GPL-3.0
- 发布页：https://github.com/shandian114514/jiami-control/releases
- 更新记录：[CHANGELOG.md](CHANGELOG.md)

## 界面预览

> 截图使用演示数据，不含真实账号或设备信息。

**总览**

![总览](docs/screenshots/dashboard.png)

| 设备控制 | 类型总览 |
|---|---|
| ![设备控制](docs/screenshots/devices.png) | ![类型总览](docs/screenshots/types.png) |

**桌面挂件（展开）**

![桌面挂件](docs/screenshots/widget.png)

## 下载

Windows 64 位：[**下载 JiaMiControl-1.2.1-x64.zip**](https://github.com/shandian114514/jiami-control/releases/download/v1.2.1/JiaMiControl-1.2.1-x64.zip)

[查看全部 Release](https://github.com/shandian114514/jiami-control/releases) · 安装方法见下方

## 功能

- 米家 App 扫码登录，登录态保存在 Windows 凭据管理器
- 设备开关、亮度、色温、空调温度、窗帘开合
- 全屋温度、湿度、功率、能耗与在线状态
- 本地场景、米家云端场景、定时任务、全局快捷键
- 桌面挂件：设备控制小条、单设备悬浮卡、装饰小部件
- 观测模式、全屏自动隐藏、开机启动、应用锁
- 总览双布局：新样式（三卡 + 设备墙 + 24H 记录）/ 经典样式
- 关于与安全面板：许可证、数据处理、已知风险和免责声明

## 安全边界

- 只控制你本人拥有或已获得明确授权的设备
- 不控制路由器、网关、光猫、Mesh 节点
- 不向未授权、未知、只读或已删除设备下发控制
- 自动测试不使用真实设备
- 设备离线、能力不匹配或用户取消确认时返回失败，不假装成功
- 控制失败会按属性回读/回滚，不静默改 UI

## 数据处理

- 米家 token 只存 Windows 凭据管理器，不写配置文件、日志或截图
- 设备布局、场景、定时、应用锁保存在 `%LOCALAPPDATA%\JiaMiControl`
- 操作记录只存本机，用于 24H 图表和最近事件
- 退出登录会清理 keyring、内存 token、Cookie 和旧账号缓存
- 卸载会删除登录 token，但保留本机配置；重装后需重新扫码

## 安装

1. 从 Releases 下载 `JiaMiControl-<version>-x64.zip`
2. 解压到全英文路径，等待解压完成
3. 运行 `JiaMiControl-Setup.exe`
4. 如遇 SmartScreen：更多信息 → 仍要运行（当前使用自签名证书）
5. 按向导创建桌面/开始菜单快捷方式

也可以在支持执行命令的 AI 助手里使用：

```text
帮我把 GitHub 上的开源项目 shandian114514/jiami-control 安装到 D 盘，并创建快捷方式
```

## 已知风险

- 自签名证书会触发 Windows SmartScreen
- 功能依赖米家云端接口，接口变更、限流或账号风控可能导致部分功能不可用
- 场景、定时、挂件均为本机逻辑，电脑关机或休眠时不会执行
- qfluentwidgets 为 GPL-3.0；闭源分发前必须单独确认授权
- 本项目不提供可用性、安全性或适销性担保

## 开发

AI 开发交接：[AI_HANDOFF.md](AI_HANDOFF.md)（版本状态、模块地图、测试/构建/发布流程、已知坑）

```bash
python -m pip install -r requirements.txt
python app_grid.py
```

构建：

```bash
pyinstaller --noconfirm JiaMiControl.spec
pyinstaller --noconfirm JiaMiControlSetup.spec
```

## 许可证

GNU GPL-3.0，完整文本见 [LICENSE](LICENSE)。第三方组件许可见 `assets/THIRD_PARTY_NOTICES.txt`。

## 免责声明

本软件仅用于控制你本人拥有或已获得明确授权的设备。禁止用于未经授权的访问、干扰他人设备、绕过访问控制、侵犯隐私或任何违法用途。使用本软件产生的账号、网络、设备与数据风险由使用者自行承担。作者与贡献者不对任何直接或间接损失承担责任。如果你不同意上述条款，请立即停止使用并卸载。
