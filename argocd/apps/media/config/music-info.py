"""Answers Lidify's questions about music in Last.fm's place.

Lidify asks Last.fm for artist searches, bios and similar artists, and Last.fm now charges for
that. This speaks just enough of Last.fm's language, and gets the answers from our own Lidarr
(search, bios, genres, pictures), ListenBrainz (similar artists, popularity) and Wikipedia (bios).
What neither has gets the same "not found" that Last.fm would give.
"""
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LIDARR = os.environ.get("LIDARR", "http://lidarr:8686/api/v1")
BRAINZ = "https://api.listenbrainz.org/1"
SIMILAR = ("https://labs.api.listenbrainz.org/similar-artists/json?algorithm=session_based_days_7500"
           "_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30&artist_mbids=")
DAY = 24 * 60 * 60
remembered, lock = {}, threading.Lock()


class NotFound(Exception):
    pass


def fetch(url, body=None, headers=None):
    """Get JSON, and remember it for a day so the free services aren't asked twice."""
    key = (url, json.dumps(body))
    with lock:
        if key in remembered and remembered[key][0] > time.time():
            return remembered[key][1]
    headers = {"User-Agent": "music-info/1.0", "Content-Type": "application/json", **(headers or {})}
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=8) as answer:
        result = json.load(answer)
    with lock:
        if len(remembered) > 500:
            remembered.clear()
        remembered[key] = (time.time() + DAY, result)
    return result


def listeners(mbids):
    """How many ListenBrainz users play each artist. Nice to have, so failing is fine."""
    try:
        rows = fetch(f"{BRAINZ}/popularity/artist", {"artist_mbids": mbids}) if mbids else []
        return {row["artist_mbid"]: row.get("total_user_count") or 0 for row in rows}
    except Exception as error:
        print("no popularity:", type(error).__name__, flush=True)
        return {}


def search(name):
    """Artists from Lidarr. Those with exactly this name come first, the best known on top."""
    if not name.strip():
        return []
    found = fetch(f"{LIDARR}/artist/lookup?term={urllib.parse.quote(name)}",
                  headers={"X-Api-Key": os.environ["API_KEY"]})
    known = listeners([artist["foreignArtistId"] for artist in found])
    for artist in found:
        artist["listeners"] = known.get(artist["foreignArtistId"], 0)

    def order(artist):
        exact = artist["artistName"].casefold() == name.strip().casefold()
        return (0, -artist["listeners"]) if exact else (1, 0)
    return sorted(found, key=order)


def describe(artist):
    pictures = [image.get("remoteUrl") or "" for image in
                sorted(artist.get("images") or [], key=lambda image: image.get("coverType") != "poster")]
    picture = next((url for url in pictures if url.startswith("https://")), "")
    mbid = artist["foreignArtistId"]
    return {"name": artist["artistName"], "mbid": mbid, "listeners": str(artist["listeners"]),
            "url": f"https://musicbrainz.org/artist/{mbid}",
            "image": [{"size": "extralarge", "#text": picture}]}


def one(name):
    found = search(name)
    if not found or found[0]["artistName"].casefold() != name.strip().casefold():
        raise NotFound
    return found[0]


def artist_search(ask):
    return {"results": {"artistmatches": {"artist": [describe(a) for a in search(ask["artist"])[:ask["limit"]]]}}}


def wikipedia(mbid):
    """Lidarr has no bio for some well-known artists. Wikipedia usually does."""
    try:
        query = ('SELECT ?page WHERE { ?artist wdt:P434 "%s". ?page schema:about ?artist; '
                 'schema:isPartOf <https://en.wikipedia.org/> } LIMIT 1' % mbid)
        rows = fetch("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(query))
        title = rows["results"]["bindings"][0]["page"]["value"].rsplit("/wiki/", 1)[1]
        return fetch("https://en.wikipedia.org/api/rest_v1/page/summary/"
                     + urllib.parse.quote(urllib.parse.unquote(title), safe="")).get("extract") or ""
    except Exception as error:
        print("no bio:", type(error).__name__, flush=True)
        return ""


def artist_info(ask):
    artist = one(ask["artist"])
    bio = artist.get("overview") or wikipedia(artist["foreignArtistId"])
    try:
        similar = similar_artists({"mbid": artist["foreignArtistId"], "limit": 10})["similarartists"]
    except Exception:
        similar = {"artist": []}
    return {"artist": {**describe(artist), "bio": {"summary": bio, "content": bio},
                       "stats": {"listeners": str(artist["listeners"])}, "similar": similar,
                       "tags": {"tag": [{"name": genre.lower()} for genre in artist.get("genres") or []]}}}


def mbid_of(ask):
    return ask.get("mbid") or one(ask.get("artist", ""))["foreignArtistId"]


def similar_artists(ask):
    rows = fetch(SIMILAR + urllib.parse.quote(mbid_of(ask)))
    if not rows:
        raise NotFound
    best = max(row["score"] for row in rows) or 1
    return {"similarartists": {"artist": [
        {"name": row["name"], "mbid": row["artist_mbid"], "match": str(round(row["score"] / best, 4)),
         "url": f"https://musicbrainz.org/artist/{row['artist_mbid']}"} for row in rows[:ask["limit"]]]}}


def top_tracks(ask):
    rows = fetch(f"{BRAINZ}/popularity/top-recordings-for-artist/{urllib.parse.quote(mbid_of(ask))}")
    return {"toptracks": {"track": [
        {"name": row["recording_name"], "mbid": row["recording_mbid"],
         "playcount": str(row["total_listen_count"]), "listeners": str(row["total_user_count"]),
         "duration": str((row.get("length") or 0) // 1000), "artist": {"name": row["artist_name"]},
         "album": {"#text": row.get("release_name") or ""}} for row in rows[:ask["limit"]]]}}


def top_albums(ask):
    rows = fetch(f"{BRAINZ}/popularity/top-release-groups-for-artist/{urllib.parse.quote(mbid_of(ask))}")
    return {"topalbums": {"album": [
        {"name": row["release_group"]["name"], "mbid": row["release_group_mbid"],
         "playcount": row["total_listen_count"], "artist": {"name": row["artist"]["name"]}}
        for row in rows[:ask["limit"]]]}}


def chart(ask):
    rows = fetch(f"{BRAINZ}/stats/sitewide/artists?range=month&count={ask['limit']}")["payload"]["artists"]
    return {"artists": {"artist": [
        {"name": row["artist_name"], "mbid": row.get("artist_mbid") or "", "listeners": "0",
         "playcount": str(row["listen_count"]), "image": []} for row in rows]}}


ANSWERS = {"artist.search": artist_search, "artist.getinfo": artist_info,
           "artist.getsimilar": similar_artists, "artist.gettoptracks": top_tracks,
           "artist.gettopalbums": top_albums, "chart.gettopartists": chart,
           # No free source is good enough for song searches, so they find nothing.
           "track.search": lambda ask: {"results": {"trackmatches": {"track": []}}}}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/health":
            return self.reply(200, {"status": "ok"})
        ask = dict(urllib.parse.parse_qsl(url.query))
        method = ask.get("method", "").lower()
        try:
            ask["limit"] = max(1, min(int(ask.get("limit", 20)), 100))
            if method not in ANSWERS:
                raise NotFound
            self.reply(200, ANSWERS[method](ask))
        except (NotFound, KeyError, ValueError) as error:
            if not isinstance(error, NotFound):
                print(method, "unexpected answer:", repr(error), flush=True)
            self.reply(404, {"error": 6, "message": "Not found"})
        except Exception as error:
            print(method, "failed:", repr(error), flush=True)
            self.reply(503, {"error": 11, "message": "Service offline, try again later"})

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("", 8080), Handler).serve_forever()
