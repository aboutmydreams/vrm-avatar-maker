"""Render only six hand-local views per archived R149 identity, outside data600."""
import argparse
import base64
import fcntl
import json
import re
import struct
from pathlib import Path
from tempfile import mkdtemp
from urllib.parse import urlsplit

from PIL import Image, ImageChops
from capture600 import MAKER, REAL4D, SEED, encoded, sha

HERE = Path(__file__).resolve().parent
VENDOR = HERE.parents[1] / "web/vendor/three-0.183.2"
MODULE = HERE / "hands169.mjs"
SCHEMA = "r169-hands-v1"
SLOTS = [f"{side}_hand/{slot}" for side in ("left", "right") for slot in ("front", "back", "side")]
FILES = {f"{s}/{name}" for s in SLOTS for name in ("camera.json", "rgba.png", "parts.png", "depth.png")}


def read(path):
    return json.loads(path.read_bytes())


def select(root, val20):
    done = read(root / "r149-complete.json")
    plan = (root / "plan.json").read_bytes()
    ledger = (root / "manifest.jsonl").read_bytes()
    proof = read(root / "r149-plan-receipt.json")
    if (done != dict(count=600, plan_sha256=sha(plan), manifest_sha256=sha(ledger))
            or (proof["maker"], proof["real4d"], proof["plan_sha256"]) != (MAKER, REAL4D, sha(plan))):
        raise ValueError("R149 completion or plan digest mismatch")
    frozen = json.loads(plan)
    rows = frozen["rows"]
    actual = [json.loads(line) for line in ledger.splitlines()]
    if frozen["seed"] != SEED or frozen["size"] != 1024 or len(actual) != 600 or len(rows) != 600:
        raise ValueError("not a completed data600 archive")
    for i, (row, r) in enumerate(zip(rows, actual), 1):
        if (row["id"] != f"V{i:04}" or row["license"] != "CC0"
                or row["split"] != ("train" if i <= 480 else "val" if i <= 540 else "test")
                or any(r.get(k) != v for k,v in row.items() if k != "recipe")):
            raise ValueError(f"R149 manifest differs from plan at {i}")
    return (rows[480:500] if val20 else rows), done


def inputs(root, row, done):
    key = row["id"]
    src = root / key
    if any(p.resolve() != p for p in (src/"avatar.glb", src/"recipe.json", src/"parts.json")):
        raise ValueError("symlinked input")
    glb = (src / "avatar.glb").read_bytes()
    magic, version, size, n, kind = struct.unpack_from("<4sIII4s", glb)
    if (magic, version, size, kind) != (b"glTF", 2, len(glb), b"JSON"):
        raise ValueError("not an archived GLB")
    meta = json.loads(glb[20:20+n])
    if any("uri" in x for k in ("buffers","images") for x in meta.get(k, [])):
        raise ValueError("only embedded avatars supported")
    recipe, labels = read(src/"recipe.json"), read(src/"parts.json")
    binding = meta["asset"]["extras"]["avatarEditorRecipe"]
    if (recipe != row["recipe"] or recipe["name"] != key or binding["name"] != key
            or binding["pose"] != row["pose"] or binding["outfit"] != recipe["outfit"]
            or labels["4"] != "left_hand" or labels["5"] != "right_hand"
            or recipe["outfit"] not in labels.values()):
        raise ValueError("wrong pose, role or part table: " + key)
    provenance = dict(schema=SCHEMA, id=key, split=row["split"], avatar_sha256=sha(glb),
                      manifest_sha256=done["manifest_sha256"], plan_sha256=done["plan_sha256"],
                      parts_sha256=sha((src/"parts.json").read_bytes()),
                      renderer_sha256=sha(MODULE.read_bytes()), driver_sha256=sha(Path(__file__).read_bytes()))
    return glb, recipe, labels, provenance


def audit(folder):
    result = {}
    for slot in SLOTS:
        path = folder / slot
        camera = read(path/"camera.json")
        if (camera["size"] != 512 or not 0 < camera["span"] < 1.1
                or slot != camera["hand"] + "/" + camera["slot"]):
            raise ValueError("invalid camera: " + slot)
        images = [Image.open(path / (name+".png")) for name in ("rgba", "parts", "depth")]
        if any(im.mode != "RGBA" or im.size != (512,512) for im in images):
            raise ValueError("expected 512 RGBA buffers")
        a = images[0].getchannel("A")
        bbox = a.getbbox()
        if not bbox or min(bbox[:2]) == 0 or max(bbox[2:]) == 512:
            raise ValueError("empty or clipped hand: " + slot)
        for im in images[1:]:
            if ImageChops.difference(a, im.getchannel("A")).getbbox():
                raise ValueError("mismatched alpha: " + slot)
        hist = images[1].getchannel("R").histogram()
        if hist[0] != a.histogram()[0] or images[2].getchannel("R").histogram()[0] != hist[0]:
            raise ValueError("invalid depth/labels: " + slot)
        result[slot] = dict(foreground=512**2-hist[0], skin=hist[4 if slot.startswith("left") else 5])
    return result


def render(browser, glb, recipe, labels):
    # Each avatar gets a new context with no server, cookies, network, or editor.
    page = browser.new_page(service_workers="block")
    def serve(route):
        url = urlsplit(route.request.url)
        if url.netloc != "localhost":
            return route.abort()
        if url.path == "/":
            return route.fulfill(content_type="text/html", body=(
                '<script type="importmap">{"imports":{"three":"/vendor/three.module.min.js",'
                '"three/addons/":"/vendor/addons/"}}</script>'))
        if url.path == "/avatar.glb":
            return route.fulfill(body=glb, content_type="model/gltf-binary")
        if url.path == "/hands169.mjs":
            return route.fulfill(body=MODULE.read_bytes(), content_type="text/javascript")
        if url.path.startswith("/vendor/"):
            path = (VENDOR / url.path[8:]).resolve()
            if path.is_relative_to(VENDOR) and path.suffix == ".js" and path.is_file():
                return route.fulfill(body=path.read_bytes(), content_type="text/javascript")
        return route.abort()
    try:
        page.route("**/*", serve)
        page.goto("http://localhost/")
        return page.evaluate("""async ([recipe, labels]) =>
            (await import('/hands169.mjs')).capture(recipe, labels)""", [recipe, labels])
    finally:
        page.close()


def hashes(folder):
    return {f: sha((folder/f).read_bytes()) for f in sorted(FILES)}


def run(root, out, rows, done, browser, device):
    for row in rows:
        key = row["id"]
        dest = out / key
        glb, recipe, labels, provenance = inputs(root, row, done)
        if dest.exists():
            receipt = read(dest/"receipt.json")
            if (dest.is_symlink() or any(receipt[k] != v for k,v in provenance.items())
                    or receipt["files"] != hashes(dest)):
                raise ValueError("stale or corrupt capture: " + key)
            print(key, "verified", flush=True)
            continue
        files = render(browser, glb, recipe, labels)
        if set(files) != FILES:
            raise ValueError("unexpected capture set")
        stage = Path(mkdtemp(dir=out, prefix="."+key+".partial-"))
        for name, payload in files.items():
            path = stage/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(encoded(payload) if name.endswith(".json") else base64.b64decode(payload,validate=True))
        coverage = audit(stage)
        receipt = dict(**provenance, files=hashes(stage), coverage=coverage, device=device)
        (stage/"receipt.json").write_bytes(encoded(receipt))
        stage.rename(dest)
        print(key, "skin pixels", {k:v["skin"] for k,v in coverage.items()}, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data600", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--val20", action="store_true", help="V0481 through V0500 only")
    p.add_argument("--check-only", action="store_true", help="verify source without starting Chrome")
    args = p.parse_args()
    root, out = args.data600.resolve(), args.out.resolve()
    if (root.is_relative_to(out) or out.is_relative_to(root)
            or any((r/".git").exists() for r in (out,*out.parents))):
        p.error("use a separate private output outside Git and data600")
    rows, done = select(root, args.val20)
    if args.check_only:
        for row in rows:
            inputs(root, row, done)
        print(f"verified {len(rows)} source avatars")
        return
    from playwright.sync_api import sync_playwright
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (out/".hands.lock").open("ab") as lock, sync_playwright() as pw:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        browser = pw.chromium.launch(headless=True,channel="chrome",args=["--enable-gpu"],
                                     ignore_default_args=["--enable-unsafe-swiftshader"])
        probe = browser.new_page()
        gpu = probe.evaluate("""() => {
            const gl=document.createElement("canvas").getContext("webgl2");
            const ext=gl?.getExtension("WEBGL_debug_renderer_info");
            return ext && gl.getParameter(ext.UNMASKED_RENDERER_WEBGL);
        }""")
        probe.close()
        if (not gpu or re.search("swiftshader|llvmpipe|software|lavapipe|warp|basic render",gpu,re.I)
                or not re.search("Apple|NVIDIA|Intel|AMD|Radeon|GeForce|Adreno|Mali",gpu,re.I)):
            raise RuntimeError(f"hardware WebGL2 required: {gpu}")
        run(root, out, rows, done, browser, dict(renderer=gpu,browser=browser.version))
        browser.close()
        print(f"verified {len(rows)} hand sets ({len(rows)*6} views)")


if __name__ == "__main__":
    main()
