"""Give every media app the same login and connect the apps to each other.

Each step looks first and only changes what's missing, so it's safe to run again
and it leaves alone anything you change later in the apps.
"""

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

PASSWORD = os.environ["PASSWORD"]
KEY = os.environ["API_KEY"]
INTERNAL = os.environ["INTERNAL_KEY"]  # signs in to Jellystat
DOMAIN = os.environ["DOMAIN"]
USER = "admin"

RADARR = "http://radarr:7878/api/v3"
SONARR = "http://sonarr:8989/api/v3"
LIDARR = "http://lidarr:8686/api/v1"
READARR = "http://readarr:8787/api/v1"
PROWLARR = "http://prowlarr:9696/api/v1"
JELLYFIN = "http://jellyfin:8096"
SABNZBD = "http://sabnzbd:8080/api"
SEERR = "http://seerr:5055/api/v1"
BAZARR = "http://bazarr:6767/api"

ARR = {"X-Api-Key": KEY}


def changed(what):
    print("changed:", what)


def call(method, url, body=None, headers=None, form=False):
    """Send one request. Returns the decoded answer and the response headers."""
    headers = dict(headers or {})
    data = None
    if form:
        data = urllib.parse.urlencode(body).encode()
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            text = response.read().decode()
            try:
                return json.loads(text), response.headers
            except ValueError:
                return text, response.headers
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:500]
        raise SystemExit(f"{method} {url} answered {error.code}: {detail}")


def wait_for(url, headers=None):
    for _ in range(60):
        try:
            request = urllib.request.Request(url, headers=headers or {})
            with urllib.request.urlopen(request, timeout=5):
                return
        except OSError:
            time.sleep(2)
    raise SystemExit(f"{url} did not start")


def arr_login(name, api):
    wait_for(f"{api}/system/status", ARR)
    host, _ = call("GET", f"{api}/config/host", headers=ARR)
    if host.get("username") != USER:
        host.update(username=USER, password=PASSWORD, passwordConfirmation=PASSWORD,
                    analyticsEnabled=False)
        call("PUT", f"{api}/config/host/{host['id']}", host, ARR)
        changed(f"{name} login")


def arr_folder(name, api, path):
    folders, _ = call("GET", f"{api}/rootfolder", headers=ARR)
    if path in [folder["path"].rstrip("/") for folder in folders]:
        return
    body = {"path": path}
    if api in (LIDARR, READARR):  # these two also want default choices for the folder
        quality, _ = call("GET", f"{api}/qualityprofile", headers=ARR)
        metadata, _ = call("GET", f"{api}/metadataprofile", headers=ARR)
        body.update(name=path.rsplit("/", 1)[-1], defaultQualityProfileId=quality[0]["id"],
                    defaultMetadataProfileId=metadata[0]["id"], defaultMonitorOption="all",
                    defaultNewItemMonitorOption="all", defaultTags=[], isCalibreLibrary=False)
    call("POST", f"{api}/rootfolder", body, ARR)
    changed(f"{name} folder")


def arr_add(name, api, kind, implementation, label, values, extra):
    """Add a download client or a connected app, starting from the app's own template."""
    if has(api, kind, implementation):
        return
    templates, _ = call("GET", f"{api}/{kind}/schema", headers=ARR)
    item = next(t for t in templates if t["implementation"] == implementation)
    item.pop("presets", None)
    for field in item["fields"]:
        if field["name"] in values:
            field["value"] = values[field["name"]]
    item.update(name=label, **extra)
    call("POST", f"{api}/{kind}", item, ARR)
    changed(f"{name}: {label}")


def has(api, kind, implementation):
    existing, _ = call("GET", f"{api}/{kind}", headers=ARR)
    return any(item["implementation"] == implementation for item in existing)


def running(url):
    try:
        with urllib.request.urlopen(url, timeout=5):
            return True
    except OSError:
        return False


def jellyfin():
    wait_for(f"{JELLYFIN}/System/Info/Public")
    info, _ = call("GET", f"{JELLYFIN}/System/Info/Public")
    if info["StartupWizardCompleted"]:
        return
    call("POST", f"{JELLYFIN}/Startup/Configuration", {
        "ServerName": "homelab", "UICulture": "en-US",
        "MetadataCountryCode": "US", "PreferredMetadataLanguage": "en"})
    call("GET", f"{JELLYFIN}/Startup/User")
    call("POST", f"{JELLYFIN}/Startup/User", {"Name": USER, "Password": PASSWORD})
    call("POST", f"{JELLYFIN}/Startup/RemoteAccess", {"EnableRemoteAccess": True})
    call("POST", f"{JELLYFIN}/Startup/Complete")
    changed("Jellyfin login")


def jellyfin_session():
    client = 'MediaBrowser Client="homelab", Device="homelab", DeviceId="homelab", Version="1"'
    session, _ = call("POST", f"{JELLYFIN}/Users/AuthenticateByName",
                      {"Username": USER, "Pw": PASSWORD}, {"Authorization": client})
    return {"Authorization": f'{client}, Token="{session["AccessToken"]}"'}


def jellyfin_key(signed_in, name):
    """Find the key with this name, or make it."""
    def find():
        keys, _ = call("GET", f"{JELLYFIN}/Auth/Keys", headers=signed_in)
        return next((k["AccessToken"] for k in keys["Items"] if k["AppName"] == name), None)

    if not find():
        call("POST", f"{JELLYFIN}/Auth/Keys?{urllib.parse.urlencode({'app': name})}", headers=signed_in)
        changed(f"Jellyfin key: {name}")
    return find()


def jellyfin_libraries(signed_in):
    folders, _ = call("GET", f"{JELLYFIN}/Library/VirtualFolders", headers=signed_in)
    names = [folder["Name"] for folder in folders]
    for name, kind, path in (
            ("Movies", "movies", "/media/movies"), ("TV", "tvshows", "/media/tv"),
            ("Music", "music", "/media/music"), ("Books", "books", "/media/books"),
            ("Comics", "books", "/media/comics")):
        if name not in names:
            query = urllib.parse.urlencode({"name": name, "collectionType": kind, "refreshLibrary": "true"})
            call("POST", f"{JELLYFIN}/Library/VirtualFolders?{query}", {"LibraryOptions": {
                "Enabled": True, "EnableRealtimeMonitor": False, "AutomaticRefreshIntervalDays": 30,
                "PathInfos": [{"Path": path}]}}, signed_in)
            changed(f"Jellyfin library: {name}")


def arr_notify_jellyfin(name, api, triggers, key):
    """Jellyfin can't see new files appear over NFS, so Radarr and Sonarr tell it."""
    arr_add(name, api, "notification", "MediaBrowser", "Jellyfin", {
        "host": "jellyfin", "port": 8096, "apiKey": key, "updateLibrary": True, "notify": False}, triggers)


def lidarr_notify_jellyfin(signed_in, key):
    """Lidarr's own Jellyfin link uses an address that Jellyfin 12 removed, so use a webhook."""
    name = "Jellyfin music"
    existing, _ = call("GET", f"{LIDARR}/notification", headers=ARR)
    for item in existing:
        if item["implementation"] == "MediaBrowser":
            call("DELETE", f"{LIDARR}/notification/{item['id']}", headers=ARR)
            changed("Lidarr: removed the old Jellyfin link")
    if any(item["name"] == name for item in existing):
        return
    folders, _ = call("GET", f"{JELLYFIN}/Library/VirtualFolders", headers=signed_in)
    music = next(folder["ItemId"] for folder in folders if folder["Name"] == "Music")
    templates, _ = call("GET", f"{LIDARR}/notification/schema", headers=ARR)
    item = next(t for t in templates if t["implementation"] == "Webhook")
    item.pop("presets", None)
    values = {"url": f"{JELLYFIN}/Items/{music}/Refresh?Recursive=true", "method": 1,
              "headers": [{"key": "Authorization", "value": f'MediaBrowser Token="{key}"'}]}
    for field in item["fields"]:
        if field["name"] in values:
            field["value"] = values[field["name"]]
    item.update(name=name, onReleaseImport=True, onUpgrade=True, onRename=True,
                onAlbumDelete=True, onArtistDelete=True)
    call("POST", f"{LIDARR}/notification", item, ARR)
    changed("Lidarr: Jellyfin webhook")


def lidarr_album_folders():
    """Without this, every album lands loose in the artist's folder and Jellyfin mixes them up."""
    naming, _ = call("GET", f"{LIDARR}/config/naming", headers=ARR)
    discs = naming["multiDiscTrackFormat"].replace("{Medium Format} {medium:00}", "Disc {medium:00}")
    if not naming["renameTracks"] or naming["multiDiscTrackFormat"] != discs:
        # Jellyfin joins folders called "Disc 01" into one album, but not "12 Vinyl 01".
        naming.update(renameTracks=True, multiDiscTrackFormat=discs)
        call("PUT", f"{LIDARR}/config/naming/{naming['id']}", naming, ARR)
        changed("Lidarr: a folder for each album")


def seerr():
    wait_for(f"{SEERR}/settings/public")
    public, _ = call("GET", f"{SEERR}/settings/public")
    if public["initialized"]:
        return
    login = {"username": USER, "password": PASSWORD}
    if public["mediaServerType"] == 4:  # 4 means no media server yet
        login.update(hostname="jellyfin", port=8096, useSsl=False, urlBase="",
                     email="admin@example.com", serverType=2)
    _, headers = call("POST", f"{SEERR}/auth/jellyfin", login)
    cookie = {"Cookie": headers["Set-Cookie"].split(";")[0]}

    libraries, _ = call("POST", f"{SEERR}/settings/jellyfin/library/sync", headers=cookie)
    for library in libraries:
        call("PUT", f"{SEERR}/settings/jellyfin/library/{library['id']}", {"enabled": True}, cookie)
    call("POST", f"{SEERR}/settings/jellyfin", {
        "externalHostname": f"https://jellyfin.{DOMAIN}"}, cookie)
    call("POST", f"{SEERR}/settings/main", {"applicationUrl": f"https://seerr.{DOMAIN}"}, cookie)

    for kind, api, port, folder, extra in (
            ("radarr", RADARR, 7878, "/media/movies", {"minimumAvailability": "released"}),
            ("sonarr", SONARR, 8989, "/media/tv", {"enableSeasonFolders": True})):
        existing, _ = call("GET", f"{SEERR}/settings/{kind}", headers=cookie)
        if existing:
            continue
        profiles, _ = call("GET", f"{api}/qualityprofile", headers=ARR)
        profile = next((p for p in profiles if p["name"] == "HD-1080p"), profiles[0])
        call("POST", f"{SEERR}/settings/{kind}", {
            "name": kind.capitalize(), "hostname": kind, "port": port, "apiKey": KEY, "useSsl": False,
            "baseUrl": "", "activeProfileId": profile["id"], "activeProfileName": profile["name"],
            "activeDirectory": folder, "is4k": False, "isDefault": True, "syncEnabled": True,
            "preventSearch": False, "externalUrl": f"https://{kind}.{DOMAIN}", **extra}, cookie)
    call("POST", f"{SEERR}/settings/initialize", headers=cookie)
    changed("Seerr")


def bazarr():
    wait_for("http://bazarr:6767/")
    settings, _ = call("GET", f"{BAZARR}/system/settings", headers={"X-API-KEY": KEY})
    if settings["auth"]["type"] == "form":
        return
    call("POST", f"{BAZARR}/system/settings", {
        "settings-general-use_radarr": "true",
        "settings-radarr-ip": "radarr", "settings-radarr-port": "7878", "settings-radarr-apikey": KEY,
        "settings-general-use_sonarr": "true",
        "settings-sonarr-ip": "sonarr", "settings-sonarr-port": "8989", "settings-sonarr-apikey": KEY,
        "settings-analytics-enabled": "false",
        "settings-auth-type": "form", "settings-auth-username": USER, "settings-auth-password": PASSWORD,
    }, {"X-API-KEY": KEY}, form=True)
    changed("Bazarr")


def kapowarr():
    url = "http://kapowarr:5656/api"
    wait_for("http://kapowarr:5656/")
    try:
        answer, _ = call("POST", f"{url}/auth", {})
    except SystemExit:  # an empty login is refused, so it already has one
        answer, _ = call("POST", f"{url}/auth", {"username": USER, "password": PASSWORD})
        new = False
    else:
        new = True
    key = "api_key=" + answer["result"]["api_key"]
    if new:
        call("POST", f"{url}/rootfolder?{key}", {"folder": "/media/comics"})
        call("PUT", f"{url}/settings?{key}", {"auth_username": USER, "auth_password": PASSWORD})
        changed("Kapowarr")
    settings, _ = call("GET", f"{url}/settings?{key}")
    if settings["result"]["file_naming"] == "{series_name} ({year}) Volume {volume_number} Issue {issue_number}":
        # Jellyfin only shows what comes before the year, so every issue had the same name.
        call("PUT", f"{url}/settings?{key}", {
            "file_naming": "{series_name} - Issue {issue_number} ({year})",
            "file_naming_empty": "{series_name} - Issue {issue_number} ({year})",
            "file_naming_special_version": "{series_name} - {special_version} ({year})",
            "file_naming_vai": "{series_name} - Volume {issue_number} ({year})"})
        changed("Kapowarr: issue names")
    if settings["result"]["create_empty_volume_folders"]:
        # Otherwise comics without any files, and ones you removed, show up in Jellyfin as empty folders.
        call("PUT", f"{url}/settings?{key}", {"create_empty_volume_folders": False, "delete_empty_folders": True})
        changed("Kapowarr: no empty folders")
    clients, _ = call("GET", f"{url}/externalclients?{key}")
    if not clients["result"] and running("http://qbittorrent:8080/"):
        call("POST", f"{url}/externalclients?{key}", {
            "download_type": 2, "client_type": "qBittorrent", "title": "qBittorrent", "enabled": True,
            "base_url": "http://qbittorrent:8080", "username": USER, "password": PASSWORD})
        changed("Kapowarr: qBittorrent")


def new_books():
    """Kapowarr and Readarr can't tell Jellyfin about new files, so look for them here."""
    now = time.time()
    folders = []
    for name, path in (("Comics", "/media/comics"), ("Books", "/media/books")):
        changes = [os.stat(folder).st_ctime for folder, _, _ in os.walk(path)]
        changes += [os.stat(os.path.join(folder, file)).st_ctime for folder, _, files in os.walk(path) for file in files]
        latest = now - max(changes, default=0)
        # Skip what's still being copied. This runs every 10 minutes, so look back further than that.
        if 60 < latest < 25 * 60:
            folders.append(name)
    if not folders:
        return
    signed_in = jellyfin_session()
    libraries, _ = call("GET", f"{JELLYFIN}/Library/VirtualFolders", headers=signed_in)
    for library in libraries:
        if library["Name"] in folders:
            call("POST", f"{JELLYFIN}/Items/{library['ItemId']}/Refresh?Recursive=true", headers=signed_in)
            print(f"Jellyfin is looking for new files in {library['Name']}")
    # That scan doesn't make covers, so ask for the missing ones.
    time.sleep(20)
    for library in libraries:
        if library["Name"] in folders:
            query = f"ParentId={library['ItemId']}&Recursive=true&IncludeItemTypes=Book"
            books, _ = call("GET", f"{JELLYFIN}/Items?{query}", headers=signed_in)
            bare = [book["Id"] for book in books["Items"] if not book.get("ImageTags")]
            for book in bare:
                call("POST", f"{JELLYFIN}/Items/{book}/Refresh?MetadataRefreshMode=FullRefresh"
                     "&ImageRefreshMode=FullRefresh", headers=signed_in)
            print(f"{library['Name']}: asked for {len(bare)} covers")


def autobrr():
    url = "http://autobrr:7474/api"
    wait_for(f"{url}/healthz/liveness")
    if not running(f"{url}/auth/onboard"):
        return
    call("POST", f"{url}/auth/onboard", {"username": USER, "password": PASSWORD})
    _, headers = call("POST", f"{url}/auth/login", {"username": USER, "password": PASSWORD})
    cookie = {"Cookie": headers["Set-Cookie"].split(";")[0]}
    for name, port in (("Radarr", 7878), ("Sonarr", 8989), ("Lidarr", 8686), ("Readarr", 8787)):
        call("POST", f"{url}/downloaders", {
            "name": name, "type": name.upper(), "enabled": True,
            "host": f"http://{name.lower()}:{port}", "settings": {"apikey": KEY}}, cookie)
    call("POST", f"{url}/downloaders", {
        "name": "qBittorrent", "type": "QBITTORRENT", "enabled": True, "host": "http://qbittorrent:8080",
        "username": USER, "password": PASSWORD, "settings": {}}, cookie)
    changed("autobrr")


def jellystat_session():
    """Jellystat trusts any login that's signed with the key we gave it."""
    def encode(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=")

    text = encode(b'{"alg":"HS256","typ":"JWT"}') + b"." + encode(
        json.dumps({"user": {"id": 1, "username": USER}, "iat": int(time.time())}).encode())
    signature = hmac.new(INTERNAL.encode(), text, hashlib.sha256).digest()
    return {"Authorization": f"Bearer {(text + b'.' + encode(signature)).decode()}"}


def jellystat():
    url = "http://jellystat:3000"
    wait_for(f"{url}/auth/isConfigured")
    state, _ = call("GET", f"{url}/auth/isConfigured")
    if state["state"] >= 2:
        return
    if state["state"] == 0:
        # People sign in with JS_USER and JS_PASSWORD, so this one is never used.
        call("POST", f"{url}/auth/createuser", {"username": USER, "password": os.urandom(32).hex()})
    call("POST", f"{url}/auth/configSetup", {
        "JF_HOST": JELLYFIN, "JF_API_KEY": jellyfin_key(jellyfin_session(), "Jellystat")},
        jellystat_session())
    changed("Jellystat")


def jellystat_key(name):
    url = "http://jellystat:3000/api/keys"
    for _ in range(2):
        keys, _ = call("GET", url, headers=jellystat_session())
        for key in keys:
            if key["name"] == name:
                return key["key"]
        call("POST", url, {"name": name}, jellystat_session())
    raise SystemExit("Jellystat didn't make a key")


def dispatcharr():
    url = "http://dispatcharr:9191/api/accounts/initialize-superuser/"
    wait_for(url)
    state, _ = call("GET", url)
    if not state["superuser_exists"]:
        call("POST", url, {"username": USER, "password": PASSWORD, "email": ""})
        changed("Dispatcharr login")


def profilarr():
    url = "http://profilarr:6868/auth/setup"
    wait_for("http://profilarr:6868/auth/login")
    with urllib.request.urlopen(url, timeout=30) as response:
        if not response.url.endswith("/auth/setup"):
            return  # it sent us to the login page, so it's already set up
    call("POST", url, {"username": USER, "password": PASSWORD, "confirmPassword": PASSWORD},
         {"Origin": f"https://profilarr.{DOMAIN}"}, form=True)
    changed("Profilarr login")


def tdarr():
    url = "http://tdarr:8265/api/v2"
    wait_for(f"{url}/status")
    try:
        call("POST", f"{url}/public/auth/register", {"username": USER, "password": PASSWORD})
    except SystemExit:
        return  # it only accepts the first person, so it's already set up
    changed("Tdarr login")


def lidify():
    url = "http://lidify:3030/api"
    wait_for(f"{url}/health")
    status, _ = call("GET", f"{url}/onboarding/status")
    new = not status["hasAccount"]
    notices, _ = call("GET", f"{LIDARR}/notification", headers=ARR)
    if not new and any(n["name"] == "Lidify" for n in notices):
        return
    answer, _ = call("POST", f"{url}/onboarding/register" if new else f"{url}/auth/login",
                     {"username": USER, "password": PASSWORD})
    signed_in = {"Authorization": f"Bearer {answer['token']}"}
    # Saving this also makes Lidarr tell Lidify about finished downloads.
    call("POST", f"{url}/system-settings", {
        "lidarrEnabled": True, "lidarrUrl": "http://lidarr:8686", "lidarrApiKey": KEY,
        "downloadSource": "lidarr", "transcodeCacheMaxGb": 5}, signed_in)
    call("POST", f"{url}/onboarding/complete", {}, signed_in)
    # Off until someone wants it: it downloads albums every Sunday and deletes them again.
    call("GET", f"{url}/discover/config", headers=signed_in)
    call("PATCH", f"{url}/discover/config", {"enabled": False}, signed_in)
    changed("Lidify")


def arrs():
    """Radarr, Sonarr, Lidarr, Readarr and Prowlarr."""
    arr_login("Prowlarr", PROWLARR)
    for name, api, port, folder in (
            ("Radarr", RADARR, 7878, "/media/movies"), ("Sonarr", SONARR, 8989, "/media/tv"),
            ("Lidarr", LIDARR, 8686, "/media/music"), ("Readarr", READARR, 8787, "/media/books")):
        arr_login(name, api)
        arr_folder(name, api, folder)
        arr_add("Prowlarr", PROWLARR, "applications", name, name, {
            "prowlarrUrl": "http://prowlarr:9696", "baseUrl": f"http://{name.lower()}:{port}",
            "apiKey": KEY}, {"syncLevel": "fullSync"})
    lidarr_album_folders()


def jellyfin_links():
    jellyfin()
    wanted = (
        ("Radarr", RADARR, {"onDownload": True, "onUpgrade": True, "onRename": True,
                            "onMovieDelete": True, "onMovieFileDelete": True}),
        ("Sonarr", SONARR, {"onDownload": True, "onUpgrade": True, "onRename": True,
                            "onSeriesDelete": True, "onEpisodeFileDelete": True}))
    notices, _ = call("GET", f"{LIDARR}/notification", headers=ARR)
    lidarr_ready = (any(n["name"] == "Jellyfin music" for n in notices)
                    and not any(n["implementation"] == "MediaBrowser" for n in notices))
    if lidarr_ready and all(has(api, "notification", "MediaBrowser") for _, api, _ in wanted):
        return
    signed_in = jellyfin_session()
    jellyfin_libraries(signed_in)
    key = jellyfin_key(signed_in, "Radarr and Sonarr")
    for name, api, triggers in wanted:
        arr_notify_jellyfin(name, api, triggers, key)
    lidarr_notify_jellyfin(signed_in, key)


def downloads():
    # qBittorrent only runs once the VPN is connected, so it can join later.
    if not running("http://qbittorrent:8080/"):
        print("qBittorrent isn't running yet, so it will be connected on a later run")
        return
    client = {"host": "qbittorrent", "port": 8080, "username": USER, "password": PASSWORD}
    for name, api, category in (
            ("Radarr", RADARR, {"movieCategory": "radarr"}), ("Sonarr", SONARR, {"tvCategory": "tv-sonarr"}),
            ("Lidarr", LIDARR, {"musicCategory": "lidarr"}), ("Readarr", READARR, {"musicCategory": "readarr"})):
        arr_add(name, api, "downloadclient", "QBittorrent", "qBittorrent",
                {**client, **category}, {"enable": True})


def sabnzbd(mode, **options):
    answer, _ = call("POST", SABNZBD, {"mode": mode, "apikey": KEY, "output": "json", **options}, form=True)
    if isinstance(answer, dict) and answer.get("error"):
        raise SystemExit(f"SABnzbd {mode}: {answer['error']}")
    return answer


def usenet():
    """Set up SABnzbd, and prefer it over torrents once it has a news server and a search site."""
    wait_for("http://sabnzbd:8080/")
    settings = sabnzbd("get_config")["config"]
    categories = [category["name"] for category in settings.get("categories", [])]
    for name, api, category, field in (
            ("Radarr", RADARR, "radarr", "movieCategory"), ("Sonarr", SONARR, "tv-sonarr", "tvCategory"),
            ("Lidarr", LIDARR, "lidarr", "musicCategory"), ("Readarr", READARR, "readarr", "musicCategory")):
        if category not in categories:
            sabnzbd("set_config", section="categories", keyword=category, dir=category, pp=3)
            changed(f"SABnzbd folder: {category}")
        arr_add(name, api, "downloadclient", "Sabnzbd", "SABnzbd", {
            "host": "sabnzbd", "port": 8080, "apiKey": KEY, field: category}, {"enable": True})
    news = usenet_servers(settings.get("servers", []))
    search = usenet_search()
    if news and search:
        working = usenet_login_works()
        for name, api in (("Radarr", RADARR), ("Sonarr", SONARR), ("Lidarr", LIDARR), ("Readarr", READARR)):
            prefer_usenet(name, api)
            allow_usenet(name, api, working)
        for name, api in (("Radarr", RADARR), ("Sonarr", SONARR)):
            choose_copies(name, api)
    else:
        print(f"Usenet isn't in use yet. News server: {news}, search site: {search}")


def usenet_servers(existing):
    """Use the login from Infisical, and follow it when it changes there."""
    user, password = os.environ.get("USENET_USERNAME"), os.environ.get("USENET_PASSWORD")
    if not user or not password:
        return any(server["enable"] for server in existing)
    # SABnzbd doesn't show its passwords, so this mark is how we notice a new one.
    mark = hmac.new(INTERNAL.encode(), f"{user}:{password}".encode(), hashlib.sha256).hexdigest()[:12]
    notes = f"The login comes from Infisical ({mark})"
    # The bonus server only fills in what the main one is missing. It allows 1,000 GB a month.
    for name, host, connections, priority in (
            ("frugal", "news.frugalusenet.com", 20, 0), ("frugal-bonus", "bonus.frugalusenet.com", 10, 1)):
        if any(server["name"] == name and server["notes"] == notes for server in existing):
            continue
        sabnzbd("set_config", section="servers", keyword=name, displayname=name, host=host, port=563, ssl=1,
                username=user, password=password, connections=connections, priority=priority,
                optional=priority, enable=1, notes=notes)
        changed(f"SABnzbd news server: {name}")
    return True


def usenet_login_works():
    user, password = os.environ.get("USENET_USERNAME"), os.environ.get("USENET_PASSWORD")
    if not user or not password:
        return True  # the servers were added by hand, so there's no login here to try
    answer = sabnzbd("config", name="test_server", host="news.frugalusenet.com", port=563, ssl=1,
                     username=user, password=password, connections=1)["value"]
    if not answer["result"]:
        print("The news server refused us, so only torrents for now:", answer["message"].replace(password, "***"))
    return answer["result"]


def allow_usenet(name, api, allowed):
    """Without this, downloads would wait forever on a news server that refuses our login."""
    delays, _ = call("GET", f"{api}/delayprofile", headers=ARR)
    delay = next(d for d in delays if not d["tags"])
    usenet = next((i for i in delay.get("items", []) if i["name"] == "Usenet"), None)
    place, field = (usenet, "allowed") if usenet else (delay, "enableUsenet")
    if place[field] != allowed:
        place[field] = allowed
        call("PUT", f"{api}/delayprofile/{delay['id']}", delay, ARR)
        changed(f"{name}: Usenet {'on' if allowed else 'off'}")


def usenet_search():
    """Add NZBgeek to Prowlarr, which passes it on to the other apps. Any other Usenet site is fine too."""
    sites, _ = call("GET", f"{PROWLARR}/indexer", headers=ARR)
    if any(site["protocol"] == "usenet" and site["enable"] for site in sites):
        return True
    key = os.environ.get("NZBGEEK_API_KEY")
    if not key or any(site["name"] == "NZBgeek" for site in sites):
        return False
    templates, _ = call("GET", f"{PROWLARR}/indexer/schema", headers=ARR)
    site = next(t for t in templates if t["name"] == "NZBgeek")
    profiles, _ = call("GET", f"{PROWLARR}/appprofile", headers=ARR)
    for field in site["fields"]:
        if field["name"] == "apiKey":
            field["value"] = key
    site.pop("presets", None)
    site.update(enable=True, appProfileId=profiles[0]["id"])
    try:
        call("POST", f"{PROWLARR}/indexer", site, ARR)
    except SystemExit as error:  # the answer can repeat the key, so keep it out of the log
        raise SystemExit(str(error).replace(key, "(key)")) from None
    changed("Prowlarr: NZBgeek")
    return True


def prefer_usenet(name, api):
    """Try Usenet first, and torrents when it has nothing. This only happens once for each app."""
    minutes = 60  # how long a brand new torrent waits, so Usenet has time to get it too
    delays, _ = call("GET", f"{api}/delayprofile", headers=ARR)
    delay = next(d for d in delays if not d["tags"])
    torrents = next((i for i in delay.get("items", []) if i["name"] == "Torrent"), None)
    if (torrents["delay"] if torrents else delay["torrentDelay"]) > 0:
        return
    # These apps compare quality before they compare Usenet with torrents. So that a slightly
    # better torrent doesn't win, count all kinds of 1080p as equally good. Music and books keep
    # their order, because there it's the difference between lossless and MP3.
    if api in (RADARR, SONARR):
        profiles, _ = call("GET", f"{api}/qualityprofile", headers=ARR)
        for profile in profiles:
            if profile["name"] == "HD-1080p" and group_qualities(profile):
                call("PUT", f"{api}/qualityprofile/{profile['id']}", profile, ARR)
                changed(f"{name}: all 1080p counts as equal")
    if torrents:
        torrents["delay"] = minutes
    else:
        delay.update(preferredProtocol="usenet", torrentDelay=minutes)
    call("PUT", f"{api}/delayprofile/{delay['id']}", delay, ARR)
    changed(f"{name}: Usenet first")


def choose_copies(name, api):
    """Steer away from copies nobody asked for. A copy below the lowest score is never taken, and one
    below 0 only when there's nothing else. It's swapped when a normal copy turns up."""
    wanted = [
        # Some groups squeeze a movie until it's small.
        ("Small copy", "ReleaseGroupSpecification", "^(YTS|YIFY|PSA|GalaxyRG|MeGusta)", False, -100),
        # These usually start in the other language, even when the original is in there too.
        ("Dubbed", "ReleaseTitleSpecification",
         r"\b(German|French|TrueFrench|Italian|Spanish|Latino|Polish|Hindi|Dubbed)\b", False, -50)]
    if api == SONARR:  # Radarr already has a setting for this. -2 means the show's own language.
        wanted.append(("Wrong language", "LanguageSpecification", -2, True, -10000))
    formats, _ = call("GET", f"{api}/customformat", headers=ARR)
    existing = [item["name"] for item in formats]
    wanted = [item for item in wanted if item[0] not in existing]
    if not wanted:
        return
    # Keep replaced files for a week, in case the new one turns out worse.
    files, _ = call("GET", f"{api}/config/mediamanagement", headers=ARR)
    if not files["recycleBin"]:
        folder = f"/media/downloads/replaced/{name.lower()}"
        os.makedirs(folder, exist_ok=True)
        files.update(recycleBin=folder, recycleBinCleanupDays=7)
        call("PUT", f"{api}/config/mediamanagement/{files['id']}", files, ARR)
    templates, _ = call("GET", f"{api}/customformat/schema", headers=ARR)
    scores = {}
    for label, kind, value, negate, score in wanted:
        rule = json.loads(json.dumps(next(t for t in templates if t["implementation"] == kind)))
        rule.pop("presets", None)
        rule.update(name=label, negate=negate, required=True)
        next(field for field in rule["fields"] if field["name"] == "value")["value"] = value
        added, _ = call("POST", f"{api}/customformat", {
            "name": label, "includeCustomFormatWhenRenaming": False, "specifications": [rule]}, ARR)
        scores[added["id"]] = score
    profiles, _ = call("GET", f"{api}/qualityprofile", headers=ARR)
    for profile in profiles:
        if profile["name"] == "HD-1080p":
            for item in profile["formatItems"]:
                item["score"] = scores.get(item["format"], item["score"])
            # A normal copy scores 0, which is good enough to stop looking.
            profile.update(upgradeAllowed=True, minFormatScore=-150, cutoffFormatScore=0)
            call("PUT", f"{api}/qualityprofile/{profile['id']}", profile, ARR)
    changed(f"{name}: avoid {', '.join(item[0].lower() for item in wanted)}")


def group_qualities(profile):
    """Put every quality the profile allows into one group. Returns False if there's nothing to do."""
    allowed = [item for item in profile["items"] if item["allowed"]]
    if len(allowed) < 2:
        return False
    members = [quality for item in allowed for quality in (item["items"] or [item])]
    group = {"id": 1100, "name": "1080p", "allowed": True, "items": members}
    place = profile["items"].index(allowed[-1])
    items = profile["items"][:place] + [group] + profile["items"][place + 1:]
    profile.update(items=[item for item in items if item not in allowed], cutoff=group["id"])
    return True


def main():
    failed = []
    for step in (arrs, jellyfin_links, seerr, bazarr, downloads, usenet, kapowarr, new_books, autobrr, jellystat,
                 dispatcharr, profilarr, tdarr, lidify):
        try:
            step()
        except (Exception, SystemExit) as error:  # one broken app shouldn't hold up the others
            print(f"failed: {step.__name__}: {type(error).__name__}: {error}")
            failed.append(step.__name__)
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
