"""R149: private 600-identity GPU capture using the pinned Real4D R132 renderer."""
import argparse
from collections import Counter, defaultdict
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

MAKER = "1435345c66da752e0e7a3b6cbae2c09bb1766c98"
REAL4D = "913656c09d9cf09fa1248aa0c79f320cbfc2e8d7"
FACTORY = Path("research/organic-reconstruction/round132/factory")
SEED = 149600
SIZES = {"train": 480, "val": 60, "test": 60}
SOURCE = ("ASSETS.md", "pipeline/catalog.json", "web/assets/index.json")
CODE = ("run.py", "capture.js", "pose.mjs")


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(x):
    return (json.dumps(x, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def plain_files(root, files, rev):
    for file in files:
        p = root / file
        if p.resolve() != p or not p.is_file() or p.read_bytes() != git(root, "show", f"{rev}:{file}"):
            raise ValueError(f"not the pinned byte copy: {file}")


def load_factory(real4d, maker):
    # No recipe imports or browser reads of untracked/ignored web content.
    if git(maker, "rev-parse", "HEAD").decode().strip() != MAKER:
        raise ValueError(f"maker checkout must be detached at {MAKER}")
    if git(maker, "status", "--porcelain", "--", "web", "pipeline", "ASSETS.md"):
        raise ValueError("dirty maker sources")
    if git(maker, "ls-files", "--others", "-z", "--", "web"):
        raise ValueError("untracked or ignored browser assets under maker/web")
    if any(x.startswith(b"120000 ") for x in git(maker, "ls-files", "-s", "--", "web").splitlines()):
        raise ValueError("no symlinked browser assets")
    plain_files(maker, SOURCE, MAKER)
    plain_files(real4d, [FACTORY / f for f in CODE], REAL4D)
    spec = importlib.util.spec_from_file_location("pinned_r132_factory", real4d / FACTORY / "run.py")
    factory = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(factory)
    if factory.PIN != MAKER:
        raise ValueError("inconsistent maker pin")
    return factory


def build(factory, maker):
    allowed = factory.eligible(maker)
    # Legacy treated one explicitly short layered ID as long. Reclassify
    # inside train only; no family is moved across a holdout boundary.
    old_family = factory.family

    def family(slot, key):
        if slot == "hair" and key == "culturalibre_hair_05":
            return "short"
        if slot == "hair" and old_family(slot, key) == "long" and key not in {
            "cortu_straight_bangs", "faydaen_hair_1", "long01"
        }:
            raise ValueError("unclassified approved hair: " + key)
        return old_family(slot, key)

    factory.family = family
    rows = factory.plan(maker, sum(SIZES.values()), SEED)
    if dict(Counter(r["split"] for r in rows)) != SIZES:
        raise ValueError("split-size contract")

    groups = defaultdict(set)
    fingerprints = set()
    cells = defaultdict(Counter)
    for i, r in enumerate(rows, 1):
        recipe = r["recipe"]
        if r["id"] != f"V{i:04}" or r["license"] != "CC0" or recipe["pose"] != r["pose"]:
            raise ValueError("unstable identity, license or pose")
        keys = {"hair": recipe["hair"]["style"], "outfit": recipe["outfit"],
                "eyebrows": recipe["eyebrows"], "shoes": recipe["shoes"]}
        for slot, key in keys.items():
            if key not in allowed[slot]:
                raise ValueError(f"unapproved asset: {slot}/{key}")
            if slot in ("hair","outfit") and r[f"{slot}_family"] != family(slot,key):
                raise ValueError("family metadata disagrees with asset")
        for key in (("hair",r["hair_family"]), ("outfit",r["outfit_family"]),
                    ("shoes",keys["shoes"])):
            groups[key].add(r["split"])
        fp = sha(encoded({k:v for k,v in recipe.items() if k not in ("name","pose")}))
        if fp in fingerprints:
            raise ValueError("duplicated character recipe excluding pose")
        fingerprints.add(fp)
        cells[r["split"]][(r["hair_family"],r["outfit_family"],r["body"],r["skin"])] += 1
    if any(len(v)!=1 for v in groups.values()):
        raise ValueError("family or footwear leaks across splits")
    for k, value in cells.items():
        h,o=factory.SPLITS[k]
        if len(value)!=len(h)*len(o)*3*4 or max(value.values())-min(value.values())>1:
            raise ValueError("imbalanced or missing family/body/skin cell")
    return rows, {s: len(c) for s,c in cells.items()}


def immutable(p, data):
    if p.exists():
        if p.read_bytes()!=data:
            raise ValueError(f"existing output has different provenance: {p.name}")
        return
    p.write_bytes(data)


def completion(out, rows, factory):
    p = out / "manifest.jsonl"
    actual = [json.loads(x) for x in p.read_bytes().splitlines()]
    expected={r["id"]:r for r in rows}
    if len(actual)!=len({r["id"] for r in actual}) or not {r["id"] for r in actual} <= expected.keys():
        raise ValueError("unexpected or duplicate manifest identity")
    for r in actual:
        key = r["id"]
        plan = expected[key]
        if any(r.get(k)!=v for k,v in plan.items() if k!="recipe"):
            raise ValueError(f"manifest metadata differs from plan: {key}")
        if factory.read(out/key/"recipe.json")!=plan["recipe"]:
            raise ValueError(f"captured recipe differs from plan: {key}")
    return len(actual), sha(p.read_bytes())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("maker",type=Path,help="separate clean pinned checkout")
    p.add_argument("real4d",type=Path,help="checkout containing pinned factory commit")
    p.add_argument("out",type=Path,help="private directory outside all Git trees")
    g=p.add_mutually_exclusive_group()
    g.add_argument("--plan-only",action="store_true")
    g.add_argument("--smoke",action="store_true",help="render one member per split in the same frozen plan")
    a=p.parse_args()
    maker,real4d,out=(getattr(a,k).resolve() for k in ("maker","real4d","out"))
    if any((root/".git").exists() for root in (out,*out.parents)):
        p.error("capture must stay outside Git")
    factory=load_factory(real4d,maker)
    rows,cells=build(factory,maker)
    plan=encoded(dict(maker=MAKER,size=1024,seed=SEED,rows=rows))
    receipt=encoded(dict(schema="real4d.r149.factory600.plan.v1", maker=MAKER, real4d=REAL4D,
                         count=len(rows), split_sizes=SIZES, covered_cells=cells, plan_sha256=sha(plan),
                         raw_view_yaw="r132-camera-nose-right-at-090",
                         assets={f:sha((maker/f).read_bytes()) for f in SOURCE},
                         renderer={f:sha((real4d/FACTORY/f).read_bytes()) for f in CODE},
                         wrapper_sha256=sha(Path(__file__).read_bytes())))
    out.mkdir(parents=True,exist_ok=True,mode=0o700)
    lock = out / ".r149.lock"
    with lock.open("ab") as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not (out/"plan.json").is_file() and any(x!=lock for x in out.iterdir()):
            raise ValueError("start with a new private directory")
        immutable(out/"plan.json",plan)
        immutable(out/"r149-plan-receipt.json",receipt)
        print(receipt.decode(),flush=True)
        if a.plan_only:
            return
        if a.smoke:
            selected = [next(r for r in rows if r["split"]==s) for s in SIZES]
        else:
            selected=rows
        factory.capture(maker,out,selected,1024,"chrome",skip_errors=True)
        n,digest=completion(out,rows,factory)
        print(f"verified {n}/{len(rows)} captures; not ready for training" if n!=len(rows)
              else "Verified 600/600; split ready for downstream ingestion",flush=True)
        if not a.smoke and n!=len(rows):
            raise SystemExit("incomplete split")
        if n==len(rows):
            immutable(out/"r149-complete.json",encoded(dict(count=n,manifest_sha256=digest,plan_sha256=sha(plan))))


if __name__=="__main__":
    try:
        main()
    except (ValueError, subprocess.CalledProcessError, BlockingIOError) as e:
        sys.exit(str(e))
