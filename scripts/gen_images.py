"""Make illustrations with the OpenAI Images API (owner's paid key, secret OPENAI_API_KEY).

Reads gen-list.jsonl: one JSON object per line
  {"path": "sat/2026-12-01-slug-scene.jpg", "prompt": "...", "size": "1536x1024"}
  optional "ref": "sat/....jpg" = make the new picture FROM that picture (same characters/faces; images/edits)
  optional "ref_crops": [[x1,y1,x2,y2], ...] = only send these boxes (one per character) as a character sheet,
           so the new picture keeps the faces but gets a completely new layout
Writes each picture as a JPG at that path, then empties the list (failed lines stay for the next run).
"""
import base64, io, json, os, sys, urllib.request, urllib.error
from PIL import Image

KEY = os.environ.get("OPENAI_API_KEY", "").strip()
MODEL = os.environ.get("IMAGE_MODEL", "gpt-image-2.5-flare")
LIST = "gen-list.jsonl"


def edit(prompt, size, quality, ref, fidelity=True):
    """Make a new picture from a reference picture (keeps the same characters' faces)."""
    import uuid
    b = "----x" + uuid.uuid4().hex
    parts = []
    fields = {"model": MODEL, "prompt": prompt, "size": size, "quality": quality, "n": "1"}
    if fidelity:
        fields["input_fidelity"] = "high"
    for k, v in fields.items():
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (b, k, v)).encode())
    data = open(ref, "rb").read()
    parts.append(("--%s\r\nContent-Disposition: form-data; name=\"image[]\"; filename=\"ref.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n" % b).encode() + data + b"\r\n")
    parts.append(("--%s--\r\n" % b).encode())
    req = urllib.request.Request("https://api.openai.com/v1/images/edits", data=b"".join(parts),
                                 headers={"Authorization": "Bearer " + KEY,
                                          "Content-Type": "multipart/form-data; boundary=" + b})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")
        if fidelity and "input_fidelity" in msg:
            print("input_fidelity not supported, retrying without it")
            return edit(prompt, size, quality, ref, fidelity=False)
        raise RuntimeError("HTTP %s %s" % (e.code, msg[:500]))
    print("usage:", json.dumps(d.get("usage", {})))
    item = d["data"][0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    with urllib.request.urlopen(item["url"], timeout=120) as r:
        return r.read()


def make(prompt, size, quality):
    body = json.dumps({"model": MODEL, "prompt": prompt, "size": size, "quality": quality, "n": 1}).encode()
    req = urllib.request.Request("https://api.openai.com/v1/images/generations", data=body,
                                 headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.load(r)
    print("usage:", json.dumps(d.get("usage", {})))
    item = d["data"][0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    with urllib.request.urlopen(item["url"], timeout=120) as r:
        return r.read()


def main():
    if not KEY:
        print("OPENAI_API_KEY is not set"); return 1
    if not os.path.exists(LIST):
        print("no list"); return 0
    lines = [l for l in open(LIST, encoding="utf-8") if l.strip()]
    left = []
    for line in lines:
        job = json.loads(line)
        path = job["path"]
        if os.path.exists(path) and not job.get("overwrite"):
            print("exists, skip:", path); continue
        try:
            if job.get("ref"):
                if not os.path.exists(job["ref"]):
                    print("reference not there yet, keep for later:", job["ref"]); left.append(line); continue
                ref = job["ref"]
                if job.get("ref_crops"):
                    # build a "character sheet": the listed boxes cut from the reference, side by side on white,
                    # so the model copies the FACES but not the old picture's layout
                    src = Image.open(ref).convert("RGB")
                    tiles = [src.crop(tuple(b)) for b in job["ref_crops"]]
                    h = max(t.height for t in tiles)
                    tiles = [t.resize((int(t.width * h / t.height), h)) for t in tiles]
                    sheet = Image.new("RGB", (sum(t.width for t in tiles) + 20 * (len(tiles) + 1), h + 40), (255, 255, 255))
                    x = 20
                    for t in tiles:
                        sheet.paste(t, (x, 20)); x += t.width + 20
                    ref = "/tmp/ref-sheet.jpg"
                    sheet.save(ref, "JPEG", quality=92)
                raw = edit(job["prompt"], job.get("size", "1536x1024"), job.get("quality", "medium"), ref)
            else:
                raw = make(job["prompt"], job.get("size", "1536x1024"), job.get("quality", "medium"))
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            img.save(path, "JPEG", quality=86, optimize=True, progressive=True)
            print("made", path, img.size)
        except urllib.error.HTTPError as e:
            print("FAILED", path, e.code, e.read()[:500].decode("utf-8", "replace")); left.append(line)
        except Exception as e:
            print("FAILED", path, repr(e)); left.append(line)
    open(LIST, "w", encoding="utf-8").write("".join(left))
    return 0


if __name__ == "__main__":
    sys.exit(main())
