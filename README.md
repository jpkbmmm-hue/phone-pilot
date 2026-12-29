# Tapopus

**Claude operates your Android phone.** This script turns Claude into an AI agent that acts on the phone itself: you write what you want in the Claude app, and Claude opens apps, taps, types, reads the screen and changes settings. No computer is needed, and root is optional.

[Website](https://jpkbmmm-hue.github.io/tapopus/) · [עברית](README.he.md) · [中文](README.zh.md) · [Русский](README.ru.md)

<a href="https://jpkbmmm-hue.github.io/tapopus/"><img src="docs/demo.gif" width="560" alt="Recorded on a real phone: Claude turns on dark mode, reads the screen, sets a timer to 8 minutes and starts it"></a>

> This is an independent project. It is not made by Anthropic or connected to it.
> Until version 2.5 it was called phone-pilot.

## What you need

- A 64-bit phone with Android 11 or later and 3 GB of free space (Android 10 is enough with root)
- A Claude plan that includes Claude Code, and the Claude app on the phone. Claude has to be [available in your country](https://www.anthropic.com/supported-countries)
- [Termux from F-Droid](https://f-droid.org/packages/com.termux/). The version from Google Play does not work
- Recommended: [Termux:API](https://f-droid.org/packages/com.termux.api/), so that Claude can come back quietly after the phone closed Termux

**On Samsung**, first turn off Auto Blocker (Settings, Security and privacy, Auto Blocker). It blocks apps from outside the stores, and debugging.
**If Android does not let you install Termux** because it does not know the developer, [Google explains the extra steps](https://developer.android.com/developer-verification). They can include a wait of one day.

## Install

Open Termux, paste this line and press Enter:

```bash
curl -fsSLO https://raw.githubusercontent.com/jpkbmmm-hue/tapopus/main/tapopus-en.sh && bash tapopus-en.sh
```

The script asks a few questions, installs everything and explains each step. The next time you only type `tapopus`.

There is one script for each language, and they all do the same: [English](tapopus-en.sh), [Chinese](tapopus-zh.sh), [Russian](tapopus-ru.sh) and [Hebrew](tapopus-he.sh). You can also download them from the [releases page](https://github.com/jpkbmmm-hue/tapopus/releases/latest). To change the language later, run `tapopus stop` and then the script of the other language. Your answers and conversations stay.

## The questions

| Question | Options |
|---|---|
| **Root** (only if there is any) | Full access through root, without Wi-Fi and debugging, or connect like any other phone |
| **How much control** | Approve every task (recommended), or always full control without approvals |
| **Banks and payments** (with full control) | Blocked until you allow one of them in the chat (recommended), or open |
| **A lock with a code** | You unlock the phone yourself (safest), Claude does it after asking you, or always without asking |
| **Connection** | Only on Wi-Fi (safest), or always, also on mobile data |
| **Start by itself** | By hand, or after the phone was turned on (needs [Termux:Boot](https://f-droid.org/packages/com.termux.boot/)) |
| **Linux** | Debian, Ubuntu, Kali, Fedora, Alpine, openSUSE, or any other image from Docker Hub |

You can change all of it later with `tapopus settings`. When you move to another Linux, the account and the conversations move along.

## What Claude can do

- **Screen:** read it, take pictures of it, tap, scroll, drag, zoom, and type in every language
- **Apps:** open, close, install an APK file, open a link, a call or a route
- **Without the screen:** notifications, contacts, the clipboard, files, Wi-Fi, Bluetooth, volume, brightness, do not disturb and more
- **Commands:** any command of Android (`phone shell`), of Termux (`phone termux`), and with root of the whole system (`phone root`)
- **Several conversations at once.** They share one screen, so each waits for its turn there. What does not need the screen goes on at the same time

## Safety

Please read this before you install. This software lets an AI act on your phone.

- **The side button stops it at once.** When you turn the screen off during a task, Claude stops, and does not go on until you ask it to. This works in every mode.
- **Approval for every task** is the default. Without your approval in the Claude app it does not touch the screen, and an approval lasts 20 minutes at most.
- **Full control** gives up the approvals. A message or a web page on the screen can try to mislead Claude, and Claude itself can make mistakes.
- **What you approve in the chat is allowed**, also when the lists say no. "Yes" counts for one task, and "always" for every conversation from then on. Only your own messages count, and never a text on the screen. To take something back, just write that.
- **A lock without a code** (swipe only) is opened by Claude when you gave it a task. **A lock with a code** stays closed, unless you let Claude open it: every time after asking you, or always. For that you save the code once, with `tapopus unlock`. It stays on the phone, but a program that runs in Termux could find it. A wrong code is tried only once. After the task the screen goes off, so that the phone locks again.
- **Apps for banking, payments, passwords and codes are blocked** by the name of the app, until you allow one of them in the chat, or all of them in the questions. The list is good, but it cannot know every app, and it does not cover payments inside another app, such as a messenger.
- **PIN, password, card number and one-time codes:** Claude enters them only when you say so. Better not write them in the chat, because the chat is kept.
- **Always connected** keeps one port open on the phone, on public networks too. An unknown computer cannot connect without your approval on the screen, so never approve a debugging request that you did not cause. `tapopus stop` closes the port.
- **Security update:** without the update of May 2026, wireless debugging is open to anyone on the same network ([CVE-2026-0073](https://nvd.nist.gov/vuln/detail/CVE-2026-0073)). The script checks this and warns you.
- **What is on the screen is sent to Claude**, like everything that you write to it. What Claude types is not kept in the diary, but its other actions are: `tapopus log`.

## Commands

| Command | What it does |
|---|---|
| `tapopus` | Starts Claude |
| `tapopus settings` | Asks the questions again |
| `tapopus unlock` | Lets Claude open a lock that has a code, or takes that back |
| `tapopus chat` | A conversation with Claude inside Termux, without the app |
| `tapopus check` | Checks whether everything works, and says what does not |
| `tapopus log` | What Claude did on the phone, and what went wrong |
| `tapopus update` | Gets the newest version |
| `tapopus stop` | Stops everything and closes the connection |
| `tapopus uninstall` | Removes everything and puts the settings of the phone back |

## Good to know

- **Installed it as phone-pilot?** Run `phone-pilot update`, then `phone-pilot stop` and `tapopus`. Your settings and conversations stay in `~/.phone-pilot`, and the old command still works.
- **When the phone closes Termux**, for example with its cleaning button, Claude starts again by itself. With Termux:API that happens in the background. Without it, Termux opens on the screen, as soon as the phone is not locked. After `tapopus stop` nothing starts by itself. Your own programs can come back too: put them into the script `~/.tapopus/on-return.sh`, or ask Claude to.
- **After the phone was turned off and on**, and without root, wireless debugging has to be turned on once by hand while there is Wi-Fi. Android allows no other way. Android 17 does it by itself on a network it knows, and there are apps that do it, for example [KeepADB](https://f-droid.org/packages/de.hohnepeople.keepadb/) (not part of this project). When the lock has a code, you also unlock the phone once yourself, because Android does not start Termux before that.
- **Always connected** moves ADB to a port of its own that does not depend on Wi-Fi. That is why it stays when you leave home.
- **With full control** all commands for the phone run without a question. Other things that Claude does, such as running programs in its Linux, go through an [automatic check](https://code.claude.com/docs/en/permission-modes) of Claude Code that can block a dangerous action. When it blocks something that you want, write in the chat exactly what may happen. When your account does not have that check, Claude asks you about those actions.
- **When Claude would turn off the only internet connection**, the phone turns it on again, because otherwise the conversation would end in the middle.
- **When the internet is gone** for more than 10 minutes, Claude stops. It comes back by itself when there is internet, to the same computer in the app and the same conversations.
- **The number of conversations** has almost no limit. To keep memory free, when too many are open (more than 9 on a phone with 4 GB, about 14 with 6 GB, 19 with 8 GB), those that nobody used for an hour are closed, the oldest first. When you write in one of them, it goes on where it was. In the window of Termux this shows as "Session failed", and that is fine.
- **Xiaomi, Redmi and POCO:** the developer options have one more switch, "USB debugging (Security settings)". Without it the phone blocks taps. The cleaning button closes Termux unless it is locked: app Security, the gear, Boost speed, Lock apps. For Termux to start by itself, autostart has to be on for it. The script opens the list where you turn that on, and checks it.
- **Typing in languages other than English** goes through the clipboard, so it replaces what you copied before.
- **Some banking apps do not open** while debugging is on. `tapopus stop` turns it off.
- **Programs that should keep running**, such as a bot, should run in Termux and not in Claude's Linux, because what runs there ends together with Tapopus. Claude knows this.
- **Your own standing instructions:** ask Claude to write them into `CLAUDE.local.md`. The script writes `CLAUDE.md` again at every start.

## Where it was tested

So far it is used on one phone, a Redmi Note 12 with Android 15 (HyperOS 2). There, Claude also came back by itself after everything of Tapopus was cut off at once, and after the phone was turned off and on. It also opened a lock with a PIN, one with a password and one with a pattern there, while the phone was lying on its face. Tested only on a pretend phone: other phones, root, and a phone that closes Termux itself. Reports from other phones are very welcome, also when everything worked.

## When something does not work

Run `tapopus check`. If that does not help, open an issue and add what it shows. Please do not add pictures with personal information.

## How it works

The phone connects to itself, through Android's own wireless debugging, which you approve on the screen, or through root (Magisk, KernelSU, APatch). Claude Code runs in a small Linux container inside Termux, and you talk to it from the Claude app with [Remote Control](https://code.claude.com/docs/en/remote-control). One script holds everything: a shell part that sets things up, and a Python part, the `phone` command that Claude uses.

The scripts for one language are made from `tapopus.sh`, so change things there, and then run `python3 languages/make.py`. To add a language, copy `languages/ru.txt`, translate it, and run the same command. The pages of the website, in `docs/`, are written by `languages/website.py`. Better translations are very welcome too.

The tests use a pretend phone, so they run on any Linux computer with bash, Python 3 and Pillow:

```bash
python3 tests/run.py
```

## License

[MIT](LICENSE)
