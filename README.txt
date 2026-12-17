Languages / 语言 / 語言 / 언어：English · 简体中文 · 繁體中文（台灣） · 繁體中文（香港） · Français · Español · 한국어

==== English ====

LiveTrans v0.4.9 Beta 4.9

Install and start
Requires a Mac with Apple silicon or an Intel processor and macOS 14 or later. Intel Macs use the smaller Whisper small model (about 0.5 GB), and verification is slower. Extract the package, then double-click 安装.command or right-click it and choose Open. Follow the prompts. If macOS says it can’t open the file or verify the developer, make sure you trust the package. In System Settings → Privacy & Security, scroll to the bottom, click Open Anyway, then confirm. You can also run xattr -dr com.apple.quarantine ~/Downloads/livetrans in Terminal and reopen the installer. Use the actual path to the extracted folder. ZIP files received via AirDrop can also be quarantined. First installation needs network access and about 3.1 GB for the model. Then open ~/Applications/LiveTrans.app: it is a standalone window and no longer uses Terminal or Safari. For in-person classes, allow microphone and speech recognition access. Online classes use system audio recording, without screen recording, plus any access needed by speech recognition. macOS may ask again after updates. Press Return to skip the API key during installation. After installing, open Settings → Claude API key in the app to verify and save, replace, or delete it. Get a key at console.anthropic.com. It’s stored in this Mac’s Keychain. Without a key, LiveTrans uses free Google Translate, which may be rate limited or fail and doesn’t add English terms in brackets. The installer also prepares Apple Japanese speech resources for Japanese lectures.

Languages
The home page and the class page offer independent interface and translation language selectors; the home page has a prominent switcher at the top right. Seven interface languages are listed below. Changes apply immediately, save ui_lang and update floating captions; viewers can also choose their page language. Choose one translation target at a time. Switching during class affects only new sentences; completed captions are retained. When starting a class, choose the "Lecture language": English or 日本語; each remembers its own translation target. Japanese lectures can be translated into the four Chinese options, English, Korean, French and Spanish (the target cannot be the lecture language); specialist terms keep the original Japanese in brackets, and the record’s "Lecture language", original-text lines and summaries follow Japanese. Chinese spoken by classmates nearby is identified by its sound and dropped, not mistaken for Japanese.
Interface language: 简体中文, 繁體中文・台灣, 繁體中文・香港, English, Français, Español, 한국어
Translation language: 简体中文, 繁體中文・台灣, 粵語・香港, 粤语・中国大陆, Français・France, Français・Canada, Español・Internacional, Español・Latinoamérica, 한국어, 日本語, English
fr-FR uses French from France. fr-CA uses Canadian French with Québec and OQLF terminology. es is international Spanish; es-419 is neutral Latin American Spanish with a Mexican base, ustedes and tú, without voseo. Each Chinese target follows local usage. Claude is prompted to retain original English specialist terms from every field in parentheses, but may omit some; Google cannot guarantee these glosses. Google fr-CA works; es-419 succeeded but matched es in both probes, so regional differences are not guaranteed. ko-KR is standard written Korean as used in South Korea, consistently in the formal -습니다 style; ja-JP is natural classroom Japanese, consistently in the polite です・ます style.

Online audio and subtitle export
Online classes: choose All computer audio or Selected app under Audio source (macOS 14.4+). On first use, click Request audio access. Allow system audio recording only; screen recording is unnecessary. Quit and reopen after changing access. For Echo360, select the browser playing the lecture; all its tabs are included. App restarts and output device changes reconnect automatically; brief gaps may lose words. Keep Microphone for in-person classes. Class records export original, translated or bilingual UTF-8 SRT beside the record without overwriting files. Timing starts when capture begins and includes silence, pauses and reconnection gaps; resumed segments follow the previous segment. Older records show the final sentence for up to 8 seconds. Captions follow this class session’s clock, not video seeks or replay position. Records identify online, in-person or mixed audio sources.

Course glossary
On the Start class page, the course name has a Course glossary row below it. Choose Import from slides… and pick PDF, PPTX, DOCX, TXT or MD files. The app picks out the technical terms (drug and condition names, acronyms, multi-word terms) and saves them to <archive folder>/术语表/<course name>.txt; classes with the same course name use it automatically. With a Claude key, Claude Haiku picks the terms, at a small API cost, and only terms that actually appear in the slides are kept. Without a key, local rules are used and the result is rougher. Open and edit lets you edit it: one term per line, write "furosemide = 呋塞米" to fix a translation, lines starting with # are comments, and importing again never overwrites what you wrote. During class the glossary is used in three places: Apple live recognition favours these words; Whisper correction is only prompted with the few terms that sound like the current sentence, so it does not invent terms; and Claude uses your fixed translations. English lectures only for now. You can set translations for several target languages on one line, for example evidence-based practice | ko-KR=근거기반실무 | zh-Hans=循证实践. A fixed translation takes precedence over the wording remembered during class.

During class
The home page has five sections (Start class, Class records, Features, Settings, About); press 1–5 or ⌘1–⌘5 to switch. On the class page, Pause/Resume or P pauses new audio; paused audio is not saved, while queued sentences still finish. Show translation toggles translated captions; A−/A+ changes text size. The menu bar caption icon controls the overlay, opacity, bilingual/translation/English modes and the lock (clicks pass through locked captions; the lock is remembered). Shared viewers cannot pause, change translation targets or request summaries. Keep the lid open; the app prevents idle sleep but not lid-close sleep. Each class gets a new viewing link; the old link stops working when the class ends.

Floating captions: closing, moving, resizing and opacity
Closing: click the caption bubble icon in the menu bar at the top of the screen and choose "Close floating captions"; right-clicking the floating captions opens the same menu. The class page, and the home page while a class is running, also have a "Close floating captions" button. Closing the floating captions does not end the class; to reopen them, use "Open floating captions" in the same place. Moving and resizing: drag inside the captions to move them; move the pointer to any edge or corner, and when it turns into a resize arrow, drag to change the size. Locking: hover over the captions and click 🔒 at the top right. Once locked, clicks, scrolling and drags pass through the captions to the window behind them, so the captions cannot be moved, resized or scrolled back. To unlock, hover over the captions for about half a second and click the small 🔒 that appears at the top right, press ⌃⌥K, or choose "Unlock floating captions" from the menu bar icon. The lock is remembered. Adjusting: in Settings on the home page, sliders set the floating caption text size and the "Floating caption background opacity" (20%–95%, default 78%); changes apply at once and are remembered. The text size and opacity choices in the menu bar icon stay in sync with Settings. Turn on “Show translation only” from the caption bubble in the menu bar or under Floating captions in Settings.
Scroll up with a mouse or trackpad to read earlier captions. Scroll to the bottom or choose “Jump to latest” to follow new captions again. Unlock the captions before scrolling.
In Flat mode, adjust Background opacity. In Glass panel mode, use Glass finish to move from clear through standard to frosted glass. Floating captions update as you drag.

Quick lookup and Catch up
Press ⌃⌥L or select the magnifying glass in the menu bar, classroom toolbar or floating captions. Type the word you want to say, then press Return or wait a moment. Select the speaker to hear it, then select it again for slower speech. During class, lookup also searches the captions and course glossary. Press ⌃⌥1, ⌃⌥3 or ⌃⌥5, or choose a duration from the classroom or floating captions. Catch up requires a Claude API key. Select any item to jump to its source caption. Switch off individual shortcuts in Settings → General → Keyboard shortcuts. Shared links give guests access to captions only.

End and summarize
Choose End on the class page or on the home page’s running-class bar. Floating captions close as saving begins. You can generate a summary on the class page, or from Class records on the home page for any saved record. Summaries follow the translation target’s language and regional usage, using paid Claude Sonnet calls. The button is unavailable without an API key. Quitting the app with ⌘Q saves and ends the class. Closing the window keeps the class running by default. Old notes can also be summarised from Terminal: livetrans --summarize "path.md" --target fr-CA. Before a summary is generated, the app estimates the cost from the record length (for example "about US$0.03") and asks you to confirm; afterwards it shows the actual tokens and cost and writes them to the .log next to the record. Summaries use Claude Sonnet at medium effort.

Notes and recovery
Default folder: ~/Documents/实时翻译记录/. Keep matching .md, .jsonl and .log files; optional audio is .wav. JSONL drives recovery. Reopen the same class and choose to continue to retry failed translations. Legacy Markdown imports keep a .pre-v020 copy; v0.2.0 zh events remain readable. New Markdown headings and metadata follow the interface language; the original course name stays in JSONL. Unrecognized audio cannot be recovered from text logs. Change the folder under Settings in the app; Class records can open a record or show it in Finder.

Settings and commands
Settings: ~/Library/Application Support/实时翻译/config.json. Example: {"target":"fr-CA","ui_lang":"zh-Hant-TW"}. Legacy target="fr" reads as fr-FR. The first interface language follows macOS preferences; later choices are remembered. Run bin/livetrans --version in the install folder to check the version; --ui-lang en sets the interface and --target es-419 sets translation. --share shares viewing; --no-web uses Terminal only; --asr whisper uses Whisper alone. Never put an API key in config.
In Settings → Appearance, choose Light, Dark or System and set the accent, text and translation colours.

Storage & Archives
In Settings → Storage & Archives, choose the folder for new classes and check how much space the installation, cache, Whisper model, diagnostic logs and class records use. You can also clear the installation cache and diagnostic logs. At most once a day on startup, LiveTrans clears diagnostic logs older than 30 days. Class records, summaries and glossaries are kept.

Update and uninstall
Quit the old app, then open the new 安装.command. Leaving the API key blank on reinstall keeps the Keychain entry. Run 卸载.command to remove the installation; notes stay. The Keychain key is kept by default (answer y, or run 卸载.command --delete-key, to delete it), and deleting the model cache is asked separately. The app’s signature changes with every reinstall, so macOS may ask for microphone and speech recognition access again. First-time permissions, Gatekeeper on another Mac and full-class recording still need real-world checks.

© 2026 Zephyr Chen
Open source under the MIT License: use, modify, redistribute and sell freely, keeping the copyright and license notice. See LICENSE.txt. Third-party components keep their own licenses.

==== 简体中文 ====

LiveTrans v0.4.9 Beta 4.9

安装与启动
适用于 Apple 芯片或 Intel 处理器的 Mac、macOS 14 或更新版本。Intel Mac 改用较小的 Whisper small 模型（约 0.5 GB），识别精校更慢。解压后，双击「安装.command」，或右键选择「打开」，按提示安装。若系统提示无法打开或无法验证开发者，确认安装包可信后，前往「系统设置 → 隐私与安全性」，滚动到底部点按「仍要打开」，然后再次确认。也可以在终端运行 xattr -dr com.apple.quarantine ~/Downloads/livetrans（路径改为实际解压位置），再打开安装脚本。AirDrop 收到的 ZIP 也可能带有隔离标记。首次需要网络和约 3.1 GB 模型下载。安装后打开 ~/Applications/LiveTrans.app：它是独立窗口，不再使用 Terminal 或 Safari。线下课允许麦克风与语音识别；网课仅需系统音频录制（不需要屏幕录制）及识别链路所需权限。更新后系统可能重新询问。也可以直接按回车跳过 key。装好后，打开 App → 设置 → Claude API key，即可验证并保存、更换或删除。key 可在 console.anthropic.com 获取，保存在本机钥匙串。没有 key 时使用免费的 Google 翻译，但可能限流或失败，也不会给专业术语括注英文。安装时还会准备 Apple 日语语音资源，供日语授课使用。

语言选择
主页的「开始上课」和课堂页可独立选择「界面语言」和「翻译语言」；主页右上角有直接切换入口。界面支持下列七种，切换即时生效并保存 ui_lang，悬浮字幕跟随；朋友观看页也可自行选择界面语言。翻译目标为单选，课堂中切换只影响之后的新句子，已完成的句子不重翻。开始上课时可选「授课语言」：English 或 日本語，分别记住各自的翻译目标。日语授课可翻译成四种中文、英语、韩语、法语和西班牙语（翻译目标不能和授课语言相同）；专业术语括注日文原词，课堂记录的「授课语言」、原文行和智能总结也随之改为日语。旁边同学说中文时，会按语音语种判断后丢弃，不会被当成日语。
界面语言: 简体中文, 繁體中文・台灣, 繁體中文・香港, English, Français, Español, 한국어
翻译语言: 简体中文, 繁體中文・台灣, 粵語・香港, 粤语・中国大陆, Français・France, Français・Canada, Español・Internacional, Español・Latinoamérica, 한국어, 日本語, English
fr-FR 为法国法语；fr-CA 为加拿大法语，采用魁北克和 OQLF 用法。es 为国际西语；es-419 为以墨西哥为基础的中性拉美西语，使用 ustedes、tú，不使用 voseo。四种中文分支各用当地习惯；粤语・中国大陆采用简体字及大陆用词。Claude 会尝试在所有领域的专业术语后括注英文原词；模型仍可能漏标，Google 退路不保证保留术语括注。Google 支持 fr-CA；es-419 请求成功，但本次两句结果与 es 相同，不保证地区差异。ko-KR 为韩国标准韩语书面语，句尾统一用「-습니다」体；ja-JP 为自然的课堂日语，统一用です・ます体。

网课音频与字幕导出
网课：主页「音源」选择电脑全部声音或指定 App（macOS 14.4+）。首次点「请求音频权限」，仅允许系统音频录制，无需屏幕录制。更改授权后退出并重开 App。Echo360 选播放课程的浏览器；同一浏览器所有标签页都包含。App 重启或输出设备变化会自动重新连接，短暂断音可能漏字。线下课继续选麦克风。课堂记录可导出原文、译文或双语 SRT，UTF-8 编码，另存到记录旁，不覆盖已有文件。时间从开始收音计算，包含静音、暂停及重连间隔；续记接在上一段后。旧记录末句最长显示 8 秒；字幕对应本次课堂时间，不会跟随视频快进或回放进度。记录会标明线上、线下或混合音源。

课程术语表
开始上课页的课程名下方有「课程术语表」。点「从课件导入…」选择 PDF、PPTX、DOCX、TXT 或 MD 文件，App 会挑出课件里的专业术语（药名、病名、缩写、多词术语），存成 <存档目录>/术语表/<课程名>.txt；同名课程以后自动使用。有 Claude key 时用 Claude Haiku 挑词，会产生少量 API 费用，且只收课件里真实出现的词；没有 key 时用本机规则挑词，较粗略。点「打开编辑」可直接编辑：一行一个术语，写成「furosemide = 呋塞米」可指定译法，井号开头是注释，重新导入不会覆盖手写内容。上课时术语表用在三处：Apple 实时识别优先认这些词；Whisper 校正时只提示和这句发音相近的几个词，避免无中生有；Claude 翻译时按指定译法翻。目前只用于英语授课。 也可在同一行用目标语言代码指定多个固定译名，例如 evidence-based practice | ko-KR=근거기반실무 | zh-Hans=循证实践。固定译名优先于本课自动记住的用词。

课堂控制
主页有开始上课、课堂记录、功能介绍、设置、关于五页，可按 1–5 或 ⌘1–⌘5 切换。课堂页的「暂停／继续」或 P 可暂停新收音，暂停时间不存录音，已经在途的句子仍会完成。「译文对照」切换译文显示；A−/A+ 改字号。菜单栏字幕图标可调悬浮字幕、透明度、双语／译文／英文和锁定（锁定后点击会穿过字幕，状态会自动记住）。朋友链接只能观看，不能控制暂停、翻译目标或总结。请保持开盖，程序防止闲置休眠但无法防止合盖休眠。每节课的观看链接都不一样，课程结束后旧链接随即失效。

悬浮字幕：关闭、移动、调整大小和透明度
关闭：点屏幕顶部菜单栏的字幕气泡图标，选「关闭悬浮字幕」；在悬浮字幕上按右键也会出现同一个菜单。课堂页，以及有课进行时的主页，也有「关闭悬浮字幕」按钮。关闭悬浮字幕不会结束课堂；要重新打开，点同一位置的「打开悬浮字幕」。移动和调整大小：在字幕内部按住拖动可以移动位置；把鼠标移到四条边或四个角，光标变成调整大小的箭头后拖动，就能改变大小。锁定：鼠标停在字幕上时，右上角会出现 🔒，点它即可锁定；锁定后点击、滚动和拖动都会穿过字幕，直接操作后面的窗口，这时不能移动、调整大小或往上翻看。解锁：把鼠标停在字幕上约半秒，右上角会出现一个小 🔒，点它即可；也可以按 ⌃⌥K，或在菜单栏图标里选「解锁悬浮字幕」。锁定状态会自动记住。调整：主页「设置」里的滑块可以调整悬浮字幕字号和「悬浮字幕背景透明度」（20%–95%，默认 78%），立即生效并自动记住；菜单栏图标里的字号和透明度选项与设置同步。点菜单栏的字幕气泡图标，或在「设置」的悬浮字幕一节开启「只显示译文」。
用滚轮或触控板往上翻，可以查看整节课的字幕。滚到底部或点「回到最新」恢复自动跟随。锁定时悬浮字幕不接收滚动，先解锁再往上翻。
扁平模式可调背景不透明度，玻璃模式可用「玻璃质感」滑杆，从清透调到标准或磨砂。悬浮字幕在调整时实时更新。

快速查词与课堂回顾
按 ⌃⌥L，或点菜单栏、课堂工具栏或悬浮字幕上的放大镜。输入想说的词，按回车或等片刻；点扬声器朗读，再点一次慢读。上课时会同时查本课字幕和课程术语表。按 ⌃⌥1、⌃⌥3 或 ⌃⌥5，或从课堂和悬浮字幕选择回顾时长。回顾需要 Claude API key，点要点可跳回来源字幕。「设置 → 通用 → 快捷键」可逐项关闭。分享链接上的访客仅可看字幕。

结束与总结
在课堂页或主页的正在上课横条点「结束」，悬浮字幕会关闭。录音保存后，可以在课堂页或「课堂记录」生成总结。总结沿用翻译目标的语言与地区规则，使用 Claude Sonnet 并产生 API 费用；没有 key 时按钮不可用。按 ⌘Q 退出会先结束课堂并保存记录。关闭窗口默认会继续上课，可在设置中改为关闭即退出。命令行也可处理旧存档：livetrans --summarize "路径.md" --target fr-CA。点「总结全文」前，会先按记录长度估算大概费用（例如「预计约 US$0.03」）并请你确认；完成后显示实际 token 数和费用，同时写进记录旁的 .log。总结使用 Claude Sonnet 的 medium 思考强度。

存档与恢复
默认目录为 ~/Documents/实时翻译记录/。保留同名 .md、.jsonl、.log；可选录音为 .wav。JSONL 是恢复依据；程序中断后重开同名课程，选择继续可补翻失败句子。继续旧 Markdown 会保留 .pre-v020 原文副本；v0.2.0 的旧 zh 译文事件仍可读取。新 Markdown 的标题与元数据按当前界面语言显示，课程原名保存在 JSONL。尚未识别的音频无法从文字日志恢复。 存档目录可在 App 的「设置」页修改，「课堂记录」页可打开、在 Finder 中显示记录。

配置与命令
配置文件：~/Library/Application Support/实时翻译/config.json。示例：{"target":"fr-CA","ui_lang":"zh-Hant-TW"}。旧 target="fr" 兼容读作 fr-FR。首次界面语言根据 macOS 首选语言，之后记住选择。运行安装目录下 bin/livetrans --version 可查看版本；--ui-lang en 临时指定界面；--target es-419 指定翻译目标。--share 分享观看；--no-web 只显示终端；--asr whisper 使用纯 Whisper。配置中不要写 API key。
在「设置 → 外观」可以切换浅色、深色或跟随系统，并选主题色、字体颜色和译文颜色。

存储与存档
「设置 → 存储与存档」可选择新课堂的存档目录，并查看安装文件、缓存、Whisper 模型、诊断日志及课堂记录的大小。可在这里清理安装缓存和诊断日志。启动时每天最多清理一次超过 30 天的诊断日志。课堂记录、总结和术语表会保留。

更新与卸载
退出旧版 App，再打开新版「安装.command」；重装时 API key 留空会保留钥匙串条目。用「卸载.command」移除安装，课堂记录保留；钥匙串里的 key 默认保留（要删除时回答 y，或运行「卸载.command --delete-key」），模型缓存也会另行询问。每次重装后 App 的签名都会变化，系统可能重新询问麦克风和语音识别权限。另一台 Mac 的首次权限与 Gatekeeper、整堂课长时间收音仍需现场验证。

© 2026 Zephyr Chen
以 MIT 许可证开源：可自由使用、修改、分发和商用，须保留版权与许可声明。详见 LICENSE.txt。第三方组件适用各自的许可证。

==== 繁體中文（台灣） ====

LiveTrans v0.4.9 Beta 4.9

安裝與啟動
適用於搭載 Apple 晶片或 Intel 處理器的 Mac、macOS 14 或更新版本。Intel Mac 改用較小的 Whisper small 模型（約 0.5 GB），辨識精校較慢。解壓縮後，按兩下「安装.command」，或按右鍵選擇「打開」，依照提示安裝。如果系統顯示無法打開或無法驗證開發者，確認安裝包來源可信後，前往「系統設定 → 隱私權與安全性」，捲動到底部，按一下「強制打開」並再次確認。也可以在「終端機」執行 xattr -dr com.apple.quarantine ~/Downloads/livetrans（請換成實際的解壓縮路徑），再打開安裝指令稿。透過 AirDrop 收到的 ZIP 檔也可能帶有隔離標記。首次需要網路並下載約 3.1 GB 的模型。安裝後開啟 ~/Applications/LiveTrans.app：它是獨立視窗，不再使用「終端機」或 Safari。實體課程請允許麥克風與語音辨識；線上課程只需系統音訊錄製（不需要螢幕錄製）及辨識所需權限。更新後系統可能再次詢問。安裝時可直接按 Return 略過金鑰。安裝完成後，到 App → 設定 → Claude API 金鑰即可驗證並儲存、更換或刪除金鑰。請到 console.anthropic.com 取得金鑰，金鑰會儲存在這台 Mac 的鑰匙圈。未設定時會使用免費的 Google 翻譯，但可能受流量限制或失敗，也不會為專業術語標註英文。安裝時也會準備 Apple 日語語音資源，供日語授課使用。

語言選擇
首頁的「開始上課」與課堂頁面可分別選擇「介面語言」及「翻譯語言」；首頁右上角有直接切換的入口。介面支援下列七種語言，切換會立即生效並儲存 ui_lang，浮動字幕隨之變更；分享觀看頁也可自行選擇介面語言。翻譯目標為單選，課堂中切換只影響之後的新句子，已完成的句子不重新翻譯。開始上課時可選「授課語言」：English 或 日本語，各自記住翻譯目標。日語授課可翻譯成四種中文、英語、韓語、法語和西班牙語（翻譯目標不能與授課語言相同）；專業術語括注日文原文，課堂紀錄的「授課語言」、原文行與智慧摘要也隨之改為日語。旁邊同學說中文時，會依語音語種判斷後捨棄，不會被當成日語。
介面語言: 简体中文, 繁體中文・台灣, 繁體中文・香港, English, Français, Español, 한국어
翻譯語言: 简体中文, 繁體中文・台灣, 粵語・香港, 粤语・中国大陆, Français・France, Français・Canada, Español・Internacional, Español・Latinoamérica, 한국어, 日本語, English
fr-FR 採法國法語；fr-CA 採加拿大法語，使用魁北克及 OQLF 用語。es 為國際西語；es-419 為以墨西哥用法為基礎的中性拉美西語，使用 ustedes、tú，不使用 voseo。四種中文分支各採當地慣用語；中國大陸粵語採簡體字及大陸用語。Claude 會嘗試在各領域專業術語後括註英文原詞；模型仍可能漏標，Google 備援不保證保留括註。Google 支援 fr-CA；es-419 請求成功，但本次兩句結果與 es 相同，不保證地區差異。ko-KR 為韓國標準韓語書面語，句尾統一使用「-습니다」體；ja-JP 為自然的課堂日語，統一使用です・ます體。

線上音訊與字幕匯出
線上課程：在首頁「音訊來源」選擇電腦所有聲音或指定 App（macOS 14.4+）。首次按「要求音訊權限」，只需允許系統音訊錄製，不需要螢幕錄製。變更授權後請結束並重新開啟 App。Echo360 請選播放課程的瀏覽器；會擷取該瀏覽器所有分頁的聲音。App 重開或輸出裝置變更後會自動重新連線，短暫中斷可能漏字。實體課程繼續選麥克風。課堂紀錄可匯出原文、譯文或雙語 SRT，採 UTF-8 編碼，另存於紀錄旁，不覆寫既有檔案。時間從開始收音計算，包含靜音、暫停及重新連線的間隔；續記接在前一段之後。舊紀錄末句最多顯示 8 秒；字幕依本次課堂時間計時，不會隨影片快轉或倒轉。紀錄會標示線上、實體或混合音訊來源。

課程術語表
開始上課頁的課程名稱下方有「課程術語表」。點「從講義匯入…」選擇 PDF、PPTX、DOCX、TXT 或 MD 檔案，App 會挑出講義裡的專業術語（藥名、病名、縮寫、多字術語），存成 <存檔目錄>/術語表/<課程名稱>.txt；同名課程之後自動使用。有 Claude key 時用 Claude Haiku 挑詞，會產生少量 API 費用，且只收講義裡真的出現過的詞；沒有 key 時用本機規則挑詞，比較粗略。點「開啟編輯」可直接編輯：一行一個術語，寫成「furosemide = 呋塞米」可指定譯法，井字號開頭是註解，重新匯入不會覆蓋手寫內容。上課時術語表用在三處：Apple 即時辨識優先認這些詞；Whisper 校正時只提示和這句發音相近的幾個詞，避免無中生有；Claude 翻譯時依指定譯法翻。目前僅用於英語授課。 同一行也可依目標語言代碼指定多個固定譯名，例如 evidence-based practice | ko-KR=근거기반실무 | zh-Hans=循证实践。固定譯名優先於本堂課自動記下的用詞。

課堂控制
首頁有開始上課、課堂紀錄、功能介紹、設定、關於五頁，可按 1–5 或 ⌘1–⌘5 切換。課堂頁面的「暫停／繼續」或 P 可暫停新收音，暫停期間不儲存錄音，已在處理的句子仍會完成。「顯示譯文」切換譯文；A−/A+ 調整字級。選單列字幕圖示可調整浮動字幕、透明度、雙語／譯文／英文及鎖定（鎖定後點擊會穿過字幕，狀態會自動記住）。分享連結僅供觀看，無法控制暫停、翻譯目標或摘要。請保持螢幕上蓋開啟，程式無法阻止闔蓋休眠。每堂課的觀看連結都不同，課程結束後舊連結隨即失效。

浮動字幕：關閉、移動、調整大小與透明度
關閉：按螢幕最上方選單列的字幕圖示，選擇「關閉浮動字幕」；在浮動字幕上按右鍵也會出現同一個選單。課堂頁面，以及課堂進行中的首頁，也有「關閉浮動字幕」按鈕。關閉浮動字幕不會結束課堂；要重新開啟，按同一位置的「開啟浮動字幕」。移動與調整大小：在字幕內部按住拖移即可移動位置；將滑鼠移到四個邊或四個角，游標變成調整大小的箭頭後拖移，即可改變大小。鎖定：滑鼠停在字幕上時，右上角會出現 🔒，按一下即可鎖定；鎖定後點擊、捲動和拖移都會穿過字幕，直接操作後方的視窗，此時無法移動、調整大小或往上捲動查看。解鎖：將滑鼠停在字幕上約半秒，右上角會出現小型 🔒，按一下即可；也可以按 ⌃⌥K，或從選單列圖示選擇「解鎖浮動字幕」。鎖定狀態會自動記住。調整：在首頁的「設定」可用滑桿調整浮動字幕字級與「浮動字幕背景透明度」（20%–95%，預設 78%），立即生效並自動記住；選單列圖示中的字級與透明度選項會與設定同步。按選單列的字幕圖示，或在「設定」的浮動字幕區塊開啟「只顯示譯文」。
用滾輪或觸控板往上捲，可查看整堂課的字幕。捲回底部或按「回到最新內容」可恢復自動跟隨。鎖定時無法捲動字幕，請先解鎖。
平面模式可調整背景不透明度，玻璃模式則可用「玻璃質感」滑桿從清透調到標準或霧面。浮動字幕會即時預覽。

快速查詞與課堂回顧
按 ⌃⌥L，或點選選單列、課堂工具列或浮動字幕上的放大鏡。輸入想說的詞，按 Return 或稍等片刻。點一下喇叭可朗讀，再點一下會慢速朗讀。上課時會一起搜尋本堂課的字幕和術語表。按 ⌃⌥1、⌃⌥3 或 ⌃⌥5，也可在課堂頁或浮動字幕上選擇回顧長度。回顧需要 Claude API 金鑰，點選重點可跳到來源字幕。可在「設定 → 一般 → 快速鍵」逐一停用。透過分享連結加入的人只能看字幕。

結束與摘要
在課堂頁面或首頁的上課橫幅按「結束」，浮動字幕會關閉。錄音儲存後，可在課堂頁面或「課堂紀錄」產生摘要。摘要沿用翻譯目標的語言與地區規則，使用 Claude Sonnet 並產生 API 費用；沒有 key 時按鈕無法使用。按 ⌘Q 結束 App 時會先結束課堂並儲存紀錄。關閉視窗預設會繼續上課，可在設定中改成關閉即結束。也可用指令處理舊存檔：livetrans --summarize "路徑.md" --target fr-CA。按下「產生智慧摘要」前，會先依紀錄長度估算大約費用（例如「預估約 US$0.03」）並請你確認；完成後顯示實際 token 數與費用，同時寫入紀錄旁的 .log。摘要使用 Claude Sonnet 的 medium 思考強度。

存檔與復原
預設目錄為 ~/Documents/实时翻译记录/。請保留同名 .md、.jsonl、.log；選存錄音為 .wav。JSONL 是復原依據；程式中斷後重新開啟同名課程，選擇繼續即可補譯失敗句子。匯入舊 Markdown 會保留 .pre-v020 原文副本；仍可讀取 v0.2.0 的 zh 譯文事件。新 Markdown 標題與中繼資料依介面語言顯示，課程原名保留於 JSONL。未辨識的音訊無法從文字記錄復原。 封存資料夾可在 App 的「設定」頁面更改，「課堂紀錄」頁面可開啟紀錄或在 Finder 中顯示。

設定與指令
設定檔：~/Library/Application Support/实时翻译/config.json。範例：{"target":"fr-CA","ui_lang":"zh-Hant-TW"}。舊 target="fr" 會視為 fr-FR。首次介面語言依 macOS 偏好設定，之後記住選擇。執行安裝目錄下的 bin/livetrans --version 查看版本；--ui-lang en 暫時指定介面；--target es-419 指定翻譯目標。--share 分享觀看；--no-web 僅顯示終端機；--asr whisper 使用純 Whisper。設定檔請勿存放 API key。
前往「設定 → 外觀」，即可切換淺色、深色或跟隨系統，並選擇主題色、文字與譯文顏色。

儲存空間與封存
在「設定 → 儲存空間與封存」可以選擇新課堂的封存資料夾，並查看安裝檔、快取、Whisper 模型、診斷記錄和課堂記錄各佔多少空間。也可清除安裝快取及診斷記錄。App 啟動時每天最多清除一次逾 30 天的診斷記錄。課堂記錄、摘要和術語表會保留。

更新與解除安裝
結束舊版 App，再打開新版「安装.command」；重新安裝時 API key 留空會保留鑰匙圈項目。執行「卸载.command」可解除安裝，課堂紀錄會保留；鑰匙圈中的 key 預設保留（要刪除時回答 y，或執行「卸载.command --delete-key」），模型快取也會另行詢問。每次重新安裝後 App 的簽章都會改變，系統可能重新詢問麥克風與語音辨識權限。另一台 Mac 的首次權限、Gatekeeper 及整堂課長時間收音仍需實際確認。

© 2026 Zephyr Chen
以 MIT 授權條款開源：可自由使用、修改、散布及商用，須保留著作權與授權聲明。詳見 LICENSE.txt。第三方元件適用各自的授權條款。

==== 繁體中文（香港） ====

LiveTrans v0.4.9 Beta 4.9

安裝及啟動
適用於搭載 Apple 晶片或 Intel 處理器的 Mac、macOS 14 或較新版本。Intel Mac 改用較細的 Whisper small 模型（約 0.5 GB），辨識精校較慢。解壓縮後，按兩下「安装.command」，或按右鍵選擇「開啟」，再按提示安裝。如果系統顯示無法開啟或無法驗證開發者，請先確認安裝套件的來源可信，然後前往「系統設定 → 私隱與保安」，捲動到底部，按一下「仍要開啟」並再次確認。你亦可以在「終端機」執行 xattr -dr com.apple.quarantine ~/Downloads/livetrans（請改用實際的解壓縮路徑），再開啟安裝指令碼。經 AirDrop 收到的 ZIP 檔案亦可能帶有隔離標記。首次需要網絡並下載約 3.1 GB 模型。安裝後開啟 ~/Applications/LiveTrans.app：它是獨立視窗，不再使用「終端機」或 Safari。面授課堂請允許咪高峰及語音辨識；網課只需系統音訊錄製（毋須螢幕錄製）及辨識所需權限。更新後系統可能再次詢問。安裝時可直接按 Return 略過密鑰。安裝完成後，到 App → 設定 → Claude API 密鑰即可驗證並儲存、更換或刪除密鑰。請到 console.anthropic.com 取得密鑰，密鑰會儲存在此 Mac 的鑰匙圈。未設定時會使用免費的 Google 翻譯，但可能受用量限制或失敗，亦不會為專業術語附上英文。安裝時亦會準備 Apple 日語語音資源，供日語授課使用。

語言選擇
主頁的「開始上課」及課堂頁面可分別選擇「介面語言」及「翻譯語言」；主頁右上角設有直接切換的入口。介面支援下列七種語言，切換會即時生效並儲存 ui_lang，浮動字幕隨之更改；分享觀看頁亦可自行選擇介面語言。翻譯目標為單選，課堂中切換只影響之後的新句子，已完成的句子不會重新翻譯。開始上課時可選「授課語言」：English 或 日本語，各自記住翻譯目標。日語授課可翻譯成四種中文、英語、韓語、法語及西班牙語（翻譯目標不能與授課語言相同）；專業術語括注日文原詞，課堂記錄的「授課語言」、原文行及智能摘要亦隨之改為日語。旁邊同學說中文時，會按語音語種判斷後捨棄，不會被當成日語。
介面語言: 简体中文, 繁體中文・台灣, 繁體中文・香港, English, Français, Español, 한국어
翻譯語言: 简体中文, 繁體中文・台灣, 粵語・香港, 粤语・中国大陆, Français・France, Français・Canada, Español・Internacional, Español・Latinoamérica, 한국어, 日本語, English
fr-FR 採法國法語；fr-CA 採加拿大法語，使用魁北克及 OQLF 用語。es 為國際西語；es-419 為以墨西哥用法為基礎的中性拉美西語，使用 ustedes、tú，不使用 voseo。四種中文分支各採當地慣用語；中國大陸粵語採簡體字及大陸用語。Claude 會嘗試在各領域專業術語後括註英文原詞；模型仍可能漏標，Google 後備不保證保留括註。Google 支援 fr-CA；es-419 要求成功，但本次兩句結果與 es 相同，不保證地區差異。ko-KR 為韓國標準韓語書面語，句尾統一使用「-습니다」體；ja-JP 為自然的課堂日語，統一使用です・ます體。

網課音訊及字幕匯出
網課：在主頁「音源」選擇電腦所有聲音或指定 App（macOS 14.4+）。首次按「要求音訊權限」，只須允許系統音訊錄製，毋須螢幕錄製。更改授權後請結束並重開 App。Echo360 請選播放課堂的瀏覽器；會收錄該瀏覽器所有分頁。App 重開或輸出裝置改變後會自動重新連接，短暫中斷可能漏字。面授課堂繼續選咪高峰。課堂記錄可匯出原文、譯文或雙語 SRT，採用 UTF-8 編碼，另存於記錄旁，不覆寫現有檔案。時間由開始收音計算，包括靜音、暫停及重新連接的間隔；續記接在上一段之後。舊記錄末句最多顯示 8 秒；字幕按今次課堂時間計時，不會跟隨影片快進或重播。記錄會標示網課、面授或混合音源。

課程術語表
開始上課頁的課程名稱下方有「課程術語表」。按「從課件匯入…」選擇 PDF、PPTX、DOCX、TXT 或 MD 檔案，App 會挑出課件中的專業術語（藥名、病名、縮寫、多字術語），儲存為 <存檔目錄>/術語表/<課程名稱>.txt；同名課程之後自動使用。有 Claude key 時以 Claude Haiku 挑選，會產生少量 API 費用，且只收錄課件中確實出現的字詞；沒有 key 時以本機規則挑選，較為粗略。按「開啟編輯」可直接編輯：每行一個術語，寫成「furosemide = 呋塞米」可指定譯法，井號開頭是註解，重新匯入不會覆蓋手寫內容。上課時術語表用於三處：Apple 即時辨識優先認出這些字詞；Whisper 校正時只提示與該句發音相近的幾個詞，避免憑空出現；Claude 翻譯時依指定譯法翻譯。目前只適用於英語授課。 同一行亦可按目標語言代碼指定多個固定譯名，例如 evidence-based practice | ko-KR=근거기반실무 | zh-Hans=循证实践。固定譯名優先於本課堂自動記下的用詞。

課堂控制
主頁設有開始上課、課堂記錄、功能介紹、設定、關於五頁，可按 1–5 或 ⌘1–⌘5 切換。課堂頁面的「暫停／繼續」或 P 可暫停新收音，暫停期間不儲存錄音，正在處理的句子仍會完成。「顯示譯文」切換譯文；A−/A+ 調整字體大小。選單列字幕圖像可調整浮動字幕、透明度、雙語／譯文／英文及鎖定（鎖定後點按會穿過字幕，狀態會自動記住）。分享連結只供觀看，無法控制暫停、翻譯目標或摘要。請保持上蓋開啟，程式無法阻止合蓋睡眠。每堂課的觀看連結都不同，課堂結束後舊連結隨即失效。

浮動字幕：關閉、移動、調整大小及透明度
關閉：按螢幕頂部選單列的字幕圖像，選擇「關閉浮動字幕」；在浮動字幕上按右鍵亦會出現同一個選單。課堂頁面，以及課堂進行期間的主頁，亦設有「關閉浮動字幕」按鈕。關閉浮動字幕不會結束課堂；如要重新開啟，按同一位置的「開啟浮動字幕」。移動及調整大小：在字幕內部按住拖曳即可移動位置；將滑鼠移到四條邊或四個角，游標變成調整大小的箭咀後拖曳，即可改變大小。鎖定：滑鼠停在字幕上時，右上角會出現 🔒，按一下即可鎖定；鎖定後點按、捲動及拖曳均會穿過字幕，直接操作後方的視窗，此時無法移動、調整大小或向上捲動翻看。解鎖：將滑鼠停在字幕上約半秒，右上角會出現小型 🔒，按一下即可；亦可按 ⌃⌥K，或從選單列圖像選擇「解鎖浮動字幕」。鎖定狀態會自動記住。調整：在主頁的「設定」可用滑桿調整浮動字幕字體大小及「浮動字幕背景透明度」（20%–95%，預設 78%），即時生效並自動記住；選單列圖像內的字體大小及透明度選項會與設定同步。按選單列的字幕圖示，或到「設定」的浮動字幕一欄開啟「只顯示譯文」。
用滾輪或觸控板向上捲動，可查看整堂課的字幕。捲回底部或按「返回最新內容」便會重新跟隨即時字幕。鎖定時無法捲動字幕，請先解鎖。
平面模式可調校背景不透明度，玻璃模式則可用「玻璃質感」滑桿由清透調至標準或磨砂。浮動字幕會即時預覽。

快速查詞與課堂回顧
按 ⌃⌥L，或按選單列、課堂工具列或浮動字幕上的放大鏡。輸入想說的詞語，按 Return 或稍等片刻。按一下揚聲器可以朗讀，再按一下會放慢速度。上課時會一併搜尋本課字幕及課程詞彙表。按 ⌃⌥1、⌃⌥3 或 ⌃⌥5，也可在課堂頁或浮動字幕選擇回顧時段。回顧需要 Claude API 金鑰，按重點可跳到相關字幕。可在「設定 → 一般 → 快捷鍵」逐項停用。使用分享連結的訪客只可觀看字幕。

結束及摘要
在課堂頁面或主頁的上課橫幅按「結束」，浮動字幕會關閉。摘要可在課堂頁面產生，亦可在主頁「課堂記錄」內對已儲存的課堂記錄產生或查看。摘要沿用翻譯目標的語言及地區規則，使用 Claude Sonnet 並產生 API 費用；沒有 key 時按鈕無法使用。按 ⌘Q 結束 App 時會先結束課堂並儲存記錄。關閉視窗預設會繼續上課，可在設定中改成關閉即結束。亦可用指令處理舊記錄：livetrans --summarize "路徑.md" --target fr-CA。按下「產生智能摘要」前，會先按記錄長度估算大約費用（例如「預計約 US$0.03」）並請你確認；完成後顯示實際 token 數及費用，同時寫入記錄旁的 .log。摘要使用 Claude Sonnet 的 medium 思考強度。

儲存及還原
預設目錄為 ~/Documents/实时翻译记录/。請保留同名 .md、.jsonl、.log；選存錄音為 .wav。JSONL 是還原依據；程式中斷後重新開啟同名課堂，選擇繼續即可補譯失敗句子。匯入舊 Markdown 會保留 .pre-v020 原文副本；仍可讀取 v0.2.0 的 zh 譯文事件。新 Markdown 標題及中繼資料按介面語言顯示，課堂原名保留於 JSONL。未辨識的音訊無法從文字記錄還原。 存檔檔案夾可在 App 的「設定」頁面更改，「課堂記錄」頁面可打開記錄或在 Finder 中顯示。

設定及指令
設定檔：~/Library/Application Support/实时翻译/config.json。例子：{"target":"fr-CA","ui_lang":"zh-Hant-TW"}。舊 target="fr" 會視為 fr-FR。首次介面語言按 macOS 偏好設定，之後記住選擇。執行安裝目錄下的 bin/livetrans --version 查看版本；--ui-lang en 暫時指定介面；--target es-419 指定翻譯目標。--share 分享觀看；--no-web 只顯示終端機；--asr whisper 使用純 Whisper。設定檔請勿存放 API key。
在「設定 → 外觀」可切換淺色、深色或跟隨系統，亦可選擇主題色、文字及譯文顏色。

儲存空間與存檔
在「設定 → 儲存空間與存檔」可以選擇新課堂的存檔檔案夾，並查看安裝檔案、快取、Whisper 模型、診斷記錄和課堂記錄所佔的空間。亦可清除安裝快取及診斷記錄。App 啟動時每天最多清除一次逾 30 天的診斷記錄。課堂記錄、摘要和詞彙表會保留。

更新及解除安裝
結束舊版 App，再開啟新版「安装.command」；重新安裝時 API key 留空會保留鑰匙圈項目。執行「卸载.command」可解除安裝，課堂記錄會保留；鑰匙圈中的 key 預設保留（如要刪除請回答 y，或執行「卸载.command --delete-key」），模型快取亦會另行詢問。每次重新安裝後 App 的簽署都會改變，系統或會重新詢問咪高峰及語音辨識權限。另一部 Mac 的首次權限、Gatekeeper 及整堂課長時間收音仍需實際確認。

© 2026 Zephyr Chen
以 MIT 許可證開源：可自由使用、修改、分發及作商業用途，須保留版權與許可聲明。詳見 LICENSE.txt。第三方組件適用各自的許可證。

==== Français ====

LiveTrans v0.4.9 Beta 4.9

Installer et démarrer
Mac avec puce Apple ou processeur Intel et macOS 14 ou ultérieur requis. Les Mac Intel utilisent le modèle plus léger Whisper small (environ 0,5 Go) et la vérification est plus lente. Décompressez l’archive, puis double-cliquez sur 安装.command, ou faites un clic droit et choisissez « Ouvrir ». Suivez les indications. Si macOS indique que le fichier ne peut pas être ouvert ou que le développeur ne peut pas être vérifié, assurez-vous que l’archive provient d’une source fiable. Dans Réglages Système → Confidentialité et sécurité, faites défiler la page jusqu’en bas, cliquez sur « Ouvrir quand même », puis confirmez. Vous pouvez aussi exécuter xattr -dr com.apple.quarantine ~/Downloads/livetrans dans Terminal, en adaptant le chemin au dossier décompressé, puis rouvrir le programme d’installation. Les archives ZIP reçues par AirDrop peuvent aussi être mises en quarantaine. La première installation nécessite Internet et un modèle d’environ 3,1 Go. Ouvrez ensuite ~/Applications/LiveTrans.app : c’est une fenêtre autonome, sans Terminal ni Safari. En présentiel, autorisez le microphone et la reconnaissance vocale. En ligne, autorisez le son système, sans enregistrement de l’écran, ainsi que les accès nécessaires à la reconnaissance. macOS peut redemander ces autorisations après une mise à jour. Appuyez sur Retour pour passer l’étape de la clé API. Après l’installation, ouvrez Réglages → Clé API Claude dans l’app pour vérifier et enregistrer la clé, la remplacer ou la supprimer. Créez-la sur console.anthropic.com. Elle est conservée dans le trousseau de ce Mac. Sans clé, LiveTrans utilise Google Traduction gratuitement, avec des limites possibles et sans les termes anglais entre parenthèses. L’installation prépare aussi les ressources de reconnaissance vocale japonaises d’Apple pour les cours en japonais.

Langues
L’accueil et la page du cours proposent des sélecteurs indépendants pour l’interface et la traduction ; l’accueil a un sélecteur bien visible en haut à droite. Sept langues d’interface figurent ci-dessous. Un changement est immédiat, enregistre ui_lang et met à jour les sous-titres flottants ; les spectateurs peuvent aussi choisir leur interface. Une seule langue de traduction à la fois. Un changement en cours n’affecte que les nouvelles phrases. Au début du cours, choisissez la « Langue du cours » : English ou 日本語 ; chacune garde sa propre langue de traduction. Un cours en japonais peut être traduit vers les quatre variantes de chinois, l’anglais, le coréen, le français et l’espagnol (la traduction ne peut pas être la langue du cours) ; les termes spécialisés gardent le japonais original entre parenthèses, et la « Langue du cours » de l’enregistrement, les lignes originales et les résumés suivent le japonais. Le chinois parlé par des voisins est reconnu à la voix et ignoré, sans être pris pour du japonais.
Langue de l’interface: 简体中文, 繁體中文・台灣, 繁體中文・香港, English, Français, Español, 한국어
Langue de traduction: 简体中文, 繁體中文・台灣, 粵語・香港, 粤语・中国大陆, Français・France, Français・Canada, Español・Internacional, Español・Latinoamérica, 한국어, 日本語, English
fr-FR suit l’usage de France ; fr-CA utilise le français canadien avec les usages québécois et la terminologie OQLF. es est international ; es-419 est un espagnol latino-américain neutre à base mexicaine, avec ustedes et tú, sans voseo. Les variantes chinoises suivent les usages locaux. Claude doit conserver les termes spécialisés anglais de tous domaines entre parenthèses, mais peut en oublier ; Google ne garantit pas ces indications. Google fr-CA fonctionne ; es-419 a réussi mais les deux résultats étaient identiques à es, sans garantie régionale. ko-KR est le coréen écrit standard de Corée du Sud, toujours au style formel en -습니다 ; ja-JP est un japonais naturel de cours, toujours au style poli です・ます.

Audio en ligne et export des sous-titres
Cours en ligne : choisissez Tout le son de l’ordinateur ou Application choisie dans Source audio (macOS 14.4+). Au premier lancement, cliquez sur Demander l’accès audio. Seul l’enregistrement du son système est nécessaire, sans accès à l’écran. Quittez et relancez l’app après toute modification de l’autorisation. Pour Echo360, sélectionnez le navigateur qui lit le cours ; tous ses onglets sont inclus. La connexion est rétablie après un redémarrage de l’app ou un changement de sortie audio ; de brèves coupures peuvent faire perdre des mots. En présentiel, gardez le microphone. Exportez les relevés en SRT UTF-8 : original, traduction ou bilingue. Les fichiers sont créés à côté du relevé, sans écrasement. Le minutage commence à la capture et inclut silences, pauses et reconnexions. Une reprise est ajoutée à la suite. Pour les anciens relevés, la dernière phrase reste affichée au maximum 8 secondes. Le minutage suit la séance, pas les déplacements dans la vidéo. La source est indiquée : en ligne, en présentiel ou mixte.

Glossaire du cours
Sur la page Commencer un cours, la ligne Glossaire du cours se trouve sous le nom du cours. Choisissez Importer des diapositives… et sélectionnez des fichiers PDF, PPTX, DOCX, TXT ou MD. L’app repère les termes techniques (médicaments, maladies, sigles, termes de plusieurs mots) et les enregistre dans <dossier d’archives>/术语表/<nom du cours>.txt ; les cours portant le même nom l’utilisent automatiquement. Avec une clé Claude, Claude Haiku choisit les termes, pour un faible coût d’API, et ne garde que ceux qui figurent réellement dans les diapositives. Sans clé, des règles locales sont utilisées et le résultat est plus approximatif. Ouvrir et modifier permet de le modifier : un terme par ligne, « furosemide = furosémide » impose une traduction, les lignes commençant par # sont des commentaires, et une nouvelle importation n’écrase jamais vos ajouts. Pendant le cours, le glossaire sert à trois endroits : la reconnaissance en direct d’Apple privilégie ces mots ; la correction Whisper ne reçoit que les quelques termes proches de la phrase en cours, pour ne pas en inventer ; Claude applique vos traductions imposées. Pour l’instant, cours en anglais uniquement. Une même ligne peut fixer une traduction pour plusieurs langues cibles, par exemple evidence-based practice | ko-KR=근거기반실무 | zh-Hans=循证实践. La traduction imposée est prioritaire sur celle mémorisée pendant le cours.

Pendant le cours
L’accueil comporte cinq sections (Commencer un cours, Historique, Fonctionnalités, Réglages, À propos) ; touches 1–5 ou ⌘1–⌘5. Sur la page du cours, Pause/Reprendre ou P suspend le nouvel audio ; les phrases en attente se terminent et l’audio suspendu n’est pas enregistré. Afficher la traduction masque ou affiche les traductions ; A−/A+ règle la taille. L’icône de sous-titres gère opacité, modes bilingue/traduction/anglais et verrouillage (les clics traversent alors les sous-titres ; le réglage est mémorisé). Les spectateurs ne peuvent ni mettre en pause, ni changer la traduction, ni demander de résumé. Gardez le capot ouvert : sa fermeture met le Mac en veille. Chaque cours reçoit un nouveau lien de visionnage ; l’ancien cesse de fonctionner à la fin du cours.

Sous-titres flottants : fermer, déplacer, redimensionner et régler l’opacité
Fermer : cliquez sur l’icône en forme de bulle de sous-titres dans la barre des menus, en haut de l’écran, puis choisissez « Fermer les sous-titres flottants » ; un clic droit sur les sous-titres flottants ouvre le même menu. La page du cours, ainsi que l’accueil pendant un cours, ont aussi un bouton « Fermer les sous-titres flottants ». Les fermer ne met pas fin au cours ; pour les rouvrir, utilisez « Ouvrir les sous-titres flottants » au même endroit. Déplacer et redimensionner : faites glisser l’intérieur des sous-titres pour les déplacer ; placez le pointeur sur un bord ou un coin et, lorsqu’il devient une flèche de redimensionnement, faites glisser pour changer la taille. Verrouiller : survolez les sous-titres et cliquez sur 🔒 en haut à droite. Une fois verrouillés, les clics, le défilement et les glissements passent à travers les sous-titres jusqu’à la fenêtre située derrière ; ils ne peuvent alors être ni déplacés, ni redimensionnés, ni remontés. Pour déverrouiller, survolez les sous-titres environ une demi-seconde et cliquez sur le petit 🔒 qui apparaît en haut à droite, appuyez sur ⌃⌥K ou choisissez « Déverrouiller les sous-titres flottants » depuis l’icône de la barre des menus. Le verrouillage est mémorisé. Régler : dans Réglages (accueil), des curseurs règlent la taille du texte et l’« Opacité du fond des sous-titres flottants » (20 %–95 %, 78 % par défaut) ; les changements s’appliquent immédiatement et sont mémorisés. Les choix de taille et d’opacité de l’icône de la barre des menus restent synchronisés avec les Réglages. Activez « Afficher uniquement la traduction » depuis la bulle de sous-titres de la barre des menus ou dans la rubrique Sous-titres flottants des réglages.
Faites défiler vers le haut pour relire les sous-titres du cours. Revenez en bas ou choisissez « Aller aux derniers sous-titres » pour reprendre le suivi. Déverrouillez les sous-titres avant de faire défiler.
En mode Fond uni, réglez l’opacité du fond. En mode Verre, le curseur Finition du verre va du transparent au dépoli en passant par le rendu standard. Les sous-titres flottants se mettent à jour en direct.

Recherche de mots et récapitulatifs
Appuyez sur ⌃⌥L ou sélectionnez la loupe dans la barre des menus, la barre d’outils du cours ou les sous-titres flottants. Saisissez le mot que vous cherchez, puis appuyez sur Retour ou patientez un instant. Cliquez sur le haut-parleur pour écouter le mot, puis une seconde fois pour ralentir la prononciation. Pendant le cours, la recherche parcourt aussi les sous-titres et le glossaire. Pour un récapitulatif, appuyez sur ⌃⌥1, ⌃⌥3 ou ⌃⌥5, ou choisissez la durée dans le cours ou les sous-titres flottants. Une clé API Claude est nécessaire. Sélectionnez un point pour retrouver le sous-titre correspondant. Chaque raccourci peut être désactivé dans Réglages → Général → Raccourcis clavier. Les invités peuvent uniquement consulter les sous-titres.

Terminer et résumer
Cliquez sur Terminer sur la page du cours ou dans le bandeau de l’accueil. Les sous-titres flottants se ferment au début de l’enregistrement. Le résumé se génère sur la page du cours ou, pour n’importe quel enregistrement, depuis l’historique de l’accueil. Il suit la langue et la variante de traduction ; les appels Claude Sonnet sont payants. Le bouton est indisponible sans clé API. Fermer la fenêtre ou faire ⌘Q termine d’abord le cours et enregistre. Anciens fichiers, depuis Terminal : livetrans --summarize "chemin.md" --target fr-CA. Avant de générer un résumé, l’app estime le coût d’après la longueur de l’enregistrement (par exemple « environ US$0.03 ») et demande confirmation ; ensuite, elle affiche les jetons et le coût réels et les inscrit dans le .log à côté de l’enregistrement. Les résumés utilisent Claude Sonnet en effort moyen (medium).

Notes et récupération
Dossier par défaut : ~/Documents/实时翻译记录/. Conservez ensemble .md, .jsonl et .log ; l’audio facultatif est en .wav. JSONL permet la récupération. Rouvrez le même cours et reprenez pour retraduire les phrases en échec. L’import d’un ancien Markdown garde une copie .pre-v020 ; les événements zh de v0.2.0 restent lisibles. Titres et métadonnées Markdown suivent l’interface ; le nom original du cours reste dans JSONL. L’audio non reconnu ne peut pas être récupéré du texte. Le dossier se change dans Réglages ; l’Historique permet d’ouvrir un enregistrement ou de l’afficher dans le Finder.

Réglages et commandes
Réglages : ~/Library/Application Support/实时翻译/config.json. Exemple : {"target":"fr-CA","ui_lang":"zh-Hant-TW"}. L’ancienne valeur target="fr" devient fr-FR. L’interface suit d’abord les préférences macOS, puis mémorise le choix. Lancez bin/livetrans --version dans le dossier d’installation ; --ui-lang en définit l’interface et --target es-419 la traduction. --share partage le visionnage ; --no-web utilise Terminal seul ; --asr whisper utilise Whisper seul. Ne placez pas de clé API dans config.
Dans Réglages → Apparence, choisissez le mode clair, sombre ou selon le système, ainsi que les couleurs d’accentuation, du texte et de la traduction.

Stockage et archives
Dans Réglages → Stockage et archives, choisissez le dossier des prochains cours et consultez l’espace occupé par l’installation, le cache, le modèle Whisper, les journaux de diagnostic et les transcriptions. Vous pouvez effacer le cache d’installation et les journaux. Au démarrage, LiveTrans efface les journaux de plus de 30 jours, au plus une fois par jour. Les transcriptions, résumés et glossaires sont conservés.

Mise à jour et désinstallation
Quittez l’ancienne app, puis ouvrez le nouveau fichier 安装.command. Laissez la clé vide à la réinstallation pour conserver le trousseau. 卸载.command supprime l’installation et conserve les notes ; la clé du trousseau est conservée par défaut (répondez y, ou lancez 卸载.command --delete-key, pour la supprimer), et la suppression du cache est demandée séparément. La signature de l’app change à chaque réinstallation : macOS peut redemander l’accès au microphone et à la reconnaissance vocale. Les premières autorisations, Gatekeeper sur un autre Mac et un cours complet restent à vérifier en situation réelle.

© 2026 Zephyr Chen
Logiciel libre sous licence MIT : utilisation, modification, redistribution et usage commercial autorisés, à condition de conserver l’avis de copyright et de licence. Voir LICENSE.txt. Les composants tiers conservent leurs propres licences.

==== Español ====

LiveTrans v0.4.9 Beta 4.9

Instalar e iniciar
Requiere un Mac con chip de Apple o procesador Intel y macOS 14 o posterior. Los Mac con Intel usan el modelo más ligero Whisper small (unos 0,5 GB) y la verificación es más lenta. Descomprima el archivo y haga doble clic en 安装.command, o haga clic derecho y elija «Abrir». Siga las indicaciones. Si macOS indica que no puede abrir el archivo o verificar al desarrollador, compruebe que el paquete sea de confianza. En Ajustes del Sistema → Privacidad y seguridad, desplácese hasta el final, seleccione «Abrir de todos modos» y confirme. También puede ejecutar xattr -dr com.apple.quarantine ~/Downloads/livetrans en Terminal, con la ruta real de la carpeta descomprimida, y volver a abrir el instalador. Los archivos ZIP recibidos por AirDrop también pueden quedar en cuarentena. La primera instalación necesita Internet y unos 3,1 GB para el modelo. Después abra ~/Applications/LiveTrans.app: es una ventana independiente que ya no usa Terminal ni Safari. En clases presenciales, permite el micrófono y el reconocimiento de voz. En línea, permite grabar el audio del sistema, sin grabar la pantalla, y los permisos que requiera el reconocimiento. macOS puede volver a pedirlos tras una actualización. Pulse Intro para omitir la clave de API durante la instalación. Después, abra Ajustes → Clave de API de Claude en la app para verificar y guardar la clave, cambiarla o eliminarla. Cree la clave en console.anthropic.com. Se guarda en el llavero de este Mac. Sin clave, LiveTrans usa Google Traductor gratis, que puede limitar las solicitudes o fallar y no incluye los términos en inglés entre paréntesis. La instalación también prepara los recursos de voz de Apple en japonés para las clases en japonés.

Idiomas
La pantalla de inicio y la página de la clase permiten elegir de forma independiente el idioma de interfaz y el de traducción; el inicio tiene un selector bien visible arriba a la derecha. Los siete idiomas de interfaz se indican abajo. Los cambios son inmediatos, guardan ui_lang y actualizan los subtítulos flotantes; los espectadores también pueden elegir su interfaz. Solo se elige un destino de traducción. Cambiarlo durante la clase afecta únicamente a frases nuevas. Al empezar la clase, elija el «Idioma de la clase»: English o 日本語; cada uno recuerda su propio idioma de traducción. Una clase en japonés puede traducirse a las cuatro variantes de chino, inglés, coreano, francés y español (la traducción no puede ser el idioma de la clase); los términos especializados conservan el japonés original entre paréntesis, y el «Idioma de la clase» del registro, las líneas originales y los resúmenes siguen el japonés. El chino que hablen compañeros cercanos se identifica por la voz y se descarta, sin confundirlo con japonés.
Idioma de la interfaz: 简体中文, 繁體中文・台灣, 繁體中文・香港, English, Français, Español, 한국어
Idioma de traducción: 简体中文, 繁體中文・台灣, 粵語・香港, 粤语・中国大陆, Français・France, Français・Canada, Español・Internacional, Español・Latinoamérica, 한국어, 日本語, English
fr-FR utiliza francés de Francia y fr-CA francés canadiense con usos de Quebec y terminología OQLF. es es internacional; es-419 es latinoamericano neutro de base mexicana, con ustedes y tú, sin voseo. Los destinos chinos siguen sus usos locales. Se pide a Claude conservar entre paréntesis los términos especializados ingleses de cualquier campo, aunque puede omitir algunos; Google no garantiza estas anotaciones. Google fr-CA funciona; es-419 respondió, pero los dos resultados coincidieron con es, sin garantía de variante regional. ko-KR es el coreano escrito estándar de Corea del Sur, siempre en el estilo formal -습니다; ja-JP es japonés natural de clase, siempre en el estilo cortés です・ます.

Audio en línea y exportación de subtítulos
Clases en línea: elija Todo el audio de la computadora o Aplicación seleccionada en Fuente de audio (macOS 14.4+). La primera vez, pulse Solicitar acceso al audio. Solo necesita permitir la grabación del audio del sistema, sin acceso a la pantalla. Cierre y vuelva a abrir la app si cambia el permiso. Para Echo360, seleccione el navegador que reproduce la clase; se incluyen todas sus pestañas. La conexión se restablece al reiniciar la app o cambiar la salida de audio; los cortes breves pueden hacer que se pierdan palabras. En clase presencial, use el micrófono. Exporte los registros a SRT UTF-8 con el original, la traducción o ambos. Se guardan junto al registro, sin sobrescribir archivos. El tiempo empieza al captar audio e incluye silencios, pausas y reconexiones. Las sesiones reanudadas se añaden a continuación. En registros antiguos, la última frase dura hasta 8 segundos. Los tiempos siguen la sesión, no los saltos ni las repeticiones del vídeo. Se indica si la fuente es en línea, presencial o mixta.

Glosario del curso
En la página Empezar la clase, debajo del nombre del curso está la fila Glosario del curso. Elija Importar diapositivas… y seleccione archivos PDF, PPTX, DOCX, TXT o MD. La app extrae los términos técnicos (fármacos, enfermedades, siglas, términos de varias palabras) y los guarda en <carpeta de archivo>/术语表/<nombre del curso>.txt; las clases con el mismo nombre de curso lo usan automáticamente. Con una clave de Claude, Claude Haiku elige los términos, con un pequeño coste de API, y solo conserva los que aparecen de verdad en las diapositivas. Sin clave se usan reglas locales y el resultado es más aproximado. Abrir y editar le permite editarlo: un término por línea, escriba «furosemide = furosemida» para fijar una traducción, las líneas que empiezan por # son comentarios y volver a importar nunca sobrescribe lo que usted escribió. Durante la clase el glosario se usa en tres sitios: el reconocimiento en directo de Apple da prioridad a estas palabras; la corrección de Whisper solo recibe los pocos términos que suenan como la frase actual, para no inventar términos; y Claude usa sus traducciones fijadas. Por ahora, solo clases en inglés. Una misma línea admite traducciones fijas para varios idiomas de destino, por ejemplo evidence-based practice | ko-KR=근거기반실무 | zh-Hans=循证实践. La traducción fija tiene prioridad sobre la que se recuerda durante la clase.

Durante la clase
La pantalla de inicio tiene cinco secciones (Empezar la clase, Historial, Funciones, Ajustes, Acerca de); use las teclas 1–5 o ⌘1–⌘5. En la página de la clase, Pausar/Continuar o P detiene el audio nuevo; no se guarda audio durante la pausa y las frases pendientes terminan. Mostrar traducción alterna los subtítulos traducidos; A−/A+ cambia el tamaño. El icono de subtítulos controla opacidad, modos bilingüe/traducción/inglés y el bloqueo (los clics atraviesan los subtítulos bloqueados; se recuerda). Los espectadores no pueden pausar, cambiar el destino ni pedir resúmenes. Mantenga la tapa abierta: cerrarla activa el reposo. Cada clase recibe un enlace nuevo; el anterior deja de funcionar cuando termina la clase.

Subtítulos flotantes: cerrar, mover, cambiar el tamaño y ajustar la opacidad
Cerrar: pulse el icono de burbuja de subtítulos de la barra de menús, en la parte superior de la pantalla, y elija «Cerrar los subtítulos flotantes»; al hacer clic derecho en los subtítulos flotantes se abre el mismo menú. La página de la clase y, durante una clase, la pantalla de inicio también tienen el botón «Cerrar los subtítulos flotantes». Cerrarlos no termina la clase; para volver a abrirlos, use «Abrir los subtítulos flotantes» en el mismo lugar. Mover y cambiar el tamaño: arrastre el interior de los subtítulos para moverlos; lleve el puntero a cualquier borde o esquina y, cuando se convierta en una flecha de cambio de tamaño, arrastre para ajustar el tamaño. Bloquear: coloque el puntero sobre los subtítulos y haga clic en 🔒, arriba a la derecha. Una vez bloqueados, los clics, el desplazamiento y los arrastres atraviesan los subtítulos hasta la ventana que hay detrás, y no se pueden mover, redimensionar ni desplazar hacia atrás. Para desbloquearlos, mantenga el puntero sobre los subtítulos durante medio segundo y haga clic en el pequeño 🔒 que aparece arriba a la derecha, pulse ⌃⌥K o elija «Desbloquear los subtítulos flotantes» en el icono de la barra de menús. El bloqueo se recuerda. Ajustar: en Ajustes (pantalla de inicio), los deslizadores controlan el tamaño del texto y la «Opacidad del fondo de los subtítulos flotantes» (20%–95%, 78% por defecto); los cambios se aplican al instante y se recuerdan. Las opciones de tamaño y opacidad del icono de la barra de menús permanecen sincronizadas con Ajustes. Active «Mostrar solo la traducción» desde el icono de subtítulos de la barra de menús o en la sección Subtítulos flotantes de Ajustes.
Desplácese hacia arriba para consultar los subtítulos de toda la clase. Vuelva al final o pulse « Ir a lo más reciente » para retomar el seguimiento. Desbloquee los subtítulos antes de desplazarse.
En el modo Plano, ajusta la opacidad del fondo. En el modo Cristal, usa Acabado del cristal para pasar de transparente a estándar o esmerilado. Los subtítulos flotantes se actualizan al instante.

Búsqueda de palabras y resúmenes
Pulsa ⌃⌥L o selecciona la lupa en la barra de menús, en la barra del aula o en los subtítulos flotantes. Escribe la palabra que quieras decir y pulsa Retorno o espera un instante. Pulsa el altavoz para escucharla y vuelve a pulsarlo para oírla más despacio. Durante la clase, también se consultan los subtítulos y el glosario del curso. Pulsa ⌃⌥1, ⌃⌥3 o ⌃⌥5, o elige la duración en el aula o en los subtítulos flotantes. Para el resumen necesitas una clave de API de Claude. Selecciona un punto para ir al subtítulo en el que se basa. Puedes desactivar cada atajo en Ajustes → General → Atajos de teclado. Los invitados que entren con el enlace compartido solo pueden ver los subtítulos.

Finalizar y resumir
Pulse Finalizar en la página de la clase o en el aviso de clase activa del inicio. Los subtítulos flotantes se cierran al empezar el guardado. El resumen se genera en la página de la clase o, para un registro finalizado guardado, desde el historial de la pantalla de inicio. Sigue el idioma y la variante del destino mediante llamadas de pago a Claude Sonnet. Sin clave API, el botón no está disponible. Pulsar ⌘Q guarda el registro y finaliza la clase. Por defecto, cerrar la ventana deja la clase activa. Apuntes anteriores, desde Terminal: livetrans --summarize "ruta.md" --target fr-CA. Antes de generar un resumen, la app estima el coste según la longitud del registro (por ejemplo, «aproximadamente US$0.03») y pide confirmación; al terminar, muestra los tokens y el coste reales y los anota en el .log junto al registro. Los resúmenes usan Claude Sonnet con esfuerzo medio (medium).

Apuntes y recuperación
Carpeta predeterminada: ~/Documents/实时翻译记录/. Conserve juntos .md, .jsonl y .log; el audio opcional es .wav. JSONL permite recuperar la sesión. Reabra la misma clase y continúe para reintentar traducciones fallidas. Al importar Markdown antiguo se guarda una copia .pre-v020; los eventos zh de v0.2.0 siguen siendo compatibles. Los títulos y metadatos Markdown siguen la interfaz; el nombre original permanece en JSONL. El audio no reconocido no puede recuperarse del registro de texto. La carpeta se cambia en Ajustes; el Historial permite abrir un registro o mostrarlo en el Finder.

Configuración y comandos
Configuración: ~/Library/Application Support/实时翻译/config.json. Ejemplo: {"target":"fr-CA","ui_lang":"zh-Hant-TW"}. El valor anterior target="fr" se lee como fr-FR. La interfaz inicial sigue macOS y recuerda las elecciones posteriores. Ejecute bin/livetrans --version en la carpeta instalada; --ui-lang en cambia la interfaz y --target es-419 la traducción. --share comparte la visualización; --no-web usa solo Terminal; --asr whisper usa solo Whisper. No guarde claves API en config.
En Configuración → Apariencia, elija el modo claro, oscuro o según el sistema, así como los colores de acento, del texto y de la traducción.

Almacenamiento y archivos
En Ajustes → Almacenamiento y archivos, elija dónde guardar las próximas clases y consulte cuánto ocupan la instalación, la caché, el modelo de Whisper, los registros de diagnóstico y las transcripciones. Puede borrar la caché de instalación y los registros de diagnóstico. Al iniciarse, LiveTrans elimina los registros de diagnóstico de más de 30 días, como máximo una vez al día. Las transcripciones, los resúmenes y los glosarios se conservan.

Actualizar y desinstalar
Cierre la app anterior y abra el nuevo archivo 安装.command. Deje la clave vacía al reinstalar para conservarla en el llavero. 卸载.command elimina la instalación y conserva los apuntes; la clave del llavero se conserva de forma predeterminada (responda y, o ejecute 卸载.command --delete-key, para eliminarla) y se pregunta por separado si se elimina la caché. La firma de la app cambia con cada reinstalación, así que macOS puede volver a pedir acceso al micrófono y al reconocimiento de voz. Los permisos iniciales, Gatekeeper en otro Mac y una clase completa aún requieren comprobación real.

© 2026 Zephyr Chen
Código abierto bajo la licencia MIT: puede usarlo, modificarlo, redistribuirlo y comercializarlo libremente, conservando el aviso de copyright y de licencia. Consulte LICENSE.txt. Los componentes de terceros conservan sus propias licencias.

==== 한국어 ====

LiveTrans v0.4.9 Beta 4.9

설치 및 시작
Apple Silicon 또는 Intel 프로세서가 탑재된 Mac과 macOS 14 이상이 필요합니다. Intel Mac에서는 더 작은 Whisper small 모델(약 0.5GB)을 사용하며 보정이 더 느립니다. 패키지의 압축을 풀고 ‘安装.command’를 이중 클릭하거나 보조 클릭한 다음 ‘열기’를 선택하세요. 화면의 안내에 따라 진행하세요. macOS에서 차단하면 시스템 설정 → 개인정보 보호 및 보안에서 ‘확인 없이 열기’를 선택한 후 확인하세요. 첫 설치에서는 Whisper 모델 약 3.1GB를 다운로드합니다. 앱을 열고 권한을 허용한 다음 강의 이름과 번역 언어를 선택하고 ‘강의 시작’을 클릭하세요.

언어
홈과 강의 페이지에서 인터페이스 언어와 번역 언어를 각각 선택할 수 있습니다. 홈 오른쪽 상단에서 일곱 가지 인터페이스 언어 중 하나를 선택하세요. 영어와 일본어 강의를 지원하며, 선택할 수 있는 번역 언어는 강의 언어에 따라 달라집니다.
인터페이스 언어: 简体中文, 繁體中文・台灣, 繁體中文・香港, English, Français, Español, 한국어
번역 언어: 简体中文, 繁體中文・台灣, 粵語・香港, 粤语・中国大陆, Français・France, Français・Canada, Español・Internacional, Español・Latinoamérica, 한국어, 日本語, English
fr-FR은 프랑스 프랑스어, fr-CA는 퀘벡의 용어를 사용하는 캐나다 프랑스어입니다. es는 국제 스페인어, es-419는 멕시코 표현을 바탕으로 한 중립적인 라틴 아메리카 스페인어입니다. 홍콩과 중국 본토의 광둥어는 각각 현지 표현을 사용합니다.

온라인 오디오 및 자막 내보내기
온라인 강의는 오디오 소스에서 ‘컴퓨터의 모든 오디오’ 또는 ‘선택한 앱’을 선택하세요(macOS 14.4 이상). 처음 사용할 때는 ‘오디오 접근 요청’을 클릭하세요. 시스템 오디오 녹음만 허용하면 됩니다. 권한을 변경한 뒤 앱을 다시 여세요. Echo360은 강의를 재생하는 브라우저를 선택하세요. 브라우저의 모든 탭이 포함됩니다. 앱을 다시 열거나 출력 기기를 변경하면 자동으로 다시 연결되지만 잠깐의 공백으로 일부 단어를 놓칠 수 있습니다. 대면 강의에서는 ‘마이크’를 사용하세요. ‘강의 기록’에서 원문, 번역 또는 둘 다를 UTF-8 SRT로 내보낼 수 있습니다. 기존 파일은 덮어쓰지 않습니다. 시간은 오디오 수집 시점부터 계산하며 무음, 일시 정지 및 재연결 구간을 포함합니다. 이어서 작성한 기록은 이전 구간 뒤에 붙습니다. 오래된 기록의 마지막 자막은 최대 8초 동안 표시됩니다. 자막 시간은 동영상 재생 위치가 아닌 강의 기록 시간을 따릅니다. 기록에 온라인·대면·혼합 오디오 소스가 표시됩니다.

강의 용어집
‘강의 시작’ 페이지의 강의 이름 아래에서 ‘강의 자료에서 가져오기’를 선택한 후 PDF, PPTX, DOCX, TXT 또는 MD 파일을 고르세요. 전문 용어를 추출하여 <기록 폴더>/术语表/<강의 이름>.txt에 저장합니다. 이름이 같은 강의에는 자동으로 적용됩니다. Claude 키가 있으면 Claude Haiku가 소액의 API 비용으로 자료에 실제로 등장한 용어만 고릅니다. 키가 없으면 이 Mac에서 규칙에 따라 추출합니다. ‘열어서 편집’을 선택하고 한 줄에 용어 하나를 입력하세요. ‘furosemide = 푸로세미드’처럼 번역을 지정할 수 있으며 #으로 시작하는 줄은 주석입니다. 다시 가져와도 기존 내용은 덮어쓰지 않습니다. Apple 음성 인식은 용어집에 있는 단어를 우선 인식하고, Whisper는 발음이 비슷한 용어만 교정에 참고합니다. Claude는 지정된 번역을 사용합니다. 현재 영어 강의에서만 사용할 수 있습니다. 한 줄에 대상 언어별 고정 번역어를 여러 개 지정할 수 있습니다. 예를 들어 evidence-based practice | ko-KR=근거기반실무 | zh-Hans=循证实践처럼 적으세요. 고정 번역어는 강의 중에 기억한 번역어보다 우선합니다.

강의 중
홈에는 강의 시작, 강의 기록, 기능 소개, 설정, 정보가 있습니다. 1~5 또는 ⌘1~⌘5로 전환하세요. 강의 페이지에서 P를 누르거나 ‘일시 정지’를 선택하면 새 오디오 수집이 멈춥니다. 일시 정지 중에는 소리가 저장되거나 번역되지 않습니다. ‘계속’을 선택하면 다시 듣기 시작합니다. 공유 링크를 열면 브라우저에서 자막을 볼 수 있습니다.

플로팅 자막 닫기, 이동 및 크기 조절
플로팅 자막을 닫으려면 메뉴 막대의 자막 아이콘이나 자막의 보조 클릭 메뉴에서 ‘플로팅 자막 닫기’를 선택하세요. 강의 페이지와 홈의 진행 중 배너에서도 열고 닫을 수 있습니다. 자막을 닫아도 강의는 계속됩니다. 자막 내부를 드래그하면 이동하며, 가장자리나 모서리를 드래그하면 크기를 조절할 수 있습니다. 자막 위에 포인터를 올리고 오른쪽 상단의 🔒를 클릭하면 잠기고, 클릭과 스크롤이 뒤의 윈도우로 전달됩니다. 잠금을 해제하려면 포인터를 약 0.5초간 올려 나타나는 🔒를 클릭하거나 ⌃⌥K를 누르세요. 메뉴 막대에서도 잠금을 해제할 수 있으며 잠금 상태는 저장됩니다. 설정과 메뉴 막대에서 자막 크기와 배경 불투명도를 조절하거나 번역만 표시하도록 설정할 수 있습니다.
위로 스크롤하면 이전 자막을 볼 수 있습니다. 맨 아래로 스크롤하거나 ‘최신 자막으로 이동’을 선택하면 새 자막이 자동으로 표시됩니다. 스크롤하려면 먼저 잠금을 해제하세요.
단색 배경에서는 배경 불투명도를 조절하세요. 유리 패널에서는 ‘유리 질감’으로 투명, 표준, 불투명 사이를 조절하세요. 변경 사항은 플로팅 자막에 바로 반영됩니다.

빠른 용어 검색 및 강의 되짚기
⌃⌥L을 누르거나 메뉴 막대, 강의 도구 막대 또는 플로팅 자막에서 돋보기를 선택하세요. 알고 싶은 단어를 입력한 다음 Return 키를 누르거나 잠시 기다리세요. 스피커를 한 번 클릭하면 발음을, 다시 클릭하면 느린 발음을 들을 수 있습니다. 강의 중에는 해당 강의의 자막과 용어집도 검색합니다. ⌃⌥1, ⌃⌥3, ⌃⌥5를 누르거나 강의 페이지 또는 플로팅 자막에서 시간 범위를 선택하세요. 강의 되짚기에는 Claude API 키가 필요합니다. 항목을 선택하면 출처 자막으로 이동합니다. 설정 → 일반 → 키보드 단축키에서 각 단축키를 끌 수 있습니다. 공유 링크에서는 자막만 볼 수 있습니다.

종료 및 요약
강의 페이지 또는 홈의 진행 중 배너에서 ‘종료’를 선택하면 저장이 시작되고 플로팅 자막이 닫힙니다. 강의 페이지나 ‘강의 기록’에서 요약을 생성할 수 있습니다. 요약은 번역 언어로 작성되며 Claude Sonnet 사용량에 따라 비용이 부과됩니다. API 키가 없으면 요약을 생성할 수 없습니다. ⌘Q로 앱을 종료하면 강의를 마치고 기록을 저장합니다. 기본적으로 윈도우만 닫으면 강의는 계속됩니다. 터미널에서 livetrans --summarize "path.md" --target fr-CA 명령으로 기존 기록도 요약할 수 있습니다. 생성 전 예상 비용을, 생성 후 실제 사용량과 비용을 표시하고 .log 파일에 남깁니다. 요약은 Claude Sonnet의 중간 추론 수준을 사용합니다.

기록 및 복구
기본 폴더는 ~/Documents/实时翻译记录/입니다. 이름이 같은 .md, .jsonl, .log 및 오디오를 저장한 경우 .wav를 함께 보관하세요. 복구에는 JSONL을 사용합니다. 같은 이름으로 강의를 열고 이어서 작성하면 번역에 실패한 문장을 다시 번역할 수 있습니다. 이전 Markdown 기록을 가져오면 .pre-v020 사본을 보관하며, v0.2.0의 zh 이벤트도 읽을 수 있습니다. 새 Markdown의 제목과 메타데이터는 인터페이스 언어를 따르고 JSONL의 원래 강의 이름은 유지됩니다. 인식하지 못한 음성은 텍스트 로그에서 복원할 수 없습니다. 설정의 ‘저장 공간 및 강의 기록’에서 폴더를 변경할 수 있습니다.

설정 및 명령어
설정 파일은 ~/Library/Application Support/实时翻译/config.json에 있습니다. 예: {"target":"ko-KR","ui_lang":"ko"}. 기존 target="fr"은 fr-FR로 해석됩니다. 최초 인터페이스 언어는 macOS를 따릅니다. 사용 가능한 명령어는 livetrans --help로 확인하세요.

저장 공간 및 강의 기록
설정 → 저장 공간 및 강의 기록에서 기록 폴더를 선택하고 설치 파일, Whisper 모델, 진단 로그 및 강의 기록의 크기를 확인하세요. 설치 캐시와 진단 로그를 지울 수 있습니다. 하루에 한 번 앱을 열 때 30일이 지난 진단 로그를 정리합니다. 강의 기록, 요약 및 용어집은 유지됩니다.

업데이트 및 제거
기존 앱을 종료한 다음 새 ‘安装.command’를 여세요. 다시 설치할 때 API 키를 입력하지 않으면 기존 키체인 항목이 유지됩니다. ‘卸载.command’를 실행하면 앱을 제거할 수 있습니다. 강의 기록은 유지되며 키체인 항목과 Whisper 모델 캐시는 선택하여 삭제할 수 있습니다.

© 2026 Zephyr Chen
MIT 라이선스로 공개된 오픈 소스입니다. 저작권 및 라이선스 고지를 유지하면 자유롭게 사용, 수정, 재배포하고 상업적으로 이용할 수 있습니다. LICENSE.txt를 참조하세요. 타사 구성 요소에는 각각의 라이선스가 적용됩니다.
