#!/usr/bin/env python3
"""The Opa card. Needs only Python 3. Opa runs opa.sh, which runs this.

  sh opa.sh                    set up: sign in, make the card, link it
  sh opa.sh "Pirate ship.m4a"  add a story to the shelf, newest first
  sh opa.sh FOLDER             add a whole folder, in order
  sh opa.sh list               see the shelf
  sh opa.sh remove 3           take number 3 off
  sh opa.sh link               link the card again
  sh opa.sh album FOLDER       a separate playlist from one ripped CD

Sending a story with the same name again replaces it. The sign-in and the shelf
are kept in ~/.config/opa-yoto/, and the sign-in is never printed.
"""
import base64, hashlib, json, os, re, secrets, select, socket, struct, sys, time
import urllib.error, urllib.parse, urllib.request, webbrowser
from pathlib import Path

API = os.environ.get("YOTO_API", "https://api.yotoplay.com")
LOGIN = os.environ.get("YOTO_LOGIN", "https://login.yotoplay.com")
BACK = "http://127.0.0.1:8787/callback"
HERE = Path(__file__).resolve().parent
SCOPES = "user:content:manage user:icons:manage family:devices:view family:devices:control offline_access"
ICON = {"icon16x16": "yoto:#ZuVmuvnoFiI4el6pBPvq0ofcgQ18HjrCmdPEE7GCnP8"}
HOME = Path(os.environ.get("OPA_YOTO_HOME", Path.home() / ".config/opa-yoto"))


TYPES = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
         ".wav": "audio/wav", ".ogg": "audio/ogg", ".opus": "audio/ogg",
         ".aif": "audio/aiff", ".aiff": "audio/aiff"}
MB = 1024 * 1024


def call(url, data=None, headers=None, method=None):
    req = urllib.request.Request(url, data, {"User-Agent": "opa-yoto/1.0", **(headers or {})}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.loads(r.read() or b"{}") if method != "PUT" else None
    except urllib.error.HTTPError as e:
        sys.exit(f"Yoto said no ({e.code}): {e.read().decode(errors='replace')[:300]}")
    except OSError as e:
        sys.exit(f"Lost the connection to Yoto ({getattr(e, 'reason', e)}). Run the same command again.")


# ---------------------------------------------------------------- sign-in

def load(name):
    try:
        return json.loads((HOME / name).read_text())
    except (OSError, ValueError):
        return {}


def keep(name, data):
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = HOME / (name + ".tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f)
    os.replace(tmp, HOME / name)


def get_token(**form):
    t = call(LOGIN + "/oauth/token", urllib.parse.urlencode(form).encode(),
             {"Content-Type": "application/x-www-form-urlencoded"})
    keep("signin.json", {"client": form["client_id"], "scopes": SCOPES, "access": t["access_token"],
                         "refresh": t.get("refresh_token") or form.get("refresh_token"),
                         "until": time.time() + t.get("expires_in", 3600) - 120})
    return t["access_token"]


def access():
    old = load("signin.json")
    if not old:
        sys.exit("Sign in first: sh opa.sh")
    if old["until"] > time.time():
        return old["access"]
    try:
        return get_token(grant_type="refresh_token", client_id=old["client"], refresh_token=old["refresh"])
    except SystemExit as e:
        if "Lost the connection" in str(e):
            raise
        print("The saved sign-in has ended, so sign in again.")
        login(old["client"])
        return load("signin.json")["access"]


def api(path, body=None, ctype="application/json"):
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    headers = {"Authorization": "Bearer " + access(), "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = ctype
    return call(API + path, body, headers)


def wait_for_reply():
    """The address Yoto sends the browser back to: caught here, or pasted by hand."""
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    watch = [] if sys.platform == "win32" else [sys.stdin]   # Windows can't wait on the keyboard
    try:
        srv.bind(("127.0.0.1", 8787))
        srv.listen(5)
        watch.append(srv)
    except OSError:
        if not watch:
            sys.exit("Something else is using port 8787. Close it and try again.")
    while True:
        for ready in select.select(watch, [], [])[0]:
            if ready is srv:
                c = srv.accept()[0]
                c.settimeout(3)
                try:
                    line = c.recv(8192).decode(errors="replace").split(" ")
                    c.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n\r\n"
                              b"Done. Go back to the terminal.")
                except OSError:
                    line = []
                c.close()
                if len(line) > 1 and line[1].startswith("/callback"):
                    return line[1]
            else:
                text = sys.stdin.readline()
                if not text:
                    sys.exit("Stopped.")
                if "code=" in text or "error=" in text:
                    return text.strip()
                if text.strip():
                    print("That isn't it. It starts with " + BACK + "?code=")


def login(client):
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    proof, state = secrets.token_urlsafe(48), secrets.token_urlsafe(12)
    url = LOGIN + "/authorize?" + urllib.parse.urlencode({
        "audience": "https://api.yotoplay.com", "scope": SCOPES,
        "response_type": "code", "client_id": client, "code_challenge_method": "S256",
        "code_challenge": b64(hashlib.sha256(proof.encode()).digest()),
        "redirect_uri": BACK, "state": state})
    print(f"1. Open this in any browser and sign in to Yoto:\n\n{url}\n\n"
          "2. If the browser is on this same machine, that's all.\n"
          "   If not, the last page won't load. That's expected.\n"
          "   Copy its whole address, paste it here and press Enter:\n", flush=True)
    if sys.platform in ("win32", "darwin") or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        webbrowser.open(url)
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(wait_for_reply()).query))
    if "code" not in q or q.get("state") != state:
        sys.exit("Sign-in failed: " + (q.get("error_description") or "that address is from an earlier try. Run this again."))
    get_token(grant_type="authorization_code", client_id=client, code=q["code"],
              code_verifier=proof, redirect_uri=BACK)
    print("Signed in.")


# ---------------------------------------------------------------- cards

def save_card(memo, card):
    ids = load("cards.json")
    if memo in ids:
        card["cardId"] = ids[memo]
    ids[memo] = api("/content", card)["card"]["cardId"]
    keep("cards.json", ids)
    if "cardId" in card:
        print(f'Updated "{card["title"]}".')
    else:
        print(f'Made "{card["title"]}".')


def chapter(n, title, **track):
    label = str(n)
    key = label.zfill(2)
    return {"key": key, "title": title, "overlayLabel": label, "display": ICON,
            "tracks": [{"key": key, "title": title, "overlayLabel": label, "display": ICON, **track}]}


def plain_face():
    """Opa as himself, or in a Santa hat on December 25."""
    santa = sorted((HERE / "faces").glob("christmas*.png"))
    return santa[0] if santa and time.strftime("%m-%d") == "12-25" else HERE / "opa.png"


def face(path, name):
    """The picture for a story: its own .png if there is one, else a face whose file name shares a word."""
    words = set(re.findall(r"[a-z]+", name.lower()))
    own = path.with_suffix(".png") if path.parent != HERE else HERE / "none"
    match = [f for f in sorted((HERE / "faces").glob("*.png")) if words & set(f.stem.split("-"))]
    pick = own if own.exists() else match[0] if match else plain_face()
    return picture(pick), pick == plain_face() and not own.exists() and not match


def picture(pick, seen={}):
    if not pick.exists():
        return ICON
    if pick not in seen:
        data = pick.read_bytes()
        exact = data[:4] == b"\x89PNG" and struct.unpack(">II", data[16:24]) == (16, 16)
        icon = api(f"/media/displayIcons/user/me/upload?autoConvert={'false' if exact else 'true'}&filename=opa",
                   data, "image/png")["displayIcon"]["mediaId"]
        seen[pick] = {"icon16x16": "yoto:#" + icon}
    return seen[pick]


def add(what=None):
    path = Path(what).expanduser().resolve() if what else HERE / "opa.mp3"
    if path.is_dir():
        tracks = read_album(path)[1]
    elif path.suffix.lower() in TYPES and path.is_file():
        tracks = [(path, path.stem.replace("_", " ").strip())]
    else:
        sys.exit(f"I can't find a sound file or folder at {path}")
    chapters, infos = send(tracks, fresh=True)
    new = []
    for (file, name), c, info in zip(tracks, chapters, infos):
        c["display"], plain = face(file, name)
        new.append({"chapter": c, "info": info, "tune": not what, "plain": plain})
    names = {name.lower() for _, name in tracks}
    save_shelf(new + [s for s in load("shelf.json").get("stories", [])
                      if not s["tune"] and s["chapter"]["title"].lower() not in names])


def save_shelf(stories):
    infos = [s["info"] for s in stories]
    problems = check([i.get("duration") or 0 for i in infos], [i.get("fileSize") or 0 for i in infos],
                     [s["chapter"]["title"] for s in stories])
    if problems:
        sys.exit("The shelf is full, so I changed nothing:\n  " + "\n  ".join(problems)
                 + "\nTake something off with: sh opa.sh remove NUMBER")
    for n, s in enumerate(stories, 1):           # only the numbers move; each story keeps its key
        if s.get("plain", s["tune"]):             # so the Santa hat comes and goes
            s["chapter"]["display"] = picture(plain_face())
        s["chapter"]["tracks"][0]["display"] = s["chapter"]["display"]
        s["chapter"]["overlayLabel"] = s["chapter"]["tracks"][0]["overlayLabel"] = str(n)
    save_card("opa", {"title": "Opa", "metadata": about(infos), "content": {
        "playbackType": "linear", "config": {"resumeTimeout": 1}, "chapters": [s["chapter"] for s in stories]}})
    keep("shelf.json", {"stories": stories, "face": plain_face().name})
    show()


def show():
    for n, s in enumerate(load("shelf.json").get("stories", []), 1):
        print(f"  {n:2}  {s['chapter']['title']}")


def opa(client, *a):
    if a == ("list",):
        return show()
    if load("signin.json").get("scopes") != SCOPES or load("signin.json").get("client") != client:
        login(client)
    if a == ("link",):
        return link()
    if len(a) == 2 and a[0] == "album":
        return album(Path(a[1]).expanduser().resolve())
    stories = load("shelf.json").get("stories", [])
    if len(a) == 2 and a[0] == "remove":
        if not (a[1].isdigit() and 0 < int(a[1]) <= len(stories)):
            sys.exit("Which number? See them with: sh opa.sh list")
        if len(stories) == 1:
            sys.exit("That's the only story. Add another one first.")
        gone = stories.pop(int(a[1]) - 1)
        save_shelf(stories)
        print(f'Took off "{gone["chapter"]["title"]}".')
    elif len(a) == 1:
        add(a[0])
    elif a:
        sys.exit(__doc__)
    elif not stories:
        add()
    elif load("shelf.json").get("face") != plain_face().name:
        save_shelf(stories)
    if load("linked.json").get("card") != load("cards.json")["opa"]:
        link()
    else:
        print("Take the Opa card out of the player and put it back in to hear it.")


def link():
    """Have the player write the card. Yoto's app does the same, but Yoto doesn't document it."""
    card = load("cards.json").get("opa") or sys.exit("Make the card first: sh opa.sh")
    found = [d for d in api("/device-v2/devices/mine").get("devices", []) if d.get("online")]
    if not found:
        sys.exit("No player is online. Switch it on, check its Wi-Fi, then run: sh opa.sh link")
    n = 1
    if len(found) > 1:
        print("\n".join(f"  {i}  {d.get('name')}" for i, d in enumerate(found, 1)))
        n = input("Which player? Type its number: ").strip()
        n = int(n) if n.isdigit() and 0 < int(n) <= len(found) else sys.exit("Not one of those numbers.")
    player = found[n - 1]
    input(f"\nPut the card for Opa into {player.get('name') or 'the player'}. It has to be a Make Your Own card,\n"
          "and what it played before is replaced. Then press Enter: ")
    api(f"/device-v2/{player['deviceId']}/command/card-link", {"cardId": card, "deviceId": player["deviceId"]})
    if input("Did a green tick show on the player? [y/N] ").strip().lower() == "y":
        keep("linked.json", {"card": card})
        print("Take the card out and put it back in. That's the Opa card.")
    else:
        sys.exit("Try again with: sh opa.sh link\n"
                 "Or link it in the Yoto phone app: Opa playlist, three dots, Link to a Card.")


def natural(path):
    return [int(w) if w.isdigit() else w.lower() for w in re.split(r"(\d+)", str(path))]


def seconds(path):
    """Length where the file says so plainly; None if not. Yoto reports the rest after upload."""
    with open(path, "rb") as f:
        head = f.read(64 * 1024)
        if head[:4] == b"fLaC":
            rate = int.from_bytes(head[18:21], "big") >> 4
            return (int.from_bytes(head[21:26], "big") & 0xFFFFFFFFF) / rate if rate else None
        if head[:4] == b"RIFF":
            i = head.find(b"fmt ")
            rate = struct.unpack("<I", head[i + 16:i + 20])[0] if i > 0 else 0
            return path.stat().st_size / rate if rate else None
    return None


def read_album(folder):
    if not folder.is_dir():
        sys.exit(f"{folder} isn't a folder")
    files = sorted((p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".")),
                   key=lambda p: natural(p.relative_to(folder)))
    audio = [p for p in files if p.suffix.lower() in TYPES]
    if not audio:
        sys.exit(f"No music files in {folder}")
    parents = {p.parent for p in audio}
    disc = re.compile(r"(\b|_)(cd|dis[ck])\s*[-_.#]?\s*\d+|^\d+$", re.I)
    if len(parents) > 1 and not all(disc.search(d.name) for d in parents - {folder}):
        sys.exit("That folder holds more than one album. Do one at a time:\n  "
                 + "\n  ".join(str(d) for d in sorted(parents, key=natural)))
    number = re.compile(r"^(?:\d{1,2}-)?\d{1,3}(?:\s*[-._)]\s*|\s+)(?=\S)")
    names = [p.stem for p in audio]
    if all(number.match(n) for n in names):      # only if every file is numbered, so "99 Balloons" survives
        names = [number.sub("", n) for n in names]
    pics = [p for p in files if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
    pics.sort(key=lambda p: (not re.search("cover|folder|front", p.stem, re.I), -p.stat().st_size))
    title = folder.name
    if disc.match(title):
        title = f"{folder.parent.name}, {title}"
    return title, [(p, n.replace("_", " ").strip()) for p, n in zip(audio, names)], pics[0] if pics else None


def check(lengths, sizes, names):
    """Yoto's limits: 100 tracks, 5 hours or 500 MB a card; 60 minutes or 100 MB a track."""
    out = []
    if len(sizes) > 100:
        out.append(f"{len(sizes)} tracks; a card holds 100")
    if sum(t or 0 for t in lengths) > 5 * 3600:
        out.append(f"{sum(t or 0 for t in lengths) / 3600:.1f} hours; a card holds 5. Try one disc at a time")
    if sum(sizes) > 500 * MB:
        out.append(f"{sum(sizes) // MB} MB in all; a card holds 500 MB")
    for t, size, name in zip(lengths, sizes, names):
        if (t or 0) > 3600:
            out.append(f"{name}: {t / 60:.0f} minutes; a track can be 60")
        if size > 100 * MB:
            out.append(f"{name}: {size // MB} MB; a track can be 100 MB")
    return out


def upload(path):
    data = path.read_bytes()
    q = urllib.parse.urlencode({"sha256": hashlib.sha256(data).hexdigest(), "filename": path.name})
    up = api("/media/transcode/audio/uploadUrl?" + q)["upload"]
    if up.get("uploadUrl"):                      # empty when Yoto already has this exact file
        call(up["uploadUrl"], data, {"Content-Type": TYPES[path.suffix.lower()]}, "PUT")
    for _ in range(600):
        done = api(f"/media/upload/{up['uploadId']}/transcoded?loudnorm=false").get("transcode") or {}
        if done.get("transcodedSha256"):
            return done["transcodedSha256"], done.get("transcodedInfo") or {}
        time.sleep(1)
    sys.exit(f"Yoto is still converting {path.name}. Run the same command again in a few minutes.")


def send(tracks, fresh=False):
    """Upload the files. fresh gives new keys, because the player may keep old audio under an old key."""
    for n, (_, name) in enumerate(tracks, 1):
        print(f"  {n:2}  {name}")
    names = [name for _, name in tracks]
    problems = check([seconds(p) for p, _ in tracks], [p.stat().st_size for p, _ in tracks], names)
    if problems:
        print("\nThis may be too much for Yoto:\n  " + "\n  ".join(problems))
        if input("Yoto shrinks files after upload, so size alone may be fine. Try anyway? [y/N] ").lower() != "y":
            sys.exit("Nothing uploaded.")
    chapters, infos, stamp = [], [], format(time.time_ns() // 10**6, "x")
    for n, (path, name) in enumerate(tracks, 1):
        print(f"  uploading {n} of {len(tracks)}: {name}", flush=True)
        sha, info = upload(path)
        infos.append(info)
        c = chapter(n, name, type="audio", trackUrl="yoto:#" + sha, format=info.get("format") or "aac",
                    **{k: info[k] for k in ("duration", "fileSize", "channels") if k in info})
        if fresh:
            c["key"] = c["tracks"][0]["key"] = f"{stamp}-{n:02}"
        chapters.append(c)
    problems = check([i.get("duration") or 0 for i in infos], [i.get("fileSize") or 0 for i in infos], names)
    if problems:
        sys.exit("Too much for one card, so I didn't change it:\n  " + "\n  ".join(problems))
    return chapters, infos


def about(infos):
    size = sum(i.get("fileSize") or 0 for i in infos)
    return {"description": "", "media": {"duration": sum(i.get("duration") or 0 for i in infos),
                                         "fileSize": size, "readableFileSize": round(size / MB, 1)}}


def album(folder):
    title, tracks, picture = read_album(folder)
    print(title)
    chapters, infos = send(tracks)
    meta = about(infos)
    if picture:
        try:
            meta["cover"] = {"imageL": api("/media/coverImage/user/me/upload?autoconvert=true&coverType=default",
                                           picture.read_bytes(), "image/png" if picture.suffix.lower() == ".png"
                                           else "image/jpeg")["coverImage"]["mediaUrl"]}
        except SystemExit as e:
            print(f"  no cover picture this time: {e}")
    save_card(str(folder), {"title": title, "metadata": meta,
                            "content": {"playbackType": "linear", "chapters": chapters}})
    print("Link it to a blank card in the Yoto app.")


def main():
    a = sys.argv[1:]
    if not a or a[-1] in ("-h", "--help", "help"):
        sys.exit(__doc__)
    opa(*a)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
