# Khaled OCR

**Version 1.0.0**

[النسخة العربية](README.ar.md)

Reads any text on screen or in an image, in Arabic and English. It describes images and the screen, speaks the result, opens a window you can read with the arrow keys, and answers your questions about the last image it read.

By Khaled Alsharqaawy.

---

## Supported environments

One package runs on four environments. The installer detects yours and configures itself for it.

| Environment | Shortcut registration | Screen capture | Clipboard |
| --- | --- | --- | --- |
| Wayland + GNOME (26.04) | gsettings, media-keys | Desktop portal, with your consent in the GNOME screenshot dialog | wl-clipboard |
| X11 + MATE (24.04) | org.mate.control-center.keybinding | Gdk, then xwd, then import, then scrot | xclip |
| X11 + GNOME (24.04) | gsettings, media-keys | Gdk, then xwd, then import, then scrot | xclip |
| Wayland + wlroots (labwc, sway) | labwc or sway config file | grim | wl-clipboard |

---

## Requirements

- Ubuntu 24.04 or 26.04, running one of the four environments above.
- An internet connection once, at install time, to fetch packages and the Arabic and English OCR models.
- The program itself needs no internet except for smart reading, image description and AI voice. Local reading always works offline.

---

## Installation

One command, from the releases page:

```bash
mkdir -p ~/khaled-ocr && cd ~/khaled-ocr && curl -sLO https://github.com/khaledalsharqaawy/khaled-ocr/releases/latest/download/khaled-ocr.zip && unzip -q -o khaled-ocr.zip && bash khaled-ocr/install.sh
```

Or from a file you downloaded yourself:

```bash
cd ~/Downloads && unzip -o khaled-ocr.zip && cd khaled-ocr && bash install.sh
```

Type `bash install.sh` exactly. If you get `Permission denied`, you typed `./install.sh`; both work once the archive is unpacked correctly.

The installer prints the session it detected, the packages it will add, the shortcuts it registered, and then runs a real check that captures your screen and reads it.

### Installer options

```bash
bash install.sh --status
```
Shows the install state, the session and the shortcuts, and runs `doctor`.

```bash
bash install.sh --alt-keys
```
Registers the shortcuts on Super+Alt instead of Ctrl+Alt.

```bash
bash install.sh --no-apt
```
Installs the program without installing system packages.

```bash
bash install.sh --prune
```
Removes the tools the program no longer needs: xdotool, and xclip on Wayland.

---

## Upgrading

```bash
bash install.sh
```

Reinstalls over the current version, replaces the files, and keeps your key and settings.

---

## Shortcuts

The number of shortcuts depends on your session: six on Wayland, eight on X11.

The reason for the difference is that Wayland does not let an ordinary program capture a single window, so the read-window and describe-window commands would read the whole screen, which duplicates the screen shortcut. They are therefore not registered on Wayland and stay available from the terminal. On X11 they are registered, because there they work.

### Three facts that apply to every shortcut

- No shortcut copies to the clipboard by itself. You copy with the "Copy" button inside the result window.
- Every shortcut reads or describes aloud and opens a window containing the text, so you can read it with the arrow keys.
- Pressing any new shortcut stops the previous speech and cancels any request that has not finished.

### On Wayland: six shortcuts

| Shortcut | Internal name | What it does |
| --- | --- | --- |
| Ctrl+Alt+6 | clip | Reads an image you copied to the clipboard, or a chosen image file, speaks its text and opens the result window |
| Ctrl+Alt+7 | screen | Reads the whole screen: captures it, reads the text, speaks it, and opens the result window |
| Ctrl+Alt+8 | translate-last | Translates the last text read into the other language, speaks the translation and prints it in the terminal, without opening a window |
| Ctrl+Alt+Shift+6 | describe-image | Describes an image from the clipboard or a file, speaks a full description, and opens the description window with a question box |
| Ctrl+Alt+Shift+7 | describe-screen | Describes the whole screen the same way |
| Ctrl+Alt+9 | ask | Captures nothing new; opens the question window for the last image read and puts the cursor in the question box |

### On X11: eight

The same six, plus:

| Shortcut | Internal name | What it does |
| --- | --- | --- |
| Ctrl+Alt+5 | window | Reads the current window: captures it, reads its text, speaks it, and opens the result window |
| Ctrl+Alt+Shift+5 | describe-window | Describes the current window in detail, speaks the description and opens its window |

The `window` and `describe-window` commands are always available from the terminal, even on Wayland, but there they read the whole screen and say so aloud.

### Changing shortcuts after installation

```bash
khaled-ocr keys install
```
Registers the shortcuts again, for example after switching session.

```bash
khaled-ocr keys status
```
Shows the shortcut state in your session.

```bash
khaled-ocr keys remove
```
Removes the registered shortcuts.

---

## Commands: reading and describing

```bash
khaled-ocr window
```
Reads the current window, prints the text and speaks it.

```bash
khaled-ocr screen
```
Reads the whole screen.

```bash
khaled-ocr clip
```
Reads the image in the clipboard.

```bash
khaled-ocr file PATH
```
Reads an image from a file.

```bash
khaled-ocr describe-window
```
Describes the current window in detail.

```bash
khaled-ocr describe-screen
```
Describes the whole screen.

```bash
khaled-ocr describe-image
```
Describes an image from the clipboard or a file.

```bash
khaled-ocr describe-file PATH
```
Describes an image from a file.

```bash
khaled-ocr last
```
Speaks the last text read again.

```bash
khaled-ocr translate-last
```
Translates the last text read.

```bash
khaled-ocr ask
```
Opens the question window for the last image.

```bash
khaled-ocr ask "your question about the image"
```
Asks about the last image and speaks the answer, without a new capture.

```bash
khaled-ocr last-image
```
Prints the path of the last saved image, and says so if there is none.

```bash
khaled-ocr compare
```
Reads the same image in smart mode and in local mode, and prints both texts with each one's time.

```bash
khaled-ocr compare PATH
```
Compares the two modes on an image file.

Add `--nogui` to any read or describe command to print the text only, with no window.

---

## Commands: settings, provider and key

```bash
khaled-ocr settings
```
Opens the settings window: provider, service address, model, key, reading language and reading mode, with a test button and a save button.

```bash
khaled-ocr set-key
```
Types the key once; it is not shown while you type.

```bash
khaled-ocr set-provider gemini
```
Selects Google Gemini, the default.

```bash
khaled-ocr set-provider openai
```
Selects OpenAI.

```bash
khaled-ocr set-provider openrouter
```
Selects OpenRouter.

```bash
khaled-ocr set-provider groq
```
Selects Groq.

```bash
khaled-ocr set-provider ollama
```
Selects a model on your own machine; it needs no key and the image never leaves your computer.

```bash
khaled-ocr set-provider any-name
```
Registers another OpenAI-compatible provider; then you need `set-base`, `set-model` and `set-key`.

```bash
khaled-ocr set-base https://address/v1
```
Sets the service address for the provider.

```bash
khaled-ocr set-model model-name
```
Sets one specific model instead of the provider's default list.

```bash
khaled-ocr set-model ""
```
Returns to the provider's default models.

```bash
khaled-ocr providers
```
Shows the providers, the current provider, and whether a key is stored.

```bash
khaled-ocr set-read smart
```
Turns on smart reading, the default; it needs a stored key.

```bash
khaled-ocr set-read local
```
Forces local reading on your machine.

```bash
khaled-ocr toggle-read
```
Switches between smart and local, and speaks the new mode.

```bash
khaled-ocr set-output ar
```
Makes any non-Arabic content translate to Arabic in smart mode, the default.

```bash
khaled-ocr set-output same
```
Returns the text as it is, with no translation.

---

## Commands: voice, language and speed

```bash
khaled-ocr set-voice local
```
Uses the session's local voice, the default; it follows your current Orca engine.

```bash
khaled-ocr set-voice ai
```
Uses the Google AI voice; it needs a Google key.

```bash
khaled-ocr toggle-voice
```
Switches between the two voices.

```bash
khaled-ocr set-voice-name NAME
```
Changes the Google voice name.

```bash
khaled-ocr set-lang ar
```
Arabic description language.

```bash
khaled-ocr set-lang en
```
English description language.

```bash
khaled-ocr set-speed fast
```
Faster reading.

```bash
khaled-ocr set-speed quality
```
More accurate, slower reading.

```bash
khaled-ocr set-thinking high
```
Deeper reasoning for descriptions, more accurate and slower.

```bash
khaled-ocr set-thinking off
```
No extra reasoning.

---

## Commands: diagnostics

```bash
khaled-ocr doctor
```
Shows the session, provider, model, where the key came from, the reading mode and the speech engine.

```bash
khaled-ocr net
```
Checks the network: host name, connection, server reply, timing, and whether the key is accepted.

```bash
khaled-ocr capture-check
```
Checks screen-capture ability in your session without opening a permission dialog.

```bash
khaled-ocr capture-debug
```
Detailed screen-capture diagnosis.

```bash
khaled-ocr last-error
```
Prints the last error that occurred.

```bash
khaled-ocr log-path
```
Prints the log file path.

```bash
khaled-ocr timing
```
Prints the timings of the last operation.

```bash
khaled-ocr reset-health
```
Clears the memory of models that failed.

```bash
khaled-ocr keys install
```
Registers the shortcuts.

```bash
khaled-ocr keys remove
```
Removes the shortcuts.

```bash
khaled-ocr keys status
```
Shows the shortcut state in your session.

```bash
khaled-ocr keys probe
```
Actually tests the shortcuts; X11 only.

---

## Provider, key and model

The key is stored on your machine alone, in a separate file per provider inside your settings folder, readable by you only (0600). It is not in this package and is not sent to anyone.

It is also read from environment variables: `GEMINI_API_KEY` and `GOOGLE_API_KEY` for Google, and `OPENAI_API_KEY`, `OPENROUTER_API_KEY` and `GROQ_API_KEY` for the others. A description may therefore work with a key you never typed here, and `doctor` says where the key came from.

The default provider is Google Gemini. The default model is `gemini-3.5-flash-lite`, because its daily free tier is far larger than flash's.

```bash
khaled-ocr set-model gemini-3.8-flash
```
For higher quality: more accurate on difficult text, but its daily free tier runs out faster.

```bash
khaled-ocr set-model ""
```
To return to the default model.

Description, smart reading and asking about an image send the screen image to the servers of the provider you chose, so do not use them on anything private. With an Ollama model on your own machine, the image never leaves your computer.

---

## Free tier

These are numbers measured in testing, not published officially by Google. The official number is what your project shows in AI Studio.

| Model | Daily limit | Per-minute limit |
| --- | --- | --- |
| Flash, `gemini-3.8-flash` | about 20 images | about 5 |
| Flash Lite, `gemini-3.5-flash-lite` | about 500 images | about 15 |

That is why Flash Lite is the default.

- The counter resets at midnight Pacific Time, which is about 10 a.m. in Egypt.
- The limit is counted per project, not per key, and each model has its own limit.
- When the limit runs out, the program reads locally and tells you once.

---

## Smart reading and local reading

Smart reading is the default: it reads the screen, the window or the image with a vision model at the provider you chose. Local reading is a fallback that runs by itself only when smart reading fails: the internet drops, the limit runs out, or the key is rejected. It gives one spoken notice and then continues silently.

Local reading uses the tesseract engine. The installer downloads the accurate Arabic and English models once (tessdata_best, about 28 MB) and uses them automatically. It reads line by line: it detects the lines and their order, reads each line on its own at the size that suits it, and inverts colours line by line in dark mode.

---

## Voice

Every utterance from the program, whether a reading result, a description, an answer to a question or an error message, goes through your session's speech engine by way of `spd-say`, so it comes out in your current Orca voice. If `spd-say` is missing it uses Auto TTS, and as a last resort `espeak-ng`.

If the free tier runs out or the internet drops, it finishes the rest of the speech with the local voice, tells you why once, and never goes silent.

### Control while speaking

| Key | What it does |
| --- | --- |
| Ctrl+P or Space | Pause, then resume |
| Ctrl+S | Stop speaking |
| Escape | Stop and close |

Closing the window in any way, or pressing a new shortcut, stops the previous speech completely and cancels any pending request.

---

## Settings window

```bash
khaled-ocr settings
```

Opens a window with every setting in one place, usable with the mouse or with Tab, and the Orca screen reader reads each element by name: provider, service address, model, key in a hidden field that is not read aloud, reading language and reading mode. It has a "Test key" button that sends a small request and reports the result in speech and on screen, and a "Save" button that saves to the same settings file and key files the commands use. Escape closes the window.

---

## Uninstall

```bash
bash install.sh --uninstall
```
Removes the program and the shortcuts, and keeps your settings and keys.

```bash
bash install.sh --uninstall --purge
```
Removes the program, the shortcuts, the settings and the keys together.

A full removal covers the program, the shortcuts from whichever environment they were registered in, the application menu entry, the settings, the Google key it stored, and temporary files. It does not touch Orca, Auto TTS, speech-dispatcher or any sound setting.

---

## Troubleshooting

The first two commands to run on any problem:

```bash
khaled-ocr net
```
Says whether the network reaches the provider and whether the key is accepted, without printing the key.

```bash
khaled-ocr doctor
```
Says the session, provider, model, where the key came from, the reading mode and the speech engine.

If the problem continues:

```bash
khaled-ocr last-error
```
Prints the text of the last error in detail.

```bash
bash install.sh --status
```
Shows the install state and the shortcuts.

```bash
bash install.sh
```
Reinstalls over the current version and keeps your key and settings.

### Screen capture on GNOME Wayland: one consent

In GNOME 49 and later, the `org.gnome.Shell.Screenshot` interface is closed to every program except the portal, and `gnome-screenshot` itself stopped working. The program therefore tries, in order, and stops at the first success: a quick attempt on Shell.Screenshot, then a silent request to the portal. If the silent request is refused, it tells you aloud that it will open the system screenshot dialog and asks you to press Enter, then opens it. If all of that fails, it gives you the manual route: PrintScreen, then Enter, then Ctrl+C, then Ctrl+Alt+6.

To see exactly what happens on your machine:

```bash
khaled-ocr capture-debug
```
Prints the portal version, whether it knows the "active window", the reply from Shell.Screenshot, the portal's reply to a silent request, and the order that will be tried.

---

## Tests

The tests live in the `tests` folder and run without internet, using a local fake Google service:

```bash
bash tests/run_all.sh
```

They cover session detection, shortcut registration against real gsettings with schemas built for the test, screen and clipboard capture on Wayland through a real message bus with fake services, speech and cancellation and timing safety, and local Arabic reading on real images. The interface tests need Xvfb and xdotool, for the tests only, not for the program.

---

## License

Free software: you may use it, modify it and distribute it. See the [LICENSE](LICENSE) file.

By Khaled Alsharqaawy.
