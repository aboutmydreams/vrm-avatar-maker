// R169: hand-local cameras in the original R132 bind-pose scene (metres).
// T is injected so camera math can also be tested against the vendored Three in Node.
export function handFrame(T, joint, side) {
  const wrist = joint("hand"), knuckle = joint("middle_01");
  const up = knuckle.clone().sub(wrist);
  const radial = joint("index_01").clone().sub(joint("pinky_01"));
  if (!(up.length() > .01)) throw Error("Invalid wrist");
  up.normalize();
  radial.addScaledVector(up, -radial.dot(up));
  if (!(radial.length() > .005)) throw Error("Invalid palm");
  radial.normalize();
  // Looking at a left palm with fingers up, the thumb is on image left.
  const palm = up.clone().cross(radial).multiplyScalar(side === "left_hand" ? 1 : -1);
  return {center: knuckle.clone(), up, views: {front: palm, back: palm.clone().negate(), side: radial}};
}

// Match R132's summed dominant skin-weight groups including garment hand patches.
// Isolate the hand; no borrowed torso pixels when a hand is next to the hip.
export function triangles(mesh, target) {
  const {index, attributes: {position, skinIndex, skinWeight}} = mesh.geometry;
  const groups = mesh.skeleton.bones.map(({name}) => {
    const h = /^(hand|thumb|index|middle|ring|pinky)(_\d+)?_([lr])$/.exec(name);
    return h ? (h[3] === "l" ? 4 : 5) : /^(head|eye_|jaw)/.test(name) ? 1 : 6;
  });
  const votes = new Float32Array(7), keep = [];
  const ids = [];
  for (let i = 0; i < (index ? index.count : position.count); i += 3) {
    votes.fill(0);
    for (let k = 0; k < 3; k++) {
      const j = ids[k] = index ? index.getX(i+k) : i+k;
      for (let n = 0; n < 4; n++)
        votes[groups[skinIndex.getComponent(j,n)]] += skinWeight.getComponent(j,n);
    }
    if (votes.indexOf(Math.max(...votes)) === target) keep.push(...ids);
  }
  return keep;
}

export async function capture(recipe, labels) {
  const T = await import("three");
  const {GLTFLoader} = await import("three/addons/loaders/GLTFLoader.js");
  const glb = await (await fetch("/avatar.glb")).arrayBuffer();
  const {scene: model} = await new GLTFLoader().parseAsync(glb, "");
  model.updateMatrixWorld(true);
  const size = 512;
  const renderer = new T.WebGLRenderer({alpha:true, antialias:false});
  renderer.setClearColor(0, 0);
  const aux = new T.WebGLRenderTarget(size, size);
  const beauty = new T.WebGLRenderTarget(size, size, {colorSpace:T.SRGBColorSpace});
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext("2d"), image = ctx.createImageData(size,size);
  const pixels = new Uint8Array(size*size*4);
  const output = {};
  const materialIDs = new Map(Object.entries(labels).map(([k,v]) => [v,Number(k)]));

  for (const [side, suffix, skin] of [["left_hand","l",4], ["right_hand","r",5]]) {
    const joint = key => model.getObjectByName(key+"_"+suffix).getWorldPosition(new T.Vector3());
    const {center, up, views} = handFrame(T,joint,side);
    const scene = new T.Scene();
    const key = new T.DirectionalLight(0xffffff,1.5);
    key.position.set(1,2,3);
    scene.add(key, new T.HemisphereLight(0xffffff,0x888888,1.7));
    const surfaces = [];
    let radius = 0;
    model.traverse(m => {
      if (!m.isMesh || !["body", recipe.outfit].includes(m.material.name)) return;
      const indices = triangles(m,skin);
      if (!indices.length) return;
      // Export baked the pose into vertices. Do not pose the skin a second time.
      const geometry = new T.BufferGeometry();
      for (const a of ["position","normal","uv"]) geometry.setAttribute(a,m.geometry.attributes[a]);
      geometry.setIndex(indices);
      const v = new T.Vector3();
      for (const j of indices) {
        v.fromBufferAttribute(geometry.attributes.position,j).applyMatrix4(m.matrixWorld);
        radius = Math.max(radius, v.distanceTo(center));
      }
      const color = m.material, mesh = new T.Mesh(geometry,color);
      mesh.applyMatrix4(m.matrixWorld);
      const label = color.name === "body" ? skin : materialIDs.get(color.name);
      if (!Number.isInteger(label) || label < 1 || label > 255) throw Error("Unknown material");
      // R132 encoding: parts in R, depth in integer mm (256*R + G).
      const data = new T.ShaderMaterial({
        side: color.side,
        uniforms:{tex:{value:color.map}, cutoff:{value:color.alphaTest}, label:{value:label}, depthPass:{value:false}},
        vertexShader:`
          varying vec2 st; varying float d;
          void main(){st=uv; vec4 p=modelViewMatrix*vec4(position,1.); d=-p.z; gl_Position=projectionMatrix*p;}`,
        fragmentShader:`
          uniform sampler2D tex; uniform float cutoff; uniform float label; uniform bool depthPass;
          varying vec2 st; varying float d;
          void main(){
            if(cutoff>0. && texture2D(tex,st).a<cutoff) discard;
            float mm=floor(d*1000.+.5);
            vec3 rgb=depthPass?vec3(floor(mm/256.),mod(mm,256.),0.):vec3(label,0.,0.);
            gl_FragColor=vec4(rgb/255.,1.);
          }`
      });
      surfaces.push({mesh,color,data});
      scene.add(mesh);
    });
    if (!(radius > .01 && radius < .5)) throw Error("Empty or corrupt hand: "+side);
    const span = 2.12*radius;
    for (const [name,dir] of Object.entries(views)) {
      const base = side+"/"+name+"/";
      const camera = new T.OrthographicCamera(-span/2,span/2,span/2,-span/2,.1,8);
      camera.position.copy(center).addScaledVector(dir,4);
      camera.up.copy(up);
      camera.lookAt(center);
      camera.updateMatrixWorld();
      output[base+"camera.json"] = {
        center:center.toArray(), right:up.clone().cross(dir).toArray(), up:up.toArray(),
        eye:camera.position.toArray(), size, span, near:.1, far:8, hand:side, slot:name,
        projection:camera.projectionMatrix.toArray(), view:camera.matrixWorldInverse.toArray()
      };
      for (const pass of ["rgba","parts","depth"]) {
        for (const {mesh,color,data} of surfaces) {
          mesh.material = pass === "rgba" ? color : data;
          data.uniforms.depthPass.value = pass === "depth";
        }
        const target = pass === "rgba" ? beauty : aux;
        renderer.setRenderTarget(target);
        renderer.render(scene,camera);
        renderer.readRenderTargetPixels(target,0,0,size,size,pixels);
        renderer.setRenderTarget(null);
        if (renderer.getContext().isContextLost()) throw Error("WebGL loss");
        for(let r=0; r<size; r++) {
          const start=(size-1-r)*size*4;
          image.data.set(pixels.subarray(start,start+size*4),r*size*4);
        }
        ctx.putImageData(image,0,0);
        output[base+pass+".png"]=canvas.toDataURL().split(",")[1];
      }
    }
  }
  aux.dispose(); beauty.dispose(); renderer.dispose(); renderer.forceContextLoss();
  return output;
}
