// Local metres, deck at y = 0. The seated companion faces +Z.
export function makeCat(T) {
  const cat = new T.Group()
  cat.name = 'companion'
  const mats = new Map()
  const fur = 0x736a65,
    light = 0xa09485,
    soot = 0x39323a,
    cream = 0xffe8bc,
    ink = 0x201a26
  const sphere = new T.SphereGeometry(1, 18, 13)
  function group(parent, x, y, z) {
    const obj = new T.Group()
    obj.position.set(x, y, z)
    parent.add(obj)
    return obj
  }
  function mesh(parent, geo, color) {
    if (!mats.has(color)) {
      const glow = color === 0xfff9ef ? 1 : color === 0xc8bf64 || color === 0x219dec ? 0.26 : 0.065
      mats.set(
        color,
        new T.MeshStandardMaterial({
          color,
          roughness: color === ink ? 0.4 : 0.84,
          emissive: color,
          emissiveIntensity: glow,
          side: T.DoubleSide,
        })
      )
    }
    const o = new T.Mesh(geo, mats.get(color))
    parent.add(o)
    return o
  }
  function ell(parent, c, x, y, z, rx, ry, rz, tilt = 0) {
    const o = mesh(parent, sphere, c)
    o.position.set(x, y, z)
    o.scale.set(rx, ry, rz)
    o.rotation.z = tilt
    return o
  }
  function path(parent, c, r, pts) {
    const curve = new T.CatmullRomCurve3(pts.map((a) => new T.Vector3(...a)))
    return mesh(parent, new T.TubeGeometry(curve, pts.length * 3, r, 6), c)
  }
  function poly(parent, c, coords) {
    const g = new T.BufferGeometry()
    g.setAttribute('position', new T.Float32BufferAttribute(coords.flat(2), 3))
    g.computeVertexNormals()
    return mesh(parent, g, c)
  }
  const chest = group(cat, 0, 0.193, -0.018)
  const hips = group(cat, 0, 0, 0)
  ell(hips, fur, 0, 0.145, -0.046, 0.128, 0.143, 0.151)
  ell(chest, fur, 0, 0.058, 0.018, 0.115, 0.158, 0.104).rotation.x = 0.16
  ell(chest, cream, 0, 0.047, 0.084, 0.078, 0.132, 0.052)
  const head = group(cat, 0, 0.417, 0.039)
  ell(head, fur, 0, 0.011, -0.006, 0.151, 0.133, 0.122)
  ell(head, light, 0, -0.03, 0.019, 0.15, 0.097, 0.109)
  ell(head, cream, 0, -0.083, 0.07, 0.081, 0.046, 0.065)
  head.rotation.order = 'YXZ'
  const eyes = [],
    ears = [],
    legs = []
  for (const s of [-1, 1]) {
    ell(hips, fur, s * 0.091, 0.11, -0.034, 0.069, 0.102, 0.117, -s * 0.09)
    ell(cat, light, s * 0.111, 0.031, 0.012, 0.048, 0.031, 0.083)
    const leg = group(cat, 0, 0, 0)
    const paw = group(cat, s * 0.047, 0.033, 0.106)
    legs.push({ s, leg, paw })
    ell(leg, light, 0, 0.084, 0, 0.043, 0.101, 0.044)
    ell(paw, cream, 0, 0, 0, 0.047, 0.033, 0.064)
    for (const dx of [-0.013, 0.013]) {
      path(paw, light, 0.0015, [
        [dx, -0.009, 0.061],
        [dx, 0.003, 0.06],
        [dx, 0.013, 0.056],
      ])
    }
    for (let i = 0; i < 2; i++) {
      const h = 0.052 + i * 0.037
      path(leg, soot, 0.006, [
        [s * 0.041, h, 0.004],
        [s * 0.028, h - 0.007, 0.034],
        [0, h - 0.012, 0.043],
      ])
      path(hips, soot, 0.008, [
        [s * 0.145, 0.151 - i * 0.043, 0.027],
        [s * 0.157, 0.145 - i * 0.043, -0.044],
        [s * 0.142, 0.128 - i * 0.043, -0.093],
      ])
    }
    const ear = group(head, s * 0.098, 0.076, -0.008)
    ears.push(ear)
    const a = [-0.065 * s, 0.018, 0.05],
      b = [0.044 * s, -0.047, 0.03],
      tip = [0.05 * s, 0.126, -0.014],
      back = [-0.004 * s, -0.008, -0.068]
    poly(ear, fur, [
      [a, b, tip],
      [a, tip, back],
      [back, tip, b],
      [back, a, b],
    ])
    poly(ear, 0xcb8e81, [
      [
        [-0.041 * s, 0.025, 0.05],
        [0.033 * s, -0.022, 0.039],
        [0.042 * s, 0.099, 0.003],
      ],
    ])
    path(ear, light, 0.005, [a, [0.004 * s, 0.091, 0.016], tip])
    path(ear, soot, 0.004, [b, [0.055 * s, 0.042, 0.004], tip])
    // The three tabby marks fall from the crown onto the forehead.
    path(head, soot, 0.008, [
      [s * 0.052, 0.122, -0.045],
      [s * 0.047, 0.134, 0.006],
      [s * 0.036, 0.104, 0.079],
      [s * 0.022, 0.064, 0.105],
    ])
    path(head, cream, 0.005, [
      [s * 0.038, 0.054, 0.105],
      [s * 0.06, 0.064, 0.092],
      [s * 0.081, 0.062, 0.079],
    ])
    for (let j = 0; j < 2; j++) {
      const y = -0.018 - j * 0.023
      path(head, soot, 0.005, [
        [s * 0.145, y, 0.046],
        [s * 0.134, y - 0.009, 0.071],
        [s * 0.108, y - 0.021, 0.095],
      ])
    }
    const eye = group(head, s * 0.064, 0.006, 0.104)
    eye.rotation.y = s * 0.32
    eye.rotation.z = s * 0.09
    const lid = path(head, ink, 0.0035, [
      [s * 0.027, 0.005, 0.125],
      [s * 0.064, 0.013, 0.118],
      [s * 0.099, 0.011, 0.098],
    ])
    lid.visible = false
    eyes.push({ eye, lid })
    ell(eye, ink, 0, 0, 0, 0.044, 0.047, 0.018)
    ell(eye, 0xc8bf64, 0, -0.002, 0.005, 0.04, 0.041, 0.018)
    ell(eye, ink, -s * 0.003, 0.003, 0.014, 0.024, 0.037, 0.014)
    ell(eye, 0xfff9ef, -0.011, 0.019, 0.027, 0.008, 0.009, 0.004)
    ell(eye, 0xfff9ef, 0.014, -0.01, 0.026, 0.003, 0.003, 0.002)
    ell(head, cream, s * 0.032, -0.055, 0.116, 0.044, 0.034, 0.035)
    for (let j = 0; j < 3; j++) {
      path(head, 0xf8e4c0, 0.0012, [
        [s * 0.049, -0.054 - j * 0.008, 0.146],
        [s * 0.111, -0.05 - j * 0.014, 0.15],
        [s * 0.178, -0.039 - j * 0.025, 0.122],
      ])
    }
    path(head, ink, 0.002, [
      [0, -0.061, 0.149],
      [s * 0.009, -0.07, 0.148],
      [s * 0.025, -0.072, 0.148],
      [s * 0.036, -0.067, 0.149],
    ])
    // Folded silk bow at the collar.
    const bow = group(chest, 0, 0.093, 0.158)
    bow.rotation.z = s * 0.06
    ell(bow, 0x145c9a, s * 0.039, 0, 0, 0.038, 0.033, 0.013)
    const p = [s * 0.012, 0, 0.016],
      lt = [s * 0.063, 0.031, 0.011],
      lb = [s * 0.063, -0.031, 0.011],
      mid = [s * 0.067, 0, 0.02]
    poly(bow, 0x219dec, [
      [p, lt, mid],
      [mid, lb, p],
    ])
    path(bow, 0x75c8fb, 0.002, [[s * 0.011, 0.005, 0.016], [s * 0.045, 0.026, 0.017], lt])
  }
  path(head, soot, 0.009, [
    [0, 0.127, -0.055],
    [0, 0.144, 0.012],
    [0, 0.108, 0.079],
    [0, 0.077, 0.102],
  ])
  ell(head, ink, 0, -0.041, 0.146, 0.021, 0.012, 0.012)
  poly(head, 0xe9a295, [
    [
      [-0.018, -0.036, 0.158],
      [0.018, -0.036, 0.158],
      [0, -0.055, 0.158],
    ],
  ])
  path(head, ink, 0.002, [
    [0, -0.052, 0.153],
    [0, -0.06, 0.149],
  ])
  ell(chest, 0x219dec, 0, 0.093, 0.174, 0.02, 0.023, 0.018)
  ell(chest, 0xfce099, 0, 0.091, 0.189, 0.008, 0.008, 0.005)
  const tail = group(cat, 0, 0.027, 0)
  const spline = new T.CatmullRomCurve3(
    [
      [0.054, 0.063, -0.133],
      [0.155, 0.018, -0.098],
      [0.176, 0.004, 0.018],
      [0.148, 0.001, 0.131],
      [0.071, 0.003, 0.187],
      [-0.073, 0.005, 0.183],
      [-0.119, 0.023, 0.156],
    ].map((p) => new T.Vector3(...p))
  )
  const tube = new T.TubeGeometry(spline, 60, 0.025, 10)
  const colors = []
  for (let i = 0; i <= 60; i++) {
    const c = new T.Color(i > 55 ? soot : i % 8 < 3 ? soot : fur)
    for (let j = 0; j <= 10; j++) colors.push(c.r, c.g, c.b)
  }
  tube.setAttribute('color', new T.Float32BufferAttribute(colors, 3))
  // Lift just the free end of the tail. The coil stays planted on the deck.
  const raised = tube.attributes.position.clone()
  for (let i = 0; i < raised.count; i++) {
    const lift = T.MathUtils.smoothstep(tube.attributes.uv.getX(i), 0.72, 1)
    raised.setY(i, raised.getY(i) + 0.067 * lift)
    raised.setZ(i, raised.getZ(i) + 0.024 * lift)
  }
  tube.morphAttributes.position = [raised]
  const curl = new T.Mesh(tube, new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.94 }))
  tail.add(curl)
  const tip = ell(tail, soot, -0.119, 0.023, 0.156, 0.025, 0.025, 0.025)

  // Pin paws to the deck and aim the forelegs from each wrist to its shoulder.
  const axis = new T.Vector3(0, 1, 0)
  const offset = new T.Vector3()
  function moveLegs(t, pet, reach, point, nap) {
    chest.updateMatrix()
    for (const { s, leg, paw } of legs) {
      const knead = pet * Math.max(0, s * Math.sin(5.7 * t)) ** 2
      const forward = s > 0 ? reach : 0
      const arc = 4 * forward * (1 - forward)
      const lift = 0.046 * knead + 0.102 * arc + (s > 0 ? 0.137 * point * (1 - nap) : 0)
      paw.position.set(
        s * 0.047 + 0.028 * forward,
        0.033 + lift,
        0.106 + 0.164 * T.MathUtils.smoothstep(forward, 0.1, 0.9)
      )
      paw.rotation.x = -0.2 * knead - 0.32 * arc
      leg.position.copy(paw.position)
      leg.position.y += 0.012
      leg.position.z -= 0.016
      offset
        .set(s * 0.058, 0.019, 0.078)
        .applyMatrix4(chest.matrix)
        .sub(leg.position)
      leg.scale.y = offset.length() / 0.168
      leg.quaternion.setFromUnitVectors(axis, offset.normalize())
    }
  }

  // Paw centre in cat space. At delivery it rests above (.075, 0, .270).
  cat.userData.paw = legs[1].paw
  const pose = { listen: 0, pet: 0, point: 0, nap: 0, watch: 0, deliver: 0 }
  const from = { ...pose }
  const modes = Object.keys(pose)
  let last,
    active,
    start,
    duration,
    yaw = 0
  cat.userData.tick = (t, look = 0, mode = 'idle') => {
    // Crossfade even if an interaction interrupts a gesture midway.
    if (last === undefined || t < last) {
      active = mode
      start = t - 1
      duration = 1
      yaw = T.MathUtils.clamp(look, -0.91, 0.91)
    } else if (active !== mode) {
      Object.assign(from, pose)
      duration = mode === 'nap' || active === 'nap' ? 1 : 0.56
      active = mode
      start = t
    }
    const mix = T.MathUtils.smoothstep(t - start, 0, duration)
    for (const key of modes) pose[key] = T.MathUtils.lerp(from[key], Number(mode === key), mix)
    const dt = T.MathUtils.clamp(t - (last ?? t), 0, 0.2)
    last = t
    yaw += (T.MathUtils.clamp(look, -0.91, 0.91) - yaw) * (1 - Math.exp(-6 * dt))
    const { listen, pet, point, nap, watch, deliver } = pose
    const reach = point + deliver
    const breath = Math.sin(2.6 * t)
    const rub = pet * Math.sin(5.7 * t)
    const sway = Math.sin(1.6 * t)
    const lean = 0.041 * reach + 0.019 * listen
    hips.scale.y = 1 - 0.26 * nap
    chest.position.set(0.008 * rub, 0.193 - 0.083 * nap - 0.022 * deliver + 0.014 * watch, -0.018 + lean)
    chest.scale.y = 1 + 0.014 * breath - 0.16 * nap
    chest.rotation.x = 0.39 * nap + 0.18 * reach + 0.08 * listen - 0.071 * watch
    moveLegs(t, pet, reach, point, nap)

    // Listen with one ear forward, follow a landmark overhead, or nose the mail.
    head.position.set(
      0.021 * rub + 0.018 * reach - 0.012 * nap,
      0.417 + 0.003 * breath - 0.202 * nap - 0.04 * deliver + 0.019 * watch - 0.014 * pet,
      0.039 + lean + 0.091 * nap + 0.018 * reach
    )
    const gaze = yaw + 0.032 * sway + 0.091 * watch * Math.sin(0.97 * t)
    head.rotation.y = T.MathUtils.clamp(gaze, -0.91, 0.91) * (1 - 0.94 * nap - 0.48 * pet - 0.66 * deliver)
    head.rotation.x =
      -0.094 +
      0.022 * Math.cos(1.8 * t) +
      0.404 * nap -
      0.22 * watch +
      0.47 * deliver -
      0.15 * pet +
      0.06 * rub +
      0.14 * point
    head.rotation.z =
      0.038 * Math.sin(0.86 * t) + 0.07 * yaw - 0.25 * listen + 0.15 * rub + 0.15 * nap - 0.095 * deliver

    const blink = T.MathUtils.smoothstep(Math.abs(((t + 0.9) % 5.3) - 2.65), 0, 0.145)
    const open = blink * (1 - nap - 0.84 * pet + 0.1 * rub)
    for (const { eye, lid } of eyes) {
      eye.visible = open > 0.11
      lid.visible = !eye.visible
      eye.scale.y = 0.042 + 0.958 * open
    }
    for (let i = 0; i < ears.length; i++) {
      const side = i * 2 - 1
      const twitch = Math.max(0, Math.cos(t * 1.4 - i * 0.27)) ** 24
      ears[i].rotation.z =
        side * (0.17 * listen + 0.12 * watch - 0.26 * nap - 0.17 * pet - 0.18 * twitch * (1 - nap))
      ears[i].rotation.x = 0.31 * listen * (1 - i) - 0.17 * nap + 0.09 * rub
    }
    const flick =
      (0.14 + 0.12 * sway) * (1 - nap) + pet * (0.44 + 0.24 * Math.sin(4.2 * t)) + 0.37 * listen + 0.31 * point
    curl.morphTargetInfluences[0] = flick
    tip.position.set(-0.119, 0.023 + 0.067 * flick, 0.156 + 0.024 * flick)
  }
  moveLegs(0, 0, 0, 0, 0)
  return cat
}
