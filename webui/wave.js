/* ============================================================
   BOSS直聘 WebUI — Stripe 首页 Hero 波浪动画（WebGL 复刻）
   着色器与参数直接提取自 stripe.com/zh-sg 官方 chunk
   (js/68654-52c3a9f84d37ce99.js)，来源见 stripe-frontend/HERO_WAVE.md
   ============================================================ */

import * as THREE from './three.module.min.js';

/* ---------- 官方着色器源码（light 主题） ---------- */

const VERTEX_SHADER = `attribute vec3 tangent;

uniform float u_time;
uniform float u_speed;
uniform vec2 u_resolution;

uniform float u_twistFrequencyX;
uniform float u_twistFrequencyY;
uniform float u_twistFrequencyZ;

uniform float u_twistPowerX;
uniform float u_twistPowerY;
uniform float u_twistPowerZ;

uniform float u_displaceFrequencyX;
uniform float u_displaceFrequencyZ;
uniform float u_displaceAmount;

varying float v_time;
varying float v_speed;
varying vec2 v_uv;
varying vec3 v_position;
varying vec4 v_clipPosition;
varying vec2 v_resolution;

float xxhash(vec2 x) {
  uvec2 t = floatBitsToUint(x);
  uint h = 0xc2b2ae3du * t.x + 0x165667b9u;
  h = (h << 17u | h >> 15u) * 0x27d4eb2fu;
  h += 0xc2b2ae3du * t.y;
  h = (h << 17u | h >> 15u) * 0x27d4eb2fu;
  h ^= h >> 15u;
  h *= 0x85ebca77u;
  h ^= h >> 13u;
  h *= 0xc2b2ae3du;
  h ^= h >> 16u;
  return uintBitsToFloat(h >> 9u | 0x3f800000u) - 1.0;
}

vec2 hash(vec2 x) {
  float k = 6.283185307 * xxhash(x);
  return vec2(cos(k), sin(k));
}

float simplexNoise(in vec2 p) {
  const float K1 = 0.366025404;
  const float K2 = 0.211324865;

  vec2 i = floor(p + (p.x + p.y) * K1);
  vec2 a = p - i + (i.x + i.y) * K2;
  float m = step(a.y, a.x);
  vec2 o = vec2(m, 1.0 - m);
  vec2 b = a - o + K2;
  vec2 c = a - 1.0 + 2.0 * K2;
  vec3 h = max(0.5 - vec3(dot(a, a), dot(b, b), dot(c, c)), 0.0);
  vec3 n = h * h * h * vec3(dot(a, hash(i + 0.0)), dot(b, hash(i + o)), dot(c, hash(i + 1.0)));

  return dot(n, vec3(32.99));
}

float expStep(float x, float n) {
  return exp2(-exp2(n) * pow(x, n));
}

float mapLinear(float value, float min1, float max1, float min2, float max2) {
  return min2 + (value - min1) * (max2 - min2) / (max1 - min1);
}

mat4 rotationMatrix(vec3 axis, float angle) {
  axis = normalize(axis);
  float s = sin(angle);
  float c = cos(angle);
  float oc = 1.0 - c;
  return mat4(oc * axis.x * axis.x + c, oc * axis.x * axis.y - axis.z * s, oc * axis.z * axis.x + axis.y * s, 0.0, oc * axis.x * axis.y + axis.z * s, oc * axis.y * axis.y + c, oc * axis.y * axis.z - axis.x * s, 0.0, oc * axis.z * axis.x - axis.y * s, oc * axis.y * axis.z + axis.x * s, oc * axis.z * axis.z + c, 0.0, 0.0, 0.0, 0.0, 1.0);
}

vec3 displace(vec2 uv, vec3 position, float time, float frequencyX, float frequencyY, float amount) {
  float noise = simplexNoise(vec2(position.x * frequencyX + time, position.z * frequencyY + time));
  position.y += amount * noise;
  return position;
}

void main(void) {
  v_time = u_time;
  v_uv = uv;
  v_resolution = u_resolution;

  float twistXNoise = simplexNoise(vec2(v_uv.y * 2.0, u_time * u_speed));
  float twistXMotion = u_twistFrequencyX - twistXNoise * 0.1;

  mat4 rotationA = rotationMatrix(vec3(0.5, 0.0, 0.5), u_twistFrequencyY * expStep(v_uv.x, u_twistPowerY));
  mat4 rotationB = rotationMatrix(vec3(0.0, 0.5, 0.5), twistXMotion * expStep(v_uv.y, u_twistPowerX));
  mat4 rotationC = rotationMatrix(vec3(0.5, 0.0, 0.5), u_twistFrequencyZ * expStep(v_uv.y, u_twistPowerZ));

  vec3 displacedPosition = displace(uv, position.xyz, u_time * u_speed, u_displaceFrequencyX, u_displaceFrequencyZ, u_displaceAmount);

  v_position = displacedPosition;
  v_position = (vec4(v_position, 1.0) * rotationA).xyz;
  v_position = (vec4(v_position, 1.0) * rotationB).xyz;
  v_position = (vec4(v_position, 1.0) * rotationC).xyz;

  v_clipPosition = projectionMatrix * modelViewMatrix * vec4(v_position, 1.0);
  gl_Position = v_clipPosition;
}
`;

const FRAGMENT_SHADER = `precision highp float;

uniform vec2 u_mousePosition;

uniform sampler2D u_paletteTexture;
uniform sampler2D u_lutTexture;
uniform sampler2D u_blueNoiseTexture;

uniform float u_colorSaturation;
uniform float u_colorContrast;
uniform float u_colorHueShift;

uniform float u_lineAmount;
uniform float u_lineThickness;
uniform float u_lineDerivativePower;

uniform float u_glowAmount;
uniform float u_glowPower;
uniform float u_glowRamp;

uniform vec3 u_clearColor;

#ifdef USE_NOISE_BANDS
uniform int u_numNoiseBands;
uniform vec4 u_noiseBandBounds[2];
uniform vec4 u_noiseBandParams[2];
uniform float u_noiseBandParabolaPower[2];
#endif

varying float v_time;
varying float v_speed;
varying vec2 v_uv;
varying vec3 v_position;
varying vec4 v_clipPosition;
varying vec2 v_resolution;

float xxhash(vec2 x) {
  uvec2 t = floatBitsToUint(x);
  uint h = 0xc2b2ae3du * t.x + 0x165667b9u;
  h = (h << 17u | h >> 15u) * 0x27d4eb2fu;
  h += 0xc2b2ae3du * t.y;
  h = (h << 17u | h >> 15u) * 0x27d4eb2fu;
  h ^= h >> 15u;
  h *= 0x85ebca77u;
  h ^= h >> 13u;
  h *= 0xc2b2ae3du;
  h ^= h >> 16u;
  return uintBitsToFloat(h >> 9u | 0x3f800000u) - 1.0;
}

vec2 hash(vec2 x) {
  float k = 6.283185307 * xxhash(x);
  return vec2(cos(k), sin(k));
}

float simplexNoise(in vec2 p) {
  const float K1 = 0.366025404;
  const float K2 = 0.211324865;

  vec2 i = floor(p + (p.x + p.y) * K1);
  vec2 a = p - i + (i.x + i.y) * K2;
  float m = step(a.y, a.x);
  vec2 o = vec2(m, 1.0 - m);
  vec2 b = a - o + K2;
  vec2 c = a - 1.0 + 2.0 * K2;
  vec3 h = max(0.5 - vec3(dot(a, a), dot(b, b), dot(c, c)), 0.0);
  vec3 n = h * h * h * vec3(dot(a, hash(i + 0.0)), dot(b, hash(i + o)), dot(c, hash(i + 1.0)));

  return dot(n, vec3(32.99));
}

float expStep(float x, float n) {
  return exp2(-exp2(n) * pow(x, n));
}

float parabola(float x, float k) {
  return pow(4.0 * x * (1.0 - x), k);
}

float mapLinear(float value, float min1, float max1, float min2, float max2) {
  return min2 + (value - min1) * (max2 - min2) / (max1 - min1);
}

vec3 contrast(in vec3 v, in float a) {
  return (v - 0.5) * a + 0.5;
}

vec3 desaturate(vec3 color, float factor) {
  vec3 lum = vec3(0.299, 0.587, 0.114);
  vec3 gray = vec3(dot(lum, color));
  return mix(color, gray, factor);
}

vec3 hueShift(vec3 color, float shift) {
  vec3 gray = vec3(0.57735);
  vec3 projection = gray * dot(gray, color);
  vec3 U = color - projection;
  vec3 V = cross(gray, U);
  vec3 shifted = U * cos(shift) + V * sin(shift) + projection;
  return shifted;
}

vec3 surfaceColor(vec2 uv, vec3 pos, float pdy) {
  vec3 color = texture2D(u_paletteTexture, vec2(uv.x, uv.y)).rgb;

  float strength = 0.2;
  float freq = 600.0;
  float colorAtten = 0.9;
  float paraPow = 3.0;

  #ifdef USE_NOISE_BANDS
  for (int i = 0; i < 2; i++) {
    if (i >= u_numNoiseBands) break;
    vec4 bounds = u_noiseBandBounds[i];
    vec4 nbp = u_noiseBandParams[i];
    float feather = nbp.x;
    float left = smoothstep(bounds.x - feather, bounds.x, uv.x);
    float right = 1.0 - smoothstep(bounds.y, bounds.y + feather, uv.x);
    float bottom = smoothstep(bounds.z - feather, bounds.z, uv.y);
    float top = 1.0 - smoothstep(bounds.w, bounds.w + feather, uv.y);
    float blend = left * right * bottom * top;
    strength = mix(strength, nbp.y, blend);
    freq = mix(freq, nbp.z, blend);
    colorAtten = mix(colorAtten, nbp.w, blend);
    paraPow = mix(paraPow, u_noiseBandParabolaPower[i], blend);
  }
  #endif

  float p = 1.0 - parabola(uv.x, paraPow);
  float n0 = simplexNoise(vec2(v_uv.x * 0.1, v_uv.y * 0.5));
  float n1 = simplexNoise(vec2(v_uv.x * (freq + (freq * 0.5 * n0)), v_uv.y * 4.0 * n0));
  n1 = mapLinear(n1, -1.0, 1.0, 0.0, 1.0);

  vec3 textureColor = color;
  textureColor += (n1 * strength * (1.0 - textureColor.b * colorAtten) * pdy * p);

  color = textureColor;
  return color;
}

void main(void) {
  vec2 st = gl_FragCoord.xy / v_resolution.xy;

  vec2 dy = dFdy(v_uv);
  float pdy = dy.y * v_resolution.y * u_glowAmount;
  pdy = mapLinear(pdy, -1.0, 1.0, 0.0, 1.0);
  pdy = clamp(pdy, 0.0, 1.0);
  pdy = pow(pdy, u_glowPower);
  pdy = smoothstep(0.0, u_glowRamp, pdy);
  pdy = clamp(pdy, 0.0, 1.0);

  vec4 color = vec4(surfaceColor(v_uv, v_position, pdy), 1.0);

  color.rgb = contrast(color.rgb, u_colorContrast);
  color.rgb = desaturate(color.rgb, 1.0 - u_colorSaturation);
  color.rgb = hueShift(color.rgb, u_colorHueShift);

  color += (1.0 - pdy) * 0.25;
  gl_FragColor = clamp(color, 0.0, 1.0);
}
`;

/* ---------- 官方 light preset 参数（extracted from 68654 chunk） ---------- */

const LIGHT_PRESET = {
  camState: {
    position: { x: 100, y: 0, z: 5000 },
    rotation: { x: 0, y: 0.019997333973150542, z: 0 },
    lookat: { x: 0, y: 0, z: 0 },
    zoom: 1,
  },
  materialProps: {
    speed: 1.2e-3, timeOffset: 17500,
    colorContrast: 1, colorSaturation: 0.85, colorHueShift: -0.00159265358979299,
    displaceFrequencyX: 0.005831, displaceFrequencyZ: 0.016001, displaceAmount: -14,
    positionX: 380, positionY: -301.7, positionZ: -11.0999999999999,
    rotationX: -0.449592653589793, rotationY: -0.117592653589793, rotationZ: 1.8744073464102,
    scaleX: 9, scaleY: 8, scaleZ: 5,
    twistFrequencyX: -0.65, twistFrequencyY: 0.41, twistFrequencyZ: -0.58,
    twistPowerX: 3.63, twistPowerY: 0.7, twistPowerZ: 3.95,
    glowRamp: 0.834, glowAmount: 1.98, glowPower: 0.806,
    lineThickness: 1, lineAmount: 1, lineDerivativePower: 1,
    lights: [],
  },
  guiState: { 'Post Processing': { blurAmount: 0.02, grainAmount: 1.1 } },
};

/* ---------- 几何体（官方 folded 变换） ---------- */

function foldedGeometry(width = 400, height = 400, subX = 128, subY = 256) {
  const geo = new THREE.PlaneGeometry(width, height, subX, subY);
  const pos = geo.attributes.position;
  const uv = geo.attributes.uv;
  const parabola = (e, k) => Math.pow(4 * e * (1 - e), k);
  const mapLinear = (v, a1, b1, a2, b2) => a2 + ((v - a1) * (b2 - a2)) / (b1 - a1);
  const axisX = new THREE.Vector3(1, 0, 0);
  const axisY = new THREE.Vector3(0, 1, 0);
  const p = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    let x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
    const v = uv.getY(i);
    const r = 4 - 2 * parabola(v, 9.5);
    if (x < -16) z += r;
    else if (x < 16) {
      z = Math.cos(mapLinear(x, -16, 16, 0, Math.PI)) * r;
      x = Math.cos(mapLinear(x, -16, 16, -Math.PI / 2, Math.PI / 2)) * r - 16;
    } else { z -= r; x = -x; }
    x += width / 4;
    p.set(x, y, z).applyAxisAngle(axisX, -Math.PI / 2).applyAxisAngle(axisY, -Math.PI / 2);
    pos.setXYZ(i, p.x, p.y, p.z);
  }
  pos.needsUpdate = true;
  geo.computeVertexNormals();
  return geo;
}

/* ---------- WaveAnimation 主类 ---------- */

export class WaveAnimation {
  constructor(container, opts = {}) {
    this.container = container;
    this.options = opts;
    this.config = LIGHT_PRESET;
    this.clearColor = new THREE.Color(1, 1, 1);
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.mouseVector = new THREE.Vector2(0, 0);
    this.pausedAtTime = null;
    this.lastDrawTime = null;
    this.rafId = null;
    this.frame = 0;
    this.loaded = false;

    this.renderer = new THREE.WebGLRenderer({
      canvas: opts.canvas,
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true,
    });
    this.renderer.setClearColor(0xffffff, 0);
    this.renderer.setPixelRatio(this.dpr);

    this.scene = new THREE.Scene();
    const cam = this.config.camState;
    this.camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 20000);
    this.camera.position.set(cam.position.x, cam.position.y, cam.position.z);
    this.camera.rotation.x = cam.rotation.x;
    this.camera.rotation.y = cam.rotation.y;
    this.camera.rotation.z = cam.rotation.z;
    this.camera.zoom = cam.zoom;
    this.camera.lookAt(cam.lookat.x, cam.lookat.y, cam.lookat.z);

    // WaveMesh
    this.waveMesh = this.createWaveMesh();
    this.scene.add(this.waveMesh.mesh);

    this.loadPaletteTexture();
    this.sizeCamera();
    this.updateConfig(this.config.materialProps, this.clearColor);
  }

  createWaveMesh() {
    const props = this.config.materialProps;
    const uniforms = {
      u_time: { value: 0 },
      u_speed: { value: 4e-5 },
      u_resolution: { value: new THREE.Vector2(1, 1) },
      u_paletteTexture: { value: null },
      u_lutTexture: { value: null },
      u_blueNoiseTexture: { value: null },
      u_colorContrast: { value: 1 },
      u_colorSaturation: { value: 1 },
      u_colorHueShift: { value: 0 },
      u_displaceFrequencyX: { value: 2.25 },
      u_displaceFrequencyZ: { value: 2.25 },
      u_displaceAmount: { value: 0 },
      u_twistFrequencyY: { value: 0 },
      u_twistFrequencyX: { value: 0 },
      u_twistFrequencyZ: { value: 0 },
      u_twistPowerY: { value: 1 },
      u_twistPowerX: { value: 1 },
      u_twistPowerZ: { value: 1 },
      u_glowAmount: { value: 0.01 },
      u_glowPower: { value: 0.01 },
      u_glowRamp: { value: 1 },
      u_mousePosition: { value: new THREE.Vector2(0, 0) },
      u_lights: { value: Array(10).fill(null) },
      u_numLights: { value: 1 },
      u_lineAmount: { value: 450 },
      u_lineThickness: { value: 0.01 },
      u_lineDerivativePower: { value: 0.9 },
      u_maxWidth: { value: 1232 },
      u_clearColor: { value: new THREE.Color(1, 1, 1) },
      u_numNoiseBands: { value: 0 },
      u_noiseBandBounds: { value: [new THREE.Vector4(0, 1, 0, 1), new THREE.Vector4(0, 1, 0, 1)] },
      u_noiseBandParams: { value: [new THREE.Vector4(0.1, 0.2, 600, 0.9), new THREE.Vector4(0.1, 0.2, 600, 0.9)] },
      u_noiseBandParabolaPower: { value: new Float32Array([3, 3]) },
    };

    const material = new THREE.ShaderMaterial({
      uniforms,
      vertexShader: VERTEX_SHADER,
      fragmentShader: FRAGMENT_SHADER,
      defines: { MAX_NOISE_BANDS: 2 },
      depthWrite: true,
      depthTest: true,
      side: THREE.DoubleSide,
      colorWrite: true,
      transparent: true,
      blending: THREE.CustomBlending,
      blendEquation: THREE.AddEquation,
      blendSrc: THREE.SrcColorFactor,
      blendDst: THREE.ZeroFactor,
    });

    const mesh = new THREE.Mesh(foldedGeometry(), material);
    // light preset 初始值
    mesh.position.set(props.positionX, props.positionY, props.positionZ);
    mesh.rotation.set(props.rotationX, props.rotationY, props.rotationZ);
    mesh.scale.set(props.scaleX, props.scaleY, props.scaleZ);
    return { mesh, material, uniforms };
  }

  updateConfig(props, clearColor) {
    const u = this.waveMesh.uniforms;
    u.u_speed.value = props.speed;
    u.u_colorContrast.value = props.colorContrast;
    u.u_colorSaturation.value = props.colorSaturation;
    u.u_colorHueShift.value = props.colorHueShift;
    u.u_displaceFrequencyX.value = props.displaceFrequencyX;
    u.u_displaceFrequencyZ.value = props.displaceFrequencyZ;
    u.u_displaceAmount.value = props.displaceAmount;
    u.u_twistFrequencyX.value = props.twistFrequencyX;
    u.u_twistFrequencyY.value = props.twistFrequencyY;
    u.u_twistFrequencyZ.value = props.twistFrequencyZ;
    u.u_twistPowerX.value = props.twistPowerX;
    u.u_twistPowerY.value = props.twistPowerY;
    u.u_twistPowerZ.value = props.twistPowerZ;
    u.u_glowAmount.value = props.glowAmount;
    u.u_glowPower.value = props.glowPower;
    u.u_glowRamp.value = props.glowRamp;
    u.u_lineThickness.value = props.lineThickness;
    u.u_lineAmount.value = props.lineAmount;
    u.u_lineDerivativePower.value = props.lineDerivativePower;
    u.u_clearColor.value = clearColor;
    u.u_numLights.value = (props.lights || []).length;
    if (props.noiseBands && props.noiseBands.length) {
      this.waveMesh.material.defines.USE_NOISE_BANDS = true;
      this.waveMesh.material.needsUpdate = true;
      this.syncNoiseBandUniforms(props.noiseBands);
    }
  }

  syncNoiseBandUniforms(bands) {
    const u = this.waveMesh.uniforms;
    for (let i = 0; i < bands.length; i++) {
      const b = bands[i];
      u.u_noiseBandBounds.value[i].set(b.startX, b.endX, b.startY, b.endY);
      u.u_noiseBandParams.value[i].set(b.feather, b.strength, b.frequency, b.colorAttenuation);
      u.u_noiseBandParabolaPower.value[i] = b.parabolaPower;
    }
    u.u_numNoiseBands.value = bands.length;
  }

  loadPaletteTexture() {
    // 官网首页暖色波浪用的是 palette-alt（橙/粉/珊瑚渐变）；
    // palette-hero 实际是冷色紫蓝（其他页面皮肤），名字有误导。
    const url = this.options.paletteUrl || 'assets/palette-alt.png';
    const tex = this.options.paletteTexture;
    if (tex) {
      this.waveMesh.uniforms.u_paletteTexture.value = tex;
      this.onLoad();
      return;
    }
    new THREE.TextureLoader().load(url, t => {
      t.colorSpace = THREE.SRGBColorSpace;
      t.magFilter = THREE.LinearFilter;
      t.minFilter = THREE.LinearMipmapLinearFilter;
      t.generateMipmaps = true;
      t.wrapS = THREE.ClampToEdgeWrapping;
      t.wrapT = THREE.ClampToEdgeWrapping;
      this.waveMesh.uniforms.u_paletteTexture.value = t;
      this.onLoad();
    }, undefined, () => this.onLoad());
  }

  onLoad() {
    this.loaded = true;
    this.container.classList.add('hero-wave--drawn');
    this.start();
  }

  sizeCamera() {
    // display:none 时 clientWidth/Height 为 0；保留上次有效尺寸，避免把画布锁死成 1x1。
    let w = this.container.clientWidth;
    let h = this.container.clientHeight;
    if (w < 2 || h < 2) {
      w = this._lastWidth || Math.max(window.innerWidth - 240, 320);
      h = this._lastHeight || Math.min(window.innerHeight * 0.68, 826);
    } else {
      this._lastWidth = w;
      this._lastHeight = h;
    }
    this.camera.left = -w / 2;
    this.camera.right = w / 2;
    this.camera.top = h / 2;
    this.camera.bottom = -h / 2;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h, false);
    this.waveMesh.uniforms.u_resolution.value.set(w * this.dpr, h * this.dpr);
  }

  onMouseMove(x, y) {
    const rect = this.container.getBoundingClientRect();
    this.mouseVector.set(
      ((x - rect.left) / rect.width) * 2 - 1,
      -(((y - rect.top) / rect.height) * 2 - 1)
    );
  }

  get paused() { return this._paused; }
  set paused(v) {
    if (v && !this._paused) {
      this.resumedAtTime = null;
      this.pausedAtTime = this.lastDrawTime;
      this.lastDrawTime = null;
    }
    this._paused = v;
  }

  start() {
    if (this.rafId) return;
    this.startTime = performance.now();
    this.animate();
  }

  animate = () => {
    this.rafId = requestAnimationFrame(this.animate);
    this.frame++;
    // 首页隐藏或显式暂停时跳过渲染，避免 0 尺寸画布继续空转。
    if (this._paused) return;
    const home = document.getElementById('page-home');
    if (home && !home.classList.contains('active')) return;

    const now = performance.now();
    if (this.lastDrawTime === null) this.lastDrawTime = now;
    const elapsed = now - this.startTime;
    this.lastDrawTime = now;

    this.waveMesh.uniforms.u_time.value = this.config.materialProps.timeOffset + elapsed;
    this.waveMesh.uniforms.u_mousePosition.value.copy(this.mouseVector);
    this.renderer.render(this.scene, this.camera);
  };

  dispose() {
    if (this.rafId) cancelAnimationFrame(this.rafId);
    this.waveMesh.mesh.geometry.dispose();
    this.waveMesh.material.dispose();
    this.renderer.dispose();
  }
}

/* ---------- 工厂：WebGL 可用性检测 + 实例化 ---------- */

export function initHeroWave(container, opts = {}) {
  if (!container) return null;
  const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduced) {
    console.warn('[hero-wave] prefers-reduced-motion，回退静态图');
    return null;
  }

  let canvas = container.querySelector('canvas');
  if (!canvas) {
    canvas = document.createElement('canvas');
    canvas.className = 'hero-wave-animation__canvas';
    container.appendChild(canvas);
  }

  try {
    const wave = new WaveAnimation(container, { ...opts, canvas });
    const onMove = e => wave.onMouseMove(e.clientX, e.clientY);
    container.addEventListener('mousemove', onMove);
    const onResize = () => wave.sizeCamera();
    window.addEventListener('resize', onResize);
    wave._cleanup = () => {
      container.removeEventListener('mousemove', onMove);
      window.removeEventListener('resize', onResize);
    };
    return wave;
  } catch (err) {
    console.warn('[hero-wave] 初始化失败，回退静态图:', err);
    document.body.setAttribute('data-wave-failed', 'init-error');
    return null;
  }
}