"""Check the bridge the window talks to, without opening a window.

Run it with:  python tests/test_api.py

Everything runs against a temporary data folder, so your real tasks are never
touched.
"""
import json
import os
import sys
import tempfile
import threading
from datetime import date, timedelta
from pathlib import Path

DATA = Path(tempfile.mkdtemp(prefix="taskmanager-test-"))
os.environ["TASKMANAGER_DATA_DIR"] = str(DATA)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from taskmanager.web import build_page  # noqa: E402
from taskmanager.web.api import Api, Backend  # noqa: E402

TODAY = date.today()
failures = []


def check(label, condition, detail=""):
    if condition:
        print(f"  ok    {label}")
    else:
        print(f"  FAIL  {label}  {detail}")
        failures.append(label)


def fresh_api():
    for item in DATA.glob("*.json"):
        item.unlink()
    return Api(Backend(), {"theme": "dark", "name": ""})


def test_envelope_and_tasks():
    api = fresh_api()
    res = api.add_task("Call the dentist tomorrow: ask about the crown")
    check("add_task succeeds", res["ok"], res)
    check("add_task returns fresh state", "state" in res and len(res["state"]["tasks"]) == 1)
    task = res["data"]
    check("title parsed", task["title"] == "Call the dentist")
    check("due parsed", task["due"] == (TODAY + timedelta(days=1)).isoformat())
    check("note parsed", task["description"] == "Ask about the crown")

    res = api.add_task("   ")
    check("empty task refused with a message", not res["ok"] and "Type" in res["error"])

    res = api.toggle_task(task["id"])
    check("toggle completes", res["ok"] and res["data"]["done"] is True)
    res = api.toggle_task(task["id"])
    check("toggle reopens", res["ok"] and res["data"]["done"] is False)

    res = api.update_task(task["id"], "Call the dentist again", "Bring the x-rays")
    check("update saves wording", res["ok"] and res["data"]["title"] == "Call the dentist again")
    res = api.update_task(task["id"], "   ", "")
    check("blank title refused", not res["ok"])

    res = api.set_task_due(task["id"], "2030-01-15")
    check("due date can be moved", res["ok"] and res["data"]["due"] == "2030-01-15")
    res = api.set_task_due(task["id"], None)
    check("due date can be cleared", res["ok"] and res["data"]["due"] is None)
    res = api.set_task_due(task["id"], "not-a-date")
    check("bad date refused", not res["ok"] and "date" in res["error"].lower())

    res = api.delete_task(task["id"])
    check("delete works", res["ok"] and res["state"]["tasks"] == [])
    res = api.toggle_task(task["id"])
    check("acting on a deleted task explains itself",
          not res["ok"] and "no longer exists" in res["error"])
    res = api.toggle_task(True)
    check("a non-number id is refused", not res["ok"])


def test_overdue_and_order():
    api = fresh_api()
    api.add_task(f"Old thing on {(TODAY - timedelta(days=3)).isoformat()}")
    api.add_task("Someday thing")
    state = api.add_task("Soon thing tomorrow")["state"]
    titles = [t["title"] for t in state["tasks"]]
    check("dated tasks sort before undated", titles[-1] == "Someday thing", titles)
    check("overdue flag computed in Python", state["tasks"][0]["overdue"] is True)


def test_parsers():
    api = fresh_api()
    res = api.parse_task("Pay rent on 25/07")
    check("parse_task previews", res["ok"] and res["data"]["title"] == "Pay rent")
    check("parse_task does not save", api.snapshot()["tasks"] == [])
    res = api.parse_event("Standup at 9:30: bring notes")
    check("parse_event reads the time",
          res["ok"] and res["data"]["time"] == "09:30" and res["data"]["displayTime"] == "9:30 am")


def test_calendar_notes_exams():
    api = fresh_api()
    res = api.add_event(TODAY.isoformat(), "Design review at 3pm")
    check("event added", res["ok"] and res["data"]["meeting"] and res["data"]["time"] == "15:00")
    res = api.delete_event(res["data"]["id"])
    check("event removed", res["ok"] and res["state"]["events"] == [])

    res = api.add_note("FYP", TODAY.isoformat(), "Keep it simple")
    check("note added", res["ok"] and res["data"]["title"] == "FYP")
    res = api.update_note(res["data"]["id"], "FYP meeting", "2030-02-01", "Bring slides")
    check("note updated", res["ok"] and res["data"]["date"] == "2030-02-01")
    check("blank note title refused", not api.add_note("  ", None, "")["ok"])

    fields = {"name": "Final", "subject": "CECL", "location": "Hall A",
              "time": "28 July 2030, 9:00 AM", "format": "Written"}
    res = api.add_exam(fields)
    check("exam added", res["ok"] and res["data"]["location"] == "Hall A")
    res = api.update_exam(res["data"]["id"], dict(fields, location="Hall B"))
    check("exam updated", res["ok"] and res["data"]["location"] == "Hall B")
    check("exam without a form refused", not api.add_exam("nope")["ok"])
    check("export without a window just does nothing",
          api.export_exams() == {"ok": True, "data": None})


def test_resources_token_guard():
    api = fresh_api()
    res = api.add_folder("CECL")
    check("folder created", res["ok"] and res["state"]["folders"][0]["name"] == "CECL")
    check("duplicate folder refused", not api.add_folder("CECL")["ok"])

    # The page cannot name a file on disk; only a token from the dialog works.
    res = api.add_material(str(Path(__file__)), "x", "CECL", "Notes", "")
    check("a raw path is not accepted as a material", not res["ok"])

    source = DATA / "lecture.txt"
    source.write_text("hello", encoding="utf-8")
    api._picked = {"tok": source}
    res = api.add_material("tok", "Lecture 1", "CECL", "Study material", "week 1")
    check("material added from a picked file", res["ok"], res)
    material = res["state"]["materials"][0]
    check("material file copied in", not material["missing"])
    res = api.add_material("tok", "Again", "CECL", "", "")
    check("a token works only once", not res["ok"])

    res = api.delete_folder("CECL")
    check("folder and its materials deleted",
          res["ok"] and res["state"]["folders"] == [] and res["state"]["materials"] == [])
    check("deleting a missing folder explains itself", not api.delete_folder("CECL")["ok"])


def test_sync_picks_up_outside_edits():
    api = fresh_api()
    api.add_task("Made in the window")
    check("sync with no changes is a no-op", api.sync() == {"ok": True, "data": False})

    # Simulate the command line adding a task while the window is open.
    tasks_file = DATA / "tasks.json"
    stored = json.loads(tasks_file.read_text(encoding="utf-8"))
    stored.append({"id": 99, "title": "Added from the CLI", "description": "",
                   "due_date": None, "done": False,
                   "created_at": "2026-01-01T00:00:00"})
    tasks_file.write_text(json.dumps(stored), encoding="utf-8")
    os.utime(tasks_file, None)

    res = api.sync()
    titles = [t["title"] for t in res.get("state", {}).get("tasks", [])]
    check("sync reloads a file changed outside the window",
          res["ok"] and res["data"] is True and "Added from the CLI" in titles, res)
    res = api.add_task("After the sync")
    titles = [t["title"] for t in res["state"]["tasks"]]
    check("next save keeps the outside edit", "Added from the CLI" in titles)

    tasks_file.write_text("{ broken", encoding="utf-8")
    res = api.sync()
    check("a broken file is reported, not wiped", not res["ok"] and "not valid JSON" in res["error"])
    check("the window keeps its last good copy", len(api.snapshot()["tasks"]) == 3)


def test_calls_are_serialised():
    api = fresh_api()
    threads = [threading.Thread(target=api.add_task, args=(f"Task {i}",)) for i in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    ids = [t["id"] for t in api.snapshot()["tasks"]]
    check("40 simultaneous adds give 40 unique ids", len(ids) == 40 and len(set(ids)) == 40, ids)


def test_settings_and_page():
    api = fresh_api()
    check("unknown theme refused", not api.set_theme("purple")["ok"])
    check("theme saved", api.set_theme("light")["ok"]
          and json.loads((DATA / "settings.json").read_text())["theme"] == "light")
    res = api.set_name("  Noah  ")
    check("name trimmed and saved", res["ok"] and res["state"]["settings"]["name"] == "Noah")

    api.add_task("</script><script>alert(1)</script>")
    page = build_page(api.snapshot(), "light")
    check("page inlines everything", "{{" not in page and "__FONT_DATA__" not in page)
    check("task text cannot close the script tag", "</script><script>alert(1)" not in page)
    check("page carries a strict CSP", "connect-src 'none'" in page)
    check("theme reaches the page", 'data-theme="light"' in page)


def test_backgrounds():
    from taskmanager import config

    api = fresh_api()
    state = api.snapshot()
    check("ten built-in backgrounds offered", len(state["backgrounds"]) == 10, state["backgrounds"])
    check("Sky is the default", state["settings"]["background"] == "sky")
    check("a built-in background can be chosen", api.set_background("ocean")["ok"]
          and json.loads((DATA / "settings.json").read_text())["background"] == "ocean")
    check("an unknown background is refused", not api.set_background("plaid")["ok"])
    check("your picture needs a picture first", not api.set_background("custom")["ok"])

    # Choosing a picture: the dialog is stood in for; everything after is real.
    from PIL import Image
    picture = DATA / "holiday.png"
    Image.new("RGB", (3000, 2000), (30, 60, 120)).save(picture)
    api._open_dialog = lambda types=(): str(picture)
    res = api.choose_background_image()
    check("a picture becomes the background", res["ok"] and res["data"]["url"].startswith("data:image/jpeg;base64,"), res.get("error"))
    stored = config.CUSTOM_BACKGROUND
    with Image.open(stored) as copy:
        check("the copy is a resized JPEG", copy.format == "JPEG" and max(copy.size) <= 1920, copy.size)
    check("the copy is small enough for the page", stored.stat().st_size <= 650 * 1024)
    meta = api.snapshot()["settings"]["photo"]
    check("its top colour and brightness are measured",
          meta["top"] == "#1e3c78" and 0 < meta["luma"] < 0.4, meta)
    check("the choice is remembered", config.load_settings()["background"] == "custom")
    page = build_page(api.snapshot(), "dark", api.get_background_image()["data"])
    check("the picture is placed in the page", "--bg-photo:url(\"data:image/jpeg" in page and 'data-bg="custom"' in page)

    fake = DATA / "notes.eps"
    fake.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\n")
    api._open_dialog = lambda types=(): str(fake)
    res = api.choose_background_image()
    check("a file needing an outside decoder is refused", not res["ok"] and "picture" in res["error"], res)
    api._open_dialog = lambda types=(): None
    check("cancelling the dialog changes nothing",
          api.choose_background_image() == {"ok": True, "data": None}
          and api.snapshot()["settings"]["background"] == "custom")

    res = api.remove_background_image()
    check("removing the picture falls back to Sky",
          res["ok"] and res["data"] == "sky" and not stored.exists())
    check("a stale 'custom' setting loads as Sky", config.load_settings()["background"] == "sky")

    check("title bar colour is validated", not api.style_window("red", "#ffffff", True)["ok"])
    check("a valid title bar colour is accepted", api.style_window("#0a1130", "#eef1ff", True)["ok"])


def test_window_frame():
    api = fresh_api()
    check("without a window, the page keeps Windows' title bar",
          api.window_state() == {"ok": True, "data": {"custom": False, "nativeDrag": False,
                                                       "maximized": False}})
    check("window buttons without a window explain themselves", not api.window_control("close")["ok"])

    class FakeFrame:
        def __init__(self):
            self.calls = []

        def state(self):
            return {"custom": True, "nativeDrag": True, "maximized": False}

        def control(self, action):
            self.calls.append(("control", action))

        def begin_resize(self, edge):
            self.calls.append(("resize", edge))

        def begin_drag(self):
            self.calls.append(("drag",))

    frame = FakeFrame()
    api = Api(Backend(), frame=frame)
    check("the frame reports its state", api.window_state()["data"]["custom"] is True)
    for action in ("minimize", "toggle", "close"):
        check(f"'{action}' is passed to the window", api.window_control(action)["ok"])
    check("an unknown window action is refused", not api.window_control("explode")["ok"])
    check("a non-text window action is refused", not api.window_control(["close"])["ok"])
    check("the top grips resize", api.begin_resize("topleft")["ok"])
    check("other edges are Windows' own, not the page's", not api.begin_resize("bottom")["ok"])
    check("a non-text edge is refused", not api.begin_resize(["top"])["ok"])
    api.begin_drag()
    check("only valid requests reach the window", frame.calls == [
        ("control", "minimize"), ("control", "toggle"), ("control", "close"),
        ("resize", "topleft"), ("drag",)], frame.calls)

    check("the page says when it draws the title bar",
          'data-frame="custom"' in build_page(api.snapshot(), "dark", frame="custom"))
    check("the page leaves Windows' title bar alone by default",
          'data-frame="native"' in build_page(api.snapshot(), "dark"))


def test_loading_card_handover():
    from taskmanager.web import splash

    api = fresh_api()
    check("the intro plays at once without the loading card",
          "window.__PAME_HOLD__ = true;" not in build_page(api.snapshot(), "dark"))
    check("the intro waits for the loading card when held",
          "window.__PAME_HOLD__ = true;" in build_page(api.snapshot(), "dark", hold=True))

    calls, done = [], threading.Event()
    held = Api(Backend(), {"theme": "dark", "name": ""},
               on_ready=lambda: (calls.append(1), done.set()))
    first, second = held.page_ready(), held.page_ready()
    done.wait(2)
    check("page_ready answers at once", first["ok"] and second["ok"])
    check("the hand-over runs exactly once", calls == [1], calls)
    check("page_ready is harmless with no loading card", api.page_ready()["ok"])

    from PIL import Image, ImageChops, ImageStat
    card = Image.open(splash.CARD_FILE)
    globe = Image.open(splash.GLOBE_FILE)
    check("the card matches the size the loader expects", card.size == splash.CARD_SIZE, card.size)
    check("the globe animation is a square loop that fits the card",
          globe.width == globe.height and getattr(globe, "n_frames", 1) > 1
          and splash.GLOBE_AT[0] + globe.width <= card.width and splash.GLOBE_AT[1] + globe.height <= card.height)
    still = Image.open(ROOT / "assets" / "splash.png").convert("RGB")
    globe.seek(0)
    expected = card.convert("RGB")
    expected.paste(globe.convert("RGB"), splash.GLOBE_AT)
    gap = ImageStat.Stat(ImageChops.difference(still, expected).convert("L")).mean[0]
    check("the .exe's still picture is the card's first frame (so the hand-over can't be seen)",
          still.size == card.size and gap < 2, gap)


if __name__ == "__main__":
    for test in (test_envelope_and_tasks, test_overdue_and_order, test_parsers,
                 test_calendar_notes_exams, test_resources_token_guard,
                 test_sync_picks_up_outside_edits, test_calls_are_serialised,
                 test_settings_and_page, test_backgrounds, test_window_frame,
                 test_loading_card_handover):
        print(test.__name__)
        test()
    print()
    if failures:
        print(f"{len(failures)} check(s) failed.")
        raise SystemExit(1)
    print("All bridge checks passed.")
