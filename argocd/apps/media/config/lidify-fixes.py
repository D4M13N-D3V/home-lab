"""Small repairs to Lidify's own code, made each time it starts.

If one no longer fits, for example after an update, it says so in the log and
Lidify starts without it.
"""
WIKIPEDIA = "workers/artistEnrichment.ts"
FIXES = [
    # Ask our own helper instead of Last.fm, which now charges. See music-info.py.
    ("services/lastfm.ts", "https://ws.audioscrobbler.com/2.0/", "http://music-info:8080/2.0/"),
    # Lidify asks Wikipedia for a bio without saying which artist, and misreads the picture.
    (WIKIPEDIA, "wikidataService.getArtistInfo(\n                    artist.mbid\n",
     "wikidataService.getArtistInfo(\n                    artist.name, artist.mbid\n"),
    (WIKIPEDIA, "heroUrl = wikidataInfo.image;", "heroUrl = wikidataInfo.heroUrl;"),
    # Wikipedia refuses visitors that don't say who they are. This one does.
    ("services/wikidata.ts", "await axios.get(\n", "await this.client.get(\n"),
    # It also loses how similar two artists are, and then can't save the link between them.
    (WIKIPEDIA, "match: s.similarity", "match: (s as any).match"),
    (WIKIPEDIA, "weight: similar.similarity", "weight: (similar as any).match"),
]

for name, old, new in FIXES:
    path = f"/app/backend/src/{name}"
    try:
        text = open(path).read()
        if old in text:
            open(path, "w").write(text.replace(old, new))
            print("homelab fix made:", name, new.split("\n")[0], flush=True)
        elif new not in text:
            print("HOMELAB FIX DOESN'T FIT ANY MORE:", name, old.split("\n")[0], flush=True)
    except OSError as error:
        print("HOMELAB FIX FAILED:", name, error, flush=True)
