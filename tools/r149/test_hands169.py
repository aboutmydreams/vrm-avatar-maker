import base64
from io import BytesIO
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import hands169 as h


def packet():
    result = {}
    for s in h.SLOTS:
        side, slot = s.split("/")
        result[s+"/camera.json"] = dict(size=512, span=.25, hand=side, slot=slot)
        for name, fg in [("rgba",(200,111,83,255)), ("parts",(4 if side == "left_hand" else 5,0,0,255)),
                         ("depth",(15,160,0,255))]:
            data = BytesIO()
            im = Image.new("RGBA",(512,512))
            im.paste(fg,(100,100,300,300))
            im.save(data, format="PNG")
            result[s+"/"+name+".png"] = base64.b64encode(data.getvalue()).decode()
    return result


class HandsTest(unittest.TestCase):
    def test_val20_and_incremental(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp)/"data600", Path(tmp)/"private"
            root.mkdir()
            rows = [dict(id=f"V{i:04}", license="CC0", pose={}, recipe=dict(name=f"V{i:04}",outfit="coat"),
                         split="train" if i <= 480 else "val" if i <= 540 else "test") for i in range(1,601)]
            plan = h.encoded(dict(rows=rows, seed=h.SEED, size=1024))
            ledger = b"".join((json.dumps(r)+"\n").encode() for r in rows)
            (root/"plan.json").write_bytes(plan)
            (root/"manifest.jsonl").write_bytes(ledger)
            (root/"r149-plan-receipt.json").write_bytes(h.encoded(dict(maker=h.MAKER,real4d=h.REAL4D,plan_sha256=h.sha(plan))))
            (root/"r149-complete.json").write_bytes(h.encoded(dict(count=600,plan_sha256=h.sha(plan),manifest_sha256=h.sha(ledger))))
            for r in rows[480:500]:
                d = root/r["id"]
                d.mkdir()
                (d/"recipe.json").write_bytes(h.encoded(r["recipe"]))
                (d/"parts.json").write_bytes(h.encoded({4:"left_hand",5:"right_hand",7:"coat"}))
                meta = h.encoded(dict(asset=dict(extras=dict(avatarEditorRecipe=dict(**r["recipe"],pose={})))))
                (d/"avatar.glb").write_bytes(struct.pack("<4sIII4s",b"glTF",2,20+len(meta),len(meta),b"JSON")+meta)
            with patch("sys.argv", ["hands169.py",str(root),str(out),"--val20","--check-only"]):
                h.main()
            self.assertFalse(out.exists())
            selected, done = h.select(root, True)
            self.assertEqual(selected,rows[480:500])
            out.mkdir()
            with patch.object(h,"render",return_value=packet()) as mock:
                for _ in range(2):
                    h.run(root,out,selected[:1],done,None,{"test":True})
                self.assertEqual(mock.call_count,1)
                self.assertEqual(len(h.read(out/"V0481/receipt.json")["files"]),24)
                (out/"V0481/right_hand/side/parts.png").write_bytes(b"bad")
                with self.assertRaisesRegex(ValueError,"stale or corrupt"):
                    h.run(root,out,selected[:1],done,None,{})
            (root/"manifest.jsonl").write_bytes(b"")
            with self.assertRaisesRegex(ValueError,"digest"):
                h.select(root,True)


if __name__ == "__main__":
    unittest.main()
