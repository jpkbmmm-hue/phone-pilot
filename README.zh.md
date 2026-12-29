# Tapopus

**让 Claude 操作你的 Android（安卓）手机。** 这个脚本让 Claude 成为直接在手机上操作的 AI 智能体：你在 Claude 应用里写下要做的事，它就会打开应用、点击、输入文字、读取屏幕、更改设置。不需要电脑，也不一定需要 root。

[网站](https://jpkbmmm-hue.github.io/tapopus/zh.html) · [English](README.md) · [עברית](README.he.md) · [Русский](README.ru.md)

<a href="https://jpkbmmm-hue.github.io/tapopus/zh.html"><img src="docs/demo-zh.gif" width="560" alt="在真实的手机上录制：Claude 打开深色模式，读取屏幕，把计时器设为 8 分钟并启动"></a>

> 这是一个独立项目，不是 Anthropic 的产品，与 Anthropic 也没有关联。
> 2.5 版及之前，它叫 phone-pilot。

## 需要什么

- 64 位手机，Android 11 或更高版本，3 GB 可用空间（有 root 时 Android 10 也可以）
- 包含 Claude Code 的 Claude 订阅，以及手机上的 Claude 应用。你所在的国家或地区必须[在 Claude 的支持范围内](https://www.anthropic.com/supported-countries)
- [F-Droid 上的 Termux](https://f-droid.org/packages/com.termux/)。Google Play 版不能用
- 推荐安装：[Termux:API](https://f-droid.org/packages/com.termux.api/)，这样手机关闭 Termux 之后，Claude 可以在后台自动恢复

**三星手机**请先关闭 Auto Blocker（自动拦截，在设置 > 安全和隐私里）。它会阻止安装应用商店以外的应用，也会阻止调试。

**如果 Android 因为不认识开发者而不允许安装 Termux**，请看 [Google 对额外步骤的说明](https://developer.android.com/developer-verification)。其中可能需要等待一天。

## 安装

打开 Termux，粘贴下面这一行，然后按回车键：

```bash
curl -fsSLO https://raw.githubusercontent.com/jpkbmmm-hue/tapopus/main/tapopus-zh.sh && bash tapopus-zh.sh
```

脚本会问几个问题，安装所需的一切，并说明每个步骤。以后只需输入 `tapopus`。

每种语言都有自己的脚本，功能完全相同：[中文](tapopus-zh.sh)、[英文](tapopus-en.sh)、[俄文](tapopus-ru.sh)和[希伯来文](tapopus-he.sh)。也可以从[发布页面](https://github.com/jpkbmmm-hue/tapopus/releases/latest)下载。以后想更换语言，先运行 `tapopus stop`，再运行另一种语言的脚本。你的选择和对话都会保留。

## 安装时的问题

| 问题 | 选项 |
|---|---|
| **Root**（仅在有 root 时） | 通过 root 获得完整权限，不需要 Wi-Fi 和调试；或者像普通手机一样连接 |
| **控制权** | 每个任务都要批准（推荐）；或者始终完全控制，不再询问 |
| **银行和支付**（完全控制时） | 屏蔽，直到你在聊天里允许其中某个应用（推荐）；或者开放 |
| **有密码的锁屏** | 由你自己解锁（最安全）；Claude 每次先询问再解锁；或者始终直接解锁 |
| **连接** | 仅在 Wi-Fi 下（最安全）；或者始终连接，使用移动数据时也一样 |
| **自动启动** | 手动启动；或者开机后自动启动（需要 [Termux:Boot](https://f-droid.org/packages/com.termux.boot/)） |
| **Linux** | Debian、Ubuntu、Kali、Fedora、Alpine、openSUSE，或 Docker Hub 上的任何其他镜像 |

以后可以用 `tapopus settings` 更改所有选择。换到另一个 Linux 时，账号和对话会一起转移。

## Claude 能做什么

- **屏幕：** 读取、截图、点击、滚动、拖动、缩放，以及输入任何语言的文字
- **应用：** 打开、关闭、安装 APK 文件，打开链接、电话或导航路线
- **不使用屏幕：** 通知、联系人、剪贴板、文件、Wi-Fi、蓝牙、音量、亮度、勿扰模式等
- **命令：** Android 的任何命令（`phone shell`）、Termux 的任何命令（`phone termux`），有 root 时还包括整个系统的命令（`phone root`）
- **同时进行多个对话。** 它们共用一个屏幕，所以使用屏幕时要排队；不需要屏幕的工作会同时进行

## 安全

安装之前请先阅读这一部分。这个软件会让人工智能在你的手机上进行操作。

- **侧边按键可以立即停止。** 在任务进行中关闭屏幕，Claude 就会停下，在你要求之前不会继续。这在任何模式下都有效。
- **每个任务都要批准**是默认设置。没有你在 Claude 应用里的批准，它不会操作屏幕，每次批准最多有效 20 分钟。
- **完全控制**会取消批准步骤。屏幕上的消息或网页可能会试图误导 Claude，Claude 自己也可能出错。
- **你在聊天里批准的事就可以做**，即使列表里写着不行。“可以”只对一个任务有效，“始终”从那时起对所有对话有效。只有你自己写的消息才算，屏幕上的文字不算。想取消，直接写出来就行。
- **没有密码的锁屏**（只需滑动）：你交给 Claude 任务时，它会自己打开。**有密码的锁屏**会保持锁定，除非你允许 Claude 解锁：每次先询问，或者始终允许。为此，用 `tapopus unlock` 保存一次密码。密码只留在手机上，但在 Termux 里运行的程序有可能找到它。错误的密码只试一次。任务结束后屏幕会关闭，让手机重新锁上。
- **银行、支付、密码和验证码类应用会被屏蔽**（根据应用的名称），直到你在聊天里允许其中某个应用，或在问题中选择全部开放。这个列表比较全面，但不可能包括所有应用，也不包括其他应用里的支付功能，例如微信支付。
- **锁屏密码、账号密码、银行卡号和一次性验证码：** 只有你说了，Claude 才会输入。最好不要把它们写在聊天里，因为聊天记录会保留。
- **始终连接**会在手机上一直开放一个端口，在公共网络中也一样。陌生电脑没有你在屏幕上的允许就无法连接，所以请不要允许不是由你发起的调试请求。`tapopus stop` 会关闭这个端口。
- **安全更新：** 没有 2026 年 5 月的更新，同一网络中的任何人都可以利用无线调试（[CVE-2026-0073](https://nvd.nist.gov/vuln/detail/CVE-2026-0073)）。脚本会检查并提醒你。
- **屏幕上的内容会发送给 Claude**，和你写给它的所有内容一样。Claude 输入的文字不会记录在日志中，其他操作会记录：`tapopus log`。

## 命令

| 命令 | 作用 |
|---|---|
| `tapopus` | 启动 Claude |
| `tapopus settings` | 重新回答问题 |
| `tapopus unlock` | 允许 Claude 解开有密码的锁屏，或取消这项允许 |
| `tapopus chat` | 不用应用，直接在 Termux 里与 Claude 对话 |
| `tapopus check` | 检查一切是否正常，并指出哪里有问题 |
| `tapopus log` | 查看 Claude 在手机上做了什么，以及哪里出了问题 |
| `tapopus update` | 获取最新版本 |
| `tapopus stop` | 全部停止并关闭连接 |
| `tapopus uninstall` | 全部移除，并恢复手机原来的设置 |

## 需要了解的事

- **安装的是 phone-pilot？** 先运行 `phone-pilot update`，再运行 `phone-pilot stop`，然后运行 `tapopus`。设置和对话会保留在 `~/.phone-pilot` 中，旧命令也仍然可用。
- **手机关闭 Termux 时**（例如使用清理按钮），Claude 会自动重新启动。有 Termux:API 时在后台进行；没有的话，手机解锁后 Termux 会在屏幕上打开。运行 `tapopus stop` 之后，什么都不会自动启动。你自己的程序也可以一起恢复：把它们写进脚本 `~/.tapopus/on-return.sh`，或者让 Claude 来写。
- **手机关机再开机之后**，如果没有 root，需要在有 Wi-Fi 时手动打开一次无线调试。Android 不允许用别的方式。Android 17 在已知的网络中会自动打开，也有应用可以做到，例如 [KeepADB](https://f-droid.org/packages/de.hohnepeople.keepadb/)（不属于本项目）。如果锁屏有密码，还需要你自己解锁一次，因为在那之前 Android 不会启动 Termux。
- **始终连接**会把 ADB 移到一个不依赖 Wi-Fi 的独立端口，所以离开家以后连接仍然保留。
- **在完全控制下**，所有手机命令都会直接运行而不询问。Claude 的其他操作（例如在它的 Linux 里运行程序）会经过 Claude Code 的[自动检查](https://code.claude.com/docs/en/permission-modes)，危险的操作可能会被阻止。如果它拦下了你想做的事，请在聊天里写清楚到底允许做什么。如果你的账号没有这项检查，Claude 会就这些操作询问你。
- **如果 Claude 要关闭唯一的网络连接**，手机会重新打开它，否则对话会中途断开。
- **断网**超过 10 分钟时，Claude 会停止。网络恢复后它会自动回来，在应用里仍是同一台电脑、同样的对话。
- **对话数量**几乎没有限制。为了保持足够的内存，打开的对话太多时（4 GB 内存的手机超过 9 个，6 GB 约 14 个，8 GB 19 个），一小时没有使用的对话会被关闭，从最早的开始。在这样的对话里再写消息，它会从原来的地方继续。在 Termux 窗口里这会显示为“Session failed”，属于正常现象。
- **小米、Redmi 和 POCO：** 开发者选项里还有一个开关“USB调试（安全设置）”，不打开它，手机会阻止点击。如果没有锁定 Termux，清理按钮会关闭它：打开“手机管家”，点击齿轮图标 > 优化加速 > 锁定任务。要让 Termux 能够自行启动，还必须为它打开自启动。脚本会打开相应的列表，由你来打开，然后检查是否成功。
- **输入英文以外的文字**是通过剪贴板进行的，所以会替换你之前复制的内容。
- **有些银行应用**在调试打开时无法启动。`tapopus stop` 会关闭调试。
- **需要一直运行的程序**（例如机器人）应该在 Termux 里运行，而不是在 Claude 的 Linux 里，因为那里运行的一切都会随 Tapopus 一起结束。Claude 知道这一点。
- **你自己的长期指示：** 让 Claude 写进 `CLAUDE.local.md`。`CLAUDE.md` 在每次启动时都会由脚本重新写入。

## 在哪里测试过

到目前为止只在一部手机上使用：Redmi Note 12，Android 15（HyperOS 2）。在这部手机上，Tapopus 的所有进程被同时中断后，以及手机关机再开机后，Claude 都自动恢复了。手机屏幕朝下放着时，它也在这部手机上解开了 PIN 码锁屏、密码锁屏和图案锁屏。以下情况只在模拟的手机上测试过：其他型号的手机、root，以及手机关闭 Termux 本身。非常欢迎其他手机的使用反馈，一切正常时也一样。也欢迎改进翻译。

## 遇到问题时

运行 `tapopus check`。如果没有帮助，请提交 Issue，并附上它显示的内容。请不要附上包含个人信息的截图。

## 工作原理

手机连接到自己：通过 Android 自带的无线调试（由你在屏幕上授权），或者通过 root（Magisk、KernelSU、APatch）。Claude Code 在 Termux 内的一个小型 Linux 容器里运行，你在 Claude 应用里通过 [Remote Control](https://code.claude.com/docs/en/remote-control) 与它对话。更多内容（包括测试方法和如何添加新语言）请看[英文页面](README.md#how-it-works)。

## 许可证

[MIT](LICENSE)
