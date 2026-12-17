<p align="center"><img src="src/AppIcon.png" width="96" alt="LiveTrans 图标"></p>

# LiveTrans

[English](README.md) · [七语完整说明](README.txt) · [更新日志](CHANGELOG.md) · [MIT 许可证](LICENSE.txt)

Mac 上的课堂实时双语字幕。LiveTrans 听英语或日语课，在本机识别语音，逐句翻译，并保存双语记录供课后复习。

这是我为自己上课做的工具，目前是测试版（v0.4.9）。

![护理学课堂页逐句显示英文和简体中文，前景悬浮窗同步展示双语字幕](docs/images/hero-zh.png)

## 功能

- **实时字幕**：可在课堂页看，也可用悬浮窗盖在课件上。锁定后，点击会穿过字幕。
- **线下课和网课**：用麦克风收音，或采集电脑全部声音、单个 App 的声音（macOS 14.4+）。
- **11 种翻译目标**：简体中文、繁体中文（台湾）、粤语（香港、中国大陆）、法语（法国、加拿大）、西班牙语（国际、拉美）、韩语、日语、英语。界面有 7 种语言。
- **课程术语表**：从 PDF、PPTX、DOCX、TXT、MD 课件导入术语，帮助识别并统一译法。
- **课堂记录**：每节课存成 Markdown 和 JSONL，可导出 SRT 字幕。可选 AI 总结，生成前先估算费用。

![深色双语悬浮字幕叠在讲解早期征象的英文课件上](docs/images/overlay-zh.png)

![开始上课页展示课程名、12 个术语、麦克风音源、英语授课和简体中文翻译目标](docs/images/start-zh.png)

![课堂记录按日期分组，可查看总结和导出字幕](docs/images/records-zh.png)

## 系统要求

- macOS 14 或更高版本。Apple 新版本机语音识别需要 macOS 26，较旧系统使用上一代接口。
- Apple 芯片或 Intel。**Intel 版只在 Rosetta 下测过，没有在真正的 Intel Mac 上跑过**，欢迎反馈。
- Xcode 命令行工具。安装器会在你的 Mac 上编译原生组件。
- Whisper 模型约 3.1 GB（Intel 约 0.5 GB）。

## 安装

```sh
git clone https://github.com/shakkspear/LiveTrans.git
cd LiveTrans
./安装.command
```

然后打开 `~/Applications/LiveTrans.app`。App 使用 ad-hoc 签名，未经 Apple 公证。每次更新后，macOS 可能重新询问麦克风和语音识别权限。卸载请运行 `./卸载.command`，课堂记录会保留。

## 翻译引擎

| | 没有 API key | 使用自己的 Claude API key |
|---|---|---|
| 引擎 | Google 翻译网页接口 | Claude |
| 费用 | 免费 | 由你的 Anthropic 账户付费 |
| 括号保留英文术语 | 不支持 | 多数情况下支持 |
| 总结和回顾 | 不支持 | 支持 |

免费方案调用的是 **Google 未公开的非官方接口**，随时可能限流或失效。

## 隐私

- 语音识别在本机完成，LiveTrans 不上传音频。
- 识别出的**文字**会发给 Google 或 Anthropic 翻译，总结会发给 Anthropic。
- API key 保存在 macOS 钥匙串。
- 可选的观看链接使用 Cloudflare 临时隧道，需要另外安装 `cloudflared`。下课前，拿到链接的人都能看到字幕。
- **录音或转写课堂前请先征得同意**，并遵守学校规定和当地法律。

识别和翻译都会出错。不要用于临床、法律、财务等高风险决定。

## 开发

主体是 Python 3.12，原生组件用 Swift。安装后用已装好的环境跑测试：

```sh
"$HOME/Library/Application Support/实时翻译/.venv/bin/python" -m unittest discover -s tests
```

- `src/`：识别、翻译、课堂会话和网页界面
- `native/`：App 窗口、悬浮字幕、Apple 语音识别和系统音频
- `bench/`：用合成讲稿做的识别评测
- 界面文字在 `src/i18n.json`，修改后运行 `python3 src/generate_i18n.py`

反馈问题时请写明 macOS 版本、芯片和 LiveTrans 版本，并先删掉日志里的私人课堂内容。

## 致谢

系统音频采集参考了 [Cicada](https://github.com/wquguru/cicada)（Apache-2.0）和 [Mimi](https://github.com/yuxino/Mimi)（MIT），详见[第三方声明](docs/THIRD_PARTY_NOTICES.txt)。大部分代码由 AI 编程代理协助完成。
