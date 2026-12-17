# LiveTrans v0.4.9 · 悬浮字幕

原生 AppKit 字幕悬浮窗，Apple Silicon / macOS 14+，无第三方依赖。不读取麦克风、不翻译，只连接本机 livetrans 的字幕服务。

## 构建与后台启动

```sh
bash overlay/build.sh
open -g overlay/实时字幕.app --args --port 8765
```

也可直接运行（不会调用 activate 或抢前台）：

```sh
overlay/实时字幕.app/Contents/MacOS/LiveTransOverlay --port 8765
```

`--port` 必须是服务的实际监听端口（默认 8765，webview 端口被占用时可能顺延）。`--version`、`--help` 可用。默认 SSE，若服务器没有 SSE 则退回 `/poll`；可用 `--transport poll` 强制轮询。短暂断线会重连。连续约 5 秒无法确认课堂会话，悬浮窗会退出。SSE 重连重放历史时整批提交，避免历史逐行闪回。

App 是 LSUIElement，不在 Dock 或菜单栏显示。主 App 的菜单栏可暂停或继续课堂、开关悬浮字幕、调字号、锁定或解锁悬浮字幕及切换「只显示译文」。主 App 的「窗口 › 悬浮字幕」也提供字幕显示模式、锁定／解锁、重置窗口和设置入口。悬浮窗的右键菜单提供翻译目标、字号、当前材质控件、字幕显示模式、锁定与重置窗口。

## 玻璃质感

设置和菜单栏面板的「玻璃质感」在悬浮字幕开启时即时预览，滑杆松开后保存。悬浮窗的右键菜单也有同一滑杆。0、50、100 对应清透、标准、磨砂。旧版 \`overlay_frost\` 会迁移到 \`overlay_glass\`。0–50 在半透明底和系统玻璃之间混合，50–100 逐渐加上磨砂色调。macOS 26 以前使用系统磨砂材质作为混合层。扁平模式用独立的「背景不透明度」。

## 锁定（v0.4.4）

鼠标悬停字幕时右上角的胶囊只放图标按钮（回顾、查词和 🔒，锁始终在最右；字号改在菜单栏图标、右键菜单、设置页滑块，或点一下字幕后按 ⌘= ⌘− ⌘0）。点 🔒 锁定：`ignoresMouseEvents` 打开，点击、滚轮、拖动全部落到后面的 App；锁定状态存进 UserDefaults 的 `locked`，重启后保持。第一次锁定时字幕顶部显示一次性提示，3 秒淡出（`lockHintShown`）。

解锁有三条路：① 锁定时每 0.1 秒用 `NSEvent.mouseLocation` 轮询指针（不装全局事件监听，不需要辅助功能权限），在字幕上停约 0.4 秒，原锁按钮位置淡入一个 28 pt 的独立 `UnlockPanel`，只有它接收点击；指针离开字幕和它约 0.35 秒后淡出。② 主 App 菜单栏图标与「窗口 › 悬浮字幕」的「锁定／解锁悬浮字幕」（POST `/overlay` 的 `lock`／`unlock`；旧的 `passthrough` 仍是切换）。悬浮窗通过 `/overlay` 的 `report_lock` 回报状态，主 App 据 `native-status` 的 `overlay_locked` 显示文案。③ 全局快捷键 ⌃⌥K（Carbon `RegisterEventHotKey`，无需权限；注册失败时只剩前两条，不弹窗）。锁定时不能拖动、调整大小，也不能往上翻看历史，这是预期行为。

关闭悬浮窗（不影响课堂）：菜单栏字幕图标或右键菜单里的「关闭悬浮字幕」，或课堂页/主页的「关闭悬浮字幕」按钮（向悬浮窗进程发 SIGTERM）。v0.2.3 去掉了 v0.2.2 的悬停「×」：它的 hitTest 把父视图坐标当成翻转后的自身坐标比较，点在「×」上实际命中的是整个面板（变成拖动），反而右下角镜像位置会误触关闭。背景透明度也可在 App 设置页用滑块调整（`overlay_opacity`，20–95，经 `/control` 的 `set_font` 动作与悬浮窗双向同步）。内部集成探针：`--probe <秒> [--probe-opacity N] [--probe-resize]`（隐形面板、内存偏好存储，不会在屏幕上出现窗口）。

拖动字幕内部移动（`performDrag`，由 WindowServer 移动窗口；v0.4.4 起字幕接受 first mouse，面板只在点字幕时成为 key，按住期间不处理指针离开，避免第一下按下被吞、拖动中被 orderOut 打断而闪烁）；四条边和四个角（边缘 7 pt、角 18 pt）可拖动调整大小，鼠标移到边缘时光标变成调整大小的箭头（macOS 15 起用系统的 frameResize 光标）；右键也可打开菜单。位置、大小、字号、背景透明度、显示模式记在 `cn.livetrans.overlay` 的 UserDefaults。背景透明度不影响文字清晰度：CGWindow alpha 保持 1，背景单独绘制 alpha。菜单可恢复默认位置，显示器变化时自动找回屏幕外的窗口。

自动跟随时按可用高度显示最近两句。往上滚可回看整节课。向下滚到底，或点击「回到最新」胶囊，可恢复自动跟随。锁定时不能滚动字幕。`final` 立即上白色英文，`en` 对同一个 id 原地改字（保留 NSView），`translation` 补译文（兼容旧 `zh` 事件），`discard` 移除。实时 partial 用灰字显示；只显示译文模式隐藏英文 partial。新出现的词以原生 Core Animation 模糊淡入，精校只对改动的词淡入。动画在「设置 → 悬浮字幕 → 悬浮字幕动画」中独立控制，默认开启。系统开启「减弱动态效果」时不播放。暂停时仍接收已在途的句子。

## 查词与回顾

- 点放大镜，或在主 App 运行时按 ⌃⌥L。输入目标语言的词，按回车或等 300 ms；Esc 交还键盘焦点。点扬声器用授课口音读出，再点一次慢读。老师说过的词可跳到对应字幕。锁定时全局快捷键仍能呼出。
- 点 ⏪ 选择 1／3／5 分钟，或按 ⌃⌥1／3／5。回顾卡片在字幕上方，空间不足时改放下方。点击要点跳到课堂原句。没有 Claude key 时按钮置灰；鼠标离开卡片 60 秒后关闭。
- 两项功能均走本机接口。分享访客只看到字幕。查词结果和回顾保存在本课记录，重复请求的缓存只在内存中。

## 安装与集成

安装器把 Swift 源码复制到最终安装目录，再执行 build.sh。失败会显示中文提示并继续安装主程序。
网页底栏「悬浮字幕」通过仅限本机的 POST /overlay 打开固定 App 路径。服务端传实际端口、课堂进程 PID、宿主 PID（App 模式）及会话 ID，重复请求复用同一进程。
启动窗口「同时打开悬浮字幕」会记住上次选择。开始结束课堂时立即关闭悬浮窗，课后总结页可继续使用。悬浮窗独立检查进程退出与课堂心跳，避免旧会话在端口复用时接上下一节课。
手动启动时可传 --owner-pid PID 绑定主程序生命周期。启动后会绑定第一个成功验证的课堂会话。

## 可复现实验

```sh
python3 overlay/verify.py --output "$HOME/Documents/Codex/work/livetrans_v020"
# 额外验证 SSE 不存在时自动回退到 /poll（独立运行，勿与上一个并行）
python3 overlay/verify.py --port 18766 --poll --output "$HOME/Documents/Codex/work/livetrans_v020"
```

`mock_server.py` 只用 Python 标准库，绑定 loopback。包含 UTF-8 拆包、CRLF SSE、英文同 id 修正、丢弃、暂停推送、五秒网络中断、重连历史、四种目标语言及 `/control` 日志。

`--qa <目录>` 是显式选择的验收模式，使用独立 UserDefaults 域 `cn.livetrans.overlay.qa`，约 78 秒后通过真实 NSMenu 的 Quit action 退出。菜单测试使用 `NSMenu.performActionForItem` 走相同的 target/action，并非重新实现控制请求。局部截图严格执行 `screencapture -x -o -l <windowID>`，JSON 存 CGWindow layer/alpha/bounds、样式和前台 pid。验收快照以收到实际消息/控制回包为触发，避免后台计时器延迟造成误判；测试期间默认穿透，防止挡住用户操作。

穿透测试在字幕下放置同进程的不激活测试窗口，只向两个测试窗口覆盖的区域投递两次鼠标点击；检查开启时下层收到、关闭后字幕层收到。不会主动申请辅助功能权限；若系统未授予事件投递权限，日志会明确跳过。普通使用字幕窗和菜单不需要该权限。CPU 读取由 Python 的 `ps -p <pid> -o pid=,%cpu=,etime=,comm=` 完成，测试结束自动关闭 mock 和字幕窗。

全屏支持采用 `.canJoinAllSpaces`、`.fullScreenAuxiliary` 与 statusBar level（25）；这两个行为由 macOS WindowServer 实现。锁屏、系统安全界面与 Mission Control 的显示策略由系统控制。

构建位置注意：构建脚本先在没有 `.app` 后缀的 `.build/NativeSubtitleBundle` 完成 bundle ad-hoc 签名和严格验证，再原子替换目标 `.app`（旧的生成物保留在 `.build/previousBundle-*`，可回退）。这是为了避开 FileProvider/Finder 在 `.app` 文件夹上自动重建 FinderInfo 与签名步骤的竞争，以及 macOS 对原位覆盖已签名可执行文件的缓存。最终本地启动、可执行文件签名和无 quarantine 已通过。同步目录里最后生成的 `.app` 仍可能被 Finder 重新加元数据，外层严格验证受此影响；安装器应在最终 Application Support 目录编译。分发源码时排除 `.build/` 缓存。


## v0.2.1 语言资源

界面文本来自上一级 `i18n.json`，Python、网页、Swift 共用这份表。`build.sh` 将其复制到 App 的 `Contents/Resources/`，同时编译共享读取器 `I18n.swift`。安装器会把两份资源都放在正确位置。

翻译目标为 zh-Hans / zh-Hant-TW / yue-HK / yue-CN / fr-FR / fr-CA / es / es-419；界面语言为 zh-Hans / zh-Hant-TW / zh-Hant-HK / en / fr / es。网页通过 `/control` 的 `set_ui_lang` 同步状态，悬浮窗收到后更新菜单和状态，不修改句子译文。

`--smoke-ui --ui-lang <代码>` 使用隔离的 QA 偏好创建真实视窗与菜单后退出，不抢前台；启动窗也提供同名验收参数。安装／卸载脚本支持 `--ui-smoke`，只显示本地化提示，不执行安装或卸载。
