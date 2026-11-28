# PAME

A task manager that reads plain English. Type *"Call the dentist next friday:
ask about the crown"* and it works out the **title**, the **due date** and the
**note** for you.

The window is a sky. Day mode is a bright daylight sky, night mode a dark sky
with an aurora, and every panel is frosted glass floating on top. Flip between
them with the sun/moon switch in the top right (or `Ctrl+D`) and the new sky
sweeps across the window from the switch. Pick from ten backgrounds — each
with a day and a night version — or use a picture of your own.

Runs as a standalone Windows program, with a command line for the same tasks.
Nothing it does touches the internet.

![PAME at night](assets/screenshot-dark.png)

## Running it

**Download `PAME.exe` from the
[Releases page](https://github.com/tyrezxs123/TaskManager/releases/latest)
and double-click it.** No Python needed, no installer, no setup. Copy that
.exe anywhere — a USB stick, your desktop — and it keeps its `data` folder
beside itself.

The first time, Windows may say *"Windows protected your PC"*, because the
.exe isn't signed by a company. Click **More info → Run anyway**.

Starting takes a few seconds, because the .exe unpacks itself each time. A
loading card shows a turning holographic globe the whole while, and fades
away as the app appears. The very first launch of a new copy is slower: Windows
Defender checks a new .exe before it lets it start, which can take up to half
a minute with nothing on screen. Give it a moment; later launches don't wait.

The window is drawn by **Microsoft Edge WebView2**, which comes with Windows 11
and current Windows 10. If it is ever missing, PAME opens its classic
window instead, so it always starts.

From source instead (needs Python 3.9+):

```powershell
pip install -r requirements.txt
python gui.py              # the window
python gui.py --classic    # the original Tk window
python main.py list        # the command line
```

## Writing tasks the way you'd say them

Type one line. The parts are picked out as you type, and shown under the box
before you commit:

| You type | Title | Due | Note |
|---|---|---|---|
| `Call the dentist tomorrow` | Call the dentist | tomorrow | — |
| `Submit the report by friday` | Submit the report | the coming Friday | — |
| `Pay rent on 25/07` | Pay rent | 25 July | — |
| `Book flights in 3 weeks` | Book flights | 3 weeks out | — |
| `Renew passport end of the month` | Renew passport | last day of month | — |
| `remind me to buy milk` | Buy milk | — | — |
| `Doctor visit in 2 days: bring the x-rays` | Doctor visit | in 2 days | Bring the x-rays |
| `Fix login bug - only on mobile safari` | Fix login bug | — | Only on mobile safari |

**Dates it understands:** `today`, `tonight`, `tomorrow`, `day after tomorrow`,
`monday`…`sunday`, `next friday`, `next week/month/year`, `in 3 days`,
`in 2 weeks`, `end of the week/month/year`, `this weekend`, `25/07`,
`25/07/2027`, `2026-08-01`, `15 September`, `Sept 15 2027`.

**Notes** start after `:`, ` - `, `;`, a line break, the word `note:`, or a
second sentence.

Two rules worth knowing:

- Slash dates are **day first** — `25/07` is 25 July, not 7 February.
- A weekday or bare date that has already passed means the **next** one.
  `friday` said on a Friday is next Friday. Want a date in the past? Write it
  in full: `2026-07-16`.

## In the window

Six pages, chosen from the left panel (or `Ctrl+1` … `Ctrl+6`).

### Home

- **The greeting** changes with the time of day. Click it to set your name.
- **The type box** sits across the top. As you type, the Title, Due and Note it
  has found appear underneath, so you see what will be saved before you press
  Enter.
- **Progress** is drawn as the sun crossing the sky (the moon, at night): it
  climbs as you finish tasks and sets when everything is done. The three
  counts under it — in progress, completed, overdue — filter the list when
  clicked.
- **This week** — the next seven days, a dot per task due. Click a day to show
  only that day's tasks; click it again to clear.
- **Someday** — everything without a date, so it doesn't get lost.
- **Tasks** — filter by All / In progress / Completed / Overdue, or search
  titles and notes. Click a task (or its circle) to complete it; click again to
  reopen it.
- Every task carries a coloured pill: **red** overdue, **amber** today and
  tomorrow, **blue** later this week, **green** done.

![PAME by day](assets/screenshot-light.png)

### Tasks

![The tasks page](assets/screenshot-tasks.png)

Every task as a card you can edit.

- **Edit the title or the description** right in the card. **Save** and
  **Discard** appear only once you change something. `Enter` in the title (or
  `Ctrl+Enter` in the description) saves, `Esc` discards.
- **Change the date** by clicking the date pill: pick a day, or choose
  "No date" to send the task to Someday.
- The tick and **Delete** are on the card too. Deleting asks first:

![The delete confirmation](assets/screenshot-dialog.png)

### Calendar

![The calendar](assets/screenshot-calendar.png)

A month at a time, with everything each day holds written into its cell.

- **Click any day** to open it in the panel on the right.
- **Add a meeting or a note** to that day. A time in the text makes it a
  meeting: `Standup at 9:30`, `Design review at 3pm`, `Lunch at noon`. No time
  makes it a note. A `:` or ` - ` adds detail — `Quarterly planning at 2pm:
  prepare the numbers slide`. The panel tells you which it will be as you type.
- Meetings sort by clock time, notes come after them, and tasks due that day
  are listed underneath.

### Exams

Each exam's name, subject, date and time, place and format. **Pick** opens a
calendar with a time, or type the time any way you like. When the date is in
the picker's format, the card counts down ("In 9 days"), and the page header
names the next exam. **Export to text** saves the whole list as a plain text
file.

### Notes

Notes with a title, a date and as much text as you need. Click a note to edit
it.

### Resources

Folders of study material. **Add material** copies a file into the hub, files
it in a folder (type a new name to make one) and labels it — lab material,
study material, assignment, notes, or your own label. **Open** hands the file
to whatever Windows uses for it.

### Backgrounds

The picture button next to the sun/moon switch opens the background picker.

- **Ten built-in backgrounds** — Sky, Sunset, Ocean, Forest, Blossom,
  Lavender, Dune, Glacier, Ember and Graphite. Each preview is split
  diagonally: the day version on the left, the night version on the right.
  Your choice follows the sun/moon switch, so you set it once.
- **Your picture** — choose any JPG, PNG, WebP, BMP or GIF from your computer.
  PAME keeps a resized copy in `data\backgrounds\custom.jpg` (so it
  travels with the program) and lays a light veil over it by day and a dark
  one at night. The veil is measured from the picture itself, so text stays
  readable whether the photo is bright or dark. **Change picture** swaps it;
  **Remove** deletes the copy and goes back to Sky — the original file on your
  computer is never touched.
- There is no separate title bar: the background runs to the very top of the
  window, with minimize, maximize and close drawn over it. Drag the top edge
  to move the window (drag it to a screen edge to snap, double-click to
  maximize, right-click for the window menu) and resize from any edge.
  `Win+Z` opens Windows' snap layouts.

Arrow keys move between backgrounds and `Esc` closes the picker.

### Keyboard

| Keys | Does |
|---|---|
| `Ctrl+N` | New task (jumps to the type box) |
| `Ctrl+D` | Day or night |
| `Ctrl+F` | Search tasks |
| `Ctrl+1` … `Ctrl+6` | Go to a page |
| `Esc` | Close a dialog, clear a search, discard an edit |

Everything also works with `Tab` and `Enter`, and if Windows is set to reduce
animations, PAME does too.

## On the command line

```powershell
python main.py add "Call the dentist next friday: ask about the crown"
python main.py add "Pay rent on the 25th" --due 2026-07-25   # override the date
python main.py add "Weird: title" --literal                  # don't interpret

python main.py list           # open tasks, soonest first
python main.py list --all     # include completed
python main.py done 3
python main.py reopen 3
python main.py remove 3
python main.py gui            # open the window
```

The window notices changes made on the command line (or by editing the files
by hand) as soon as you switch back to it, and shows them instead of saving
over them.

## Privacy and safety

This program is offline by design, and that is enforced, not just promised:

- **The window loads nothing from anywhere.** The whole interface — layout,
  script, icons and the bundled font — is handed to WebView2 as a single page
  in memory. It is not served from a local web server and it never loads a
  file or URL.
- **The page is locked down.** Its Content-Security-Policy refuses every
  network request (`connect-src 'none'`, no remote scripts, styles, images or
  fonts), and dropping a file on the window cannot navigate away from the app.
- **The Python side cannot open a connection.** pywebview needs Python's
  networking modules to load, so they are inside the .exe — but at start-up
  PAME disables every socket connect, listen and host-name lookup in
  its own process. Anything that tried would get an error. The one
  connection made before that is local and internal: the .exe's launcher
  shows the loading card's still picture while it unpacks, and PAME tells it
  to close over a connection to itself on your own PC (PyInstaller's
  standard splash mechanism). Nothing leaves the machine.
- **No browser profile is left behind.** WebView2 runs in private mode: its
  working files live in a temporary folder that is deleted when you close the
  window.
- **The page can only touch your files through a narrow bridge.** It can ask
  Python to add, change or delete your tasks, events, notes, exams and
  materials, and nothing else. It cannot name a file on your disk: adding a
  material goes through the Windows file dialog, and the page only gets back a
  one-time ticket for the file you picked. A background picture is chosen,
  copied and resized entirely in Python; only common picture formats are
  opened, so an unusual file can never reach a decoder that runs other
  programs.
- **Your data stays in files you can read**: `data\tasks.json`,
  `data\events.json`, `data\notes.json`, `data\exams.json` and
  `data\resources.json`, next to the program. Nothing is sent anywhere.
- **Saves cannot corrupt your data.** Each save is written to a temporary file
  and swapped into place, so a crash mid-save cannot lose the file.
- **The data files are treated as untrusted.** They are validated on load; a
  damaged entry is skipped, and a damaged file gives a clear message instead
  of wiping your data.

Third-party code in the .exe: **pywebview** (BSD) and **pythonnet** (MIT) to
host WebView2, and **Pillow** for the classic window. The font is
**Bricolage Grotesque** (SIL Open Font License, see
`src/taskmanager/web/ui/fonts/OFL.txt`).

One honest caveat: **Windows SmartScreen or your antivirus may warn about
`PAME.exe`.** That is normal for any new unsigned program built with
PyInstaller — it is about the missing code-signing certificate, not about
anything found in the file. You built it yourself on this machine from the
source in this folder.

## Good to know

- **One copy at a time is still best.** Each window keeps your data in memory.
  It reloads a file that changed on disk when you switch back to it, but two
  windows editing at the same moment can still overwrite each other.
- All data sits next to the program in `data\`, as plain text you can read or
  back up. Your theme, background and name are in `data\settings.json`; your
  own background picture is `data\backgrounds\custom.jpg`.
- There is no undo after deleting — hence the confirmation.

## How it fits together

```
 Interface (HTML/CSS/JS in WebView2)
        │   window.pywebview.api.add_task("…")      one call per action
        ▼
 web/api.py  ── Api ──  one lock, one reply shape:
        │                 {ok: true,  data, state}  ← fresh snapshot after every change
        │                 {ok: false, error}        ← plain-language message
        ▼
 services/  (TaskService, EventService, …)   the same layer the command line uses
        ▼
 storage/   atomic JSON files in data\
```

The interface never keeps its own copy of the rules: what counts as overdue,
how tasks sort and what a date means all come from Python with every reply.

`web/frame.py` takes away Windows' title bar while keeping the window
behaving normally: WebView2 moves it from the page's top strip, Windows' own
invisible borders resize it, and maximizing stops one pixel short of the
screen when the taskbar auto-hides, so the taskbar can still slide up. If any
of that fails, the Windows title bar comes back and the page hides its
buttons.

## Rebuilding the .exe

```powershell
.venv-build\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
.venv-build\Scripts\python.exe build_exe.py
```

Only `dist\PAME.exe` is replaced — the `dist\data` folder with your
tasks is never touched. Close PAME first; the build stops with a
message if the old .exe is still running. `--out some\folder` builds
somewhere else instead.

`.venv-build\` is an isolated environment holding PyInstaller, kept out of
your main Python install. `build\` and `.venv-build\` are throwaway — delete
them any time.

The logo lives in `assets\logo.svg`. After changing it, run
`.venv-build\Scripts\python.exe tools\make_icon.py` to redraw `assets\icon.ico`
(the build also does this by itself when the logo is newer than the icon).

The loading card is drawn by `tools\make_loader.py` (the globe's continents
come from the simplified outlines in `tools\world_outline.py`). After changing
its look, run `.venv-build\Scripts\python.exe tools\make_loader.py` to redraw
`assets\splash.png` and `src\taskmanager\web\ui\loader\`; the build draws them
by itself if they are missing. Set `PAME_NO_LOADER=1` to start without it.

## Tests

```powershell
python tests\test_nlp.py    # 24 cases for the language parser
python tests\test_api.py    # the bridge: replies, validation, sync, locking, backgrounds
```

The bridge tests run against a temporary data folder, so they never touch
your tasks. Set `TASKMANAGER_DATA_DIR` to point the app itself at another
folder the same way.

## Project structure

```
TaskManager/
├── dist/PAME.exe               # the built program (not in git: see Releases)
├── gui.py                      # entry point — window
├── main.py                     # entry point — command line
├── build_exe.py                # builds the .exe
├── requirements.txt            # pywebview, Pillow
├── assets/                     # logo.svg, icon.ico, splash.png, the screenshots here
├── tests/                      # parser and bridge tests
├── tools/
│   ├── make_icon.py            # turns logo.svg into icon.ico
│   ├── make_loader.py          # draws the loading card and its turning globe
│   └── world_outline.py        # simplified continent outlines for the globe
└── src/taskmanager/
    ├── config.py               # where data lives (works frozen or from source)
    ├── models/                 # Task, Event, Note, Exam, Resource — validated
    ├── storage/                # atomic saves, defensive reads
    ├── services/               # the rules: add / list / complete / remove …
    ├── utils/nlp.py            # the plain-English parser (dates and times)
    ├── cli/commands.py         # command-line interface
    ├── web/
    │   ├── __init__.py         # opens the window, locks down networking
    │   ├── api.py              # the bridge between the page and the services
    │   ├── frame.py            # PAME's own title bar: move, resize, maximize
    │   ├── splash.py           # the loading card shown while PAME starts
    │   └── ui/                 # index.html, app.css, app.js, the font, loader/
    └── gui/                    # the classic Tk window (fallback)
```
