"""Put a GIF on a video: the GIF that best matches a text. The node finds the GIF itself (D9).

Sources: Giphy, if the environment has GIPHY_API_KEY (a free key from developers.giphy.com); else Wikimedia
Commons, which needs no key. A folder of GIF files on disk is a 3rd source, only if you choose it. The node sends
only the search words of the text to the source, and keeps the GIF, its page and its licence in the result.
"""
import glob, json, os, re, subprocess, urllib.parse, urllib.request

from playground.node import Input, Node, Param


STOP = set("a an and are as at be but by for from has have he her his i in is it its of on or our she that the their "
           "them then there they this to was we were what when which who will with you your not no so do does".split())


def words(text):
    """The words of a text that can match: lower case, no short words, no stop words."""
    return {w for w in re.split(r"[^a-z0-9]+", (text or "").lower()) if len(w) > 2 and w not in STOP}


def library(folder):
    """The GIF files of the folder, in alphabetical order."""
    return sorted(glob.glob(os.path.join(os.path.expanduser(folder), "*.gif")))


def tags(gif):
    """The words of the file name, and the words of the file <name>.gif.txt beside it, if it exists."""
    found = words(os.path.splitext(os.path.basename(gif))[0])
    side = gif + ".txt"
    if os.path.exists(side):
        with open(side) as f: found |= words(f.read())
    return found


def video_size(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
    w, h = r.stdout.strip().split("\n")[0].split(",")[:2]
    return int(w), int(h)


AGENT = "video-playground/0.1 (a local tool; https://github.com/Incept5/video-playground)"


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)


def download(url, dst):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=60) as r, open(dst, "wb") as f: f.write(r.read())
    return dst


def queries(text, query):
    """The searches to try, the most precise first: the query of the person, then the longest words of the text."""
    if (query or "").strip(): return [query.strip()]
    kw = sorted(words(text), key=lambda w: (-len(w), w))
    out = [" ".join(kw[:3]), " ".join(kw[:2])] + kw[:3]
    return [q for i, q in enumerate(out) if q and q not in out[:i]]


def giphy(q, key, n=10):
    u = "https://api.giphy.com/v1/gifs/search?" + urllib.parse.urlencode({"api_key": key, "q": q, "limit": n, "rating": "g"})
    return [{"url": g["images"]["original"]["url"], "title": g.get("title") or q, "page": g.get("url", ""),
             "licence": "Giphy terms (https://giphy.com/terms)", "credit": (g.get("user") or {}).get("display_name") or g.get("username") or "GIPHY"}
            for g in get_json(u).get("data", [])]


def commons(q, n=10):
    u = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrsearch": f"{q} filemime:image/gif",
        "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 640})
    pages = sorted(get_json(u).get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    out = []
    for p in pages:
        i = (p.get("imageinfo") or [{}])[0]; m = i.get("extmetadata", {})
        out.append({"url": i.get("thumburl") or i.get("url"), "title": p["title"].removeprefix("File:"), "page": i.get("descriptionurl", ""),
                    "licence": (m.get("LicenseShortName") or {}).get("value", "see the page"),
                    "credit": re.sub(r"<[^>]+>", "", (m.get("Artist") or {}).get("value", "")).strip() or "Wikimedia Commons"})
    return out


def frames(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries", "stream=nb_read_packets",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try: return int(r.stdout.strip().split("\n")[0])
    except ValueError: return 0


POSITIONS = {"top-left": ("{m}", "{m}"), "top-right": ("W-w-{m}", "{m}"), "bottom-left": ("{m}", "H-h-{m}"),
             "bottom-right": ("W-w-{m}", "H-h-{m}"), "centre": ("(W-w)/2", "(H-h)/2")}


class GifOverlay(Node):
    category = "media"
    title = "GIF overlay"
    doc = ("Find the GIF that best matches the text, and put it on top of the video. The node searches Giphy (with the key "
           "GIPHY_API_KEY) or Wikimedia Commons (no key) for the words of the text, and takes the first animated GIF. "
           "You need no GIF files. The result says which GIF it took, and its licence.")
    inputs = {"video": Input("VIDEO", doc="The video to put the GIF on."),
              "text": Input("TEXT", doc="The text of the beat. Its words select the GIF.")}
    outputs = {"video": "VIDEO", "info": "JSON"}
    stage = "result"
    output_docs = {"video": "the video with the GIF on top, to watch",
                   "info": "the GIF that the node picked, its score and the words that matched"}
    params = {"source": Param("choice", "auto", choices=["auto", "giphy", "commons", "folder"],
                              doc="Where the GIF comes from. auto: Giphy if GIPHY_API_KEY is set, else Wikimedia Commons. folder: your own GIF files."),
              "query": Param("text", "", doc="The words to search for. Empty: the longest words of the text."),
              "folder": Param("text", "~/gifs", pick="folder", doc="Only for the source folder: the folder of your GIF files. The words of a file name, and of a file <name>.gif.txt beside it, are its tags."),
              "position": Param("choice", "top-right", choices=list(POSITIONS), doc="The place of the GIF on the video."),
              "size": Param("number", 0.3, min=0.05, max=1.0, step=0.05, doc="The width of the GIF, as a part of the width of the video."),
              "margin": Param("int", 24, min=0, doc="The space between the GIF and the edge of the video, in pixels."),
              "start": Param("number", 0.0, min=0, step=0.5, doc="The time when the GIF comes on, in seconds."),
              "seconds": Param("number", 0.0, min=0, step=0.5, doc="How long the GIF stays on, in seconds. 0: to the end of the video."),
              "need_match": Param("bool", False, doc="Only for the source folder: stop with an error if no GIF matches a word of the text. Off: use the first GIF of the folder.")}

    @classmethod
    def fingerprint(cls, params):
        if params.get("source") != "folder": return ""   # an online GIF: the text and the params are the key
        parts = []
        for g in library(params.get("folder") or "~/gifs"):
            for p in (g, g + ".txt"):
                if os.path.exists(p):
                    st = os.stat(p); parts.append(f"{os.path.basename(p)}:{st.st_size}:{st.st_mtime_ns}")
        return "|".join(parts) or "empty"

    def run(self, ctx, video, text, source, query, folder, position, size, margin, start, seconds, need_match):
        if source == "folder": best, about = self.from_folder(ctx, text, folder, need_match)
        else: best, about = self.from_web(ctx, text, source, query)

        # The width of the GIF in pixels, an even number for the encoder.
        vw, _ = video_size(video)
        gw = max(2, int(vw * size) // 2 * 2)
        x, y = (s.format(m=margin) for s in POSITIONS.get(position, POSITIONS["top-right"]))
        on = f"gte(t,{start})" if seconds <= 0 else f"between(t,{start},{start + seconds})"

        # The GIF loops until the video ends (ignore_loop 0 and shortest=1). Its first frame shows at the start time.
        graph = (f"[1:v]scale={gw}:-2,setpts=PTS+{start}/TB[g];"
                 f"[0:v][g]overlay=x={x}:y={y}:enable='{on}':shortest=1:format=auto,format=yuv420p[v]")
        out = ctx.path("gif_overlay.mp4")
        ctx.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-ignore_loop", "0", "-i", best,
                "-filter_complex", graph, "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-crf", "18",
                "-preset", "medium", "-c:a", "copy", out])

        info = {"gif": best, **about, "position": position, "width_px": gw, "start": start, "seconds": seconds or "to the end"}
        with open(ctx.path("info.json"), "w") as f: json.dump(info, f, indent=1)
        return {"video": out, "info": info}

    def from_web(self, ctx, text, source, query):
        key = os.environ.get("GIPHY_API_KEY", "")
        if source == "giphy" and not key: raise RuntimeError("the source giphy needs GIPHY_API_KEY in the environment of the server (a free key: developers.giphy.com). Or choose the source auto.")
        use = "giphy" if source == "giphy" or (source == "auto" and key) else "commons"
        tried = []
        for q in queries(text, query):
            tried.append(q)
            found = giphy(q, key) if use == "giphy" else commons(q)
            ctx.log(f"# {use}: '{q}' gives {len(found)} GIFs")
            for i, g in enumerate(found[:6]):
                if not g.get("url"): continue
                dst = ctx.path(f"gif_{len(tried)}_{i}.gif")
                try: download(g["url"], dst)
                except OSError as e: ctx.log(f"# cannot download {g['url']}: {e}"); continue
                n = frames(dst)
                if n > 1:
                    ctx.log(f"# took '{g['title']}' ({n} frames), {g['licence']}, by {g['credit']}")
                    return dst, {"source": use, "search": q, "title": g["title"], "page": g["page"], "licence": g["licence"], "credit": g["credit"], "frames": n}
                os.remove(dst)
        raise RuntimeError(f"{use} has no animated GIF for {tried}. Put words in 'query', or link a different text.")

    def from_folder(self, ctx, text, folder, need_match):
        gifs = library(folder)
        if not gifs: raise FileNotFoundError(f"no GIF files in {os.path.expanduser(folder)}. Put GIF files there, or choose the source auto.")
        want = words(text)   # each GIF scores the number of words of the text in its tags; the first GIF wins a tie
        best, best_score, best_hits = gifs[0], 0, []
        for g in gifs:
            hits = sorted(want & tags(g))
            if len(hits) > best_score: best, best_score, best_hits = g, len(hits), hits
        if best_score == 0:
            if need_match: raise RuntimeError(f"no GIF in {folder} matches a word of the text: {sorted(want)}")
            ctx.log("# no GIF matches the text: the node uses the first GIF of the folder")
        ctx.log(f"# GIF {os.path.basename(best)}, score {best_score}, words {best_hits}")
        return best, {"source": "folder", "score": best_score, "matched_words": best_hits, "text_words": sorted(want), "gifs_in_folder": len(gifs)}
