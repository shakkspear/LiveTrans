<p align="center"><img src="src/AppIcon.png" width="96" alt="LiveTrans icon"></p>

# LiveTrans

[简体中文](README.zh-CN.md) · [Full manual in 7 languages](README.txt) · [Changelog (Chinese)](CHANGELOG.md) · [MIT License](LICENSE.txt)

Live bilingual captions for lectures, on your Mac. LiveTrans listens to an English or Japanese class, transcribes it on the device, translates each sentence, and saves a bilingual record you can review afterwards.

I built it for my own classes. It is beta software (v0.4.9).

![English nursing lecture with Simplified Chinese translations on the class page and in floating captions](docs/images/hero-en.png)

## What it does

- **Live captions** in a class page and in a floating window that stays above your slides. Lock the window and clicks pass through it.
- **In-person or online classes**: use the microphone, or capture system audio from all apps or one app (macOS 14.4+).
- **11 translation targets**: Simplified Chinese, Traditional Chinese (Taiwan), Cantonese (Hong Kong and mainland China), French (France and Canada), Spanish (international and Latin America), Korean, Japanese and English. The interface comes in 7 languages.
- **Course glossaries**: import terms from PDF, PPTX, DOCX, TXT or MD slides to help recognition and keep translations consistent.
- **Records**: Markdown and JSONL for every class, SRT export, and optional AI summaries with a cost estimate first.

![Floating English and Chinese captions over a lecture slide about early signs of deterioration](docs/images/overlay-en.png)

![Start a class with a course glossary, microphone input, English speech and Simplified Chinese translation](docs/images/start-en.png)

![Class records grouped by date with summary and subtitle export controls](docs/images/records-en.png)

## Requirements

- macOS 14 or later. Apple's newer on-device speech recognizer needs macOS 26; older systems use the previous one.
- Apple silicon, or Intel. **Intel support has only been tested under Rosetta, never on a real Intel Mac.** Reports are welcome.
- Xcode Command Line Tools. The installer compiles the native parts on your Mac.
- About 3.1 GB for the Whisper model (about 0.5 GB on Intel).

## Install

```sh
git clone https://github.com/shakkspear/LiveTrans.git
cd LiveTrans
./安装.command
```

Then open `~/Applications/LiveTrans.app`. The app is ad-hoc signed and not notarized. macOS may ask for microphone and speech recognition access again after each update. Run `./卸载.command` to uninstall; your class records stay.

## Translation engines

| | Without an API key | With your own Claude API key |
|---|---|---|
| Engine | Google Translate web endpoint | Claude |
| Cost | Free | Billed to your Anthropic account |
| English terms kept in brackets | No | Usually |
| Summaries and catch-up | No | Yes |

The free option calls an **unofficial, undocumented Google endpoint**. It can be rate limited or stop working at any time.

## Privacy

- Speech recognition runs on your Mac. LiveTrans does not upload audio.
- Transcribed **text** goes to Google or Anthropic for translation. Summaries go to Anthropic.
- The API key is stored in the macOS Keychain.
- The optional viewing link uses a temporary Cloudflare tunnel and needs `cloudflared` installed separately. Anyone with the link can read the captions until the class ends.
- **Ask before you record or transcribe a class**, and follow your school's rules and local law.

Recognition and translation make mistakes. Do not rely on them for clinical, legal, financial or other high-stakes decisions.

## Development

The app is Python 3.12 with native Swift components. After installing, run the tests with the installed environment:

```sh
"$HOME/Library/Application Support/实时翻译/.venv/bin/python" -m unittest discover -s tests
```

- `src/`: recognition, translation, sessions and the web interface
- `native/`: app window, floating captions, Apple speech and system audio
- `bench/`: recognition benchmark using synthetic lectures ([notes in Chinese](bench/README.md))
- Interface text lives in `src/i18n.json`. Run `python3 src/generate_i18n.py` after editing it.

Bug reports should include your macOS version, chip and LiveTrans version. Remove private class content from logs first.

## Credits

System audio capture was informed by [Cicada](https://github.com/wquguru/cicada) (Apache-2.0) and [Mimi](https://github.com/yuxino/Mimi) (MIT). See [third-party notices](docs/THIRD_PARTY_NOTICES.txt). Much of the code was written with AI coding agents.
