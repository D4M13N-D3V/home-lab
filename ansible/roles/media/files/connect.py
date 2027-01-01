#!/usr/bin/env python3
"""Give every media app the same login and connect the apps to each other.

Each step looks first and only changes what's missing, so it's safe to run again
and it leaves alone anything you change later in the apps.
"""

import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

PASSWORD = os.environ["MEDIA_PASSWORD"]
KEY = os.environ["MEDIA_API_KEY"]
DOMAIN = os.environ["MEDIA_DOMAIN"]
VPN = os.environ["MEDIA_VPN"] == "yes"
USER = "admin"

RADARR = "http://127.0.0.1:7878/api/v3"
SONARR = "http://127.0.0.1:8989/api/v3"
PROWLARR = "http://127.0.0.1:9696/api/v1"
JELLYFIN = "http://127.0.0.1:8096"
SEERR = "http://127.0.0.1:5055/api/v1"
BAZARR = "http://127.0.0.1:6767/api"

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
    if path not in [folder["path"].rstrip("/") for folder in folders]:
        call("POST", f"{api}/rootfolder", {"path": path}, ARR)
        changed(f"{name} folder")


def arr_add(name, api, kind, implementation, label, values, extra):
    """Add a download client or a connected app, starting from the app's own template."""
    existing, _ = call("GET", f"{api}/{kind}", headers=ARR)
    if any(item["implementation"] == implementation for item in existing):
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


def qbittorrent():
    """qBittorrent trusts requests from inside its own container, so set the login there."""
    def inside(path, data=None):
        command = ["docker", "exec", "-i", "media-qbittorrent-1", "curl", "-fsS",
                   f"http://127.0.0.1:8080/api/v2/{path}"]
        if data is not None:
            command += ["--data-urlencode", "json@-"]
        return subprocess.run(command, input=data, capture_output=True, text=True, check=True).stdout

    wait_for("http://127.0.0.1:8080/")
    if json.loads(inside("app/preferences"))["web_ui_username"] != USER or \
            not json.loads(inside("torrents/categories")):
        inside("app/setPreferences", json.dumps({"web_ui_username": USER, "web_ui_password": PASSWORD}))
        for category in ("radarr", "tv-sonarr"):
            subprocess.run(["docker", "exec", "media-qbittorrent-1", "curl", "-fsS", "-d",
                            f"category={category}",
                            "http://127.0.0.1:8080/api/v2/torrents/createCategory"],
                           capture_output=True, check=True)
        changed("qBittorrent login")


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


def jellyfin_setup():
    """Add the libraries, and return the key that Radarr and Sonarr use."""
    client = 'MediaBrowser Client="ansible", Device="ansible", DeviceId="ansible", Version="1"'
    session, _ = call("POST", f"{JELLYFIN}/Users/AuthenticateByName",
                      {"Username": USER, "Pw": PASSWORD}, {"Authorization": client})
    signed_in = {"Authorization": f'{client}, Token="{session["AccessToken"]}"'}

    folders, _ = call("GET", f"{JELLYFIN}/Library/VirtualFolders", headers=signed_in)
    names = [folder["Name"] for folder in folders]
    for name, kind, path in (("Movies", "movies", "/media/movies"), ("TV", "tvshows", "/media/tv")):
        if name not in names:
            query = urllib.parse.urlencode({"name": name, "collectionType": kind, "refreshLibrary": "true"})
            call("POST", f"{JELLYFIN}/Library/VirtualFolders?{query}", {"LibraryOptions": {
                "Enabled": True, "EnableRealtimeMonitor": False, "AutomaticRefreshIntervalDays": 30,
                "PathInfos": [{"Path": path}]}}, signed_in)
            changed(f"Jellyfin library: {name}")

    def find_key():
        keys, _ = call("GET", f"{JELLYFIN}/Auth/Keys", headers=signed_in)
        return next((k["AccessToken"] for k in keys["Items"] if k["AppName"] == "Radarr and Sonarr"), None)

    if not find_key():
        call("POST", f"{JELLYFIN}/Auth/Keys?app=Radarr%20and%20Sonarr", headers=signed_in)
        changed("Jellyfin key")
    key = find_key()
    call("POST", f"{JELLYFIN}/Sessions/Logout", headers=signed_in)
    return key


def arr_notify_jellyfin(name, api, triggers, key):
    """Jellyfin can't see new files appear over NFS, so Radarr and Sonarr tell it."""
    arr_add(name, api, "notification", "MediaBrowser", "Jellyfin", {
        "host": "jellyfin", "port": 8096, "apiKey": key, "updateLibrary": True, "notify": False}, triggers)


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
    wait_for("http://127.0.0.1:6767/")
    for _ in range(30):
        text = open("/opt/media/bazarr/config/config.yaml").read()
        section = text.split("\nauth:\n", 1)[-1]
        key = next((line.split(":", 1)[1].strip().strip("'\"") for line in section.splitlines()
                    if line.strip().startswith("apikey:")), "")
        if key:
            break
        time.sleep(2)
    headers = {"X-API-KEY": key}
    settings, _ = call("GET", f"{BAZARR}/system/settings", headers=headers)
    if settings["auth"]["type"] == "form":
        return
    call("POST", f"{BAZARR}/system/settings", {
        "settings-general-use_radarr": "true",
        "settings-radarr-ip": "radarr", "settings-radarr-port": "7878", "settings-radarr-apikey": KEY,
        "settings-general-use_sonarr": "true",
        "settings-sonarr-ip": "sonarr", "settings-sonarr-port": "8989", "settings-sonarr-apikey": KEY,
        "settings-analytics-enabled": "false",
        "settings-auth-type": "form", "settings-auth-username": USER, "settings-auth-password": PASSWORD,
    }, headers, form=True)
    changed("Bazarr")


arr_login("Radarr", RADARR)
arr_login("Sonarr", SONARR)
arr_folder("Radarr", RADARR, "/media/movies")
arr_folder("Sonarr", SONARR, "/media/tv")
jellyfin()
jellyfin_token = jellyfin_setup()
arr_notify_jellyfin("Radarr", RADARR, {
    "onDownload": True, "onUpgrade": True, "onRename": True, "onMovieDelete": True,
    "onMovieFileDelete": True}, jellyfin_token)
arr_notify_jellyfin("Sonarr", SONARR, {
    "onDownload": True, "onUpgrade": True, "onRename": True, "onSeriesDelete": True,
    "onEpisodeFileDelete": True}, jellyfin_token)
seerr()
bazarr()

if VPN:
    qbittorrent()
    client = {"host": "gluetun", "port": 8080, "username": USER, "password": PASSWORD}
    arr_add("Radarr", RADARR, "downloadclient", "QBittorrent", "qBittorrent",
            {**client, "movieCategory": "radarr"}, {"enable": True})
    arr_add("Sonarr", SONARR, "downloadclient", "QBittorrent", "qBittorrent",
            {**client, "tvCategory": "tv-sonarr"}, {"enable": True})
    arr_login("Prowlarr", PROWLARR)
    for app, port in (("Radarr", 7878), ("Sonarr", 8989)):
        arr_add("Prowlarr", PROWLARR, "applications", app, app, {
            "prowlarrUrl": "http://gluetun:9696", "baseUrl": f"http://{app.lower()}:{port}",
            "apiKey": KEY}, {"syncLevel": "fullSync"})
