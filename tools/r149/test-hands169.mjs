// No browser or generated dataset required: the actual shipped rig and skin.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {gunzipSync} from "node:zlib";
import * as T from "../../web/vendor/three-0.183.2/three.module.min.js";
import {handFrame,triangles} from "./hands169.mjs";

const asset = f => readFileSync(new URL("../../web/assets/"+f, import.meta.url));
const rig = JSON.parse(asset("rig.json"));
const base = JSON.parse(asset("base.json"));
const bytes = gunzipSync(asset("base.bin.gz"));
const skin = gunzipSync(asset("skin.bin.gz"));
const attr = (b, [start,n,type]) => new ({I:Uint32Array,H:Uint16Array,f:Float32Array}[type])(b.buffer,b.byteOffset+start,n);
const P = attr(bytes,base.layout.positions);
const geometry = new T.BufferGeometry();
geometry.setIndex(new T.BufferAttribute(attr(bytes,base.layout.indices),1));
const src = attr(bytes,base.layout.source);
for (const [key,data] of [["skinIndex","joints"],["skinWeight","weights"]]) {
  const a = attr(skin,rig.layout[data]);
  const values = new Float32Array(src.length*4);
  src.forEach((ix,i) => values.set(a.subarray(ix*4,ix*4+4),i*4));
  geometry.setAttribute(key,new T.BufferAttribute(values,4));
}
for (const [side,suffix,label] of [["left_hand","l",4],["right_hand","r",5]]) {
  const joint = name => {
    const h = rig.bones.find(b=>b.name === name+"_"+suffix).head;
    const ids = h.mean ?? rig.cubes[h.cube];
    return ids.reduce((s,i)=>s.add(new T.Vector3().fromArray(P,i*3)),new T.Vector3()).divideScalar(ids.length*10);
  };
  const {center,up,views} = handFrame(T,joint,side);
  const indices = triangles({geometry,skeleton:rig},label);
  assert.ok(indices.length>300);
  const radius = Math.max(...indices.map(i=>new T.Vector3().fromArray(P,src[i]*3).divideScalar(10).distanceTo(center)));
  assert.ok(radius>.05 && radius<.25);
  assert.ok(views.front.dot(views.back)<-.99999);
  assert.ok(views.side.dot(joint("thumb_03").sub(center))>0);
  assert.ok(views.front.dot(joint("thumb_03").sub(center))>0);
  const rotation = new T.Quaternion().setFromEuler(new T.Euler(.27,-.9,.74));
  const turned = handFrame(T,k=>joint(k).applyQuaternion(rotation),side);
  for (const [name,d] of Object.entries(views)) {
    assert.ok(d.clone().applyQuaternion(rotation).distanceTo(turned.views[name])<1e-10);
    const c = new T.OrthographicCamera(-radius,radius,radius,-radius,.1,8);
    c.position.copy(center).addScaledVector(d,4); c.up.copy(up); c.lookAt(center); c.updateMatrixWorld();
    const sample = joint("thumb_02"), p = sample.clone().project(c);
    const offset = sample.sub(center);
    assert.ok(Math.abs(p.x-offset.dot(up.clone().cross(d))/radius)<1e-10);
    assert.ok(Math.abs(p.y-offset.dot(up)/radius)<1e-10);
  }
  console.log(side,indices.length/3,"triangles, radius",radius);
}
