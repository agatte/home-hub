// A single ray per output pixel through the fixed-pitch bedroom panorama.
// Layer files contain sqrt(linear radiance / peak). Apply lamp colors before
// the shared display transform so spill, shadows and reflections add together.
const layers = ['Room', 'Screen', 'Hearth', 'Shade', 'Glass', 'GradientLow', 'GradientHigh']
// Angular extents in the two display planes, normalized by perpendicular depth.
const projector = [-0.02524534, -0.17067274, -0.77193856, -0.59059878]
const monitor = [0.25602220, -0.35534115, 0.06778913, -0.46112372]

export function projectorCorners({ yaw, shift, lens }, width, height) {
  const a = yaw * Math.PI / 180
  const p = Math.PI / 20
  const [left, top, right, bottom] = projector
  const corners = []
  for (const [y, z] of [[left, top], [right, top], [right, bottom], [left, bottom]]) {
    const forward = Math.cos(a) + Math.sin(a) * y
    const depth = Math.cos(p) * forward - Math.sin(p) * z
    if (depth <= 0) return null
    const scale = width * lens / (36 * depth)
    corners.push(width / 2 + scale * (Math.sin(a) - Math.cos(a) * y),
      height / 2 + width * shift - scale * (Math.cos(p) * z + Math.sin(p) * forward))
  }
  return corners
}

const vertex = `#version 300 es
void main() {
  vec2 corner = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  gl_Position = vec4(corner * 2.0 - 1.0, 0.0, 1.0);
}`

const fragment = `#version 300 es
precision highp float;
uniform vec2 size;
uniform vec3 camera;
uniform vec3 original;
uniform highp sampler2D displayFrame;
uniform int overlay;
uniform vec4 bounds;
uniform highp sampler3D displayCube;
${layers.map(key => 'uniform highp sampler2D map' + key + '; uniform vec3 gain' + key + ';').join('\n')}
out vec4 pixel;

vec3 decodeLight(vec3 value, vec3 gain) {
  return value * value * gain;
}

void main() {
  // Lower-left framebuffer origin, top-left panorama. Sensor width is 36 mm.
  vec2 ray = ((gl_FragCoord.xy - size * 0.5) / size.x + vec2(0.0, camera.y)) * (36.0 / camera.z);
  float pitch = radians(9.0);
  float forward = cos(pitch) + ray.y * sin(pitch);
  float up = ray.y * cos(pitch) - sin(pitch);
  float longitude = degrees(atan(ray.x, forward));
  float latitude = degrees(atan(up, length(vec2(ray.x, forward))));
  vec2 uv = vec2((23.0 + longitude - camera.x) / 136.0, (29.0 - latitude) / 78.0);

  vec3 light = vec3(0.0);
  ${layers.map(key => 'light += decodeLight(texture(map' + key + ', uv).rgb, gain' + key + ');').join('\n  ')}
  vec3 index = min(4.5 * log2(1.0 + light * 1024.0), vec3(63.0));
  pixel = vec4(texture(displayCube, (index + 0.5) / 64.0).rgb, 1.0);
  if (overlay == 0) return;

  // Reproject just the display surface. The original movie was rendered
  // from the same eye, with a different field of view and heading.
  float a = radians(camera.x);
  vec2 world = mat2(cos(a), sin(a), sin(a), -cos(a)) * vec2(forward, ray.x);
  float plane = overlay == 1 ? -world.y : world.x;
  if (plane <= 0.0) return;
  vec2 hit = vec2(overlay == 1 ? world.x : world.y, up) / plane;
  if (any(greaterThan(hit, bounds.xy)) || any(lessThan(hit, bounds.zw))) return;

  float b = radians(original.x);
  float along = dot(world, vec2(cos(b), sin(b)));
  float depth = cos(pitch) * along - sin(pitch) * up;
  if (depth <= 0.0) return;
  vec2 xy = vec2(dot(world, vec2(sin(b), -cos(b))), -cos(pitch) * up - sin(pitch) * along);
  vec2 frame = 0.5 + (xy * (original.z / (36.0 * depth)) + vec2(0.0, original.y)) * size.x / size;
  if (all(greaterThanEqual(frame, vec2(0.0))) && all(lessThanEqual(frame, vec2(1.0)))) {
    pixel = vec4(texture(displayFrame, frame).rgb, 1.0);
  }
}`

function shader(gl, program, type, source) {
  const part = gl.createShader(type)
  if (!part) throw new Error('Cannot allocate panorama shader')
  try {
    gl.shaderSource(part, source)
    gl.compileShader(part)
    if (!gl.getShaderParameter(part, gl.COMPILE_STATUS)) throw new Error('Panorama shader unavailable')
    gl.attachShader(program, part)
  } finally {
    gl.deleteShader(part)
  }
}

// This renderer exclusively owns a detached canvas. Copy the frame immediately
// after draw. Source bitmaps remain owned by the caller and can close on upload.
export function createPanorama(canvas, images, peaks, lut) {
  if (!(lut instanceof Uint8Array) || lut.length !== 64 ** 3 * 3 ||
      layers.some(key => images[key]?.width !== 2720 || images[key]?.height !== 1560 ||
        !Number.isFinite(peaks[key]) || peaks[key] <= 0)) {
    throw new Error('Invalid panorama assets')
  }
  const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, depth: false })
  if (!gl || gl.getParameter(gl.MAX_TEXTURE_SIZE) < 2720) throw new Error('Panorama requires WebGL2')
  const program = gl.createProgram()
  if (!program) throw new Error('Cannot allocate panorama program')
  /** @type {WebGLTexture[]} */
  const textures = []
  let closed = false

  function close() {
    if (closed) return
    closed = true
    gl.clearColor(0, 0, 0, 1)
    gl.clear(gl.COLOR_BUFFER_BIT)
    for (const texture of textures) gl.deleteTexture(texture)
    gl.useProgram(null)
    gl.deleteProgram(program)
  }

  function texture(target, name) {
    const handle = gl.createTexture()
    if (!handle) throw new Error('Cannot allocate panorama texture')
    const unit = textures.length
    textures.push(handle)
    gl.activeTexture(gl.TEXTURE0 + unit)
    gl.bindTexture(target, handle)
    gl.texParameteri(target, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
    gl.texParameteri(target, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
    gl.texParameteri(target, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
    gl.texParameteri(target, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
    gl.uniform1i(gl.getUniformLocation(program, name), unit)
  }

  try {
    shader(gl, program, gl.VERTEX_SHADER, vertex)
    shader(gl, program, gl.FRAGMENT_SHADER, fragment)
    gl.linkProgram(program)
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error('Cannot link panorama program')
    gl.useProgram(program)
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE)
    const gains = layers.map(key => {
      texture(gl.TEXTURE_2D, 'map' + key)
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB8, gl.RGB, gl.UNSIGNED_BYTE, images[key])
      return gl.getUniformLocation(program, 'gain' + key)
    })
    texture(gl.TEXTURE_3D, 'displayCube')
    gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_WRAP_R, gl.CLAMP_TO_EDGE)
    gl.texImage3D(gl.TEXTURE_3D, 0, gl.RGB8, 64, 64, 64, 0, gl.RGB, gl.UNSIGNED_BYTE, lut)
    texture(gl.TEXTURE_2D, 'displayFrame')
    // Keep the optional sampler complete even when there is no movie frame.
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, null)
    const overlay = gl.getUniformLocation(program, 'overlay')
    const bounds = gl.getUniformLocation(program, 'bounds')
    const original = gl.getUniformLocation(program, 'original')
    if (gl.getError() !== gl.NO_ERROR || gl.isContextLost()) throw new Error('Cannot upload panorama')
    const camera = gl.getUniformLocation(program, 'camera')
    const size = gl.getUniformLocation(program, 'size')

    function draw(pose, { shade, glass, low, high }, frame = /** @type {any} */ (null)) {
      const { yaw, shift, lens, desk, cinema } = pose
      if (closed || gl.isContextLost()) throw new Error('Panorama unavailable')
      const mode = pose.overlay === 'desk' ? 1 : pose.overlay === 'cinema' ? 2 : 0
      if (mode && frame && pose.original) {
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, frame)
        gl.uniform3f(original, pose.original.yaw, pose.original.shift, pose.original.lens)
        gl.uniform4fv(bounds, mode === 1 ? monitor : projector)
        gl.uniform1i(overlay, mode)
      } else gl.uniform1i(overlay, 0)
      gl.viewport(0, 0, canvas.width, canvas.height)
      gl.uniform2f(size, canvas.width, canvas.height)
      gl.uniform3f(camera, yaw, shift, lens)
      const values = [1, desk, cinema, shade, glass, low, high]
      layers.forEach((key, i) => {
        const color = values[i]
        const peak = peaks[key]
        if (typeof color === 'number') {
          const level = peak * color
          gl.uniform3f(gains[i], level, level, level)
        } else {
          gl.uniform3f(gains[i], peak * color[0], peak * color[1], peak * color[2])
        }
      })
      gl.drawArrays(gl.TRIANGLES, 0, 3)
    }
    return { draw, close }
  } catch (error) {
    close()
    throw error
  }
}
