"""Small client for the official YouTube Data API v3, with a per-scan quota budget."""
import json
import re
import time
import urllib.parse
import urllib.request
import urllib.error

API = "https://www.googleapis.com/youtube/v3/"

# Unit cost of each endpoint (from Google's quota table)
COST = {"search": 100, "videos": 1, "channels": 1, "playlistItems": 1}


class QuotaBudgetExceeded(Exception):
    pass


class YouTube:
    def __init__(self, api_key, max_units=2300, transport=None, region="US"):
        self.key = api_key
        self.region = region
        self.max_units = max_units
        self.units = 0
        self.transport = transport or self._http

    # ---- low level -------------------------------------------------------
    def _http(self, endpoint, params):
        url = API + endpoint + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())

    def call(self, endpoint, **params):
        cost = COST[endpoint]
        if self.units + cost > self.max_units:
            raise QuotaBudgetExceeded(f"{endpoint} would exceed the {self.max_units}-unit scan budget")
        params = {k: v for k, v in params.items() if v is not None}
        params["key"] = self.key
        last = None
        for attempt in range(3):
            try:
                self.units += cost
                return self.transport(endpoint, params)
            except urllib.error.HTTPError as e:
                body = e.read().decode(errors="ignore")
                if e.code == 403 and "quota" in body.lower():
                    raise QuotaBudgetExceeded("Google says the daily API quota is used up") from e
                if e.code in (400, 401, 403, 404):
                    raise RuntimeError(f"YouTube API {endpoint} error {e.code}: {body[:300]}") from e
                last = e
            except (urllib.error.URLError, TimeoutError) as e:
                last = e
            time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"YouTube API {endpoint} failed after retries: {last}")

    # ---- high level ------------------------------------------------------
    def search(self, q, published_after, duration="any", max_results=25, order="viewCount"):
        r = self.call("search", part="snippet", q=q, type="video", order=order,
                      publishedAfter=published_after, maxResults=max_results,
                      videoDuration=duration if duration != "any" else None,
                      relevanceLanguage="en", regionCode=self.region, safeSearch="none")
        return [i["id"]["videoId"] for i in r.get("items", []) if i.get("id", {}).get("videoId")]

    def trending(self, region, category=None, max_results=50):
        r = self.call("videos", part="snippet,statistics,contentDetails", chart="mostPopular",
                      regionCode=region, videoCategoryId=category, maxResults=max_results)
        return r.get("items", [])

    def videos(self, ids):
        out = []
        ids = list(dict.fromkeys(ids))
        for i in range(0, len(ids), 50):
            r = self.call("videos", part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50]),
                          maxResults=50)
            out += r.get("items", [])
        return out

    def channels(self, ids):
        out = []
        ids = list(dict.fromkeys(ids))
        for i in range(0, len(ids), 50):
            r = self.call("channels", part="statistics,contentDetails,snippet", id=",".join(ids[i:i + 50]),
                          maxResults=50)
            out += r.get("items", [])
        return out

    def recent_uploads(self, uploads_playlist, n=12):
        r = self.call("playlistItems", part="contentDetails", playlistId=uploads_playlist, maxResults=n)
        return [i["contentDetails"]["videoId"] for i in r.get("items", [])]


def parse_duration(iso):
    """ISO 8601 duration (PT1M5S) -> seconds."""
    if not iso:
        return None
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso)
    if not m:
        return None
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s
