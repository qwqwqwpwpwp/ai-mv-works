const TAU = 2 * Math.PI;
const clamp = (x, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x));
const mix = (a, b, u) => a + (b - a) * u;
const smooth = u => u * u * (3 - 2 * u);
const cubicOut = u => 1 - (1 - u) ** 3;
const progress = (t, a, b) => b > a ? clamp((t - a) / (b - a)) : Number(t >= b);
const finite = (value, fallback) => Number.isFinite(value) ? value : fallback;

function defaults(input, fields) {
  return Object.fromEntries(Object.entries(fields).map(([key, fallback]) => {
    const value = input?.[key];
    if (Array.isArray(fallback)) {
      return [key, fallback.map((component, i) => finite(value?.[i], component))];
    }
    return [key, typeof fallback === "number" ? finite(value, fallback) : value ?? fallback];
  }));
}

function mulberry32(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let x = Math.imul(state ^ (state >>> 15), state | 1);
    x ^= x + Math.imul(x ^ (x >>> 7), x | 61);
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

const header = `#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
`;

const fullscreen = `${header}
out vec2 vUV;
void main() {
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  vUV = vec2(p.x, 1.0 - p.y);
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`;

const fragment = `${header}
in vec2 vUV;
out vec4 outColor;

vec2 framebufferUV(vec2 uv) {
  return vec2(uv.x, 1.0 - uv.y);
}

vec4 frameSample(sampler2D image, vec2 uv) {
  return texture(image, framebufferUV(uv));
}
`;

const noise = `
uint scramble(uint x) {
  x = (x ^ (x >> 16u)) * 0x7feb352du;
  x = (x ^ (x >> 15u)) * 0x846ca68bu;
  return x ^ (x >> 16u);
}

float hash01(ivec2 p, uint seed) {
  uint bits = scramble(uint(p.x) * 0x9e3779b9u ^ uint(p.y) * 0x85ebca6bu ^ seed);
  return float(bits >> 8u) / 16777216.0;
}

float valueNoise1(float x, uint seed) {
  int i = int(floor(x));
  float f = fract(x);
  return mix(hash01(ivec2(i, 0), seed), hash01(ivec2(i + 1, 0), seed),
             f * f * (3.0 - 2.0 * f));
}

float valueNoise2(vec2 p, uint seed) {
  ivec2 i = ivec2(floor(p));
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  float a = mix(hash01(i, seed), hash01(i + ivec2(1, 0), seed), f.x);
  float b = mix(hash01(i + ivec2(0, 1), seed), hash01(i + ivec2(1, 1), seed), f.x);
  return mix(a, b, f.y);
}

float fbm(vec2 p, uint seed) {
  float sum = 0.0;
  float weight = 0.5;
  mat2 transform = mat2(1.6, 1.2, -1.2, 1.6);
  for (int i = 0; i < 4; ++i) {
    sum += weight * valueNoise2(p, seed + uint(i) * 83u);
    p = transform * p + vec2(11.7, 3.1);
    weight *= 0.5;
  }
  return sum / 0.9375;
}
`;

function sceneShader(maxExclusions) {
  return `${fragment}${noise}
uniform sampler2D uStill;
uniform vec2 uOrigin, uSpan, uSize;
uniform float uAspect, uK, uTime, uExposure;
uniform uint uSeed;
uniform vec2 uFlickerPos, uHairRoot, uHairDir;
uniform vec3 uFlicker;
uniform vec4 uHairBox, uBakedTrail;
uniform float uHairAmp, uHairFreq;
uniform float uS02, uChroma;
uniform vec2 uChromaCenter;
uniform int uExcludeCount;
uniform vec3 uExclude[${maxExclusions}];

float redKey(vec3 c) {
  float hi = max(c.r, max(c.g, c.b));
  float lo = min(c.r, min(c.g, c.b));
  float delta = max(hi - lo, 0.00001);
  float hue;
  if (hi == c.r) hue = (c.g - c.b) / delta;
  else if (hi == c.g) hue = 2.0 + (c.b - c.r) / delta;
  else hue = 4.0 + (c.r - c.g) / delta;
  hue = fract(hue / 6.0);
  float red = 1.0 - smoothstep(0.085, 0.115, hue) + smoothstep(0.915, 0.945, hue);
  return red * smoothstep(0.37, 0.43, delta / max(hi, 0.00001))
             * smoothstep(0.12, 0.18, hi);
}

vec2 hairOffset(vec2 uv, vec2 dx, vec2 dy) {
  if (uHairAmp == 0.0) return vec2(0.0);
  vec2 inside = smoothstep(uHairBox.xy - 0.02, uHairBox.xy + 0.02, uv)
              * (1.0 - smoothstep(uHairBox.zw - 0.02, uHairBox.zw + 0.02, uv));
  float mask = inside.x * inside.y;
  if (mask <= 0.0) return vec2(0.0);

  for (int i = 0; i < uExcludeCount; ++i) {
    vec3 circle = uExclude[i];
    mask *= smoothstep(circle.z * 0.8, circle.z * 1.2, distance(uv, circle.xy));
  }
  if (mask <= 0.0) return vec2(0.0);

  vec2 radius = 3.0 * uK * uSpan / uSize;
  float keyed = redKey(textureGrad(uStill, uv, dx, dy).rgb);
  for (int i = 0; i < 8; ++i) {
    float a = float(i) * 0.7853981634;
    vec2 tap = uv + radius * vec2(cos(a), sin(a));
    keyed += redKey(textureGrad(uStill, tap, dx, dy).rgb);
  }
  vec2 p = uv * 3.0 + vec2(0.0, uTime * uHairFreq);
  float along = 2.0 * fbm(p, uSeed) - 1.0;
  float across = 2.0 * fbm(p + vec2(23.2, 7.8), uSeed ^ 0xb59du) - 1.0;
  vec2 perpendicular = vec2(-uHairDir.y, uHairDir.x);
  float tip = smoothstep(0.0, 0.35, distance(uv, uHairRoot));
  return uHairAmp * mask * (keyed / 9.0) * tip
       * (uHairDir * along + 0.23 * perpendicular * across);
}

void main() {
  vec2 uv = uOrigin + vUV * uSpan;
  vec2 dx = dFdx(uv);
  vec2 dy = dFdy(uv);
  vec2 sampleUV = uv - hairOffset(uv, dx, dy);
  if (uS02 > 0.0) {
    vec2 d = (uv - vec2(0.786, 0.525)) / vec2(0.068, 0.115);
    float cloak = 1.0 - smoothstep(0.28, 1.0, length(d));
    cloak *= 1.0 - smoothstep(0.075, 0.16, redKey(textureGrad(uStill, uv, dx, dy).rgb));
    sampleUV += cloak * vec2(0.0015, 0.0007) * sin(uTime * 6.6 + uv.y * 49.0);
  }
  vec3 color = textureGrad(uStill, sampleUV, dx, dy).rgb;
  if (uS02 > 0.0) {
    float sky = (1.0 - smoothstep(0.55, 0.65, uv.x)) * (1.0 - smoothstep(0.38, 0.56, uv.y));
    float ice = smoothstep(0.40, 0.77, color.g) * smoothstep(0.05, 0.15, color.b-color.r);
    float crawl = pow(0.5 + 0.5 * sin(21.0 * distance(uv,vec2(0.59,0.34))-5.0*uTime), 2.5);
    color += sky * ice * crawl * vec3(0.060,0.100,0.140);
  }
  if (uChroma > 0.0) {
    vec2 delta = uv - uChromaCenter;
    float falloff = (1.0 - smoothstep(0.10,0.35,length(delta))) * uChroma;
    vec2 pull = normalize(delta + vec2(0.000001)) * falloff * vec2(0.0020,0.0015);
    color.r = textureGrad(uStill, sampleUV - pull, dx, dy).r;
    color.b = textureGrad(uStill, sampleUV + pull, dx, dy).b;
  }
  if (uBakedTrail.w > 0.0) {
    // Pull the painted blue streak into the background before adding the moving light.
    float left = 1.0 - smoothstep(uBakedTrail.x - 0.035, uBakedTrail.x, uv.x);
    float band = 1.0 - smoothstep(0.32 * uBakedTrail.z, uBakedTrail.z, abs(uv.y - uBakedTrail.y));
    float blue = smoothstep(0.018, 0.075, color.b - color.r);
    float hot = smoothstep(0.31, 0.60, color.g) * max(blue, smoothstep(0.70, 0.88, color.g));
    color = mix(color, min(color, vec3(0.19, 0.285, 0.45)), uBakedTrail.w * left * band * hot);
  }
  color *= uExposure;
  if (uFlicker.y != 0.0 || uFlicker.z != 0.0) {
    float f = 0.5 * sin(6.2831853072 * 1.7 * uTime)
            + 0.3 * sin(6.2831853072 * 4.3 * uTime + 1.0)
            + 0.2 * (2.0 * valueNoise1(uTime * 9.0, uSeed) - 1.0);
    float d = length((uv - uFlickerPos) * vec2(uAspect, 1.0));
    float local = uFlicker.y * f * (1.0 - smoothstep(0.0, uFlicker.x, d));
    color *= 1.0 + uFlicker.z * f + local;
    color *= 1.0 + max(local, 0.0) * vec3(0.22, 0.06, -0.24);
  }
  outColor = vec4(color, 1.0);
}`;
}

const dissolveShader = `${fragment}${noise}
uniform sampler2D uFrom, uTo;
uniform vec3 uEdgeColor;
uniform float uProgress, uAspect, uNoiseScale, uNoiseMix, uEdge, uEdgeGain;
uniform uint uSeed;
void main() {
  vec3 a = frameSample(uFrom, vUV).rgb;
  vec3 b = frameSample(uTo, vUV).rgb;
  if (uProgress <= 0.0) { outColor = vec4(a, 1.0); return; }
  if (uProgress >= 1.0) { outColor = vec4(b, 1.0); return; }
  float textureNoise = fbm(vUV * vec2(uAspect, 1.0) * uNoiseScale, uSeed ^ 0x49a3u);
  float front = dot(vUV, vec2(0.72, 0.28));
  float n = mix(textureNoise, front, 1.0 - uNoiseMix);
  // Spend more of the transition around the dense middle of the noise distribution.
  float q = 2.0 * uProgress - 1.0;
  float q2 = q * q;
  float threshold = 0.522 + q * (0.15 + 0.22 * q2 * q2 * q2) + 0.5 * uEdge;
  float keep = smoothstep(threshold - uEdge, threshold, n);
  float rim = keep * (1.0 - keep) * uEdgeGain;
  outColor = vec4(mix(b, a, keep) + uEdgeColor * rim, 1.0);
}`;

const copyShader = `${fragment}
uniform sampler2D uSource;
void main() { outColor = frameSample(uSource, vUV); }
`;

const snowShader = `${fragment}
uniform sampler2D uSource, uSnow;
void main() {
  vec3 color = frameSample(uSource, vUV).rgb;
  vec4 snow = texture(uSnow, vUV);
  color += (1.0 - clamp(color, 0.0, 1.0)) * snow.rgb * snow.a;
  outColor = vec4(color, 1.0);
}`;

const releaseShader = `${fragment}
uniform sampler2D uSource;
uniform vec2 uCenter, uShake, uSize;
uniform float uAspect, uK, uProgress, uBlur;
uniform int uTaps, uBefore;
uniform float uRingRadius, uRingWidth, uRingAmp;
uniform float uTrailY, uHeadX, uCorePx, uGlowPx;
uniform vec3 uTrailCore, uTrailGlow;

float gaussian(float x, float sigma) {
  float a = x / max(sigma, 0.001);
  return exp(-0.5 * a * a);
}

void main() {
  vec2 uv = vUV + uShake;
  float rim = 0.0;
  if (uBefore != 0) {
    vec2 delta = (uv - uCenter) * vec2(uAspect, 1.0);
    float radius = length(delta);
    float x = (radius - uRingRadius) / max(0.001, uRingWidth * 0.5);
    float band = 1.0 - smoothstep(0.35, 1.0, abs(x));
    float bump = sign(x) * smoothstep(0.0, 0.4, abs(x)) * band;
    vec2 radial = delta / max(radius, 0.00001) / vec2(uAspect, 1.0);
    uv += radial * uRingAmp * (1.0 - uProgress) * bump;
    rim = 0.12 * band * (1.0 - uProgress) * smoothstep(0.0, 0.15, uProgress);
  }

  vec3 color = vec3(0.0);
  for (int i = 0; i < uTaps; ++i) {
    float part = float(i) / float(max(1, uTaps - 1));
    color += frameSample(uSource, mix(uv, uCenter, part * uBlur)).rgb;
  }
  color /= float(uTaps);
  color += vec3(0.38, 0.78, 1.0) * rim;

  if (uBefore != 0) {
    float attack = smoothstep(0.0, 0.12, uProgress);
    float fade = attack * (1.0 - smoothstep(0.6, 1.0, uProgress));
    float behind = vUV.x - uHeadX;
    float tail = max(uCenter.x - uHeadX, 0.00001);
    float feather = 1.5 * uK / uSize.x;
    float run = clamp(behind / tail, 0.0, 1.0);
    float streak = smoothstep(-feather, feather, behind)
                 * (1.0 - smoothstep(0.50, 1.0, run)) * exp(-2.6 * run);
    float y = (vUV.y - uTrailY) * uSize.y;
    vec2 fromHead = (vUV - vec2(uHeadX, uTrailY)) * uSize;
    float core = gaussian(y, uCorePx * mix(1.0, 0.5, run));
    float head = gaussian(fromHead.x, 11.0 * uK) * gaussian(fromHead.y, 2.4 * uK);
    float halo = gaussian(fromHead.x, 25.0 * uK) * gaussian(fromHead.y, 6.0 * uK);
    color += fade * (uTrailCore * (0.78 * streak * core + 1.15 * head)
                   + uTrailGlow * (0.26 * streak * gaussian(y, uGlowPx) + 0.36 * halo));
  }
  outColor = vec4(color, 1.0);
}`;

const burstShader = `${fragment}${noise}
uniform vec2 uCenter;
uniform vec3 uColor;
uniform float uAspect, uHeight, uLength, uIntensity, uBloomSize;
uniform int uRays, uBloom, uCrystals;
uniform uint uSeed;

vec2 hexLocal(vec2 p, out ivec2 cell) {
  vec2 lattice = vec2(1.0, 1.7320508);
  vec2 a = mod(p, lattice) - 0.5 * lattice;
  vec2 b = mod(p - 0.5 * lattice, lattice) - 0.5 * lattice;
  vec2 local = dot(a, a) < dot(b, b) ? a : b;
  cell = ivec2(round(2.0 * (p - local) / lattice));
  return local;
}

void main() {
  const float tau = 6.2831853072;
  vec2 p = (vUV - uCenter) * vec2(uAspect, 1.0);
  float r = length(p);
  float light = 0.0;

  if (uBloom != 0) {
    float x = r / uBloomSize;
    light += 0.48 * exp(-0.5 * x * x) + 0.8 * exp(-10.0 * x * x);
  }

  if (uCrystals != 0 && uRays > 0 && r < uLength + 0.035) {
    float count = float(uRays);
    float sector = fract(atan(p.y, p.x + 0.0000001) / tau) * count;
    int base = int(floor(sector));
    float halo = 0.0;
    float aa = 1.0 / uHeight;
    for (int j = -1; j <= 1; ++j) {
      int i = (base + j + uRays) % uRays;
      float jitter = hash01(ivec2(i, 13), uSeed);
      float tip = uLength * mix(0.35, 1.0, hash01(ivec2(i, 29), uSeed));
      float angle = sector - (float(i) + 0.5 + (jitter - 0.5) * 0.68);
      angle = (angle - count * round(angle / count)) * tau / count;
      float along = r * cos(angle);
      float side = abs(r * sin(angle));
      float run = clamp(along / max(tip, 0.001), 0.0, 1.0);
      float width = mix(0.0028, 0.00045, run);
      float taper = smoothstep(0.0, 0.022, along)
                  * (1.0 - smoothstep(tip * 0.70, max(0.001, tip), along));
      float ray = 1.0 - smoothstep(max(0.0, width - aa), width + aa, side);
      light += ray * taper * mix(0.18, 0.60, jitter);
      halo = max(halo, taper * (1.0 - smoothstep(0.003, 0.022, side)));
    }

    if (halo > 0.0) {
      ivec2 cell;
      vec2 q = abs(hexLocal(p / 0.027, cell));
      float shape = max(q.x, dot(q, vec2(0.5, 0.8660254)));
      float fleck = hash01(cell, uSeed ^ 0x4db1u);
      float size = mix(0.04, 0.13, fleck);
      light += 0.21 * halo * smoothstep(0.56, 1.0, fleck)
             * (1.0 - smoothstep(size * 0.55, size, shape));
    }
  }
  outColor = vec4(uColor * light * uIntensity, 0.0);
}`;

const cellVertex = `${header}
layout(location = 0) in vec2 aUV;
uniform vec2 uPivot, uOffset, uRotationScale;
uniform float uAspect;
out vec2 vUV;
void main() {
  vec2 p = (aUV - uPivot) * vec2(uAspect, 1.0);
  vec2 rotated = mat2(uRotationScale.x, uRotationScale.y,
                     -uRotationScale.y, uRotationScale.x) * p;
  vec2 position = uPivot + uOffset + rotated / vec2(uAspect, 1.0);
  vUV = aUV;
  gl_Position = vec4(2.0 * position.x - 1.0, 1.0 - 2.0 * position.y, 0.0, 1.0);
}`;

function cellShader(maxEdges) {
  return `${fragment}
uniform sampler2D uSource;
uniform vec2 uCenter;
uniform vec3 uCrackColor;
uniform float uAspect, uWidth, uCrackRadius, uScale, uAlpha;
uniform int uEdgeCount, uBreaking;
uniform vec3 uEdges[${maxEdges}];

void main() {
  vec2 p = vUV * vec2(uAspect, 1.0);
  float d = 10.0;
  for (int i = 0; i < uEdgeCount; ++i) {
    d = min(d, abs(dot(uEdges[i].xy, p) + uEdges[i].z));
  }
  d *= uScale;
  float fromCenter = length(p - uCenter * vec2(uAspect, 1.0));
  float front = uBreaking != 0 ? 1.0
              : 1.0 - smoothstep(uCrackRadius - 0.014, uCrackRadius + 0.014, fromCenter);
  float emphasis = 1.0 - 0.60 * smoothstep(0.10, 0.90, fromCenter);
  float core = 1.0 - smoothstep(0.30 * uWidth, 0.72 * uWidth, d);
  float glow = 1.0 - smoothstep(0.20 * uWidth, 3.0 * uWidth, d);
  vec3 color = frameSample(uSource, vUV).rgb;
  color += uCrackColor * front * emphasis * (core * 0.54 + glow * 0.18);
  outColor = vec4(color, uAlpha);
}`;
}

const finalShader = `${fragment}${noise}
uniform sampler2D uSource, uTitle;
uniform vec2 uSize;
uniform float uAspect, uStrength, uVignette, uGrain, uGrainPx;
uniform uint uFrame, uSeed;

float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }

vec3 grade(vec3 color) {
  vec3 c = clamp(color, 0.0, 1.0);
  float y = luma(c);
  c += vec3(0.02, 0.05, 0.12) * (1.0 - smoothstep(0.0, 0.60, y)) * (1.0 - c);
  float mid = 4.0 * y * (1.0 - y);
  c *= mix(vec3(1.0), vec3(0.88, 0.97, 1.12), mid);
  c = mix(c, vec3(luma(c)), 0.15);
  c = mix(c, smoothstep(vec3(0.0), vec3(1.0), c), 0.20);
  return mix(color, c, uStrength);
}

void main() {
  vec3 c = grade(frameSample(uSource, vUV).rgb);

  vec2 metric = vec2(uAspect, 1.0);
  float r = length((vUV - 0.5) * metric) / (0.5 * length(metric));
  c *= 1.0 - uVignette * smoothstep(0.35, 1.05, r);

  float cellPx = max(1.0, uGrainPx * uSize.y / 1080.0);
  vec2 grainUV = (vUV * uSize - 0.5) / cellPx;
  uint seed = scramble(uSeed ^ uFrame);
  float grain = 2.0 * valueNoise2(grainUV, seed) - 1.0;
  float y = clamp(luma(c), 0.0, 1.0);
  float mid = 4.0 * y * (1.0 - y);
  c += grain * uGrain * (0.10 + 0.90 * mid * mid);

  vec4 title = texture(uTitle, vUV);
  c = mix(c, title.rgb, title.a);
  outColor = vec4(clamp(c, 0.0, 1.0), 1.0);
}`;

function compile(gl, kind, source) {
  const shader = gl.createShader(kind);
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const message = gl.getShaderInfoLog(shader);
    gl.deleteShader(shader);
    throw new Error(`Opening shader compilation failed:\n${message}`);
  }
  return shader;
}

function makeProgram(gl, vertex, fragmentSource) {
  const vs = compile(gl, gl.VERTEX_SHADER, vertex);
  const fs = compile(gl, gl.FRAGMENT_SHADER, fragmentSource);
  const handle = gl.createProgram();
  gl.attachShader(handle, vs);
  gl.attachShader(handle, fs);
  gl.linkProgram(handle);
  gl.deleteShader(vs);
  gl.deleteShader(fs);
  if (!gl.getProgramParameter(handle, gl.LINK_STATUS)) {
    throw new Error(`Opening shader link failed:\n${gl.getProgramInfoLog(handle)}`);
  }

  const uniforms = new Map();
  for (let i = 0; i < gl.getProgramParameter(handle, gl.ACTIVE_UNIFORMS); i++) {
    const { name, type } = gl.getActiveUniform(handle, i);
    uniforms.set(name.replace(/\[0\]$/, ""), [gl.getUniformLocation(handle, name), type]);
  }
  return { handle, uniforms };
}

function setUniforms(gl, program, values) {
  for (const [name, value] of Object.entries(values)) {
    const uniform = program.uniforms.get(name);
    if (!uniform) continue;
    const [loc, type] = uniform;
    switch (type) {
      case gl.SAMPLER_2D:
      case gl.INT: gl.uniform1i(loc, value); break;
      case gl.UNSIGNED_INT: gl.uniform1ui(loc, value); break;
      case gl.FLOAT: gl.uniform1f(loc, value); break;
      case gl.FLOAT_VEC2: gl.uniform2fv(loc, value); break;
      case gl.FLOAT_VEC3: gl.uniform3fv(loc, value); break;
      case gl.FLOAT_VEC4: gl.uniform4fv(loc, value); break;
      default: throw new Error(`Unsupported opening uniform ${name}`);
    }
  }
}

function checkGL(gl, label) {
  if (gl.isContextLost()) throw new Error("Opening WebGL context lost");
  const error = gl.getError();
  if (error !== gl.NO_ERROR) throw new Error(`${label}: WebGL error 0x${error.toString(16)}`);
}

function bindTexture(gl, texture, unit = 0) {
  gl.activeTexture(gl.TEXTURE0 + unit);
  gl.bindTexture(gl.TEXTURE_2D, texture);
}

function makeTexture(gl, mipmaps = false) {
  const texture = gl.createTexture();
  bindTexture(gl, texture);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mipmaps ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
  return texture;
}

function makePlate(gl, w, h, internalFormat, type) {
  const texture = makeTexture(gl);
  gl.texImage2D(gl.TEXTURE_2D, 0, internalFormat, w, h, 0, gl.RGBA, type, null);
  return texture;
}

function makeTargets(gl, w, h) {
  function tryFormat(format, type) {
    const targets = [];
    for (let i = 0; i < 4; i++) {
      const texture = makePlate(gl, w, h, format, type);
      const fbo = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
      targets.push({ texture, fbo });
      if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) {
        for (const target of targets) {
          gl.deleteFramebuffer(target.fbo);
          gl.deleteTexture(target.texture);
        }
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        return null;
      }
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return targets;
  }

  if (gl.getExtension("EXT_color_buffer_float")) {
    const targets = tryFormat(gl.RGBA16F, gl.HALF_FLOAT);
    if (targets) return targets;
    checkGL(gl, "Allocating float framebuffers");
  }
  const targets = tryFormat(gl.RGBA8, gl.UNSIGNED_BYTE);
  if (!targets) throw new Error("Could not create opening framebuffers");
  return targets;
}

async function loadStill(gl, url) {
  if (typeof url !== "string" || !url) throw new Error("A shot is missing its still URL");
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Still ${url}: HTTP ${response.status}`);
  let bitmap;
  try {
    bitmap = await createImageBitmap(await response.blob(), {
      colorSpaceConversion: "none",
      premultiplyAlpha: "none",
    });
  } catch (error) {
    throw new Error(`Could not decode still ${url}`, { cause: error });
  }
  try {
    const texture = makeTexture(gl, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, bitmap);
    gl.generateMipmap(gl.TEXTURE_2D);
    checkGL(gl, `Uploading still ${url}`);
    return { texture, aspect: bitmap.width / bitmap.height };
  } finally {
    bitmap.close();
  }
}

async function loadShots(gl, definitions) {
  if (!Array.isArray(definitions) || !definitions.length) throw new Error("Config has no shots");
  const shots = definitions.map((definition, index) => ({
    ...definition,
    id: definition.id ?? `shot-${index + 1}`,
    start: finite(definition.start, index ? finite(definitions[index - 1].end, 0) : 0),
  })).sort((a, b) => a.start - b.start);

  if (new Set(shots.map(shot => shot.id)).size !== shots.length) throw new Error("Duplicate shot ID");
  return Promise.all(shots.map(async (shot, index) => {
    const end = finite(shot.end, shots[index + 1]?.start ?? Infinity);
    const push = defaults(shot.push, {
      from: 1, to: 1, anchor: [0.5, 0.5], t0: shot.start,
      t1: Number.isFinite(end) ? end : shot.start + 1, ease: "smooth",
    });
    const hair = defaults(shot.hair, {
      box: [0, 0, 1, 1], root: [0.5, 0.5], dir: [1, 0], amp: 0, freq: 0.5,
    });
    const exclusions = (shot.hair?.exclude ?? [])
      .filter(circle => Number.isFinite(circle?.[2]) && circle[2] > 0);
    return {
      ...shot,
      ...await loadStill(gl, shot.still),
      end,
      push,
      hair,
      bakedTrail: defaults(shot.bakedTrail, { right: 0, y: 0.5, halfHeight: 0.06, strength: 0 }),
      grade: clamp(finite(shot.grade, 0.7)),
      exclusions: new Float32Array(exclusions.flatMap(circle => [
        finite(circle[0], 0.5), finite(circle[1], 0.5), circle[2],
      ])),
      exposure: defaults(shot.exposureIn, { t0: shot.start, t1: shot.start + 0.35, from: 1 }),
      flicker: defaults(shot.flicker, { pos: [0, 0], radius: 1, amount: 0, global: 0 }),
    };
  }));
}

function shotAt(shots, t) {
  let nearest = shots[0];
  let distance = Infinity;
  for (const shot of shots) {
    if (t >= shot.start && t < shot.end) {
      nearest = shot;
      distance = 0;
      continue;
    }
    const d = t < shot.start ? shot.start - t : t - shot.end;
    if (d < distance) {
      nearest = shot;
      distance = d;
    }
  }
  return nearest;
}

function pushScale(shot, t) {
  const push = shot.push;
  const p = progress(t, push.t0, push.t1);
  const u = push.ease === "linear" ? p : push.ease === "in" ? p ** 3 : smooth(p);
  return Math.max(1, mix(push.from, push.to, u));
}

function camera(shot, aspect, scale) {
  const cover = [Math.min(1, aspect / shot.aspect), Math.min(1, shot.aspect / aspect)];
  const span = cover.map(value => value / Math.max(1, scale));
  const origin = span.map((value, i) => {
    const anchor = shot.push.anchor[i];
    // Apply centered cover first, then zoom about the anchor in still space.
    return clamp(anchor + ((1 - cover[i]) * 0.5 - anchor) / Math.max(1, scale), 0, 1 - value);
  });
  return {
    origin,
    span,
    screen: point => point.map((value, i) => (value - origin[i]) / span[i]),
  };
}

function effectsFor(config, shots) {
  const byId = new Map(shots.map(shot => [shot.id, shot]));
  const resolve = (id, fallback) => {
    if (id == null) return fallback;
    if (!byId.has(id)) throw new Error(`Unknown effect shot ${id}`);
    return byId.get(id);
  };
  const effects = {};

  if (config.dissolve) {
    const d = config.dissolve;
    const from = resolve(d.from, shots[0]);
    const to = resolve(d.to, shots[1] ?? from);
    effects.dissolve = {
      ...defaults(d, {
        t0: to.start, t1: to.start + 0.8, noiseScale: 3, noiseMix: 1, edge: 0.06,
        edgeColor: [0.7, 0.85, 1], edgeGain: 1, fromExtraZoom: 0, toZoomFrom: 1,
      }),
      from, to,
    };
  }

  if (config.release) {
    const r = config.release;
    const shot = resolve(r.shot, shotAt(shots, finite(r.t, shots[0].start) - 0.001));
    const next = shots[shots.indexOf(shot) + 1] ?? shot;
    const t = finite(r.t, next.start);
    effects.release = {
      ...defaults(r, {
        t, dur: 0.3, point: [0.5, 0.5], trailY: 0.5, blurMax: 0.05, blurTaps: 12,
        ringWidth: 0.035, ringMaxR: 0.5, ringAmp: 0.01, trailCore: [0.92, 0.97, 1],
        trailGlow: [0.35, 0.65, 1], trailCorePx: 3, trailGlowPx: 22,
      }),
      shot,
      after: r.after && {
        ...defaults(r.after, { dur: 0.14, point: [0.5, 0.5], shake: 0 }),
        shot: resolve(r.after.shot, next),
      },
    };
  }

  if (config.burst) {
    const b = config.burst;
    const t0 = finite(b.t0, shots[0].start);
    const peak = finite(b.peak, t0 + 0.5);
    effects.burst = {
      ...defaults(b, { t0, peak, t1: peak + 0.45, center: [0.5, 0.5], color: [0.78, 0.9, 1], rays: 24, maxR: 0.8 }),
      shot: resolve(b.shot, shotAt(shots, t0)),
    };
  }

  if (config.shatter) {
    const s = config.shatter;
    const t0 = finite(s.t0, shots.at(-1).start);
    const crackEnd = finite(s.crackEnd, t0 + 0.2);
    effects.shatter = {
      ...defaults(s, {
        t0, crackEnd, t1: crackEnd + 0.6, cells: 32, center: [0.5, 0.5],
        crackColor: [0.8, 0.93, 1], crackPx: 2.5, fly: 0.35,
      }),
      from: resolve(s.from, shotAt(shots, t0 - 0.001)),
      to: resolve(s.to, shots.at(-1)),
    };
  }

  return effects;
}

function make2D(w, h) {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d", { alpha: true });
  if (!ctx) throw new Error("Canvas 2D is unavailable");
  return ctx;
}

function rgb(color) {
  return `rgb(${color.map(value => clamp(value, 0, 255)).join(",")})`;
}

function rgba(color, alpha) {
  return `rgba(${color.map(value => clamp(value, 0, 255)).join(",")},${clamp(alpha)})`;
}

function makeSnow(config, seed, fps, w, h, k) {
  const ctx = make2D(w, h);
  const settings = defaults(config, { wind: 0, color: [235, 242, 255] });
  const layers = (config?.layers ?? []).map((input, index) => {
    const layer = defaults(input, {
      name: ["far", "mid", "near"][index] ?? "mid", count: 0,
      rMin: 1, rMax: 2, vMin: 20, vMax: 40, alpha: 0.5, blurPx: 0, sway: 0,
    });
    const rand = mulberry32(seed + index * 1000);
    const particles = Array.from({ length: Math.max(0, Math.floor(layer.count)) }, () => ({
      x: rand() * w,
      y: rand() * h,
      radius: Math.max(0.01, mix(layer.rMin, layer.rMax, rand()) * k),
      speed: mix(layer.vMin, layer.vMax, rand()) * k,
      phase: rand() * TAU,
      hz: mix(0.15, 0.45, rand()),
    }));
    return { layer, particles };
  });

  function wrap(value, size, margin) {
    const span = size + 2 * margin;
    return ((value + margin) % span + span) % span - margin;
  }

  const solid = rgb(settings.color);
  const clear = rgba(settings.color, 0);
  const soft = rgba(settings.color, 0.25);
  const bokeh = rgba(settings.color, 0.54);
  return {
    canvas: ctx.canvas,
    draw(frame) {
      ctx.clearRect(0, 0, w, h);
      const seconds = frame / fps;
      for (const { layer, particles } of layers) {
        const blur = Math.max(0, layer.blurPx) * k;
        const hard = layer.name === "far" && blur === 0;
        ctx.globalAlpha = clamp(layer.alpha);
        if (hard) ctx.fillStyle = solid;
        for (const particle of particles) {
          const r = particle.radius;
          const sway = layer.sway * k * Math.sin(TAU * particle.hz * seconds + particle.phase);
          const x = wrap(particle.x + settings.wind * k * seconds + sway, w, 2 * r);
          const y = wrap(particle.y + particle.speed * seconds, h, 2 * r);
          const extent = r + 1.25 * blur;
          if (x + extent < 0 || x - extent > w || y + extent < 0 || y - extent > h) continue;
          if (!hard) {
            const gradient = ctx.createRadialGradient(x, y, 0, x, y, extent);
            gradient.addColorStop(0, solid);
            if (layer.name === "near") {
              gradient.addColorStop(0.40 * r / extent, bokeh);
              gradient.addColorStop(0.78, soft);
            } else {
              gradient.addColorStop(0.56 * r / extent, soft);
            }
            gradient.addColorStop(1, clear);
            ctx.fillStyle = gradient;
          }
          ctx.beginPath();
          ctx.arc(x, y, extent, 0, TAU);
          ctx.fill();
        }
      }
      ctx.globalAlpha = 1;
    },
  };
}

async function makeTitle(fontConfig, titleConfig, w, h, k, shot) {
  const ctx = make2D(w, h);
  const title = defaults(titleConfig, {
    t0: shot.start, stagger: 0.08, charFade: 0.5, subDelay: 0.3, frostBand: titleConfig?.frostBand ?? .27,
    main: "", sub: "", mainPx: 120, subPx: 50, mainWeight: 700, subWeight: 500,
    mainTracking: 0.12, subTracking: 0.25, mainY: 0.20, subY: 0.30,
    color: [244, 246, 250], glow: [170, 205, 255],
    glowPx: 18, glowAlpha: 0.55, glowPulse: 0.6,
  });
  const fadeOut = defaults(titleConfig, { fadeOut: [Infinity, Infinity] }).fadeOut;
  const cannotShow = !titleConfig;
  const family = fontConfig?.family ?? (fontConfig?.url ? "OpeningSerif" : "serif");
  const fontFamily = fontConfig?.family || fontConfig?.url ? JSON.stringify(family) : "serif";
  if (fontConfig?.url) {
    const face = new FontFace(family, `url(${JSON.stringify(fontConfig.url)})`, { weight: "100 900" });
    document.fonts.add(face);
    await face.load();
  }

  const segmenter = new Intl.Segmenter(undefined, { granularity: "grapheme" });
  async function layout(text, weight, px, tracking, y) {
    text = String(text);
    const em = Math.max(0.01, px * k);
    const font = `${weight} ${em}px ${fontFamily}`;
    await document.fonts.load(font, text || " ");
    ctx.font = font;
    ctx.textAlign = "left";
    ctx.textBaseline = "alphabetic";
    const glyphs = [];
    let cursor = 0;
    let left = Infinity;
    let right = -Infinity;
    let ascent = 0;
    let descent = 0;
    for (const { segment } of segmenter.segment(text)) {
      const metric = ctx.measureText(segment);
      const space = /^\s+$/u.test(segment);
      glyphs.push({ text: segment, x: cursor, space });
      if (!space) {
        left = Math.min(left, cursor - metric.actualBoundingBoxLeft);
        right = Math.max(right, cursor + metric.actualBoundingBoxRight);
        ascent = Math.max(ascent, metric.actualBoundingBoxAscent);
        descent = Math.max(descent, metric.actualBoundingBoxDescent);
      }
      cursor += metric.width + tracking * em;
    }
    const offset = Number.isFinite(left) ? (w - left - right) * 0.5 : 0;
    for (const glyph of glyphs) glyph.x += offset;
    return { glyphs, font, baseline: y * h + (ascent - descent) * 0.5 };
  }

  // Both layouts share a 2D context, so measure them sequentially.
  const main = await layout(title.main, title.mainWeight, title.mainPx, title.mainTracking, title.mainY);
  const sub = await layout(title.sub, title.subWeight, title.subPx, title.subTracking, title.subY);
  const subStart = title.t0 + Math.max(0, main.glyphs.length - 1) * title.stagger + title.subDelay;
  const glowPx = Math.max(0, title.glowPx * k);
  const ink = rgb(title.color);

  return {
    canvas: ctx.canvas,
    draw(t, visible) {
      ctx.clearRect(0, 0, w, h);
      const fade = 1 - smooth(progress(t, fadeOut[0], fadeOut[1]));
      if (cannotShow || !visible || t < title.t0 || fade <= 0) return;

      function drawLine(line, start, stagger, glow) {
        ctx.font = line.font;
        for (let j = 0; j < line.glyphs.length; j++) {
          const glyph = line.glyphs[j];
          const a = smooth(progress(t, start + j * stagger, start + j * stagger + title.charFade));
          if (glyph.space || a === 0) continue;
          const y = line.baseline + 8 * k * (1 - a);
          if (glow) {
            if (glowPx <= 0 || title.glowAlpha <= 0) continue;
            // Displace the source ink off-canvas and bring only its shadow back.
            const offset = 2 * w;
            ctx.shadowOffsetX = offset;
            ctx.shadowBlur = glowPx;
            ctx.shadowColor = rgba(title.glow, title.glowAlpha * (1 + title.glowPulse * (1 - a)) * a * fade);
            ctx.fillText(glyph.text, glyph.x - offset, y);
            ctx.fillText(glyph.text, glyph.x - offset, y);
          } else {
            ctx.globalAlpha = a * fade;
            const em=title.mainPx*k, edge=glyph.x+em*(a*1.4-.2);
            const ice=ctx.createLinearGradient(edge-em*title.frostBand,y,edge+em*title.frostBand,y-em*.17);
            ice.addColorStop(0,ink);ice.addColorStop(.45,"#efffff");ice.addColorStop(.61,"#97b8cb");ice.addColorStop(.78,"#dfedf2");ice.addColorStop(1,"rgba(210,231,245,0)");
            ctx.fillStyle=a<.999?ice:ink;
            ctx.fillText(glyph.text, glyph.x, y);
          }
        }
      }

      ctx.fillStyle = ink;
      drawLine(main, title.t0, title.stagger, true);
      drawLine(sub, subStart, 0, true);
      ctx.shadowColor = "transparent";
      ctx.shadowOffsetX = 0;
      ctx.shadowBlur = 0;
      drawLine(main, title.t0, title.stagger, false);
      drawLine(sub, subStart, 0, false);
      const ok = smooth(progress(t,subStart,subStart+.20))*(1-smooth(progress(t,subStart+1.20,subStart+1.44)));
      if(ok>0){
        ctx.font = (18*k) + "px " + fontFamily;
        const label = "200 OK";
        ctx.globalAlpha = .35*ok*fade;
        ctx.fillText(label,(w-ctx.measureText(label).width)/2,sub.baseline+34*k);
      }
      ctx.globalAlpha = 1;
    },
  };
}

// Geometry lives in frame-height units. Keep screen UVs for sampling the source.
function clipPolygon(points, nx, ny, limit) {
  const result = [];
  let a = points.at(-1);
  let da = a[0] * nx + a[1] * ny - limit;
  for (const b of points) {
    const db = b[0] * nx + b[1] * ny - limit;
    if ((da <= 0) !== (db <= 0)) {
      const u = da / (da - db);
      result.push([mix(a[0], b[0], u), mix(a[1], b[1], u)]);
    }
    if (db <= 0) result.push(b);
    a = b;
    da = db;
  }
  return result;
}

function makeCells(gl, requestedCount, aspect, seed) {
  const count = Math.max(1, Math.floor(requestedCount));
  const rand = mulberry32(seed ^ 0xc491a52b);
  const rows = clamp(Math.round(Math.sqrt(count / aspect)), 1, count);
  const seeds = [];
  for (let row = 0; row < rows; row++) {
    const cols = Math.floor(count / rows) + Number(row < count % rows);
    for (let col = 0; col < cols; col++) {
      const x = aspect * (col + mix(0.16, 0.84, rand())) / cols;
      const y = (row + mix(0.16, 0.84, rand())) / rows;
      seeds.push({ x, y, angle: mix(-12, 12, rand()) * Math.PI / 180 });
    }
  }

  const corners = [[0, 0], [aspect, 0], [aspect, 1], [0, 1]];
  const vertices = [];
  const cells = [];
  for (const seed of seeds) {
    let polygon = corners;
    for (const other of seeds) {
      if (other === seed) continue;
      const nx = other.x - seed.x;
      const ny = other.y - seed.y;
      const limit = 0.5 * (nx * (seed.x + other.x) + ny * (seed.y + other.y));
      polygon = clipPolygon(polygon, nx, ny, limit);
      if (polygon.length < 3) break;
    }
    if (polygon.length < 3) continue;

    const first = vertices.length / 2;
    const pivot = [seed.x / aspect, seed.y];
    vertices.push(...pivot);
    for (const [x, y] of polygon) vertices.push(x / aspect, y);
    vertices.push(polygon[0][0] / aspect, polygon[0][1]);

    const edges = [];
    for (let i = 0; i < polygon.length; i++) {
      const [ax, ay] = polygon[i];
      const [bx, by] = polygon[(i + 1) % polygon.length];
      const eps = 1e-8;
      const border = (Math.abs(ax - bx) < eps && (ax < eps || ax > aspect - eps))
                  || (Math.abs(ay - by) < eps && (ay < eps || ay > 1 - eps));
      const length = Math.hypot(bx - ax, by - ay);
      if (border || length < eps) continue;
      const nx = (ay - by) / length;
      const ny = (bx - ax) / length;
      edges.push(nx, ny, -nx * ax - ny * ay);
    }
    cells.push({ ...seed, pivot, edges: new Float32Array(edges), first, size: polygon.length + 2 });
  }

  const vao = gl.createVertexArray();
  gl.bindVertexArray(vao);
  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(vertices), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.bindVertexArray(null);
  return { vao, cells, corners, maxEdges: Math.max(1, ...cells.map(cell => cell.edges.length / 3)) };
}

function inactive(effect, t) {
  return !effect || t < effect.t0 || t >= effect.t1;
}

function bytesToBase64(bytes) {
  if (typeof bytes.toBase64 === "function") return bytes.toBase64();
  const parts = [];
  // The chunk size is divisible by three, so only the final chunk can have padding.
  for (let offset = 0; offset < bytes.length; offset += 0x6000) {
    parts.push(btoa(String.fromCharCode.apply(null, bytes.subarray(offset, offset + 0x6000))));
  }
  return parts.join("");
}

class OpeningRenderer {
  constructor(gl, w, h, config, shots, effects, snow, title) {
    Object.assign(this, { gl, w, h, shots, effects, snow, title });
    this.k = h / 1080;
    this.aspect = w / h;
    this.size = [w, h];
    this.seed = finite(config.seed, 0) >>> 0;
    this.fps = Math.max(1, finite(config.fps, 24));
    this.grade = defaults(config.grade, { vignette: 0.28, grain: 0.035, grainPx: 1.85 });
    this.titleShot = effects.shatter?.to ?? shots.at(-1);

    this.fullscreenVAO = gl.createVertexArray();
    this.targets = makeTargets(gl, w, h);
    this.snowTexture = makePlate(gl, w, h, gl.RGBA8, gl.UNSIGNED_BYTE);
    this.titleTexture = makePlate(gl, w, h, gl.RGBA8, gl.UNSIGNED_BYTE);
    const maxExclusions = Math.max(1, ...shots.map(shot => shot.exclusions.length / 3));
    this.geometry = effects.shatter && makeCells(gl, effects.shatter.cells, this.aspect, this.seed);

    this.programs = Object.fromEntries(Object.entries({
      scene: sceneShader(maxExclusions),
      dissolve: dissolveShader,
      copy: copyShader,
      snow: snowShader,
      release: releaseShader,
      burst: burstShader,
      final: finalShader,
    }).map(([name, source]) => [name, makeProgram(gl, fullscreen, source)]));
    if (this.geometry) {
      this.programs.cells = makeProgram(gl, cellVertex, cellShader(this.geometry.maxEdges));
      const b = effects.burst;
      if (b?.shot === effects.shatter.from) this.burstFixedCenter = this.transform(b.shot, b.peak).screen(b.center);
    }
    this.rgbaBytes = new Uint8Array(w * h * 4);
    this.rgbBytes = new Uint8Array(w * h * 3);
    checkGL(gl, "Initializing opening renderer");
  }

  transform(shot, t, scale = pushScale(shot, t)) {
    const duration = shot.end - shot.start;
    const minScale = Math.min(shot.push.from,shot.push.to);
    const overscan = shot.id === "S03" ? 1 : Math.max(1,(1.055+.018*duration)/minScale);
    const view = camera(shot,this.aspect,scale*overscan);
    const d = .018*(clamp(t,shot.start-.4,shot.end+.4)-shot.start-duration*.5);
    view.origin = view.origin.map((o,i)=>clamp(o+d*view.span[i]*(i===0?shot.panSign:shot.panTilt),0,1-view.span[i]));
    view.screen = point=>point.map((x,i)=>(x-view.origin[i])/view.span[i]);
    return view;
  }

  begin(program, target, vao) {
    const gl = this.gl;
    gl.bindFramebuffer(gl.FRAMEBUFFER, target?.fbo ?? null);
    gl.bindVertexArray(vao);
    gl.useProgram(program.handle);
  }

  pass(name, target, uniforms, textures = []) {
    const gl = this.gl;
    const program = this.programs[name];
    this.begin(program, target, this.fullscreenVAO);
    textures.forEach((texture, unit) => bindTexture(gl, texture, unit));
    setUniforms(gl, program, uniforms);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  upload(texture, canvas) {
    const gl = this.gl;
    bindTexture(gl, texture);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, canvas);
  }

  scene(shot, t, target, transform = this.transform(shot, t)) {
    const { exposure, flicker, hair, bakedTrail } = shot;
    const { release, burst } = this.effects;
    const impact = release?.shot === shot ? release.t : burst?.shot === shot ? burst.peak : null;
    const delay = release?.shot === shot ? -6 / 60 : -1 / 60;
    const fxTime = impact === null ? -1 : (t - impact - delay) * 60;
    const chroma = fxTime >= 0 && fxTime < 6 ? Math.sin(Math.PI * (fxTime + 0.5) / 6.5) : 0;
    const u = smooth(progress(t, exposure.t0, exposure.t1));
    const uniforms = {
      uStill: 0, uOrigin: transform.origin, uSpan: transform.span, uSize: this.size,
      uAspect: shot.aspect, uK: this.k, uTime: t, uSeed: this.seed,
      uExposure: mix(exposure.from, 1, u), uS02: Number(shot.id === 'S02'),
      uChroma: chroma, uChromaCenter: release?.shot === shot ? release.point : burst?.center ?? [0.5,0.5],
      uFlickerPos: flicker.pos, uFlicker: [Math.max(0.0001, flicker.radius), flicker.amount, flicker.global],
      uBakedTrail: [bakedTrail.right, bakedTrail.y, Math.max(0.001, bakedTrail.halfHeight), clamp(bakedTrail.strength)],
      uHairRoot: hair.root, uHairBox: hair.box, uHairDir: hair.dir,
      uHairAmp: hair.amp, uHairFreq: hair.freq, uExcludeCount: shot.exclusions.length / 3,
    };
    if (shot.exclusions.length) uniforms.uExclude = shot.exclusions;
    this.pass("scene", target, uniforms, [shot.texture]);
  }

  releaseUniforms(t, shot) {
    const r = this.effects.release;
    if (!r) return null;
    const before = r.shot === shot && r.dur > 0 && t >= r.t - r.dur && t < r.t;
    const after = r.after?.shot === shot && r.after.dur > 0 && t >= r.t && t < r.t + r.after.dur;
    if (!before && !after) return null;

    const u = before ? progress(t, r.t - r.dur, r.t) : progress(t, r.t, r.t + r.after.dur);
    const transform = this.transform(shot, t);
    const center = transform.screen(before ? r.point : r.after.point);
    const elapsed = t - r.t;
    const shake = before ? 0 : r.after.shake * (1 - u) ** 2;
    const head = clamp(u / 0.76) ** 1.7;
    return {
      uSource: 0, uCenter: center, uSize: this.size, uAspect: this.aspect, uK: this.k,
      uBefore: Number(before), uProgress: u, uTaps: Math.max(1, Math.round(r.blurTaps)),
      uBlur: r.blurMax * (before ? u ** 2 : 0.72 * (1 - u) ** 2),
      uShake: before ? [0, 0] : [shake * Math.sin(TAU * 37 * elapsed + 0.7) / this.aspect,
                                 shake * Math.sin(TAU * 29 * elapsed + 1.8)],
      uRingRadius: 0.02 + r.ringMaxR * cubicOut(u),
      uRingWidth: r.ringWidth, uRingAmp: r.ringAmp,
      uTrailY: before ? transform.screen([r.point[0], r.trailY])[1] : 0,
      uHeadX: mix(center[0], -0.06, head),
      uTrailCore: r.trailCore, uTrailGlow: r.trailGlow,
      uCorePx: r.trailCorePx * this.k, uGlowPx: r.trailGlowPx * this.k,
    };
  }

  burst(t, target, shot, bloom, crystals, fixed = false) {
    const b = this.effects.burst;
    if (inactive(b, t) || b.shot !== shot) return;
    const rise = progress(t, b.t0, b.peak);
    const decay = progress(t, b.peak, b.t1);
    const intensity = smooth(rise) * (1 - smooth(decay));
    const gl = this.gl;
    gl.enable(gl.BLEND);
    gl.blendFuncSeparate(gl.ONE, gl.ONE, gl.ZERO, gl.ONE);
    this.pass("burst", target, {
      uCenter: (fixed && this.burstFixedCenter) || this.transform(shot, t).screen(b.center),
      uColor: b.color, uAspect: this.aspect, uHeight: this.h,
      uLength: b.maxR * cubicOut(rise), uIntensity: intensity,
      uBloomSize: Math.max(0.001, b.maxR) * mix(0.045, 0.16, cubicOut(rise)) * mix(1, 0.32, smooth(decay)),
      uRays: Math.max(0, Math.round(b.rays)), uSeed: this.seed ^ 0x6613,
      uBloom: Number(bloom), uCrystals: Number(crystals),
    });
    gl.disable(gl.BLEND);
  }

  shatter(t, effect, outgoing, incoming, target) {
    this.pass("copy", target, { uSource: 0 }, [incoming.texture]);

    const { cells, corners, vao } = this.geometry;
    const gl = this.gl;
    const program = this.programs.cells;
    const center = this.transform(effect.from, t).screen(effect.center);
    const cx = center[0] * this.aspect;
    const cy = center[1];
    const maxRadius = Math.max(...corners.map(([x, y]) => Math.hypot(x - cx, y - cy)));
    const distances = cells.map(cell => Math.hypot(cell.x - cx, cell.y - cy));
    const maxDistance = Math.max(0.00001, ...distances);
    const breaking = t >= effect.crackEnd;
    const crackProgress = smooth(progress(t, effect.t0, effect.crackEnd));
    const duration = Math.max(0, effect.t1 - effect.crackEnd);

    this.begin(program, target, vao);
    bindTexture(gl, outgoing.texture);
    gl.enable(gl.BLEND);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    setUniforms(gl, program, {
      uSource: 0, uAspect: this.aspect, uCenter: center, uCrackColor: effect.crackColor,
      uCrackRadius: mix(-0.014, maxRadius + 0.014, crackProgress), uBreaking: Number(breaking),
      uWidth: Math.max(0, effect.crackPx) / 1080,
    });

    for (let i = 0; i < cells.length; i++) {
      const cell = cells[i];
      const distance = distances[i];
      const start = effect.crackEnd + 0.55 * (distance / maxDistance) * duration;
      const v = breaking ? progress(t, start, start + 0.45 * duration) : 0;
      if (v >= 1) continue;
      const scale = 1 - 0.25 * v;
      const angle = cell.angle * v;
      const fly = effect.fly * v ** 2 / Math.max(0.00001, distance);
      const uniforms = {
        uPivot: cell.pivot, uOffset: [fly * (cell.x - cx) / this.aspect, fly * (cell.y - cy)],
        uRotationScale: [scale * Math.cos(angle), scale * Math.sin(angle)],
        uScale: scale, uAlpha: 1 - smooth(v), uEdgeCount: effect.crackPx > 0 ? cell.edges.length / 3 : 0,
      };
      if (cell.edges.length) uniforms.uEdges = cell.edges;
      setUniforms(gl, program, uniforms);
      gl.drawArrays(gl.TRIANGLE_FAN, cell.first, cell.size);
    }
    gl.disable(gl.BLEND);
  }

  render(t) {
    if (!Number.isFinite(t)) throw new TypeError("Song time must be finite");
    const gl = this.gl;
    if (gl.isContextLost()) throw new Error("Opening WebGL context lost");

    const [a, b, blend, snowTarget] = this.targets;
    const { dissolve, shatter } = this.effects;
    const frame = Math.round(t * this.fps);
    let shot = shotAt(this.shots, t);
    let source = a;
    let strength = shot.grade;

    if (!inactive(shatter, t)) {
      shot = shatter.from;
      this.scene(shot, t, a);
      // Crystals travel with the outgoing shards. The central bloom is added later.
      this.burst(t, a, shot, false, true, true);
      this.scene(shatter.to, t, b);
      this.shatter(t, shatter, a, b, blend);
      source = blend;
      strength = mix(shot.grade, shatter.to.grade, progress(t, shatter.t0, shatter.t1));
    } else if (!inactive(dissolve, t)) {
      const u = progress(t, dissolve.t0, dissolve.t1);
      const ease = smooth(u);
      const fromScale = pushScale(dissolve.from, t) + dissolve.fromExtraZoom * ease;
      const toScale = mix(dissolve.toZoomFrom, pushScale(dissolve.to, t), ease);
      this.scene(dissolve.from, t, a, this.transform(dissolve.from, t, fromScale));
      this.scene(dissolve.to, t, b, this.transform(dissolve.to, t, toScale));
      this.pass("dissolve", blend, {
        uFrom: 0, uTo: 1, uProgress: u, uAspect: this.aspect, uSeed: this.seed,
        uNoiseScale: dissolve.noiseScale, uNoiseMix: clamp(dissolve.noiseMix), uEdge: Math.max(0.0001, dissolve.edge),
        uEdgeColor: dissolve.edgeColor, uEdgeGain: dissolve.edgeGain,
      }, [a.texture, b.texture]);
      source = blend;
      strength = mix(dissolve.from.grade, dissolve.to.grade, u);
    } else {
      this.scene(shot, t, a);
    }

    this.snow.draw(frame);
    this.upload(this.snowTexture, this.snow.canvas);
    this.pass("snow", snowTarget, { uSource: 0, uSnow: 1 }, [source.texture, this.snowTexture]);
    source = snowTarget;

    const release = this.releaseUniforms(t, shot);
    if (release) {
      this.pass("release", a, release, [source.texture]);
      source = a;
    }

    const breaking = !inactive(shatter, t);
    this.burst(t, source, shot, true, !breaking, breaking);
    this.title.draw(t, breaking ? shatter.to === this.titleShot : shot === this.titleShot);
    this.upload(this.titleTexture, this.title.canvas);

    this.pass("final", null, {
      uSource: 0, uTitle: 1, uSize: this.size, uAspect: this.aspect,
      uStrength: strength, uVignette: this.grade.vignette, uGrain: this.grade.grain,
      uGrainPx: this.grade.grainPx, uSeed: this.seed, uFrame: frame >>> 0,
    }, [source.texture, this.titleTexture]);

    gl.readPixels(0, 0, this.w, this.h, gl.RGBA, gl.UNSIGNED_BYTE, this.rgbaBytes);
    checkGL(gl, "Reading opening frame");
    let dst = 0;
    for (let y = this.h - 1; y >= 0; y--) {
      let src = y * this.w * 4;
      const end = src + this.w * 4;
      while (src < end) {
        this.rgbBytes[dst++] = this.rgbaBytes[src];
        this.rgbBytes[dst++] = this.rgbaBytes[src + 1];
        this.rgbBytes[dst++] = this.rgbaBytes[src + 2];
        src += 4;
      }
    }
    return bytesToBase64(this.rgbBytes);
  }
}

function dimension(query, key, fallback) {
  const value = Number(query.get(key) ?? fallback);
  if (!Number.isSafeInteger(value) || value < 1) throw new Error(`Invalid canvas dimension ${key}`);
  return value;
}

let renderer;
async function initialize() {
  const query = new URLSearchParams(location.search);
  const canvas = document.getElementById("c");
  const w = dimension(query, "w", 1920);
  const h = dimension(query, "h", 1080);
  canvas.width = w;
  canvas.height = h;
  const gl = canvas.getContext("webgl2", {
    antialias: false, alpha: false, premultipliedAlpha: false, preserveDrawingBuffer: true,
  });
  if (!gl) {
    window.openingError = "nowebgl2";
    throw new Error("nowebgl2");
  }
  canvas.addEventListener("webglcontextlost", () => {
    window.openingError = "contextlost";
    throw new Error("Opening WebGL context lost");
  });
  if (gl.drawingBufferWidth !== w || gl.drawingBufferHeight !== h) {
    throw new Error(`WebGL drawing buffer could not match ${w}×${h}`);
  }
  gl.viewport(0, 0, w, h);
  gl.disable(gl.DITHER);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
  gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);

  const configURL = query.get("cfg") ?? "/__config.json";
  const response = await fetch(configURL, { cache: "no-store" });
  if (!response.ok) throw new Error(`Config ${configURL}: HTTP ${response.status}`);
  const config = await response.json();
  const shots = await loadShots(gl, config.shots);
  const effects = effectsFor(config, shots);
  const k = h / 1080;
  const fps = Math.max(1, finite(config.fps, 24));
  const seed = finite(config.seed, 0) >>> 0;
  const snow = makeSnow(config.particles, seed, fps, w, h, k);
  const title = await makeTitle(config.font, config.title, w, h, k, effects.shatter?.to ?? shots.at(-1));
  renderer = new OpeningRenderer(gl, w, h, config, shots, effects, snow, title);

  const debug = gl.getExtension("WEBGL_debug_renderer_info");
  return gl.getParameter(debug ? debug.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
}

window.openingReady = initialize();
// CDP consumes initialization failures explicitly, including the GPU fallback signal.
window.openingReady.catch(() => {});
window.renderFrameRGB = async t => {
  await window.openingReady;
  return renderer.render(t);
};
