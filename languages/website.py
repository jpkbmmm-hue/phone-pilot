#!/usr/bin/env python3
"""Writes the pages of the website in docs/, one for each language, and the sitemap for search engines.

    python3 languages/website.py            writes them
    python3 languages/website.py --check    only says whether they are up to date

All texts are here, so change them here and not in docs/. How the pages look is in docs/style.css, and what moves is in docs/demo.js.
To add a language, copy the texts of one to a new T["..."] below, translate them, and add its name to FILES and NAMES.
"""
import html, json, re, sys, time
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"

BASE = "https://jpkbmmm-hue.github.io/tapopus/"
REPO = "https://github.com/jpkbmmm-hue/tapopus"
FILES = {"en": "", "he": "he.html", "ru": "ru.html", "zh": "zh.html"}
NAMES = {"en": "English", "he": "עברית", "ru": "Русский", "zh": "中文"}
COMMANDS = ["phone set dark on", "phone look", "phone drag 270 540 270 270", 'phone tap "Start timer"']
TERMUX, API, WHERE = "https://f-droid.org/packages/com.termux/", "https://f-droid.org/packages/com.termux.api/", "https://www.anthropic.com/supported-countries"

T = {}
T["en"] = dict(
    title="Claude controls your Android phone, no PC needed | Tapopus",
    description="Tapopus is a free, open-source script that turns Claude into an AI agent on your Android phone: it opens apps, taps, types and changes settings. No PC, no root.",
    h1="Let Claude operate your Android phone",
    lead="Tapopus is a free script that turns Claude into an AI agent on your Android phone. Write what you want in the Claude app, and Claude opens apps, taps, types, reads the screen and changes settings. It all runs on the phone itself: no computer, and root is optional.",
    start="To start, paste this line into Termux:", copy="Copy", copied="Copied", free="Free and open source.", first="What you need first",
    ask="Turn on dark mode and set a timer for 8 minutes",
    steps=["Turns on dark mode", "Reads the screen", "Turns the minutes to 8", "Starts the timer"],
    done="Done. Dark mode is on and the timer is running.",
    note="Recorded on a Redmi Note 12. Waiting times are cut out.", play="Play or pause the recording", video="Claude turns on dark mode and starts a timer on a real phone",
    asks_h="Ask in your own words",
    asks=[("Sum up my new notifications", "Reads them without touching the screen"),
          ("Tell Dana on WhatsApp that I'll be there in ten minutes", "Finds the contact, types and sends"),
          ("How do I get to the central station?", "Opens the route in your maps app"),
          ("Turn down the brightness and switch on do not disturb", "Changes settings, even while the screen is off"),
          ("Pack last week's photos into one ZIP file", "Works with the files on the phone"),
          ("Build me a small bot and keep it running", "Writes programs and runs them in Termux")],
    asks_note="You can keep several conversations going. On the screen they wait for their turn, and everything else runs side by side.",
    install_h="Install",
    install=[("Install <a href=\"%s\">Termux from F-Droid</a>" % TERMUX, "The version from Google Play does not work. <a href=\"%s\">Termux:API</a> is recommended too: with it, Claude comes back quietly after the phone closed Termux. On Samsung, first turn off Auto Blocker." % API),
             ("Paste this line into Termux and press Enter", None),
             ("Answer the questions", "The script installs everything and explains each step, also how to turn on wireless debugging and sign in to Claude. After that you only type <code>tapopus</code>.")],
    need_h="What you need",
    need=["A 64-bit phone with Android 11 or later and 3 GB of free space (Android 10 is enough with root)",
          "A Claude plan that includes Claude Code, and the Claude app on the phone",
          "A country <a href=\"%s\">where Claude is available</a>" % WHERE,
          "No computer, no cable, no root"],
    care_h="Before you install: an AI will act on your phone",
    care=["<b>The side button stops it at once.</b> Turn the screen off, and Claude stops until you ask it to go on.",
          "<b>You approve every task.</b> That is the default, and an approval lasts 20 minutes at most.",
          "<b>Apps for banking, payments, passwords and codes are blocked</b> by name, until you allow one of them. The list cannot know every app.",
          "<b>A lock with a code stays closed,</b> unless you let Claude open it: after asking you, or always. Other passwords it enters only when you say so.",
          "<b>Claude can make mistakes,</b> and a message or a web page can try to mislead it. Full control without approvals is your choice, and your risk.",
          "<b>What is on the screen is sent to Claude,</b> like everything that you write to it."],
    care_link=("All the details about safety", "README.md#safety"),
    q_h="Questions",
    q=[("What is an AI agent for the phone?", "An AI that acts instead of only answering. Here it is Claude, made by Anthropic: it looks at the screen, decides on the next tap and checks the result, step by step, until the task is done."),
       ("Can Claude control an Android phone without a computer?", "Yes. The phone connects to itself through Android's own wireless debugging, which you approve on the screen. Claude Code runs in a small Linux inside Termux, and you talk to it from the Claude app. There is no computer in between, and this project has no server."),
       ("Can I run Claude Code on Android?", "Yes. The script installs it in Termux for you. Besides operating the phone, it can write and run programs there, like on a computer. <code>tapopus chat</code> opens it right inside Termux, without the app."),
       ("Does it need root?", "No. With root it also works without Wi-Fi and debugging, and from Android 10."),
       ("What does it cost?", "The script is free, under the MIT license. You need a Claude plan that includes Claude Code."),
       ("Which phones does it work on?", "So far it is used on one phone, a Redmi Note 12 with Android 15 (HyperOS 2). There are notes for Samsung and Xiaomi, but other phones were only tested on a pretend phone. Reports are very welcome, also when everything worked."),
       ("Is it made by Anthropic?", "No. Tapopus is an independent project and is not connected to Anthropic."),
       ("In which languages can I use it?", "Write to Claude in your own language. The script, its questions and its messages exist in English, Hebrew, Russian and Chinese.")],
    share="Share",
    foot=["Code on GitHub", "Downloads", "Report a problem", "MIT license"],
    foot_note="Tapopus is an independent project. It is not made by Anthropic or connected to it. It used to be called phone-pilot.")
T["he"] = dict(
    title="Claude מפעיל את הטלפון שלך, בלי מחשב | Tapopus",
    description="Tapopus הוא סקריפט חינמי לאנדרואיד שהופך את Claude לסוכן AI בטלפון: כותבים מה לעשות, והוא פותח אפליקציות, לוחץ, מקליד ומשנה הגדרות. בלי מחשב, ורוט הוא לא חובה.",
    h1="Claude מפעיל את הטלפון שלך",
    lead="Tapopus הוא סקריפט חינמי שהופך את Claude לסוכן AI בטלפון האנדרואיד שלך. כותבים באפליקציית Claude מה לעשות, והוא פותח אפליקציות, לוחץ, מקליד, קורא את המסך ומשנה הגדרות. הכול רץ על הטלפון עצמו: בלי מחשב, ורוט הוא לא חובה.",
    start="כדי להתחיל, מדביקים את השורה הזו ב-Termux:", copy="העתקה", copied="הועתק", free="חינם ובקוד פתוח.", first="מה צריך לפני זה",
    ask="תפעיל מצב כהה ותשים טיימר ל-8 דקות",
    steps=["מפעיל מצב כהה", "קורא את המסך", "מסובב את הדקות ל-8", "מפעיל את הטיימר"],
    done="בוצע. מצב כהה פועל והטיימר רץ.",
    note="צולם בטלפון Redmi Note 12. זמני ההמתנה קוצרו.", play="הפעלה או עצירה של הסרטון", video="Claude מפעיל מצב כהה וטיימר בטלפון אמיתי",
    asks_h="מבקשים במילים רגילות",
    asks=[("תסכם לי את ההתראות החדשות", "קורא אותן בלי לגעת במסך"),
          ("תכתוב לדנה בוואטסאפ שאגיע בעוד עשר דקות", "מוצא את איש הקשר, מקליד ושולח"),
          ("איך מגיעים מכאן לתחנה המרכזית?", "פותח את המסלול באפליקציית המפות"),
          ("תוריד את הבהירות ותפעיל נא לא להפריע", "משנה הגדרות, גם כשהמסך כבוי"),
          ("תארוז את התמונות מהשבוע האחרון לקובץ ZIP אחד", "עובד עם הקבצים שבטלפון"),
          ("תבנה לי בוט קטן ותשאיר אותו רץ", "כותב תוכנות ומריץ אותן ב-Termux")],
    asks_note="אפשר לנהל כמה שיחות במקביל. על המסך הן מחכות בתור, וכל השאר רץ יחד.",
    install_h="התקנה",
    install=[("מתקינים את <a href=\"%s\">Termux מ-F-Droid</a>" % TERMUX, "הגרסה מ-Google Play לא מתאימה. מומלץ להוסיף גם את <a href=\"%s\">Termux:API</a>, כדי ש-Claude יוכל לחזור בשקט אחרי שהטלפון סגר את Termux. בסמסונג מכבים קודם את Auto Blocker." % API),
             ("מדביקים את השורה הזו ב-Termux ומקישים Enter", None),
             ("עונים על השאלות", "הסקריפט מתקין הכול ומסביר כל שלב בעברית, גם איך מפעילים ניפוי באגים אלחוטי ואיך נכנסים לחשבון Claude. אחר כך כותבים רק <code>tapopus</code>.")],
    need_h="מה צריך",
    need=["טלפון 64 ביט עם אנדרואיד 11 ומעלה ו-3 ג'יגה פנויים (עם רוט מספיק אנדרואיד 10)",
          "מנוי Claude שכולל את Claude Code, ואפליקציית Claude בטלפון",
          "להיות <a href=\"%s\">במדינה ש-Claude זמין בה</a>, וישראל ביניהן" % WHERE,
          "לא צריך מחשב, כבל או רוט"],
    care_h="לפני שמתקינים: בינה מלאכותית תפעל בטלפון שלך",
    care=["<b>כפתור הצד עוצר מיד.</b> מכבים את המסך, ו-Claude מפסיק עד שמבקשים ממנו להמשיך.",
          "<b>כל משימה מחכה לאישור שלך.</b> זו ברירת המחדל, וכל אישור טוב ל-20 דקות לכל היותר.",
          "<b>אפליקציות של בנק, תשלומים, סיסמאות וקודים חסומות</b> לפי השם, עד שמאשרים אחת מהן. הרשימה לא יכולה להכיר כל אפליקציה.",
          "<b>נעילה עם קוד נשארת סגורה,</b> אלא אם מרשים ל-Claude לפתוח אותה: אחרי אישור, או תמיד. סיסמאות אחרות הוא מקליד רק כשאומרים לו.",
          "<b>Claude יכול לטעות,</b> והודעה או אתר יכולים לנסות להטעות אותו. שליטה מלאה בלי אישורים היא בחירה שלך, ועל אחריותך.",
          "<b>מה שעל המסך נשלח ל-Claude,</b> כמו כל דבר שכותבים לו."],
    care_link=("כל הפרטים על הבטיחות", "README.he.md#בטיחות"),
    q_h="שאלות",
    q=[("מה זה סוכן AI לטלפון?", "בינה מלאכותית שגם עושה, ולא רק עונה. כאן זה Claude (קלאוד) של Anthropic: הוא מסתכל על המסך, מחליט על הלחיצה הבאה ובודק את התוצאה, צעד אחר צעד, עד שהמשימה גמורה."),
       ("האם קלוד (Claude) יכול לשלוט בטלפון אנדרואיד בלי מחשב?", "כן. הטלפון מתחבר לעצמו דרך ניפוי הבאגים האלחוטי של אנדרואיד, שמאשרים על המסך. Claude Code רץ בלינוקס קטן בתוך Termux, ומדברים איתו מאפליקציית Claude. אין מחשב באמצע, ולפרויקט אין שרת משלו."),
       ("אפשר להריץ Claude Code על אנדרואיד?", "כן. הסקריפט מתקין אותו ב-Termux. חוץ מלהפעיל את הטלפון, הוא יכול לכתוב ולהריץ שם תוכנות, כמו במחשב. <code>tapopus chat</code> פותח אותו בתוך Termux, בלי האפליקציה."),
       ("צריך רוט?", "לא. עם רוט זה עובד גם בלי Wi-Fi ובלי ניפוי באגים, וכבר מאנדרואיד 10."),
       ("כמה זה עולה?", "הסקריפט חינם, ברישיון MIT. צריך מנוי Claude שכולל את Claude Code."),
       ("באילו טלפונים זה עובד?", "בינתיים זה בשימוש בטלפון אחד, Redmi Note 12 עם אנדרואיד 15 (HyperOS 2). יש הסברים לסמסונג ולשיאומי, אבל טלפונים אחרים נבדקו רק על טלפון מדומה. דיווחים יעזרו מאוד, גם כשהכול עבד."),
       ("זה של Anthropic?", "לא. Tapopus הוא פרויקט עצמאי, והוא לא קשור ל-Anthropic."),
       ("באילו שפות אפשר להשתמש?", "ל-Claude כותבים בשפה שנוחה לך. הסקריפט, השאלות וההודעות שלו קיימים בעברית, באנגלית, ברוסית ובסינית.")],
    share="שיתוף",
    foot=["הקוד ב-GitHub", "הורדות", "דיווח על בעיה", "רישיון MIT"],
    foot_note="Tapopus הוא פרויקט עצמאי. הוא לא של Anthropic ולא קשור אליה. בעבר הוא נקרא phone-pilot.")
T["ru"] = dict(
    title="Claude управляет телефоном на Android без компьютера | Tapopus",
    description="Tapopus — это бесплатный скрипт, который делает Claude ИИ-агентом на телефоне Android: Claude нажимает, вводит текст и меняет настройки. Без компьютера и root.",
    h1="Claude управляет вашим телефоном на Android",
    lead="Tapopus — это бесплатный скрипт, который делает Claude ИИ-агентом на вашем телефоне Android. Вы пишете в приложении Claude, что нужно сделать, а Claude открывает приложения, нажимает, вводит текст, читает экран и меняет настройки. Всё работает на самом телефоне: компьютер не нужен, root необязателен.",
    start="Чтобы начать, вставьте эту строку в Termux:", copy="Копировать", copied="Готово", free="Бесплатно, с открытым кодом.", first="Что понадобится",
    ask="Включи тёмную тему и поставь таймер на 8 минут",
    steps=["Включает тёмную тему", "Читает экран", "Ставит 8 минут", "Запускает таймер"],
    done="Готово. Тёмная тема включена, таймер идёт.",
    note="Записано на Redmi Note 12. Ожидание вырезано.", play="Запустить или остановить запись", video="Claude включает тёмную тему и таймер на настоящем телефоне",
    asks_h="Просите обычными словами",
    asks=[("Перескажи коротко новые уведомления", "Читает их, не трогая экран"),
          ("Напиши Ане в WhatsApp, что я буду через десять минут", "Находит контакт, набирает и отправляет"),
          ("Как проехать к вокзалу?", "Открывает маршрут в картах"),
          ("Убавь яркость и включи «Не беспокоить»", "Меняет настройки, даже если экран выключен"),
          ("Собери фото за последнюю неделю в один ZIP", "Работает с файлами на телефоне"),
          ("Сделай мне небольшого бота, и пусть он работает постоянно", "Пишет программы и запускает их в Termux")],
    asks_note="Можно вести несколько чатов сразу. На экране они ждут своей очереди, всё остальное идёт параллельно.",
    install_h="Установка",
    install=[("Установите <a href=\"%s\">Termux из F-Droid</a>" % TERMUX, "Версия из Google Play не подходит. Рекомендуется и <a href=\"%s\">Termux:API</a>: с ним Claude незаметно вернётся после того, как телефон закрыл Termux. На Samsung сначала выключите «Автоблокировка»." % API),
             ("Вставьте эту строку в Termux и нажмите Enter", None),
             ("Ответьте на вопросы", "Скрипт всё установит и объяснит каждый шаг, в том числе как включить отладку по Wi-Fi и войти в Claude. Потом достаточно ввести <code>tapopus</code>.")],
    need_h="Что понадобится",
    need=["64-битный телефон с Android 11 или новее и 3 ГБ свободного места (с root достаточно Android 10)",
          "Подписка Claude, в которую входит Claude Code, и приложение Claude на телефоне",
          "Страна, <a href=\"%s\">в которой доступен Claude</a>" % WHERE,
          "Компьютер, кабель и root не нужны"],
    care_h="Перед установкой: на вашем телефоне будет действовать ИИ",
    care=["<b>Боковая кнопка останавливает сразу.</b> Выключите экран, и Claude остановится, пока вы не попросите продолжить.",
          "<b>Каждую задачу подтверждаете вы.</b> Так настроено по умолчанию, и одно подтверждение действует не дольше 20 минут.",
          "<b>Приложения банков, платежей, паролей и кодов заблокированы</b> по имени, пока вы не разрешите одно из них. Список не может знать каждое приложение.",
          "<b>Блокировка с кодом остаётся закрытой,</b> если вы не разрешили Claude её снимать: после вопроса или всегда. Другие пароли он вводит, только если вы это сказали.",
          "<b>Claude может ошибиться,</b> а сообщение или сайт могут попытаться его обмануть. Полный контроль без подтверждений: ваш выбор и ваш риск.",
          "<b>То, что на экране, отправляется в Claude,</b> как и всё, что вы ему пишете."],
    care_link=("Подробнее о безопасности", "README.ru.md#безопасность"),
    q_h="Вопросы",
    q=[("Что такое ИИ-агент для телефона?", "Это искусственный интеллект, который не только отвечает, но и действует. Здесь это Claude от Anthropic: он смотрит на экран, выбирает следующее нажатие и проверяет результат, шаг за шагом, пока задача не выполнена."),
       ("Может ли Claude управлять телефоном на Android без компьютера?", "Да. Телефон подключается сам к себе через отладку по Wi-Fi, которую вы разрешаете на экране. Claude Code работает в небольшом Linux внутри Termux, а вы общаетесь с ним из приложения Claude. Компьютера между ними нет, и своего сервера у проекта тоже нет."),
       ("Можно ли запустить Claude Code на Android?", "Да. Скрипт сам установит его в Termux. Кроме управления телефоном он может писать и запускать там программы, как на компьютере. <code>tapopus chat</code> открывает его прямо в Termux, без приложения."),
       ("Нужен ли root?", "Нет. С root всё работает и без Wi-Fi и отладки, начиная с Android 10."),
       ("Сколько это стоит?", "Скрипт бесплатный, лицензия MIT. Нужна подписка Claude, в которую входит Claude Code."),
       ("На каких телефонах это работает?", "Пока это используется на одном телефоне, Redmi Note 12 с Android 15 (HyperOS 2). Есть подсказки для Samsung и Xiaomi, но другие телефоны проверены только на имитации. Сообщения с других телефонов очень помогут, даже если всё сработало."),
       ("Это проект Anthropic?", "Нет. Tapopus: независимый проект, не связанный с Anthropic."),
       ("На каких языках это работает?", "Пишите Claude на своём языке. Скрипт, его вопросы и сообщения есть на русском, английском, иврите и китайском.")],
    share="Поделиться",
    foot=["Код на GitHub", "Скачать", "Сообщить о проблеме", "Лицензия MIT"],
    foot_note="Tapopus: независимый проект. Он не создан компанией Anthropic и не связан с ней. Раньше он назывался phone-pilot.")
T["zh"] = dict(
    title="让 Claude 操作你的安卓手机，不需要电脑 | Tapopus",
    description="Tapopus 是一个免费开源脚本，让 Claude 成为 Android（安卓）手机上的 AI 智能体：写下要做的事，它就会打开应用、点击、输入、更改设置。不需要电脑，也不一定需要 root。",
    h1="让 Claude 操作你的安卓手机",
    lead="Tapopus 是一个免费脚本，让 Claude 成为你安卓手机上的 AI 智能体。在 Claude 应用里写下要做的事，Claude 就会打开应用、点击、输入文字、读取屏幕、更改设置。一切都在手机本身运行：不需要电脑，也不一定需要 root。",
    start="把这一行粘贴到 Termux 里就可以开始：", copy="复制", copied="已复制", free="免费，开源。", first="需要什么",
    ask="打开深色模式，再设一个 8 分钟的计时器",
    steps=["打开深色模式", "读取屏幕", "把分钟拨到 8", "启动计时器"],
    done="好了。深色模式已打开，计时器正在运行。",
    note="在 Redmi Note 12 上录制，等待时间已剪掉。", play="播放或暂停录像", video="Claude 在真实的手机上打开深色模式并启动计时器",
    asks_h="用平常的话告诉它",
    asks=[("把新通知总结一下", "不碰屏幕就能读取"),
          ("给小李发消息，说我十分钟后到", "找到联系人，输入并发送"),
          ("去火车站怎么走？", "在地图应用里打开路线"),
          ("把亮度调低，再打开勿扰模式", "屏幕关着也能更改设置"),
          ("把上周的照片打包成一个 ZIP", "处理手机里的文件"),
          ("帮我写个小机器人，让它一直运行", "编写程序，并在 Termux 里运行")],
    asks_note="可以同时进行多个对话。使用屏幕时要排队，其他工作同时进行。",
    install_h="安装",
    install=[("从 F-Droid 安装 <a href=\"%s\">Termux</a>" % TERMUX, "Google Play 版不能用。推荐再安装 <a href=\"%s\">Termux:API</a>，这样手机关闭 Termux 之后，Claude 可以在后台自动恢复。三星手机请先关闭 Auto Blocker（自动拦截）。" % API),
             ("把这一行粘贴到 Termux 里，然后按回车键", None),
             ("回答几个问题", "脚本会安装所需的一切，并说明每个步骤，包括打开无线调试和登录 Claude。以后只需输入 <code>tapopus</code>。")],
    need_h="需要什么",
    need=["64 位手机，Android 11 或更高版本，3 GB 可用空间（有 root 时 Android 10 也可以）",
          "包含 Claude Code 的 Claude 订阅，以及手机上的 Claude 应用",
          "所在的国家或地区<a href=\"%s\">在 Claude 的支持范围内</a>" % WHERE,
          "不需要电脑、数据线或 root"],
    care_h="安装之前：人工智能会在你的手机上操作",
    care=["<b>侧边按键可以立即停止。</b>关闭屏幕，Claude 就会停下，直到你让它继续。",
          "<b>每个任务都由你批准。</b>这是默认设置，每次批准最多有效 20 分钟。",
          "<b>银行、支付、密码和验证码类应用会被屏蔽</b>（根据名称），直到你允许其中某个应用。这个列表不可能包括所有应用。",
          "<b>有密码的锁屏会保持锁定，</b>除非你允许 Claude 解锁：每次先询问，或者始终允许。其他密码只有你说了它才会输入。",
          "<b>Claude 可能出错，</b>消息或网页也可能试图误导它。不经批准的完全控制由你选择，风险也由你承担。",
          "<b>屏幕上的内容会发送给 Claude，</b>和你写给它的所有内容一样。"],
    care_link=("更多安全说明", "README.zh.md#安全"),
    q_h="常见问题",
    q=[("什么是手机上的 AI 智能体？", "它不只是回答问题，还会动手操作。这里用的是 Anthropic 的 Claude：它查看屏幕，决定下一步点哪里，再检查结果，一步一步直到任务完成。"),
       ("没有电脑，Claude 能控制安卓手机吗？", "能。手机通过 Android 自带的无线调试连接到自己，由你在屏幕上授权。Claude Code 在 Termux 内的一个小型 Linux 里运行，你在 Claude 应用里和它对话。中间没有电脑，本项目也没有服务器。"),
       ("能在安卓手机上运行 Claude Code 吗？", "能。脚本会替你在 Termux 里安装。除了操作手机，它还能像在电脑上一样编写和运行程序。<code>tapopus chat</code> 可以不用应用，直接在 Termux 里打开它。"),
       ("需要 root 吗？", "不需要。有 root 时，没有 Wi-Fi 和调试也能用，而且 Android 10 就可以。"),
       ("要花多少钱？", "脚本免费，采用 MIT 许可证。你需要包含 Claude Code 的 Claude 订阅。"),
       ("支持哪些手机？", "到目前为止只在一部手机上使用：Redmi Note 12，Android 15（HyperOS 2）。有针对三星和小米的说明，但其他手机只在模拟的手机上测试过。非常欢迎反馈，一切正常时也一样。"),
       ("这是 Anthropic 的产品吗？", "不是。Tapopus 是独立项目，与 Anthropic 没有关联。"),
       ("可以用哪些语言？", "用你自己的语言给 Claude 写就行。脚本本身、它的问题和提示有中文、英文、希伯来文和俄文版本。")],
    share="分享",
    foot=["GitHub 上的代码", "下载", "反馈问题", "MIT 许可证"],
    foot_note="Tapopus 是一个独立项目，不是 Anthropic 的产品，与 Anthropic 也没有关联。它以前叫 phone-pilot。")


def ruler(right):
    """The ruler beside the phone is on the side of the heading, so that it does not touch the steps."""
    out = []
    for y in range(0, 1201, 50):
        if y != 600:
            long = y % 200 == 0
            out.append('<path d="M%d %dh%d"/>' % (556 if right else -16, y, (38 if long else 22) * (1 if right else -1)))
            if long:
                out.append('<text x="%d" y="%d" text-anchor="%s">%d</text>' % (604 if right else -64, y + 10, "start" if right else "end", y))
    for x in range(0, 541, 50):
        long = x % 200 == 0
        out.append('<path d="M%d %dv%d"/>' % (x, -54 if long else -38, 38 if long else 22))
        if long:
            out.append('<text x="%d" y="-66" text-anchor="middle">%d</text>' % (x, x))
    return "".join(out)


def page(lang):
    """The whole page in this language."""
    t = T[lang]
    e = lambda s: html.escape(s, quote=True)
    url = BASE + FILES[lang]
    command = "curl -fsSLO https://raw.githubusercontent.com/jpkbmmm-hue/tapopus/main/tapopus-%s.sh && bash tapopus-%s.sh" % (lang, lang)
    shown = e(command).replace("/", "/<wbr>")
    line = '<div class="line"><code>%s</code><button type="button" data-done="%s">%s</button></div>' % (shown, e(t["copied"]), e(t["copy"]))
    data = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "Tapopus", "description": t["description"], "url": url, "inLanguage": lang,
            "image": BASE + "social.png", "operatingSystem": "Android 11+", "applicationCategory": "UtilitiesApplication", "isAccessibleForFree": True,
            "license": REPO + "/blob/main/LICENSE", "downloadUrl": REPO + "/releases/latest", "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}}
    links = "\n".join('    <a href="%s" lang="%s" hreflang="%s"%s>%s</a>' % (FILES[l] or "./", l, l, ' aria-current="page"' if l == lang else "", NAMES[l]) for l in FILES)
    other = "\n".join('<link rel="alternate" hreflang="%s" href="%s">' % (l, BASE + FILES[l]) for l in FILES)
    steps = ["        <li class=\"ok\">%s <code>%s</code></li>" % (e(s), e(c)) for s, c in zip(t["steps"], COMMANDS)]
    asks = "\n".join('    <li><p class="says">%s</p><p>%s</p></li>' % (e(a), e(b)) for a, b in t["asks"])
    install = "\n".join("      <li><h3>%s</h3>%s</li>" % (a, "<p>%s</p>" % b if b else line) for a, b in t["install"])
    foot = "\n".join('  <a href="%s">%s</a>' % (u, e(s)) for u, s in zip((REPO, REPO + "/releases/latest", REPO + "/issues", REPO + "/blob/main/LICENSE"), t["foot"]))
    return f"""<!doctype html>
<html lang="{lang}"{' dir="rtl"' if lang == "he" else ""}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(t["title"])}</title>
<meta name="description" content="{e(t["description"])}">
<link rel="canonical" href="{url}">
{other}
<link rel="alternate" hreflang="x-default" href="{BASE}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Tapopus">
<meta property="og:title" content="{e(t["h1"])}">
<meta property="og:description" content="{e(t["description"])}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}social.png">
<meta property="og:image:width" content="1280">
<meta property="og:image:height" content="640">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="style.css">
<script type="application/ld+json">{json.dumps(data, ensure_ascii=False)}</script>
</head>
<body>
<nav>
  <a class="name" href="{FILES[lang] or "./"}">Tapopus</a>
  <div>
{links}
  </div>
  <a href="{REPO}">GitHub</a>
</nav>
<main>
<section class="hero">
  <div class="lead">
    <h1>{e(t["h1"])}</h1>
    <p>{e(t["lead"])}</p>
  </div>
  <div class="phone">
    <video src="screen.mp4" poster="screen.jpg" width="540" height="1200" muted loop playsinline preload="auto" aria-label="{e(t["video"])}"></video>
    <svg viewBox="0 0 540 1200" aria-hidden="true"><g class="ruler">{ruler(lang == "he")}</g></svg>
    <button class="play" type="button" aria-label="{e(t["play"])}"></button>
  </div>
  <div class="log">
    <div>
      <p class="says">{e(t["ask"])}</p>
      <ol>
{chr(10).join(steps[:2])}
      </ol>
    </div>
    <div>
      <ol start="3">
{chr(10).join(steps[2:])}
      </ol>
      <p class="says claude">{e(t["done"])}</p>
    </div>
  </div>
  <p class="note">{e(t["note"])}</p>
  <div class="start">
    <p>{e(t["start"])}</p>
    {line}
    <p>{e(t["free"])} <a href="#install">{e(t["first"])}</a></p>
  </div>
</section>
<section class="ask">
  <h2>{e(t["asks_h"])}</h2>
  <ul>
{asks}
  </ul>
  <p>{e(t["asks_note"])}</p>
</section>
<section class="install" id="install">
  <h2>{e(t["install_h"])}</h2>
  <div class="two">
    <ol>
{install}
    </ol>
    <div>
      <h3>{e(t["need_h"])}</h3>
      <ul>
{chr(10).join("        <li>%s</li>" % n for n in t["need"])}
      </ul>
    </div>
  </div>
</section>
<section class="care">
  <h2>{e(t["care_h"])}</h2>
  <ul>
{chr(10).join("    <li>%s</li>" % c for c in t["care"])}
  </ul>
  <p><a href="{REPO}/blob/main/{t["care_link"][1]}">{e(t["care_link"][0])}</a></p>
</section>
<section class="questions">
  <h2>{e(t["q_h"])}</h2>
  <dl>
{chr(10).join("    <div><dt>%s</dt><dd>%s</dd></div>" % (e(a), b) for a, b in t["q"])}
  </dl>
</section>
</main>
<footer>
  <button class="share" type="button" data-done="{e(t["copied"])}" hidden>{e(t["share"])}</button>
{foot}
  <p>{e(t["foot_note"])}</p>
</footer>
<script src="demo.js"></script>
</body>
</html>
"""


def unbroken(text):
    """Keeps Hebrew prefixes together with the word after the hyphen, in what is shown."""
    head, body = text.split("<body>")
    word = re.compile(r"(?<![\w>])([א-ת]{1,3}-[A-Za-z0-9][\w:]*)")
    body = re.sub(r">[^<]+<", lambda m: word.sub(r'<span class="nw">\1</span>', m.group(0)), body)
    return head + "<body>" + body


def sitemap(dates):
    entries = "\n".join("  <url><loc>%s</loc><lastmod>%s</lastmod>%s</url>" % (BASE + FILES[l], dates[l], "".join(
        '<xhtml:link rel="alternate" hreflang="%s" href="%s"/>' % (m, BASE + FILES[m]) for m in FILES)) for l in FILES)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n%s\n</urlset>\n' % entries)


def main(check):
    old = {p.name: p.read_text(encoding="utf-8") for p in DOCS.glob("*.*ml")}
    before = dict(re.findall(r"<loc>(.*?)</loc><lastmod>(.*?)</lastmod>", old.get("sitemap.xml", "")))
    new, dates = {}, {}
    for lang in FILES:
        name = FILES[lang] or "index.html"
        new[name] = unbroken(page(lang))
        # the date tells search engines when a page changed, so it stays when it did not
        dates[lang] = before.get(BASE + FILES[lang]) if new[name] == old.get(name) else None
        dates[lang] = dates[lang] or time.strftime("%Y-%m-%d")
    new["sitemap.xml"] = sitemap(dates)
    changed = [name for name in new if new[name] != old.get(name)]
    if check:
        for name in changed:
            print("docs/%s is not up to date. Run: python3 languages/website.py" % name)
        return 1 if changed else 0
    for name in changed:
        (DOCS / name).write_text(new[name], encoding="utf-8")
        print("written: docs/" + name)
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
