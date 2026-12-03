"""Make illustrations with the OpenAI Images API (owner's paid key, secret OPENAI_API_KEY).

Reads gen-list.jsonl: one JSON object per line
  {"path": "sat/2026-12-01-slug-scene.jpg", "prompt": "...", "size": "1536x1024"}
Writes each picture as a JPG at that path, then empties the list (failed lines stay for the next run).
"""
import base64, io, json, os, sys, urllib.request, urllib.error
from PIL import Image

KEY = os.environ.get("OPENAI_API_KEY", "").strip()
MODEL = os.environ.get("IMAGE_MODEL", "gpt-image-2.5-flare")
LIST = "gen-list.jsonl"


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
