"""Starts the project and takes clean screenshots of every dashboard page.
Output: docs/screens/*.png   (run with take_screenshots.bat)"""
import socket, subprocess, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "screens"
OUT.mkdir(parents=True, exist_ok=True)
LOG = open(OUT / "log.txt", "w", encoding="utf-8")

def say(msg):
    print(msg); LOG.write(msg + "\n"); LOG.flush()

def up(port):
    s = socket.socket(); s.settimeout(1)
    ok = s.connect_ex(("127.0.0.1", port)) == 0
    s.close(); return ok

def wait_port(port, secs=90):
    for _ in range(secs):
        if up(port): return True
        time.sleep(1)
    return False

if not up(27017):
    say("MongoDB is not running - trying 'net start MongoDB'")
    subprocess.run("net start MongoDB", shell=True)
say("MongoDB up: %s" % wait_port(27017, 20))

flask = None
if not up(5000):
    flask = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT / "backend",
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
vite = None
if not up(5173):
    vite = subprocess.Popen("npm run dev", cwd=ROOT / "frontend", shell=True,
                            creationflags=subprocess.CREATE_NEW_CONSOLE)
say("Flask up: %s   Vite up: %s" % (wait_port(5000), wait_port(5173)))

def full_shot(page, name):
    """viewport shot + a tall shot of the whole page + every panel separately"""
    page.wait_for_timeout(2500)
    page.screenshot(path=str(OUT / f"{name}.png"))
    h = page.evaluate("""() => Math.max(document.documentElement.scrollHeight,
        ...[...document.querySelectorAll('.main,.content')].map(e => e.scrollHeight + e.getBoundingClientRect().top))""")
    h = int(min(max(h, 900), 6000))
    page.set_viewport_size({"width": 1440, "height": h})
    page.wait_for_timeout(1200)
    page.screenshot(path=str(OUT / f"{name}_full.png"))
    for i, el in enumerate(page.query_selector_all("section.panel")):
        try: el.screenshot(path=str(OUT / f"{name}_panel{i + 1}.png"))
        except Exception as e: say(f"panel {name} {i}: {e}")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_timeout(500)
    say("saved " + name)

def go(page, label):
    page.click(f"aside.sidebar nav button:has-text('{label}')")
    page.wait_for_timeout(2500)

with sync_playwright() as p:
    try:
        browser = p.chromium.launch(channel="chrome", headless=False)
    except Exception:
        browser = p.chromium.launch(channel="msedge", headless=False)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
    page = ctx.new_page()
    page.goto("http://localhost:5173")
    page.evaluate("localStorage.setItem('ep_theme','light')")
    page.reload()
    page.wait_for_selector("#username")
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / "01_login.png"))
    page.fill("#username", "unknown_user")
    page.fill("#password", "wrong-password")
    page.click("button[type=submit]")
    page.wait_for_timeout(2500)
    page.screenshot(path=str(OUT / "02_login_wrong.png"))
    page.fill("#username", ""); page.fill("#password", "")
    say(">>> PLEASE LOG IN AS ADMIN IN THE CHROME WINDOW (waiting up to 20 minutes) <<<")
    page.wait_for_selector("aside.sidebar", timeout=20 * 60 * 1000)
    page.wait_for_timeout(3000)

    go(page, "Overview");          full_shot(page, "10_overview")
    go(page, "Live Devices");      full_shot(page, "11_live_devices")
    go(page, "Device Profiles");   full_shot(page, "12_profiles")
    go(page, "Classify Device")
    try:
        opts = page.eval_on_selector_all("#device-type option", "o => o.map(x => x.value)")
        pick = "smartphone" if "smartphone" in opts else opts[0]
        page.select_option("#device-type", pick)
        box = page.query_selector("label.check-row input[type=checkbox]")
        if box and box.is_checked(): box.uncheck()          # do not add a profile to the database
        page.click("button:has-text('Run classification')")
        page.wait_for_timeout(4000)
    except Exception as e:
        say("classify: %s" % e)
    full_shot(page, "13_classify")
    go(page, "Model Performance"); full_shot(page, "14_models")
    go(page, "Security");          full_shot(page, "15_security")

    # dark mode
    go(page, "Overview")
    page.evaluate("localStorage.setItem('ep_theme','dark')"); page.reload(); page.wait_for_selector("aside.sidebar")
    full_shot(page, "16_overview_dark")
    go(page, "Live Devices"); full_shot(page, "17_live_devices_dark")
    go(page, "Model Performance"); full_shot(page, "18_models_dark")
    page.evaluate("localStorage.setItem('ep_theme','light')"); page.reload(); page.wait_for_selector("aside.sidebar")

    # error handling: stop Flask, let the page refresh by itself (no reload, so the session stays)
    if flask is not None:
        go(page, "Overview")
        flask.terminate(); flask.wait(10)
        page.click("button:has-text('Refresh')") if page.query_selector("button:has-text('Refresh')") else None
        page.wait_for_timeout(8000)
        page.screenshot(path=str(OUT / "20_api_down.png")); say("saved 20_api_down")
        flask = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT / "backend",
                                 creationflags=subprocess.CREATE_NEW_CONSOLE)
        wait_port(5000); page.wait_for_timeout(2000)
        page.click("button:has-text('Refresh')") if page.query_selector("button:has-text('Refresh')") else None
        page.wait_for_timeout(6000)
        page.screenshot(path=str(OUT / "21_api_back.png")); say("saved 21_api_back")
    else:
        say("Flask was already running, skipped the API-down screenshot")
    browser.close()

say("DONE - screenshots are in docs\\screens. Flask and Vite windows are left running.")
