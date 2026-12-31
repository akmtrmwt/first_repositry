"""Tor Browser desktop control over its local Firefox WebDriver BiDi endpoint."""
import base64
import json
import os
from pathlib import Path
import subprocess
import time

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from websockets.sync.client import connect
from websockets.exceptions import WebSocketException

from draw import SITE
from optimize_ki import samples

CHECK = "https://check.torproject.org/"
FIND_TOR = ("対戦専用の公式 Tor Browser が必要です。BIMOJI_TOR_BROWSER に "
            "Tor Browser の Browser 内の firefox.exe を指定してください。")


class TorError(RuntimeError):
    pass


def binary():
    override = os.environ.get("BIMOJI_TOR_BROWSER")
    if override:
        exe = Path(override).expanduser()
    elif os.name == "nt":
        exe = Path.home()/"Desktop"/"Tor Browser"/"Browser"/"firefox.exe"
    else:
        exe = Path.home()/"tor-browser"/"Browser"/"firefox"
    exe = exe.resolve()
    marker = exe.parent/"application.ini"
    tor = exe.parent/"TorBrowser"/"Tor"/("tor.exe" if os.name == "nt" else "tor")
    if (exe.name.lower() not in ("firefox", "firefox.exe") or not exe.is_file()
            or not tor.is_file() or not marker.is_file()
            or "Vendor=Tor Project" not in marker.read_text(encoding="utf8").splitlines()):
        raise TorError(FIND_TOR)
    return exe


def wait_for(fn, timeout=30000):
    end = time.monotonic() + timeout/1000
    while True:
        value = fn()
        if value:
            return value
        if time.monotonic() >= end:
            raise PlaywrightTimeout("Tor Browser の画面を確認できません")
        time.sleep(.1)


class Browser:
    def __init__(self):
        self.ws = self.proc = None
        self.seq = 0
        self.pages = []

    def launch(self):
        exe = binary()
        profile = exe.parent/"TorBrowser"/"Data"/"Browser"/"profile.default"
        info = profile/"WebDriverBiDiServer.json"
        previous = info.stat().st_mtime_ns if info.exists() else None
        command = [str(exe), "--no-remote", "--remote-debugging-port", "0"]
        if os.name == "nt":
            command.append("--wait-for-browser")
        self.proc = subprocess.Popen(command + ["about:blank"], cwd=exe.parent,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def endpoint():
            if self.proc.poll() is not None:
                raise TorError("Tor Browser が終了しました。起動済みの Tor Browser を閉じてください。")
            try:
                if info.stat().st_mtime_ns == previous:
                    return None
                data = json.loads(info.read_text(encoding="utf8"))
            except (FileNotFoundError, json.JSONDecodeError):
                return None
            if data.get("ws_host") not in ("localhost", "127.0.0.1"):
                raise TorError("操作用接続がローカルではありません")
            return data["ws_port"]

        port = wait_for(endpoint, 90000)
        caps = self.attach(port)
        if (Path(caps["moz:profile"]).resolve() != profile.resolve()
                or caps.get("acceptInsecureCerts") is not False
                or caps.get("browserName") != "firefox"):
            raise TorError("Tor Browser の専用プロフィールを確認できません")
        self.verify_tor()
        return self

    def attach(self, port):
        if type(port) is not int or not 0 < port < 65536:
            raise TorError("Tor Browser の操作用ポートが不正です")
        self.ws = connect(f"ws://127.0.0.1:{port}/session", proxy=None, close_timeout=2,
                          max_size=12*1024*1024, ping_interval=None)
        caps = self.call("session.new", capabilities={})["capabilities"]
        self.call("network.setCacheBehavior", cacheBehavior="bypass")
        tabs = self.call("browsingContext.getTree", maxDepth=0)["contexts"]
        if len(tabs) != 1:
            raise TorError("対戦専用の Tor Browser はタブを1枚だけ開いてください")
        self.pages = [Page(self, tabs[0]["context"])]
        return caps

    def verify_tor(self):
        page = self.pages[0]
        print("Tor Browser で接続を完了してください。Tor 経由の確認を待っています。", flush=True)
        wait_for(lambda: not page.url.startswith("about:torconnect"), 180000)
        page.goto(CHECK)
        if not page.url.startswith(CHECK) or page.evaluate("""async () => {
            const r=await fetch('/api/ip',{cache:'no-store',credentials:'omit',redirect:'error'});
            return r.ok && (await r.json()).IsTor === true;
        }""") is not True:
            raise TorError("Tor 経由の通信を確認できないため停止しました")
        print("Tor 接続を確認しました。", flush=True)

    def call(self, method, **params):
        self.seq += 1
        try:
            return self._send(method, params)
        except (OSError, WebSocketException) as exc:
            raise TorError("Tor Browser との接続が切れました") from exc

    def _send(self, method, params):
        self.ws.send(json.dumps(dict(id=self.seq, method=method, params=params)))
        while True:
            res = json.loads(self.ws.recv(timeout=60))
            if res.get("id") == self.seq:
                if res.get("type") != "success":
                    raise TorError(f"Tor Browser 操作失敗 {method} ({res.get('error')})")
                return res["result"]

    def close(self):
        if self.ws:
            try:
                self.call("browser.close")
            except (OSError, WebSocketException, TorError):
                pass
            finally:
                self.ws.close()
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.terminate()


def open_profile():
    browser = Browser()
    try:
        return browser.launch()
    except (WebSocketException, KeyError, json.JSONDecodeError) as exc:
        browser.close()
        raise TorError("Tor Browser のローカル操作用接続を確認できません") from exc
    except BaseException:
        browser.close()
        raise


class Page:
    def __init__(self, context, tab):
        self.context, self.tab = context, tab
        self.timeout = 30000

    def set_default_timeout(self, timeout):
        self.timeout = timeout

    @property
    def url(self):
        return self.context.call("browsingContext.getTree", root=self.tab, maxDepth=0)["contexts"][0]["url"]

    def goto(self, url):
        self.context.call("browsingContext.navigate", context=self.tab, url=url, wait="interactive")

    def wait_for_url(self, url):
        wait_for(lambda: self.url == url, self.timeout)

    def bring_to_front(self):
        self.context.call("browsingContext.activate", context=self.tab)

    def wait_for_timeout(self, ms):
        time.sleep(ms/1000)

    def screenshot(self, *, path):
        result = self.context.call("browsingContext.captureScreenshot", context=self.tab)
        Path(path).write_bytes(base64.b64decode(result["data"], validate=True))

    def evaluate(self, fn):
        result = self.context.call("script.evaluate", target={"context": self.tab},
            expression=f"Promise.resolve(({fn})()).then(v=>JSON.stringify(v??null))", awaitPromise=True)
        if result["type"] != "success":
            raise TorError("Tor Browser でページの状態を確認できません")
        return json.loads(result["result"]["value"])

    def open_lobby(self):
        self.goto("about:blank")
        self.goto(SITE)
        if self.url != SITE:
            raise TorError("対戦ページの URL が一致しません")

    def rankings(self):
        if self.url != SITE+"#duel":
            raise TorError("全国対戦画面から移動しました")
        return self.evaluate("""async () => {
            const r=await fetch("https://api.mana11.app/bimoji/live",
                                {credentials:"omit",cache:"no-store",redirect:"error"});
            return r.ok ? await r.json() : null;
        }""")

    def locator(self, selector):
        return Elements(self, f"Array.from(document.querySelectorAll({json.dumps(selector)}))")

    def get_by_text(self, text, exact=False):
        predicate = "===" + json.dumps(text) if exact else ".includes(" + json.dumps(text) + ")"
        return Elements(self, f"""Array.from(document.body.querySelectorAll('*')).filter(e=>{{
            const match=n=>n.textContent.trim(){predicate};
            return match(e) && !Array.from(e.children).some(match);
        }})""")

    def get_by_label(self, name, exact=True):
        return Elements(self, f"""Array.from(document.querySelectorAll('input,textarea')).filter(e=>
            e.getAttribute('aria-label')==={json.dumps(name)} ||
            Array.from(e.labels||[]).some(l=>l.textContent.trim()==={json.dumps(name)}))""")

    def get_by_role(self, role, *, name, exact=True):
        if role == "checkbox":
            return Elements(self, self.get_by_label(name).expr + ".filter(e=>e.type==='checkbox')")
        if role != "button":
            raise TorError("未対応の操作です")
        return Elements(self, f"""Array.from(document.querySelectorAll('button,[role=button]'))
            .filter(e=>(e.getAttribute('aria-label')||e.textContent).trim()==={json.dumps(name)})""")


    def draw_route(self, paper, row, *, deadline=None):
        paper.scroll_into_view_if_needed()
        box = paper.bounding_box()
        strokes = samples(row["paths"], row["speed"], char=row["char"])["strokes"]
        if sum(map(len, strokes)) > 500 or len(strokes) > 80:
            raise TorError("対戦経路の入力上限を超えています")
        # Keep all points of a stroke together. A local round trip for every
        # pointerMove can use the entire round budget before the final stroke.
        start = time.monotonic()
        for stroke in strokes:
            if deadline is not None and time.monotonic() >= deadline:
                return False
            actions = []
            # In handwriting mode a slow pointerUp round trip must not
            # compress the beginning of the next stroke into a sudden jump.
            if row.get("source") == "handwriting":
                elapsed = round(stroke[0]["t"])
            else:
                elapsed = round((time.monotonic() - start)*1000)
            for i, point in enumerate(stroke):
                delay = round(point["t"]) - elapsed
                if delay > 0:
                    actions.append(dict(type="pause", duration=delay))
                    elapsed += delay
                actions.append(dict(type="pointerMove", duration=0,
                    x=round(box["x"] + point["x"]*box["width"]),
                    y=round(box["y"] + point["y"]*box["height"])))
                if not i:
                    actions.append(dict(type="pointerDown", button=0))
            actions.append(dict(type="pointerUp", button=0))
            self.context.call("input.performActions", context=self.tab, actions=[
                dict(type="pointer", id="pen", parameters={"pointerType": "mouse"}, actions=actions)])
        return True


class Elements:
    def __init__(self, page, expr):
        self.page, self.expr = page, expr

    @property
    def first(self):
        return Elements(self.page, self.expr + ".slice(0,1)")

    def locator(self, css):
        return Elements(self.page, self.expr + f".flatMap(e=>Array.from(e.querySelectorAll({json.dumps(css)})))")

    def evaluate_all(self, fn):
        return self.page.evaluate(f"()=>({fn})({self.expr})")

    def count(self):
        return self.evaluate_all("els=>els.length")

    def is_visible(self):
        return self.evaluate_all("els=>els.length===1 && els[0].getClientRects().length>0 && getComputedStyle(els[0]).visibility!=='hidden'")

    def wait_for(self, state="visible", timeout=None):
        wait_for(lambda: self.is_visible() == (state == "visible"), timeout or self.page.timeout)

    def one(self, expression):
        return self.evaluate_all("els=>{if(els.length!==1)throw Error();const e=els[0];return "+expression+"}")

    def inner_text(self):
        return self.one("e.innerText")

    def all_text_contents(self):
        return self.evaluate_all("els=>els.map(e=>e.textContent)")

    def is_checked(self):
        return self.one("e.checked")

    def input_value(self):
        return self.one("e.value")

    def fill(self, value):
        self.one("""(()=>{Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),'value').set.call(e,"""
                 +json.dumps(value)+""");e.dispatchEvent(new Event('input',{bubbles:true}));return true})()""")

    def scroll_into_view_if_needed(self, timeout=None):
        self.one("e.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'})")

    def bounding_box(self):
        return self.one("e.getBoundingClientRect().toJSON()")

    def is_enabled(self, timeout=None):
        return self.evaluate_all("els=>els.length===1 && !els[0].disabled")

    def click(self, timeout=None):
        self.wait_for(timeout=timeout)
        self.one("(()=>{if(e.disabled)throw Error();e.click()})()")

    def set_checked(self, checked):
        if self.is_checked() != checked:
            self.click()
        if self.is_checked() != checked:
            raise TorError("対戦モードを切り替えられません")
