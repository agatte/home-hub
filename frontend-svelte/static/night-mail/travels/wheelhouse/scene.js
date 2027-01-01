import { makeCat } from './cat.js'
import { BRIDGE, LANDINGS, MILL, trainX, windowAt, underTrain, strength, names, clamp } from './route.js'

// Keep one renderer per crossing. Shared meshes and lanterns are batched in pack().
// The night chart can also be used without the renderer.
export function makeScene(T, canvas, trip, reduce) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' })
  const scene = new T.Scene(),
    camera = new T.PerspectiveCamera(62, 1, 0.034, 450)
  const { sin, cos, PI, abs, min, max } = Math,
    V = (...a) => new T.Vector3(...a)
  function put(p, o, x = 0, y = 0, z = 0) {
    p.add(o)
    o.position.set(x, y, z)
    return o
  }
  const group = (p, ...xyz) => put(p, new T.Group(), ...xyz)
  let seed = 31038
  function rand() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
    return seed / 4294967296
  }
  const matMap = new Map(),
    materials = (c) => {
      if (typeof c !== 'string') return c
      if (!matMap.has(c))
        matMap.set(
          c,
          c.startsWith('!')
            ? new T.MeshBasicMaterial({ color: c.slice(1) })
            : new T.MeshLambertMaterial({ color: c, flatShading: true })
        )
      return matMap.get(c)
    }
  const cube = new T.BoxGeometry(),
    ball = new T.SphereGeometry(1, 14, 9),
    cyl = new T.CylinderGeometry(1, 1, 1, 16),
    cone = new T.ConeGeometry(1, 1, 8),
    rock = new T.IcosahedronGeometry(1, 1)
  function obj(p, g, c, x, y, z, a = 1, b = 1, d = 1) {
    let m = put(p, new T.Mesh(g, materials(c)), x, y, z)
    m.scale.set(a, b, d)
    return m
  }
  const box = (p, ...a) => obj(p, cube, ...a),
    orb = (p, ...a) => obj(p, ball, ...a)
  function tube(p, c, x, y, z, r, h) {
    return obj(p, cyl, c, x, y, z, r, h, r)
  }
  function rod(p, c, r, x, y, z, u, v, w) {
    let dir = V(u - x, v - y, w - z),
      m = tube(p, c, (x + u) / 2, (y + v) / 2, (z + w) / 2, r, dir.length())
    m.quaternion.setFromUnitVectors(V(0, 1, 0), dir.normalize())
    return m
  }
  function pack(p) {
    const sets = new Map()
    p.updateMatrixWorld(true)
    const inv = p.matrixWorld.clone().invert()
    p.traverse((o) => {
      if (!o.isMesh) return
      let k = o.geometry.uuid + o.material.uuid
      if (!sets.has(k)) sets.set(k, [])
      sets.get(k).push(o)
    })
    for (let set of sets.values()) {
      if (set.length < 3) continue
      let m = new T.InstancedMesh(set[0].geometry, set[0].material, set.length)
      set.forEach((o, i) => {
        m.setMatrixAt(i, new T.Matrix4().multiplyMatrices(inv, o.matrixWorld))
        o.removeFromParent()
      })
      p.add(m)
    }
  }
  const world = group(scene),
    land = group(world),
    boat = group(scene),
    wood = group(boat)
  const iron = '#182438',
    cream = '#f5d69e',
    gold = '#d9924b',
    teak = '#8b4129',
    deep = '#371f2a',
    red = '#b83a2d',
    lamp = '!#ffce76',
    hot = '!#fff6bd',
    ice = '!#84ffe2'
  scene.background = new T.Color('#fc9871')
  scene.fog = new T.FogExp2('#905f7d', 0.0081)
  scene.add(new T.HemisphereLight(0xffeadb, 0x9871a0, 1.36))
  put(scene, new T.DirectionalLight(0xffce94, 2.1), 35, 24, -35)
  put(boat, new T.PointLight(0xffbe70, 6, 6), 0.25, 2.42, 1.65)
  function tex(w, h, draw) {
    let c = document.createElement('canvas')
    c.width = w
    c.height = h
    draw(c.getContext('2d'))
    let t = new T.CanvasTexture(c)
    t.colorSpace = T.SRGBColorSpace
    return t
  }
  const aura = tex(128, 128, (c) => {
    let g = c.createRadialGradient(64, 64, 0, 64, 64, 64)
    g.addColorStop(0, '#fff')
    g.addColorStop(0.18, '#ffffff64')
    g.addColorStop(0.55, '#ffffff18')
    g.addColorStop(1, '#ffffff00')
    c.fillStyle = g
    c.fillRect(0, 0, 128, 128)
  })
  function glow(p, x, y, z, s, col = '#ffb459', alpha = 0.7) {
    const m = new T.SpriteMaterial({
      map: aura,
      color: col,
      opacity: alpha,
      transparent: true,
      depthWrite: false,
      blending: T.AdditiveBlending,
    })
    let a = put(p, new T.Sprite(m), x, y, z)
    a.scale.setScalar(s)
    return a
  }
  function plaque(p, x, y, z, w, h, str, fg = '#ffe2a0', bg = '#182335', fs = 64) {
    let t = tex(512, 128, (c) => {
      c.fillStyle = bg
      c.fillRect(0, 0, 512, 128)
      c.fillStyle = fg
      c.font = 'bold ' + fs + 'px Georgia'
      c.textAlign = 'center'
      c.fillText(str, 256, 65 + fs * 0.32, 466)
      c.strokeStyle = fg
      c.lineWidth = 3
      c.strokeRect(7, 7, 498, 114)
    })
    return obj(p, new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ map: t }), x, y, z)
  }
  const skyTex = tex(3072, 1536, (c) => {
    let g = c.createLinearGradient(0, 0, 0, 1536)
    for (let [u, v] of [
      [0, '#08142e'],
      [0.31, '#102748'],
      [0.395, '#534e80'],
      [0.45, '#c87182'],
      [0.48, '#ffad79'],
      [0.5, '#ffe7a5'],
      [0.6, '#f97a52'],
      [1, '#9fa0c1'],
    ])
      g.addColorStop(u, v)
    c.fillStyle = g
    c.fillRect(0, 0, 4096, 1536)
    for (let i = 0; i < 960; i++) {
      let x = rand() * 4096,
        y = rand() * 680,
        s = rand() ** 4 * 1.9 + 0.45
      c.globalAlpha = rand() * 0.9
      c.fillStyle = '#fff7d9'
      c.beginPath()
      c.arc(x, y, s, 0, 7)
      c.fill()
      if (s > 2) {
        c.fillRect(x - 0.6, y - 5, 1.2, 10)
        c.fillRect(x - 5, y - 0.6, 10, 1.2)
      }
    }
    for (let i = 0; i < 64; i++) {
      let x = rand() * 4096,
        y = 620 + rand() * 127,
        w = 25 + rand() * 200
      c.fillStyle = i % 3 ? '#ffe6b4' : '#ac6c89'
      c.globalAlpha = 0.16
      for (let j = 0; j < 5; j++) {
        c.beginPath()
        c.ellipse(x + rand() * w, y - rand() * 11, 0.2 * w + rand() * 0.4 * w, rand() * 6, 0, 0, 7)
        c.fill()
      }
    }
  })
  const sky = obj(
    world,
    new T.SphereGeometry(353, 64, 48),
    new T.MeshBasicMaterial({ map: skyTex, side: T.BackSide, fog: false }),
    0,
    0,
    0
  )

  const skyBox = group(world)
  skyBox.add(sky)
  const luminaries = trip.stars || []
  for (const star of luminaries) {
    if (star.alt <= 0) continue
    const az = (star.az * PI) / 180,
      alt = (star.alt * PI) / 180
    const u = sin(az) * cos(alt) * 290,
      v = sin(alt) * 290,
      w = -cos(az) * cos(alt) * 290
    const radius = star.bright ? 0.69 : 0.39
    orb(
      skyBox,
      new T.MeshBasicMaterial({ color: star.bright ? '#dbffff' : '#ffe9ba', fog: false }),
      u,
      v,
      w,
      radius,
      radius,
      radius
    )
    if (star.bright) glow(skyBox, u, v, w, 12, '#b0ffff', 0.74).material.fog = false
  }
  const reflection = new T.WebGLRenderTarget(800, 480)
  const water = obj(
    scene,
    new T.PlaneGeometry(620, 620),
    new T.ShaderMaterial({
      uniforms: { mirror: { value: reflection.texture }, t: { value: 0 }, res: { value: new T.Vector2() } },
      vertexShader:
        'varying vec3 w;void main(){w=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}',
      fragmentShader: `uniform sampler2D mirror;uniform float t;uniform vec2 res;varying vec3 w;
float hash(vec2 p){return fract(sin(dot(p,vec2(41.1,289.41)))*9876.5);}
float noise(vec2 p){vec2 a=floor(p),b=fract(p);b=b*b*(3.-2.*b);return mix(mix(hash(a),hash(a+vec2(1,0)),b.x),mix(hash(a+vec2(0,1)),hash(a+vec2(1)),b.x),b.y);}
void main(){vec2 p=w.xz*vec2(.65,5.);float l=length(cameraPosition-w);float n=noise(p+vec2(0.,t*1.2))+.42*noise(p*2.8-vec2(t*.7,t*1.5))-.71;
vec2 uv=gl_FragCoord.xy/res+vec2(.014,.07)*n*min(1.,36./l);
vec3 m=texture2D(mirror,uv).rgb;
gl_FragColor=vec4(mix(vec3(.009,.057,.094),m,.23+.55*smoothstep(0.,26.,l))+vec3(.16,.21,.26)*smoothstep(.48,.69,n),1.);
#include <colorspace_fragment>
}`,
    }),
    0,
    0,
    -91
  )
  water.rotation.x = -PI / 2

  let lastW, lastH
  function resize() {
    const w = canvas.clientWidth || innerWidth,
      h = canvas.clientHeight || innerHeight
    if (w === lastW && h === lastH) return
    lastW = w
    lastH = h
    camera.aspect = w / h
    camera.fov = clamp(74 / camera.aspect ** 0.34, 56, 102)
    camera.updateProjectionMatrix()
    renderer.setPixelRatio(min(1.5, devicePixelRatio, Math.sqrt(1728000 / (w * h))))
    renderer.setSize(w, h, false)
    renderer.getDrawingBufferSize(water.material.uniforms.res.value)
    reflection.setSize(min(880, w), min(540, h))
  }
  const banks = [-1, 1]
  function pine(x, z, y, h) {
    tube(land, deep, x, y + h * 0.25, z, 0.14, h * 0.5)
    for (let j = 0; j < 3; j++)
      obj(
        land,
        cone,
        ['#12273b', '#213747', '#2d4753'][j],
        x,
        y + h * (0.36 + j * 0.22),
        z,
        h * (0.22 - 0.032 * j),
        h * 0.55,
        h * (0.22 - 0.032 * j)
      )
  }
  function house(x, z, y, w, h, rot) {
    let p = group(land, x, y, z)
    p.rotation.y = rot
    box(p, ['#934648', '#84706a', '#354766', '#d48a5e'][Math.floor(rand() * 4)], 0, h / 2, 0, w, h, w * 0.8)
    obj(p, new T.CylinderGeometry(0, w * 0.81, w * 0.44, 4), iron, 0, h + w * 0.22, 0).rotation.y = PI / 4
    box(p, deep, w * 0.23, h + 0.8, 0, 0.48, 1.8, 0.5)
    for (let i = -1; i <= 1; i++)
      for (let j = 1; j < h - 0.1; j += 1.65) {
        let u = i * 0.29 * w
        box(p, deep, u, j, w * 0.402, w * 0.19, 1, 0.12)
        box(p, rand() < 0.63 ? lamp : '#283948', u, j, w * 0.402 + 0.07, w * 0.14, 0.73, 0.035)
        box(p, iron, u, j, w * 0.402 + 0.1, 0.055, 0.8, 0.035)
      }
  }

  for (let i = 0; i < 110; i++) {
    const a = i * 0.387,
      r = 205 + rand() * 42,
      s = 28 + rand() * 32
    obj(
      land,
      rock,
      i % 2 ? '#3f4467' : '#593e60',
      cos(a) * r,
      0,
      sin(a) * r - 104,
      s,
      s * (0.24 + rand() * 0.43),
      s
    )
  }
  for (const sign of banks) {
    box(land, iron, sign * 93, 0, -99, 90, 1.65, 327)
    for (let j = 0; j < 134; j++) {
      const z = -246 + rand() * 300,
        h = rand() * 6 + 4
      obj(land, rock, '#273c4b', sign * (54 + rand() * 10), 0, z, 6, h * 0.62, 7)
      pine(sign * (55 + rand() * 16), z, 1, h + 5 + rand() * 8)
    }
    for (let j = 0; j < 30; j++) {
      const z = 19 - j * 8.36
      if (abs(z - BRIDGE) > 13 && (sign > 0 || abs(z - MILL.z) > 26))
        house(sign * (50.2 + rand() * 3), z, 0.78, 4.9 + rand() * 2, 3.8 + rand() * 4, -sign * 1.26)
    }
    for (let j = 0; j < 47; j++) {
      const z = 18 - j * 5.45
      tube(land, deep, sign * 48, 0.85, z, 0.09, 2.2)
      orb(land, lamp, sign * 48, 2, z, 0.16, 0.24, 0.16)
      if (j % 6 === 0) glow(world, sign * 48, 2, z, 2.3)
    }
    const end = sign > 0 ? 32 : -234
    box(land, iron, 0, 0, end + 17 * sign, 134, 1.8, 36)
    for (let j = -8; j <= 8; j++) {
      house(j * 6.6, end + sign * 4, 0.9, 5.1, 5 + rand() * 10, sign < 0 ? 0 : PI)
      pine(j * 6.6 + 3.1, end + sign * 6, 1, 12 + rand() * 11)
    }
    // Full-width tunnel cuttings occlude both ends of the railway.
    for (let k of banks) {
      box(land, '#262c3f', sign * 69, 5, BRIDGE + k * 2.5, 46, 12, 1)
      for (let j = 0; j < 21; j++)
        pine(sign * (49 + rand() * 23), BRIDGE + k * (3.8 + rand() * 4), 1, 13 + rand() * 10)
    }
    box(land, iron, sign * 69, 11, BRIDGE, 46, 1, 6)
  }
  const bz = BRIDGE
  box(land, iron, 0, 7, bz, 129, 1.1, 3.1)
  box(land, '#d57840', 0, 7.17, bz + 1.59, 98, 0.13, 0.075)
  for (let x of [-45, 0, 45]) {
    box(land, '#394058', x, 3.1, bz, 4.8, 7.5, 5.2)
    for (let y of [0.65, 5.6, 6.35]) box(land, y === 5.6 ? teak : iron, x, y, bz, 5.3, 0.41, 5.42)
    for (let j = -1; j < 2; j++) box(land, '#252d43', x + 1.06 * j, 3, bz + 2.65, 0.76, 4.8, 0.07)
  }
  for (let x = -46; x <= 46; x += 1.52) {
    box(land, deep, x, 7.74, bz + 1.56, 0.065, 0.9, 0.065)
    box(land, lamp, x, 6.96, bz + 1.68, 0.19, 0.13, 0.06)
  }
  box(land, iron, 0, 8.15, bz + 1.56, 94, 0.09, 0.09)
  for (let i of banks)
    for (let z of [bz - 1.43, bz + 1.43]) {
      function rise(j) {
        return 7.53 + 10 * sin((PI * j) / 20)
      }
      for (let j = 0; j < 20; j++) {
        let x = i * 22.5 - 22.5 + j * 2.25,
          n = x + 2.25
        rod(land, '#a84532', 0.32, x, rise(j), z, n, rise(j + 1), z)
        if (j) rod(land, iron, 0.108, x, 7.53, z, x, rise(j), z)
        rod(land, '#783333', 0.09, x, j % 2 ? rise(j) : 7.53, z, n, j % 2 ? 7.53 : rise(j + 1), z)
        if (j % 2 === 1) orb(land, hot, x, rise(j) - 0.45, z + 0.17, 0.13, 0.13, 0.13)
      }
    }
  const train = group(world, 0, 7.95, bz)
  for (let i = 0; i < 5; i++) {
    let x = -i * 7.4
    box(train, red, x, 0.92, 0, 7, 2, 1.87)
    for (let y of [-0.1, 1.92]) box(train, iron, x, y, 0, 7.2, 0.24, 2)
    for (let d of banks) {
      box(train, cream, x, 0.41, d * 0.945, 6.94, 0.13, 0.055)
      for (let j = -3; j < 4; j++) box(train, hot, x + j * 0.93, 1.18, d * 0.949, 0.72, 0.75, 0.06)
      for (let j of [-2.3, 2.3]) tube(train, iron, x + j, -0.11, d * 0.75, 0.37, 0.33).rotation.x = PI / 2
    }
  }
  orb(train, hot, 3.54, 1, 0, 0.21, 0.21, 0.21)
  pack(train)

  function moorings(x, z, turn = 0) {
    const p = group(land, x, 0, z)
    p.rotation.y = turn
    for (let j = 0; j < 22; j++) box(p, j % 2 ? '#8b5240' : '#a06649', 0, 0.91, j * 0.26 - 2.6, 16, 0.34, 0.25)
    for (let a of [-7.4, -2, 2, 7.4])
      for (let b of [-2, 2.4]) {
        tube(p, deep, a, 0.7, b, 0.24, 2.2)
        tube(p, cream, a, 1.67, b, 0.255, 0.21)
        if (abs(a) > 6 && b > 0) {
          tube(p, gold, a, 2.21, b, 0.12, 1)
          orb(p, lamp, a, 2.8, b, 0.25, 0.34, 0.25)
        }
      }
  }
  const landSigns = [],
    lights = []
  const pawInk = '!#8b3f29'
  function pawMark(parent, x, y, z, scale) {
    const g = group(parent, x, y, z)
    g.scale.setScalar(scale)
    g.rotation.z = -0.16
    orb(g, pawInk, 0, -0.11, 0, 0.22, 0.18, 0.008)
    for (const side of [-1, 1]) {
      orb(g, pawInk, side * 0.25, 0.065, 0, 0.072, 0.108, 0.009).rotation.z = -side * 0.49
      orb(g, pawInk, side * 0.094, 0.205, 0, 0.078, 0.117, 0.009).rotation.z = -side * 0.16
    }
    return g
  }
  const seal = pawMark(world, 0, 2.7, -218.853, 1.04)
  const ribbon = group(seal)
  for (const side of [-1, 1]) {
    rod(ribbon, red, 0.023, 0.01, -0.44, 0.02, side * 0.19, -0.69, 0.018)
    obj(ribbon, new T.TorusGeometry(0.088, 0.016, 5, 16), red, side * 0.105, -0.414, 0.02, 1.35, 0.65, 1)
  }
  for (const [index, d] of LANDINGS.entries()) {
    const x = d.x
    moorings(x, -218)
    house(x, -224, 0.88, 10, 7.65, 0)
    box(land, '#25314a', x, 3, -219.8, 8.98, 4.16, 0.4)
    for (let j = -3; j <= 3; j++) {
      box(land, iron, x + j * 1.2, 2.65, -219.3, 1.25, 2.73, 0.24)
      box(land, '#203046', x + j * 1.2, 2.65, -219.1, 0.91, 2.37, 0.1)
      lights.push([box(world, hot, x + j * 1.2, 2.65, -219, 0.91, 2.37, 0.12), index, j])
      box(land, '#322c31', x + j * 1.2, 3.34, -218.93, 0.94, 0.052, 0.06)
    }
    box(land, teak, x, 7.36, -219.54, 7.6, 5.48, 0.5)
    plaque(land, x, 7.36, -219.22, 7.38, 4.86, '◈', '#9ca7a8', '#172e44', 108)
    const p = group(world, x, 7.36, -219.14)
    plaque(p, 0, -0.72, 0.84, 7.36, 3.06, names[index].toUpperCase(), '#ffe7a9', '#142337', 75)
    const shape = group(p, 0, 1.39, 0.92)
    shape.scale.setScalar(0.69)
    if (index === 0) {
      const path = new T.Shape()
      for (let j = 0; j <= 10; j++) {
        const a = (j * PI) / 5,
          r = j % 2 ? 0.66 : 1.55
        if (j === 0) path.moveTo(0, r)
        else path.lineTo(sin(a) * r, cos(a) * r)
      }
      obj(shape, new T.ShapeGeometry(path), hot, 0, 0, 0)
    } else {
      for (let j = 0; j < 3; j++) obj(shape, cone, ice, 0, 1 - j * 0.84, 0, 0.77 + j * 0.36, 1.83, 0.2)
      box(shape, ice, 0, -1.37, 0, 0.4, 0.88, 0.06)
    }
    glow(p, 0, 0, 1, 10, '#ffcf65', 0.44)
    landSigns.push(p)
  }
  function buoy(x, z) {
    tube(land, red, x, 0.25, z, 0.48, 0.63)
    tube(land, cream, x, 0.64, z, 0.28, 0.28)
    tube(land, iron, x, 0.91, z, 0.105, 0.65)
    orb(land, ice, x, 1.31, z, 0.17, 0.17, 0.17)
  }
  for (let sign of banks) {
    for (let z of [-13, -42, -88, -110, -126, -145, -183]) {
      if (z >= -42) buoy(18 * sign - 12, z)
      else if (z === -183) buoy(35 * sign, z)
      else {
        buoy(9 * sign, z)
        buoy(38 * sign, z)
      }
    }
  }
  for (let j = 0; j < 17; j++) {
    const x = (rand() - 0.5) * 10,
      z = -101 + (rand() - 0.5) * 14
    obj(land, rock, '#29414c', x, 0, z, 3, 1.2 + rand(), 3.55)
    pine(x, z, 1.04, rand() * 5 + 4)
  }
  box(land, deep, 0, 2.3, -90.8, 0.23, 5, 0.23)
  plaque(land, 0, 4, -90.62, 7, 1.44, '←   R A I L   →')
  moorings(43, -106, -PI / 2)
  house(46, -106, 1, 9, 4.9, -PI / 2)
  plaque(land, 41.96, 4, -106, 7.5, 1.3, 'BOAT  SHED').rotation.y = -PI / 2
  // The pickup dock and undershot wheel face the channel.
  moorings(-42, -65, PI / 2)
  const mill = group(land, -50, 0, -67)
  mill.rotation.y = PI / 2
  for (let j = -1; j <= 1; j++) {
    const y = 10 + 4 * (j === 0)
    box(mill, j === 0 ? '#9e4736' : '#6e3841', j * 11, y / 2, 0, 11.4, y, 10)
    box(mill, iron, j * 11, y, 0, 11.7, 0.54, 11)
    for (let a = -2; a <= 2; a++)
      for (let b = 0; b < 3; b++) {
        let u = j * 11 + a * 1.95,
          v = 2.2 + b * 3.1
        box(mill, deep, u, v, 5.09, 1.66, 2.39, 0.19)
        box(mill, (a + b) % 4 ? lamp : '#1b2943', u, v, 5.2, 1.39, 1.96, 0.08)
        box(mill, iron, u, v, 5.32, 0.12, 1.98, 0.08)
      }
  }
  for (let j of [-3, 3]) {
    tube(mill, teak, j, 17, 0, 1.34, 24)
    for (let y of [18, 25, 28.85]) tube(mill, cream, j, y, 0, 1.44, 0.74)
  }
  plaque(mill, 0, 12, 5.58, 17, 3.55, 'WEST  MILL', undefined, undefined, 78)
  plaque(mill, -9, 10.45, 5.64, 9.6, 1.78, trip.city.split(',')[0].toUpperCase(), undefined, undefined, 61)
  plaque(land, -40, 8.4, -57, 10, 2.8, 'PAPER  DOCK').rotation.y = 0.44
  tube(land, deep, -40, 4.3, -57, 0.15, 8)
  const paddle = group(world, -42.2, 5.3, -70)
  paddle.rotation.y = PI / 2
  for (let offset of [-0.92, 0.92]) {
    obj(paddle, new T.TorusGeometry(5, 0.25, 6, 48), deep, 0, 0, offset)
    obj(paddle, new T.TorusGeometry(4.75, 0.065, 6, 48), lamp, 0, 0, offset + 0.1)
  }
  for (let j = 0; j < 20; j++) {
    const a = (j * PI) / 10,
      u = sin(a),
      v = cos(a)
    rod(paddle, teak, 0.14, 0, 0, 0, u * 5.1, v * 5.1, 0)
    box(paddle, '#a25437', u * 5.23, v * 5.23, 0, 0.32, 0.65, 2.33).rotation.z = -a
  }
  pack(paddle)
  pack(land)
  // All distances on deck are in metres.
  box(wood, red, 0, -0.43, 0.4, 5.56, 0.98, 10.6)
  for (let i = -14; i < 15; i++)
    box(wood, [teak, '#914933', '#a55538'][Math.abs(i % 3)], i * 0.195, 0.05, 0.4, 0.189, 0.12, 10.65)
  for (let d of banks) {
    box(wood, deep, d * 2.72, 0.26, 0.4, 0.14, 0.4, 10.6)
    for (let k = 0; k < 11; k++) tube(wood, gold, d * 2.7, 0.64, -4.69 + k, 0.029, 0.84)
    for (let h of [0.73, 1.05]) rod(wood, gold, 0.032, d * 2.7, h, -4.69, d * 2.7, h, 5.54)
    for (let z of [-0.64, 3.5]) {
      box(wood, teak, d * 1.98, 1.69, z, 0.14, 3.25, 0.14)
      for (let y of [0.3, 1.12, 3.01]) box(wood, gold, d * 1.98, y, z, 0.17, 0.115, 0.17)
      rod(wood, teak, 0.07, d * 1.98, 2.53, z, d * 1.33, 3.21, z)
    }
    box(wood, '#592826', d * 1.99, 0.49, 1.5, 0.11, 0.85, 4)
    box(wood, teak, d * 1.99, 0.95, 1.5, 0.18, 0.11, 4.2)
    box(wood, teak, d * 1.3, 0.37, 3.9, 1.39, 0.54, 0.56)
    box(wood, '#23656b', d * 1.3, 0.67, 3.9, 1.35, 0.13, 0.58)
    tube(wood, iron, d * 1.82, 0.39, -4.23, 0.16, 0.58)
    tube(wood, d < 0 ? '!#f36550' : ice, d * 1.82, 0.78, -4.23, 0.124, 0.25)
  }
  // The gangplank lines up with the landing even when the boat arrived at an angle.
  const gate = group(boat)
  for (let y of [0.64, 0.92]) {
    for (const side of [-1, 1]) rod(wood, gold, 0.035, side * 2.7, y, -4.71, side * 0.97, y, -4.71)
    rod(gate, gold, 0.035, -0.97, y, -4.71, 0.97, y, -4.71)
  }
  for (let x of [-2.7, -1, 1, 2.7]) tube(wood, deep, x, 0.56, -4.71, 0.04, 0.86)
  const ramp = group(boat)
  for (let j = 0; j <= 20; j++) {
    const z = -4.61 - j * 0.256,
      y = 0.075 + j * 0.016
    box(ramp, j % 2 ? '#a66a43' : '#99542f', 0, y, z, 1.79, 0.129, 0.248).rotation.x = 0.062
    if (j % 5 === 0)
      for (const d of [-1, 1]) {
        tube(ramp, deep, d * 0.867, y + 0.48, z, 0.052, 1.02)
        orb(ramp, lamp, d * 0.867, y + 1.01, z, 0.065, 0.065, 0.065)
      }
  }
  for (let d of [-1, 1]) rod(ramp, gold, 0.033, d * 0.867, 1.02, -4.61, d * 0.867, 1.34, -9.73)
  pack(ramp)

  box(wood, teak, 0, 3.35, 1.25, 4.54, 0.21, 4.96)
  for (let z = -0.9; z < 4; z += 0.48) box(wood, deep, 0, 3.2, z, 4.42, 0.11, 0.11)
  box(wood, deep, 0, 3.16, -0.65, 4.21, 0.33, 0.25)
  box(wood, teak, 0, 0.49, -0.51, 4, 0.92, 0.21)
  box(wood, deep, 0, 0.86, -0.15, 4, 0.12, 1.08)
  box(wood, '#ab5c39', 0, 0.94, -0.15, 4, 0.056, 1.08)
  box(wood, gold, 0, 0.88, 0.398, 4, 0.028, 0.016)
  box(wood, iron, 0, 0.61, 0.31, 0.66, 0.99, 0.56)
  plaque(wood, 0, 0.46, 0.601, 0.46, 0.123, 'M O T H')
  const wheel = group(boat, 0, 0.96, 0.685)
  wheel.rotation.x = -0.22
  for (let [s, r, c] of [
    [0.363, 0.036, '#572324'],
    [0.385, 0.009, gold],
    [0.132, 0.02, gold],
  ])
    obj(wheel, new T.TorusGeometry(s, r, 9, 56), c, 0, 0, 0)
  for (let i = 0; i < 8; i++) {
    let a = (PI * i) / 4,
      u = sin(a),
      v = cos(a)
    rod(wheel, gold, 0.017, 0, 0, 0, u * 0.44, v * 0.44, 0)
    rod(wheel, teak, 0.03, u * 0.43, v * 0.43, 0, u * 0.502, v * 0.502, 0)
    orb(wheel, gold, u * 0.507, v * 0.507, 0, 0.032, 0.032, 0.032)
  }
  for (let [z, r, c] of [
    [0, 0.107, deep],
    [0.052, 0.081, gold],
    [0.084, 0.061, iron],
  ])
    tube(wheel, c, 0, 0, z, r, 0.061).rotation.x = PI / 2
  pack(wheel)
  const throttle = group(boat, 0.586, 0.99, 0.18)
  box(wood, iron, 0.586, 1, 0.13, 0.22, 0.098, 0.42)
  rod(throttle, gold, 0.018, 0, 0, 0, 0, 0.21, 0)
  orb(throttle, red, 0, 0.21, 0, 0.053, 0.056, 0.053)
  const radio = group(wood, -1.17, 0.97, 0.01)
  radio.rotation.y = 0.21
  box(radio, '#4c2320', 0, 0.252, 0, 0.94, 0.5, 0.43)
  box(radio, gold, 0, 0.258, 0.215, 0.887, 0.427, 0.02)
  box(radio, iron, 0, 0.258, 0.227, 0.858, 0.404, 0.02)
  for (let j = -5; j <= 5; j++) box(radio, '#956048', -0.239 + j * 0.03, 0.252, 0.247, 0.014, 0.335, 0.018)
  plaque(radio, 0.182, 0.366, 0.243, 0.42, 0.107, 'NIGHT  MAIL', '#341d1a', '#ffc16a', 54)
  for (let x of [0.06, 0.279]) {
    tube(radio, gold, x, 0.166, 0.251, 0.077, 0.052).rotation.x = PI / 2
    tube(radio, deep, x, 0.166, 0.277, 0.061, 0.046).rotation.x = PI / 2
    box(radio, cream, x, 0.198, 0.302, 0.008, 0.038, 0.008)
  }
  const dot = orb(boat, lamp, -1.13, 1.26, 0.29, 0.042, 0.042, 0.042)
  const gl = glow(boat, -1.13, 1.26, 0.31, 0.48)
  // The padded mail chest beside the rail doubles as a perch.
  box(wood, deep, -1.34, 0.48, -4.03, 0.83, 0.73, 0.78)
  box(wood, teak, -1.34, 0.59, -3.628, 0.81, 0.44, 0.036)
  box(wood, gold, -1.34, 0.69, -3.604, 0.12, 0.17, 0.023)
  box(wood, '#24646c', -1.34, 0.885, -4.03, 0.86, 0.117, 0.8)
  for (const x of [-1.65, -1.03]) box(wood, gold, x, 0.475, -3.601, 0.044, 0.71, 0.034)
  const cat = put(boat, makeCat(T), 1.14, 0.973, 0.024)
  cat.scale.setScalar(1.17)
  let previouslyOnBow = false
  for (let i = 0; i < 3; i++)
    box(wood, i === 0 ? red : cream, 1.64, 0.999 + 0.061 * i, 0, 0.33, 0.059, 0.48).rotation.y = i * 0.1
  const letter = group(boat, -0.57, 0.984, 0.13)
  letter.rotation.y = 0.16
  box(letter, '#ffe6bb', 0, 0, 0, 0.31, 0.013, 0.203)
  for (let d of banks) rod(letter, '#8f5533', 0.003, d * 0.152, 0.008, -0.097, 0, 0.008, 0.033)
  tube(letter, red, 0, 0.012, 0.033, 0.031, 0.01)
  box(wood, deep, 0, 0.5, 5.55, 5.39, 0.7, 0.15)
  box(wood, gold, 0, 0.86, 5.55, 5.39, 0.05, 0.18)

  const shaft = put(boat, new T.PointLight(0xffb147, 0, 5), 0, 2.25, 1.09)
  const souvenir = group(boat, 0.898, 1.004, 0.297)
  souvenir.rotation.y = -0.25
  plaque(souvenir, 0, 0, 0, 0.34, 0.099, 'TWIN BRIDGES', '#531b1e', '#ffb46f', 60).rotation.x = -PI / 2
  souvenir.visible = false
  const cabinLamp = group(boat, -1.26, 2.36, -0.14)
  tube(cabinLamp, iron, 0, 0.56, 0, 0.024, 0.73)
  tube(cabinLamp, lamp, 0, 0, 0, 0.145, 0.31)
  tube(cabinLamp, deep, 0, -0.165, 0, 0.19, 0.042)
  obj(cabinLamp, new T.CylinderGeometry(0.094, 0.227, 0.144, 16), gold, 0, 0.205, 0)
  for (let i of [-1, 1]) rod(cabinLamp, deep, 0.011, i * 0.16, -0.14, 0, i * 0.16, 0.16, 0)
  glow(cabinLamp, 0, 0, 0.12, 1.54, '#ff9f39', 0.86)
  const cabinWarm = put(boat, new T.PointLight(0xffaf47, 1.9, 3.1), -1.25, 2.21, 0.23)
  const stamp = group(boat, 1.087, 0.984, 0.351)
  stamp.rotation.y = -0.12
  box(stamp, cream, 0, 0, 0, 0.36, 0.015, 0.198)
  for (let [u, v, a] of [
    [0, 0.012, 0.03],
    [-0.041, -0.013, 0.012],
    [-0.015, -0.033, 0.012],
    [0.015, -0.033, 0.012],
    [0.041, -0.013, 0.012],
  ])
    tube(stamp, deep, u, 0.01, v, a, 0.003)
  const sheet = group(boat, 0, 1, 0)
  box(sheet, cream, 0, 0, 0, 0.42, 0.022, 0.23)
  plaque(sheet, 0, 0.014, 0, 0.37, 0.119, 'WEST MILL', '#742e20', '#fee5b0', 66).rotation.x = -PI / 2
  // Mount the searchlight beside the gangplank, clear of the walk to shore.
  const beam = group(boat, 1.19, 1.24, -4.48)
  tube(wood, iron, 1.19, 0.65, -4.48, 0.068, 1.16)
  tube(beam, gold, 0, 0, 0, 0.173, 0.38).rotation.x = PI / 2
  tube(beam, iron, 0, 0, -0.12, 0.18, 0.16).rotation.x = PI / 2
  const spot = put(beam, new T.SpotLight(0xffeebc, 0, 106, 0.23, 0.64, 1.05), 0, 0, -0.31)
  spot.target = group(beam, 0, 4, -62)
  const beamShape = obj(
    beam,
    new T.ConeGeometry(8.9, 64, 30, 1, true),
    new T.MeshBasicMaterial({
      color: 0xffecca,
      transparent: true,
      opacity: 0.061,
      side: T.DoubleSide,
      depthWrite: false,
      fog: true,
    }),
    0,
    1.77,
    -32
  )
  beamShape.rotation.x = PI / 2 + 0.056
  const lens = orb(beam, hot, 0, 0, -0.23, 0.167, 0.167, 0.045)
  const warm = glow(beam, 0, 0, -0.22, 2)
  // A small rotating loop above the lamp follows the captain’s gaze.
  const loop = obj(beam, new T.TorusGeometry(0.145, 0.013, 5, 25), gold, 0, 0.32, -0.02)
  const flag = group(boat, 1.68, 1.061, 0.095)
  for (let j = 0; j < 6; j++)
    obj(flag, new T.TorusGeometry(0.096, 0.007, 7, 32), '#dc4427', 0, j * 0.011, 0).rotation.x = PI / 2
  rod(flag, '#eb4825', 0.01, 0, 0.05, 0.08, -0.15, -0.07, 0.21)
  const knob = box(boat, red, -1, 1.34, 0.235, 0.011, 0.084, 0.009)
  const tray = group(boat, -0.75, 0.956, 0.196)
  const strip = box(tray, cream, 0.03, 0.021, 0, 0.215, 0.01, 0.18)
  for (let j = 0; j < 5; j++)
    box(tray, deep, 0.03, 0.029, -0.045 + j * 0.021, 0.12 + 0.049 * rand(), 0.002, 0.006)
  pack(wood)
  // A paper shade with the same paw print that appears on the chosen window.
  const lantern = group(camera)
  const paperColor = '!#ffcd76'
  box(lantern, paperColor, 0, 0, 0, 0.216, 0.291, 0.174)
  for (let d of [-1, 1]) {
    box(lantern, deep, 0, d * 0.144, 0, 0.23, 0.02, 0.187)
    for (let k of [-1, 1]) box(lantern, teak, k * 0.104, 0, d * 0.086, 0.009, 0.284, 0.009)
  }
  const handle = obj(lantern, new T.TorusGeometry(0.09, 0.007, 7, 18, PI), gold, 0, 0.155, 0)
  const thread = group(lantern)
  for (let i = 0; i < 4; i++) box(thread, red, 0, -0.11 + i * 0.006, 0, 0.222, 0.005, 0.18)
  pawMark(lantern, 0, 0.012, 0.089, 0.177)
  const wick = put(lantern, new T.PointLight(0xffb968, 1.67, 3.2), 0, 0, -0.12)
  glow(lantern, 0, 0, 0.09, 0.71, '#ffaf66', 0.37)
  const pinboard = group(boat, -1.71, 1.88, -0.36)
  pinboard.rotation.y = 0.38
  box(pinboard, deep, 0, 0, 0, 0.46, 0.365, 0.024)
  const pinTexture = tex(512, 390, () => {})
  obj(pinboard, new T.PlaneGeometry(0.43, 0.335), new T.MeshBasicMaterial({ map: pinTexture }), 0, 0, 0.014)
  pinboard.visible = false
  function pin(item, image) {
    pinboard.visible = !!item
    const c = pinTexture.image.getContext('2d')
    c.fillStyle = '#ffe8bc'
    c.fillRect(0, 0, 512, 390)
    if (!item) {
      pinTexture.needsUpdate = true
      return
    }
    if (image) c.drawImage(image, 12, 12, 488, 366)
    else {
      c.fillStyle = '#543225'
      c.textAlign = 'center'
      c.font = 'bold 34px Georgia'
      c.fillText('NIGHT WATCH', 256, 54)
      c.font = 'bold 30px Georgia'
      c.fillText(item.title, 256, 115, 455)
      c.font = 'bold 28px monospace'
      c.fillText(item.band, 256, 165, 455)
      const bins = item.bins || [],
        peak = Math.max(1, ...bins),
        step = 450 / Math.max(1, bins.length)
      c.fillStyle = '#2b666a'
      for (let j = 0; j < bins.length; j++) {
        const height = (139 * bins[j]) / peak
        c.fillRect(32 + j * step, 344 - height, Math.max(0.5, step * 0.84), height)
      }
    }
    pinTexture.needsUpdate = true
  }

  const lanterns = []
  for (let i = 0; i < 30; i++) {
    const balloon = group(world)
    tube(balloon, '!#ffba58', 0, 0.17, 0, 0.22, 0.48)
    tube(balloon, hot, 0, -0.08, 0, 0.16, 0.14)
    glow(balloon, 0, 0.14, 0, 2.5, '#ff9233')
    lanterns.push([balloon, rand() * 26 - 13, rand() * 7.5, rand() * 5])
  }
  const foam = group(boat)
  for (let i = 0; i < 22; i++) {
    const s = i % 2 === 0 ? -1 : 1
    const mark = box(
      foam,
      new T.MeshBasicMaterial({ color: '#ade6d7', transparent: true, opacity: 0.31 }),
      s * (2.94 + rand() * 0.58),
      -0.577,
      rand() * 8 - 3,
      0.056,
      0.029,
      0.18 + rand() * 0.74
    )
    mark.rotation.y = s * 0.26
  }
  boat.add(camera)
  camera.position.set(0, 1.74, 2.43)
  let cut = false,
    timer = 0,
    paperAt = -10,
    lastPhase = '',
    previousReflection = -1
  const still = reduce ? 0 : 1
  function render(run, pose, dt) {
    resize()
    const { x, z, head, speed, turn, clock: t, phase } = run
    timer += dt
    if (lastPhase !== phase) {
      if (phase === 'sheet' || phase === 'home') paperAt = timer
      lastPhase = phase
    }
    skyBox.position.set(x, 0, z)
    train.position.x = trainX(run)
    paddle.rotation.z = -t * 0.48
    const boardOpen = phase === 'home'
    const movingPaper = clamp((timer - paperAt) / 1.5, 0, 1)
    sheet.visible = phase === 'sheet' || phase === 'cross'
    sheet.position.set(
      -1.1 + 0.56 * movingPaper,
      1.009 + 0.21 * sin(movingPaper * PI),
      -0.61 + 0.76 * movingPaper
    )
    sheet.rotation.y = 0.28 - movingPaper * 0.2
    stamp.visible = boardOpen || phase === 'stamp'
    const walk = phase === 'pier' && !pose.radio
    gate.visible = !walk && !boardOpen
    ramp.visible = phase === 'pier' || boardOpen
    lantern.visible = walk
    wick.intensity = walk ? 1.67 : 0
    thread.visible = run.shelter
    lantern.position.set(
      min(0.319, camera.aspect * 0.184),
      -0.217 + 0.008 * still * sin(t * 2.1) + pose.bob * 0.53,
      -0.667
    )
    lantern.rotation.z = still * (0.027 * sin(t * 1.5) + pose.bob * 2.2)
    seal.visible = boardOpen
    seal.position.x = LANDINGS[run.mark].x + run.pane * 1.2
    ribbon.visible = run.shelter
    souvenir.visible = run.ticket
    letter.visible = !sheet.visible
    tray.visible = pose.radio || pose.incoming
    tray.scale.z = 0.34 + 0.69 * (pose.incoming ? 0.5 + 0.5 * sin(timer * 2) : 1)
    knob.position.x = -1.173 + run.frequency * 0.004
    dot.material = materials(
      boardOpen
        ? ice
        : phase === 'call' && !pose.radio
          ? sin(t * 5) > 0
            ? hot
            : '#ab4531'
          : pose.radio && strength(run) < 0.87
            ? red
            : hot
    )
    gl.visible = dot.material === materials(hot)
    gl.scale.setScalar(0.42 + (pose.incoming ? 0.18 * sin(t * 21) : 0))
    cabinWarm.intensity = pose.reading ? 4.3 : 1.9
    const timeSince = timer - paperAt
    for (const [p, u, v, w] of lanterns) {
      p.visible = boardOpen && timeSince > v * 0.42
      if (!p.visible) continue
      const a = (timeSince - v * 0.42) % (23 + w)
      p.position.set(
        LANDINGS[run.mark].x + u + 1.45 * sin(a * 0.65 + w),
        1.25 + a * 0.83,
        -216 + w + 1.28 * cos(a * 0.38 + v)
      )
    }
    for (let j = 0; j < 2; j++) landSigns[j].visible = !!(run.seen & (1 << j))
    for (let [m, i, j] of lights) {
      const dist = abs(j - run.pane)
      m.visible =
        i === run.mark &&
        ((boardOpen && timeSince >= 0.29 * dist) || (walk && pose.pz <= -10.22 && j === windowAt(pose.px)))
      m.material = materials(boardOpen ? hot : '!#d88b48')
    }
    const fan = pose.yaw
    flag.visible = run.shelter
    loop.visible = phase === 'cross'
    if (pose.ping) {
      dot.material = materials(hot)
      gl.visible = true
      gl.scale.setScalar(0.65)
    }
    beam.rotation.y = -fan
    beamShape.visible = lens.visible = warm.visible = run.light
    spot.intensity = run.light ? 245 : 0
    if (run.light) spot.target.position.y = 4
    shaft.intensity = underTrain(run) ? 5 + 3 * sin((train.position.x - x) * 6.7) : 0
    shaft.position.x = 1.4 * sin((train.position.x - x) * 0.8)
    wheel.rotation.z = -turn * 1.15
    throttle.rotation.x = -speed * 0.094
    foam.visible = abs(speed) > 1.12
    for (let i = 0; i < foam.children.length; i++)
      foam.children[i].position.z = ((timer * abs(speed) * 0.68 + i * 0.409) % 9) - 3.62
    boat.position.set(x, 0.63 + still * 0.022 * sin(t * 1.27), z)
    boat.rotation.set(
      0.002 * still * sin(t),
      -head,
      still * (-0.004 * sin(t * 1.1) + turn * speed * 0.004),
      'YXZ'
    )
    // Change seats only at the same camera cuts as the walk to and from the bow.
    const atBow = pose.withCat && !pose.radio
    if (atBow) cat.position.set(-1.34, 0.946, -4.03)
    else cat.position.set(1.14, 0.973, 0.024)
    const starwatch = atBow && trip.focus && !run.chart && !boardOpen
    const watching = starwatch ? PI + head - (trip.focus.az * PI) / 180 : 0.48
    const angle = watching - cat.rotation.y
    if (!atBow) cat.rotation.y = -0.42
    else if (!previouslyOnBow || reduce) cat.rotation.y = watching
    else cat.rotation.y += Math.atan2(sin(angle), cos(angle)) * (1 - Math.exp(-dt * 3.6))
    previouslyOnBow = atBow
    const catMode = starwatch ? 'watch' : pose.mode
    const yaw = atBow
      ? starwatch
        ? 0.06
        : clamp((pose.px + 1.34) * 0.26 - 0.34, -0.67, 0.7)
      : catMode === 'watch'
        ? clamp((train.position.x - x) * 0.043, -0.89, 0.89)
        : catMode === 'listen' || catMode === 'point'
          ? -0.68
          : clamp((pose.px - 1.14) * 0.38 + 0.4, -0.7, 0.65)
    cat.userData.tick(t, yaw, catMode)
    const climb = walk ? 0.35 * clamp((-pose.pz - 4.61) / 5.12, 0, 1) : 0
    const target = V(pose.px, 1.74 + climb + pose.bob * still, pose.pz)
    camera.position.lerp(target, cut ? 1 : 1 - Math.exp(-dt * 12))
    cut = false
    camera.rotation.set(pose.pitch, -pose.yaw, 0, 'YXZ')
    water.material.uniforms.t.value = t
    boat.updateMatrixWorld(true)
    // Clip the reflection at the waterline by rendering only the river valley.
    if (previousReflection < 0 || timer - previousReflection > 0.041 || abs(speed) > 0.1 || pose.moving) {
      water.visible = boat.visible = false
      world.scale.y = -1
      renderer.setRenderTarget(reflection)
      renderer.render(scene, camera)
      world.scale.y = 1
      boat.visible = water.visible = true
      previousReflection = timer
    }
    renderer.setRenderTarget(null)
    renderer.render(scene, camera)
  }
  function dispose() {
    const resources = new Set()
    scene.traverse((o) => {
      if (o.geometry) resources.add(o.geometry)
      if (o.isInstancedMesh) resources.add(o)
      if (o.material) {
        for (const m of [].concat(o.material)) {
          if (m.map) resources.add(m.map)
          resources.add(m)
        }
      }
    })
    for (const m of matMap.values()) resources.add(m)
    for (const resource of resources) resource.dispose()
    reflection.dispose()
    renderer.dispose()
  }
  return {
    render,
    dispose,
    pin,
    cut: () => {
      cut = true
    },
  }
}
