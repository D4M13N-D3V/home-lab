"""Write an app's settings file before the app starts.

Bazarr, qBittorrent and SABnzbd only get their first settings, so changes you make in them
are kept. The other three have no settings page: this file is where you change them.
"""

import base64
import hashlib
import json
import os
import pathlib
import sys
import time
import urllib.request

KEY = os.environ["API_KEY"]
PASSWORD = os.environ["PASSWORD"]


def wait_for(*addresses):
    """Some apps only look for the others once, when they start."""
    for address in addresses:
        while True:
            try:
                with urllib.request.urlopen(address, timeout=5):
                    break
            except OSError:
                time.sleep(5)


def bazarr():
    return "config/config.yaml", f"auth:\n  apikey: {KEY}\n"


def qbittorrent():
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha512", PASSWORD.encode(), salt, 100_000)
    hashed = f"{base64.b64encode(salt).decode()}:{base64.b64encode(digest).decode()}"
    return "qBittorrent/qBittorrent.conf", rf"""[BitTorrent]
Session\DefaultSavePath=/media/downloads
Session\Interface=tun0
Session\InterfaceName=tun0

[LegalNotice]
Accepted=true

[Preferences]
WebUI\LocalHostAuth=false
WebUI\Username=admin
WebUI\Password_PBKDF2="@ByteArray({hashed})"
"""


def sabnzbd():
    return "sabnzbd.ini", f"""__version__ = 19
[misc]
username = admin
password = {PASSWORD}
api_key = {KEY}
host_whitelist = sabnzbd, sabnzbd.{os.environ.get("DOMAIN", "")}
download_dir = /media/downloads/usenet/incomplete
complete_dir = /media/downloads/usenet/complete
cache_limit = 512M
"""


def cross_seed():
    """Finds other sites that want the files you already have, and shares them there too."""
    request = urllib.request.Request("http://prowlarr:9696/api/v1/indexer", headers={"X-Api-Key": KEY})
    with urllib.request.urlopen(request, timeout=30) as response:
        sites = [site for site in json.load(response) if site["enable"] and site["protocol"] == "torrent"]
    return "config.js", "module.exports = " + json.dumps({
        "apiKey": KEY,
        "torznab": [f"http://prowlarr:9696/{site['id']}/api?apikey={KEY}" for site in sites],
        "sonarr": [f"http://sonarr:8989/?apikey={KEY}"],
        "radarr": [f"http://radarr:7878/?apikey={KEY}"],
        "torrentClients": [f"qbittorrent:http://admin:{PASSWORD}@qbittorrent:8080"],
        "useClientTorrents": True,
        "linkDirs": ["/media/downloads/cross-seed"],
        "linkType": "hardlink",
        "action": "inject",
        "searchCadence": "1 day",
        "excludeRecentSearch": "3 days",
        "excludeOlder": "2 weeks",
        "rssCadence": "30 minutes",
    }, indent=2) + ";\n"


def decluttarr():
    """Removes downloads that are stuck, and searches again for what's missing."""
    def app(name, port):
        return [{"base_url": f"http://{name}:{port}", "api_key": KEY}]

    wait_for("http://radarr:7878/ping", "http://sonarr:8989/ping", "http://lidarr:8686/ping",
             "http://readarr:8787/ping", "http://qbittorrent:8080/")
    return "config.yaml", json.dumps({
        "general": {"log_level": "INFO", "test_run": False, "timer": 10, "protected_tag": "Keep"},
        "job_defaults": {"max_strikes": 3, "min_days_between_searches": 7, "max_concurrent_searches": 3},
        "jobs": {
            "remove_failed_downloads": None,
            "remove_failed_imports": {"message_patterns": [
                "Not a Custom Format upgrade for existing*", "Not an upgrade for existing*"]},
            "remove_metadata_missing": None,
            "remove_orphans": None,
            "remove_slow": {"min_speed": 100},
            "remove_stalled": None,
            "remove_unmonitored": None,
            "search_missing": None,
        },
        "instances": {"radarr": app("radarr", 7878), "sonarr": app("sonarr", 8989),
                      "lidarr": app("lidarr", 8686), "readarr": app("readarr", 8787)},
        "download_clients": {"qbittorrent": [{
            "base_url": "http://qbittorrent:8080", "username": "admin", "password": PASSWORD}],
            "sabnzbd": [{"base_url": "http://sabnzbd:8080", "api_key": KEY}]},
    }, indent=2)


def janitorr():
    """Deletes old media when the disk fills up. Set dry-run to False to let it delete."""
    import connect  # the script that links the apps together

    return "application.yml", json.dumps({
        "logging": {"level": {"com.github.schaka": "INFO"}},
        "file-system": {
            "access": True, "validate-seeding": True, "from-scratch": True,
            "leaving-soon-dir": "/media/leaving-soon", "media-server-leaving-soon-dir": "/media/leaving-soon",
            "free-space-check-dir": "/media"},
        "application": {
            "dry-run": True,
            "run-once": False, "whole-tv-show": False, "whole-show-seeding-check": False,
            "leaving-soon": "14d", "exclusion-tags": ["keep"],
            "media-deletion": {
                "enabled": True,
                # Free space in percent, and how old something must be before it's deleted.
                "movie-expiration": {"5": "15d", "10": "30d", "15": "60d", "20": "90d"},
                "season-expiration": {"5": "15d", "10": "20d", "15": "60d", "20": "120d"}},
            "tag-based-deletion": {"enabled": False, "minimum-free-disk-percent": 100, "schedules": []},
            "episode-deletion": {"enabled": False, "tag": "janitorr_daily", "max-episodes": 10, "max-age": "30d"}},
        "clients": {
            "default": {"connect-timeout": "60s", "read-timeout": "60s", "level": "NONE"},
            "sonarr": {"enabled": True, "url": "http://sonarr:8989", "api-key": KEY, "delete-empty-shows": True},
            "radarr": {"enabled": True, "url": "http://radarr:7878", "api-key": KEY, "only-delete-files": False},
            "bazarr": {"enabled": False, "url": "http://bazarr:6767", "api-key": KEY},
            "jellyfin": {
                "enabled": True, "url": "http://jellyfin:8096", "delete": True,
                "api-key": connect.jellyfin_key(connect.jellyfin_session(), "Janitorr"),
                "username": "admin", "password": PASSWORD, "exclude-favorited": True,
                "leaving-soon-tv": "Shows (Leaving Soon)", "leaving-soon-movies": "Movies (Leaving Soon)",
                "leaving-soon-type": "MOVIES_AND_TV"},
            "emby": {"enabled": False, "url": "http://emby", "api-key": "", "username": "", "password": ""},
            "jellyseerr": {"enabled": True, "url": "http://seerr:5055", "api-key": KEY, "match-server": False},
            "jellystat": {"enabled": True, "whole-tv-show": False, "url": "http://jellystat:3000",
                          "api-key": connect.jellystat_key("Janitorr")},
            "streamystats": {"enabled": False, "url": "http://streamystats", "api-key": ""}},
    }, indent=2)


app = sys.argv[1]
name, text = {"bazarr": bazarr, "qbittorrent": qbittorrent, "sabnzbd": sabnzbd, "cross-seed": cross_seed,
              "decluttarr": decluttarr, "janitorr": janitorr}[app]()
path = pathlib.Path("/config") / name
if app not in ("bazarr", "qbittorrent", "sabnzbd") or not path.exists():
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    print("wrote", path)
