import React, { useEffect, useRef } from 'react';

const LUT_W = 768;
const LUT_H = 768;
const CRITICAL_IMPACT = Math.sqrt(27);
const IMPACT_SPAN = 42;
const CAMERA_ELEVATION = (16 * Math.PI) / 180;
const TIME_SCALE = 0.58;
const TONE_EXP = 0.82;
const TONE_GAIN = 1.02;
const PAGE_BG_GL = [8, 13, 21].map((v) => (v / 255).toFixed(8)).join(', ');
const INNER_RAY_RANGE = Math.sqrt((CRITICAL_IMPACT - 0.08) / IMPACT_SPAN);
const TWO_PI = Math.PI * 2;

const ZOOM_LOG_MAX = Math.log(12);
const ZOOM_START = 0.495;
const ZOOM_MID = 1.6;
const ZOOM_SIDE = 0.79;
const ZOOM_ORBIT_LOG = Math.log(1.4);
const AIM_Y_OFFSET = 0.234;
const AIM_X_SIDE = 0.24;
const AIM_Y_SIDE = 0.005 - 0.05; // -0.045
const TARGET_ZOOM_DEFAULT = Math.exp(ZOOM_LOG_MAX);
const SHADOW_SCREEN_RADIUS = (0.93 * 0.86 * Math.sqrt(27)) / 26;

let cachedPhotonLUT = null;

function clamp01(value, max = 1) {
  return Math.min(max, Math.max(0, value));
}

function smootherstep(edge0, edge1, x) {
  const r = clamp01((x - edge0) / (edge1 - edge0), 1);
  return r * r * r * (r * (6 * r - 15) + 10);
}

function smoothstep(edge0, edge1, x) {
  const r = clamp01((x - edge0) / (edge1 - edge0), 1);
  return r * r * (3 - 2 * r);
}

function inverseToneMap(rgb) {
  return rgb
    .map((channel) => {
      const normalized = (channel / 255) ** (1 / TONE_EXP);
      return (-Math.log1p(-normalized) / TONE_GAIN).toFixed(8);
    })
    .join(', ');
}

function buildPhotonPathsLUT() {
  if (cachedPhotonLUT) return cachedPhotonLUT;
  const lut = new Uint8Array(LUT_W * LUT_H * 2);
  const step = TWO_PI / 767;
  const accel = (u) => u * (3 * u - 1);

  for (let col = 0; col < LUT_W; col++) {
    const sParam = (col / 767) * (1 + INNER_RAY_RANGE) - INNER_RAY_RANGE;
    const b = CRITICAL_IMPACT + sParam * Math.abs(sParam) * IMPACT_SPAN;
    let u = 0;
    let du = 1 / b;

    for (let row = 1; row < LUT_H; row++) {
      if (u < 0.5 && (u > 0 || du > 0)) {
        const k1du = accel(u);
        const u2 = u + (du * step) / 2;
        const du2 = du + (k1du * step) / 2;
        const k2du = accel(u2);
        const u3 = u + (du2 * step) / 2;
        const du3 = du + (k2du * step) / 2;
        const k3du = accel(u3);
        const u4 = u + du3 * step;
        const du4 = du + k3du * step;

        u = Math.min(0.5, Math.max(0, u + ((du + 2 * du2 + 2 * du3 + du4) * step) / 6));
        du += ((k1du + 2 * k2du + 2 * k3du + accel(u4)) * step) / 6;
      }
      const encoded = Math.round(u * 131070);
      const idx = (row * LUT_W + col) * 2;
      lut[idx] = encoded >> 8;
      lut[idx + 1] = encoded & 255;
    }
  }

  cachedPhotonLUT = lut;
  return cachedPhotonLUT;
}

function computeTargetZoom(width, height) {
  const aspect = width / Math.max(1, height);
  const cropX = Math.max(1, aspect / 1.5);
  const cropY = Math.max(1, 1.5 / aspect);
  return (1.12 * (0.5 * Math.hypot(1.5 * cropX, cropY))) / SHADOW_SCREEN_RADIUS;
}

function computeCameraState(p, targetZoom = TARGET_ZOOM_DEFAULT, isDesktop = 0) {
  const side = isDesktop * (1 - smootherstep(0.18, 0.3, p));
  const zoomBase = ZOOM_START + 1.105 * smootherstep(0, 0.18, p);
  const zoomStart = zoomBase + Math.max(0, ZOOM_SIDE - zoomBase) * side;
  const plunge = smootherstep(0.66, 0.88, p);
  const s = clamp01((p - 0.66) / 0.22, 1);
  const rush = 16 * s * s * (1 - s) * (1 - s);
  const logTarget = Math.log(Math.max(targetZoom, ZOOM_MID * Math.exp(ZOOM_ORBIT_LOG)));

  return {
    zoom: Math.exp(
      Math.log(zoomStart) +
        ZOOM_ORBIT_LOG * smootherstep(0.18, 0.66, p) +
        (logTarget - Math.log(ZOOM_MID) - ZOOM_ORBIT_LOG) * plunge
    ),
    orbit: TWO_PI * smootherstep(0.1, 0.58, p),
    center: smootherstep(0.3, 0.62, p),
    plunge,
    depth: plunge,
    rush,
    spaceMix: smootherstep(0.88, 0.98, p),
    spaceTravel: smootherstep(0.86, 1.0, p) * 0.6,
    exit: smootherstep(0.9, 1.0, p),
    rise:
      0.12 * isDesktop * smootherstep(0, 0.25, p) +
      (1 - 0.12 * isDesktop) * smootherstep(0.25, 0.7, p),
    side,
  };
}

const VERTEX_SHADER = `
  attribute vec2 position;
  varying vec2 uv;
  void main() {
    uv = position * vec2(0.5, -0.5) + 0.5;
    gl_Position = vec4(position, 0.0, 1.0);
  }
`;

const FRAGMENT_SHADER = `
  precision highp float;
  varying vec2 uv;
  uniform vec2 crop;
  uniform float phase;
  uniform float viewZoom;
  uniform float orbitAngle;
  uniform vec2 cameraAim;
  uniform float spaceMix;
  uniform float spaceTravel;
  uniform float incline;
  uniform float sidePose;
  uniform float skyPixel;
  uniform float depth;
  uniform float rush;
  uniform sampler2D photonPaths;

  const float pi = 3.14159265;
  const float cameraElevation = ${CAMERA_ELEVATION.toFixed(8)};
  const float criticalImpact = ${CRITICAL_IMPACT.toFixed(8)};
  const float impactSpan = ${IMPACT_SPAN.toFixed(1)};
  const float innerRayRange = ${INNER_RAY_RANGE.toFixed(8)};
  const vec3 pageBackground = vec3(${PAGE_BG_GL});
  const vec3 copper = vec3(${inverseToneMap([198, 87, 47])});
  const vec3 amber = vec3(${inverseToneMap([244, 165, 83])});
  const vec3 hotPlasma = vec3(${inverseToneMap([252, 215, 167])});
  const float diskSize = 0.93;
  const float meteorDuration = 4.8;

  float hash(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
  }

  float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
      mix(hash(i + vec2(0.0, 1.0)), hash(i + 1.0), f.x),
      f.y
    );
  }

  float radiusAt(float ray, float theta) {
    vec2 texel = vec2(ray, theta / (2.0 * pi)) * vec2(767.0, 767.0) + 0.5;
    vec4 encoded = texture2D(photonPaths, texel / vec2(768.0, 768.0));
    return 514.0 / max(0.001, encoded.r * 256.0 + encoded.a);
  }

  vec4 diskAt(float r, float phi, float angularMomentum, float path) {
    if (r < 5.2 || r > 36.0) return vec4(0.0);
    float inner = smoothstep(5.3, 7.5, r);
    float outer = 1.0 - smoothstep(18.0, 36.0, r);
    float omega = pow(r, -1.5);
    float drift = phi - phase * 0.62;
    vec2 orbit = vec2(cos(drift), sin(drift));
    float cloud = noise(orbit * 5.0 + vec2(r * 0.54, r * 0.73));

    float shear = phi - phase * 0.96 + r * 0.20 + 0.52 * cloud;
    vec2 flow = vec2(cos(shear), sin(shear));
    float threads = noise(flow * 12.0 + vec2(r * 3.2, -r * 2.2));
    float whorl = noise(flow * 7.5 + vec2(r * 0.52, r * 1.1));
    float eddies = noise(flow * 26.0 + vec2(r * 6.1, r * 3.9) + whorl * 2.0);
    float grain = 0.27 + 0.91 * cloud * cloud + 0.39 * whorl + 0.44 * threads * threads + 0.16 * eddies;
    float shifts = sqrt(1.0 - 3.0 / r) / (1.0 - omega * angularMomentum);
    float brightness = 5.0 * inner * outer * pow(7.0 / r, 1.7) * pow(shifts, 3.0) * grain;
    float heat = pow(7.5 / r, 0.72) * shifts;
    vec3 tint = mix(copper, amber, smoothstep(0.36, 0.88, heat));
    float hotCore = smoothstep(1.25, 3.8, brightness) * smoothstep(0.63, 1.02, heat);
    vec3 glow = mix(tint, hotPlasma, hotCore) * brightness * path;
    return vec4(glow, inner * outer * 0.95);
  }

  vec3 starLayer(vec2 position, float density, float key, float threshold, float intensity) {
    vec2 grid = position * density;
    vec2 cell = floor(grid);
    float seed = hash(cell + key);
    if (seed < threshold) return vec3(0.0);

    vec2 offset = vec2(hash(cell + key + 3.2), hash(cell + key + 6.7));
    vec2 delta = fract(grid) - mix(vec2(0.32), vec2(0.68), offset);
    float radius = length(delta);
    float power = hash(cell + key + 14.4);
    float bright = smoothstep(0.77, 1.0, power);
    float rate = mix(1.6, 4.2, hash(cell + key + 21.7));
    float shimmer = sin(phase * rate + offset.y * 32.0) * 0.6
      + sin(phase * rate * 2.37 + offset.x * 17.0) * 0.4;
    float sparkle = pow(max(0.0, sin(phase * rate * 0.31 + seed * 61.0)), 40.0);
    float flicker = 0.22 + 0.78 * smoothstep(-0.85, 0.95, shimmer) + 1.4 * sparkle * bright;
    float core = exp2(-radius * radius * mix(980.0, 445.0, bright));
    float glow = exp2(-radius * radius * 110.0) * (0.042 + bright * 0.105);
    vec2 axis = abs(delta);
    float rays = exp2(-dot(axis, vec2(26.0, 215.0))) +
      exp2(-dot(axis, vec2(215.0, 26.0)));
    float falloff = 1.0 - smoothstep(0.11, 0.21, radius);

    float behind = -delta.x;
    float wakeProgress = clamp(behind / 0.20, 0.0, 1.0);
    float bend = mix(-0.037, 0.037, step(0.5, offset.x)) *
      sin(wakeProgress * 2.0 * pi) * sin(wakeProgress * pi);
    float wakeHeight = 0.35 * behind + bend;
    float wakeWidth = mix(0.025, 0.012, wakeProgress);
    float wakeDistance = (delta.y - wakeHeight) / wakeWidth;
    float wake = exp2(-wakeDistance * wakeDistance) * smoothstep(0.0, 0.033, behind) *
      (1.0 - smoothstep(0.05, 0.20, behind));
    float light = (core + glow + (0.20 + 0.9 * sparkle) * bright * rays) * falloff + 0.59 * bright * wake;
    vec3 tint = offset.y > 0.62 ? vec3(1.0, 0.63, 0.20) : vec3(0.90, 0.94, 1.0);
    return tint * light * flicker * intensity * mix(0.28, 1.0, power);
  }

  vec3 starfield(vec2 far, vec2 near) {
    far += vec2(-0.0035 * phase, 0.0018 * phase + 0.004 * sin(0.41 * phase));
    near += vec2(-0.011 * phase, 0.0055 * phase + 0.012 * sin(0.53 * phase));
    return starLayer(far, 67.0, 17.0, 0.989, 0.52) +
      starLayer(near, 28.0, 63.0, 0.980, 1.8);
  }

  void meteorState(float edge, out float headX, out vec4 track, out vec3 tint) {
    float time = mod(phase / 0.58, 21.0);
    float start = 0.85;
    track = vec4(1.0, 0.55, 0.015, 0.10);
    tint = vec3(1.0, 0.64, 0.25);
    if (time >= 14.1) {
      start = 14.1;
      track = vec4(1.0, -0.40, 0.055, -0.12);
      tint = vec3(1.0, 0.75, 0.44);
    } else if (time >= 7.45) {
      start = 7.45;
      track = vec4(-1.0, -0.52, 0.034, 0.095);
      tint = vec3(0.76, 0.89, 1.0);
    }
    float t = (time - start) / meteorDuration;
    headX = 0.0;
    if (t < 0.0 || t >= 1.0) {
      tint = vec3(0.0);
      return;
    }
    headX = track.x * mix(-edge, edge, t);
  }

  vec3 meteorLight(vec2 screen, float headX, vec4 track, vec3 tint, float edge, float radius) {
    if (tint.r == 0.0) return vec3(0.0);
    float deltaX = (screen.x - headX) * track.x;
    if (deltaX < -0.14 || deltaX > 0.018) return vec3(0.0);

    float pathX = screen.x + cameraAim.x;
    float bendAngle = pi * pathX / edge;
    float bendSide = track.x * sign(track.w) * (1.0 - smoothstep(1.7, 3.2, viewZoom));
    float bendSpan = radius * 3.2;
    float bendStart = clamp((pathX * track.x + radius * 0.6) / bendSpan, 0.0, 1.0);
    float sling = bendStart * bendStart * (3.0 - 2.0 * bendStart);
    float pathY = track.y * pathX + track.w * sin(bendAngle) - cameraAim.y + track.z
      + bendSide * 0.11 * sling;
    float slope = track.y + track.w * (pi / edge) * cos(bendAngle)
      + bendSide * 0.11 * 6.0 * bendStart * (1.0 - bendStart) * track.x / bendSpan;
    float stretch = sqrt(1.0 + slope * slope);
    float along = deltaX * stretch;
    float across = abs(screen.y - pathY) / stretch;
    float width = max(0.0009, 0.6 * skyPixel);
    if (along < -0.14 || along > 0.018 || across > width * 10.0 + 0.005) return vec3(0.0);

    float tail = clamp(-along / 0.14, 0.0, 1.0);
    float narrow = width * mix(1.42, 0.55, tail);
    float streak = exp2(-pow(across / narrow, 2.0));
    float glow = exp2(-pow(across / (narrow * 3.1), 2.0));
    float falloff = pow(1.0 - tail, 2.4) * (1.0 - smoothstep(0.0, 0.013, along));
    vec2 tip = vec2(along / max(0.0034, skyPixel), across / (width * 1.42));
    float core = exp2(-dot(tip, tip));
    return tint * (0.84 * streak + 0.22 * glow) * falloff + vec3(1.5, 1.38, 1.17) * core;
  }

  vec3 meteorShower(vec2 screen, float edge) {
    vec3 total = vec3(0.0);
    for (int i = 0; i < 7; i++) {
      float fi = float(i);
      float period = mix(4.5, 12.0, hash(vec2(fi, 1.7)));
      float t = phase / 0.58 + hash(vec2(fi, 9.1)) * period;
      float cycle = floor(t / period);
      float duration = mix(0.6, 2.6, hash(vec2(fi, cycle + 3.3)));
      float local = t - cycle * period;
      if (local > duration) continue;
      float k = local / duration;
      float size = mix(0.35, 1.7, pow(hash(vec2(fi, cycle + 5.1)), 1.6));
      float dir = hash(vec2(fi, cycle + 7.7)) < 0.5 ? -1.0 : 1.0;
      float heading = mix(0.22, 0.8, hash(vec2(fi, cycle + 2.2)));
      vec2 v = vec2(dir * cos(heading), -sin(heading));
      vec2 start = vec2(
        mix(-edge, edge, hash(vec2(fi, cycle + 4.4))),
        mix(0.05, 0.5, hash(vec2(fi, cycle + 6.6)))
      );
      vec2 head = start + v * mix(0.45, 1.2, hash(vec2(fi, cycle + 8.8))) * k;
      vec2 d = screen - head;
      float along = dot(d, v);
      float across = dot(d, vec2(-v.y, v.x));
      float len = 0.05 + 0.17 * size;
      if (along > 0.02 || along < -len) continue;
      float tail = clamp(-along / len, 0.0, 1.0);
      float width = max(0.7 * skyPixel, 0.0011 * size) * mix(1.0, 0.25, tail);
      float streak = exp2(-pow(across / width, 2.0)) * pow(1.0 - tail, 2.2) * step(along, 0.0);
      float halo = exp2(-dot(d, d) / (width * width * 9.0));
      float fade = sin(k * pi) * mix(0.5, 1.0, size / 1.7);
      vec3 tint = mix(vec3(1.0, 0.66, 0.3), vec3(0.75, 0.88, 1.0), hash(vec2(fi, cycle + 11.0)));
      total += (tint * streak * 0.9 + vec3(1.4, 1.3, 1.15) * halo) * fade;
    }
    return total;
  }

  vec3 toneMap(vec3 color, vec3 base) {
    vec3 light = pow(1.0 - exp(-color * 1.02), vec3(0.82));
    return mix(base, vec3(1.0), light);
  }

  vec3 openSpace(vec2 screen) {
    vec2 direction = vec2(-0.24, 0.13) * spaceTravel;
    vec2 near = screen / (1.0 + 0.91 * spaceTravel) + direction;
    vec2 far = screen / (1.0 + 0.27 * spaceTravel) + direction * 0.34;
    vec2 dust = far * vec2(3.4, 7.3);
    float cloud = noise(dust + 0.45 * noise(dust * 3.1))
      * (0.45 + 0.55 * noise(dust * 2.05 + 3.7));
    float band = screen.y - 0.31 * screen.x + 0.08 + (cloud - 0.4) * 0.26;
    float nebula = exp(-band * band * 11.0) * cloud * cloud;
    vec3 color = vec3(0.021, 0.055, 0.046) * nebula;
    color += meteorShower(screen, 0.75 * crop.x + 0.18) * spaceMix;
    return toneMap(color + starfield(far, near), pageBackground);
  }

  void main() {
    vec2 screen = (uv - 0.5) * crop * vec2(1.5, -1.0);
    if (spaceMix >= 1.0) {
      gl_FragColor = vec4(openSpace(screen), 1.0);
      return;
    }

    float orbitX = sin(orbitAngle);
    float orbitY = 1.0 - cos(orbitAngle);
    float calm = 1.0 - incline;
    float elevation = mix(cameraElevation + calm * (0.19 * orbitX - 0.031 * orbitY) - 0.10 * sidePose, 1.5533, incline);
    float inclinationSin = cos(elevation);
    float inclinationCos = sin(elevation);
    float roll = 0.175 + calm * (0.34 * orbitX + 0.12 * orbitY) - 0.6113 * sidePose;
    mat2 diskTilt = mat2(cos(roll), -sin(roll), sin(roll), cos(roll));
    vec2 sky = diskTilt * (screen / viewZoom) / (1.0 + 0.9 * depth * depth);

    float meteorHeadX;
    vec4 meteorTrack;
    vec3 meteorTint;
    float meteorEdge = 0.75 * crop.x + 0.18;
    meteorState(meteorEdge, meteorHeadX, meteorTrack, meteorTint);

    float diskZoom = viewZoom * diskSize;
    float impactScale = diskZoom * 0.86;
    vec2 centered = (screen + cameraAim) / impactScale;

    float outer = smoothstep(0.235, 0.56, length(centered)) * (1.0 - incline);
    float extraRoll = roll - 0.175;
    mat2 squashTurn = mat2(cos(extraRoll), -sin(extraRoll), sin(extraRoll), cos(extraRoll));
    mat2 referenceTilt = mat2(cos(0.175), -sin(0.175), sin(0.175), cos(0.175));
    vec2 p = referenceTilt * ((squashTurn * centered) / mix(vec2(1.0), vec2(0.92, 0.69), outer));
    float impact = length(p) * 26.0;
    vec2 tangent = p / max(length(p), 0.00001);
    float theta = atan(inclinationCos, -inclinationSin * tangent.y);
    float signedImpact = impact - criticalImpact;
    float t = sign(signedImpact) * sqrt(abs(signedImpact) / impactSpan);
    float ray = clamp((t + innerRayRange) / (1.0 + innerRayRange), 0.0, 1.0);

    float phi = atan(
      tangent.y * inclinationCos * sin(theta) - inclinationSin * cos(theta),
      tangent.x * sin(theta) + 0.00001
    ) + orbitAngle;
    float angularMomentum = -p.x * 26.0 * inclinationSin;
    vec4 nearDisk = diskAt(radiusAt(ray, theta), phi, angularMomentum, 1.0);
    vec4 farDisk = diskAt(radiusAt(ray, theta + pi), phi + pi, angularMomentum, 0.94);

    float shadow = smoothstep(criticalImpact - 0.025, criticalImpact + 0.045, impact);
    float cloud = noise(sky * 4.1 + 18.0) * noise(sky * 8.8 - 5.0);
    float field = length(sky * vec2(1.1, 2.0));
    float haze = exp(-field * field * 2.35) * (0.23 + cloud * 0.50);
    float corona = exp(-abs(impact - 6.2) * 0.42) * 0.11
      * exp(-pow(abs(p.y - 0.05) * 5.3, 2.0)) * (0.4 + cloud);
    float edgeHeight = p.y + 0.07;
    float edgeFlow = noise(vec2(p.x * 5.0 - phase * 0.12, edgeHeight * 25.0));
    float outskirts = smoothstep(0.42, 0.72, abs(p.x))
      * exp(-abs(edgeHeight) * (5.5 + edgeFlow * 5.0))
      * (0.35 + edgeFlow * 0.65) * (1.0 - smoothstep(1.0, 1.8, abs(p.x)));
    float holeX = 2.0 * (screen.x + cameraAim.x) / (crop.x * 1.5);
    float portraitSpread = max(1.0, crop.y / (crop.x * 1.5));
    float diskFraming = 1.0 - smoothstep(0.82, 0.98, abs(holeX) / (diskZoom * portraitSpread));
    vec3 disk = (farDisk.rgb * (1.0 - nearDisk.a) + nearDisk.rgb) * diskFraming;
    float diskLuminance = dot(disk, vec3(0.2126, 0.7152, 0.0722));
    float backgroundTransmission = exp(-diskLuminance * 2.6);
    float rim = exp2(-abs(signedImpact - 0.025) * 29.0) * (0.20 + 0.24 * max(0.0, tangent.y));

    vec2 farShift = vec2(0.12, -0.06) * orbitX;
    vec2 nearShift = vec2(0.29, -0.15) * orbitX;
    vec3 stars;
    float edgeWeight = clamp(dot(screen, screen) * 1.6, 0.0, 1.0);
    float streak = 0.07 * rush + 0.025 * depth * edgeWeight;
    if (streak > 0.002) {
      vec3 streaked = vec3(0.0);
      for (int i = 0; i < 6; i++) {
        float k = float(i) / 5.0;
        vec2 q = sky * (1.0 - streak * k);
        vec3 tint = mix(vec3(1.0, 0.80, 0.70), vec3(0.70, 0.86, 1.0), k);
        streaked += starfield(q + farShift, q + nearShift) * tint;
      }
      stars = streaked * (1.0 / 6.0) * (1.0 + 0.5 * depth);
    } else {
      stars = starfield(sky + farShift, sky + nearShift);
    }

    vec3 color = (vec3(0.061, 0.030, 0.014) * (haze + corona + 0.42 * outskirts) +
      amber * rim * backgroundTransmission) * shadow + stars * backgroundTransmission + disk;
    float pull = depth * exp(-dot(screen, screen) * 2.2);
    color *= mix(vec3(1.0), vec3(0.82, 0.98, 1.35), 0.6 * pull) * (1.0 + 0.4 * pull);
    float shadowRadius = impactScale * criticalImpact / 26.0;
    color += meteorShower(screen, meteorEdge) * exp(-diskLuminance * 19.0) * shadow;
    color += meteorLight(screen, meteorHeadX, meteorTrack, meteorTint, meteorEdge, shadowRadius) *
      exp(-diskLuminance * 19.0);

    vec3 mapped = toneMap(color, pageBackground * shadow * backgroundTransmission);
    float lightCoverage = max(mapped.r, max(mapped.g, mapped.b));
    float coverage = mix(lightCoverage, 1.0, shadow);
    if (spaceMix > 0.0) mapped = mix(mapped, openSpace(screen), spaceMix);
    gl_FragColor = vec4(mapped, mix(coverage, 1.0, spaceMix));
  }
`;

function createBlackHoleRenderer(gl) {
  const program = gl.createProgram();
  if (!program) return null;

  const shaders = [
    [gl.VERTEX_SHADER, VERTEX_SHADER],
    [gl.FRAGMENT_SHADER, FRAGMENT_SHADER],
  ];
  const compiled = [];

  for (const [type, source] of shaders) {
    const shader = gl.createShader(type);
    if (!shader) continue;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      console.error('BlackHole shader compile error:', gl.getShaderInfoLog(shader));
    }
    gl.attachShader(program, shader);
    compiled.push(shader);
  }

  gl.linkProgram(program);
  compiled.forEach((s) => gl.deleteShader(s));

  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.error('BlackHole program link error:', gl.getProgramInfoLog(program));
    gl.deleteProgram(program);
    return null;
  }

  gl.useProgram(program);

  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);

  const positionLoc = gl.getAttribLocation(program, 'position');
  gl.enableVertexAttribArray(positionLoc);
  gl.vertexAttribPointer(positionLoc, 2, gl.FLOAT, false, 0, 0);

  const texture = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, texture);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texImage2D(
    gl.TEXTURE_2D,
    0,
    gl.LUMINANCE_ALPHA,
    LUT_W,
    LUT_H,
    0,
    gl.LUMINANCE_ALPHA,
    gl.UNSIGNED_BYTE,
    buildPhotonPathsLUT()
  );

  gl.uniform1i(gl.getUniformLocation(program, 'photonPaths'), 0);

  const locCrop = gl.getUniformLocation(program, 'crop');
  const locPhase = gl.getUniformLocation(program, 'phase');
  const locZoom = gl.getUniformLocation(program, 'viewZoom');
  const locOrbit = gl.getUniformLocation(program, 'orbitAngle');
  const locAim = gl.getUniformLocation(program, 'cameraAim');
  const locSpaceMix = gl.getUniformLocation(program, 'spaceMix');
  const locSpaceTravel = gl.getUniformLocation(program, 'spaceTravel');
  const locIncline = gl.getUniformLocation(program, 'incline');
  const locSidePose = gl.getUniformLocation(program, 'sidePose');
  const locSkyPixel = gl.getUniformLocation(program, 'skyPixel');
  const locDepth = gl.getUniformLocation(program, 'depth');
  const locRush = gl.getUniformLocation(program, 'rush');

  let cropX = 1;
  let cropY = 1;

  return {
    resize() {
      const aspect = gl.canvas.width / Math.max(1, gl.canvas.height);
      cropX = Math.max(1, aspect / 1.5);
      cropY = Math.max(1, 1.5 / aspect);
      gl.viewport(0, 0, gl.canvas.width, gl.canvas.height);
      gl.uniform2f(locCrop, cropX, cropY);
      gl.uniform1f(locSkyPixel, cropY / Math.max(1, gl.canvas.height));
    },
    draw(phase, state, sideSign) {
      const sinOrbit = Math.sin(state.orbit);
      const oneMinusCos = 1 - Math.cos(state.orbit);
      const aimX =
        0.098 * sinOrbit * (1 - state.center) + AIM_X_SIDE * sideSign * cropX * state.side;
      const aimY =
        ((0.034 * cropY - 0.022 * oneMinusCos - AIM_Y_OFFSET * cropY) * (1 - state.side) -
          AIM_Y_SIDE * cropY * state.side) *
        (1 - state.center);

      state.aim = [aimX, aimY];

      gl.uniform1f(locPhase, phase);
      gl.uniform1f(locZoom, state.zoom);
      gl.uniform1f(locOrbit, state.orbit);
      gl.uniform2f(locAim, aimX, aimY);
      gl.uniform1f(locSpaceMix, state.spaceMix);
      gl.uniform1f(locSpaceTravel, state.spaceTravel);
      gl.uniform1f(locIncline, state.rise);
      gl.uniform1f(locSidePose, state.side);
      gl.uniform1f(locDepth, state.depth ?? 0);
      gl.uniform1f(locRush, state.rush ?? 0);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      return { cropX, cropY };
    },
    dispose() {
      gl.deleteTexture(texture);
      gl.deleteBuffer(buffer);
      gl.deleteProgram(program);
    },
  };
}

// Endurance-style 12-module orbiting ring spacecraft
const SHIP_MODULES = 12;
const SHIP_RX = 46;
const SHIP_RY = 13;
const COLOR_LIT = [214, 208, 198];
const COLOR_DARK = [58, 62, 72];
const COLOR_WARM = [255, 176, 112];
const SVG_NS = 'http://www.w3.org/2000/svg';
let shipUid = 0;

function lerpColor(a, b, t) {
  return [
    Math.round(a[0] + (b[0] - a[0]) * t),
    Math.round(a[1] + (b[1] - a[1]) * t),
    Math.round(a[2] + (b[2] - a[2]) * t),
  ];
}

function rgbStr(c) {
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

function createSvgNode(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
  return el;
}

function createShipModule(index, uid) {
  const group = createSvgNode('g');
  let panel = null;
  if (index % 2 === 0) {
    panel = createSvgNode('rect', {
      x: -9.4,
      y: -1.2,
      width: 4,
      height: 2.4,
      fill: `url(#bh-ship-panel-${uid})`,
      stroke: '#6a7385',
      'stroke-width': 0.2,
    });
    group.append(panel);
  }
  const top = createSvgNode('path');
  const face = createSvgNode('rect', { y: -2.6, height: 5 });
  const rim = createSvgNode('path', { 'stroke-width': 0.5 });
  const seams = createSvgNode('path', { stroke: '#00000040', 'stroke-width': 0.25 });
  const porthole = createSvgNode('rect', { y: -0.6, width: 0.9, height: 0.7, fill: '#ffe2b0' });
  group.append(top, face, rim, seams, porthole);
  return { group, top, face, rim, seams, porthole, panel };
}

function updateShipModule(mod, angle) {
  const x = Math.cos(angle) * SHIP_RX;
  const y = Math.sin(angle) * SHIP_RY;
  const rotDeg = (Math.atan2(Math.cos(angle) * SHIP_RY, -Math.sin(angle) * SHIP_RX) * 180) / Math.PI;
  const depthSin = Math.sin(angle);
  const lit = Math.max(0, 0.55 + 0.45 * depthSin - 0.25 * Math.cos(angle));
  const faceColor = lerpColor(COLOR_DARK, lerpColor(COLOR_LIT, COLOR_WARM, 0.25), lit);
  const width = 7 + 3.2 * Math.abs(depthSin);
  const half = width / 2;

  mod.group.setAttribute('transform', `translate(${x.toFixed(2)} ${y.toFixed(2)}) rotate(${rotDeg.toFixed(1)})`);
  if (mod.panel) mod.panel.setAttribute('x', (-half - 4.6).toFixed(2));
  mod.top.setAttribute(
    'd',
    `M${-half} -2.6 L${half} -2.6 L${half - 0.8} -3.8 L${-half + 0.8} -3.8 Z`
  );
  mod.top.setAttribute('fill', rgbStr(lerpColor(COLOR_DARK, COLOR_LIT, Math.min(1, lit + 0.25))));
  mod.face.setAttribute('x', String(-half));
  mod.face.setAttribute('width', String(width));
  mod.face.setAttribute('fill', rgbStr(faceColor));
  mod.rim.setAttribute('d', `M${-half} 2.4 L${half} 2.4`);
  mod.rim.setAttribute('stroke', rgbStr(lerpColor(faceColor, COLOR_WARM, 0.6)));
  mod.seams.setAttribute(
    'd',
    `M${(-half + width * 0.33).toFixed(2)} -2.6 V2.4 M${(-half + width * 0.66).toFixed(2)} -2.6 V2.4`
  );
  mod.porthole.setAttribute('x', (-half + 1).toFixed(2));
  mod.porthole.setAttribute('opacity', (0.25 + 0.5 * lit).toFixed(2));
}

function mountEnduranceShip(stageEl, onClick) {
  const uid = ++shipUid;
  const wrapper = document.createElement('div');
  wrapper.className = 'bh-ship';
  wrapper.innerHTML = `
    <button type="button" class="bh-ship-btn" aria-label="Enter Event Horizon">
      <svg viewBox="-62 -30 124 60" aria-hidden="true">
        <defs>
          <linearGradient id="bh-ship-hub-${uid}" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stop-color="#3a3f4a"/><stop offset="0.35" stop-color="#c9c6bf"/>
            <stop offset="0.6" stop-color="#8c8f96"/><stop offset="1" stop-color="#2b2f38"/>
          </linearGradient>
          <linearGradient id="bh-ship-panel-${uid}" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stop-color="#1c2a45"/><stop offset="0.5" stop-color="#2e4370"/><stop offset="1" stop-color="#121a2c"/>
          </linearGradient>
        </defs>
        <g data-back></g>
        <ellipse cx="0" cy="0" rx="${SHIP_RX}" ry="${SHIP_RY}" fill="none" stroke="#5b606b" stroke-width="0.7"/>
        <g>
          <path d="M-40 0 L-7 0 M7 0 L40 0" stroke="#4d525c" stroke-width="0.6"/>
          <rect x="-6.5" y="-5" width="13" height="10" rx="2" fill="url(#bh-ship-hub-${uid})"/>
          <ellipse cx="0" cy="-5" rx="6.5" ry="2.1" fill="#d6d2ca"/>
          <ellipse cx="0" cy="-5" rx="3.2" ry="1" fill="#6f747e"/>
          <path d="M0 -6 L0 -13" stroke="#a7abb2" stroke-width="0.6"/>
          <path d="M-3.5 -14.6 Q0 -12 3.5 -14.6" fill="none" stroke="#cfccc5" stroke-width="0.9"/>
          <circle class="bh-ship-beacon" cx="0" cy="-13.4" r="0.7" fill="#ff4a3a"/>
          <path d="M-6.5 3.5 L6.5 3.5" stroke="#ffb070" stroke-width="0.6" opacity="0.55"/>
        </g>
        <g data-front></g>
      </svg>
    </button>
  `;

  const btn = wrapper.querySelector('button');
  if (btn) {
    if (onClick) {
      btn.addEventListener('click', onClick);
    } else {
      btn.disabled = true;
      btn.tabIndex = -1;
      btn.setAttribute('aria-hidden', 'true');
    }
  }

  stageEl.append(wrapper);

  const backGroup = wrapper.querySelector('[data-back]');
  const frontGroup = wrapper.querySelector('[data-front]');
  if (!backGroup || !frontGroup) {
    return {
      update: () => {},
      dispose: () => wrapper.remove(),
    };
  }

  frontGroup.append(
    createSvgNode('path', {
      d: `M-${SHIP_RX} 0 A${SHIP_RX} ${SHIP_RY} 0 0 0 ${SHIP_RX} 0`,
      fill: 'none',
      stroke: '#7d828c',
      'stroke-width': 0.8,
    })
  );

  const modules = Array.from({ length: SHIP_MODULES }, (_, idx) => createShipModule(idx, uid));
  let width = stageEl.clientWidth;
  let height = stageEl.clientHeight;
  const startTime = performance.now();

  let resizeObs = null;
  if (typeof ResizeObserver !== 'undefined') {
    resizeObs = new ResizeObserver(() => {
      width = stageEl.clientWidth;
      height = stageEl.clientHeight;
    });
    resizeObs.observe(stageEl);
  }

  wrapper.setAttribute('data-active', '');

  return {
    update(state) {
      if (state.plunge >= 0.8) {
        wrapper.style.opacity = '0';
        return;
      }
      const unit = Math.min(height, width / 1.5);
      const elapsed = (performance.now() - startTime) / 1000;
      const [aimX, aimY] = state.aim || [0, 0];
      const diskRad = state.zoom * SHADOW_SCREEN_RADIUS;
      const plungeSmooth = smoothstep(0, 1, state.plunge);
      const rPx = diskRad * unit;
      const cx = -aimX * unit;
      const cy = aimY * unit;

      const orbitArc = (dx) => {
        const t = Math.min(1, Math.abs(dx) / Math.max(1, rPx * 3.2));
        return cy + rPx * (1.32 - 0.22 * t * t) - dx * 0.07;
      };

      const cycle = (elapsed / 52) % 1;
      const sweepX = cx + rPx * (-1.25 + 4.4 * cycle);
      const x = sweepX + (cx - sweepX) * plungeSmooth;
      const yBase = orbitArc(sweepX - cx);
      const y = yBase + (cy - yBase) * plungeSmooth;
      const slope = (orbitArc(sweepX - cx + 1) - orbitArc(sweepX - cx - 1)) / 2;
      const rotDeg = Math.atan2(slope * (1 - plungeSmooth), 1) * (180 / Math.PI) * 0.6;
      const scale = (unit / 1100) * (1 - 0.9 * plungeSmooth);
      const spin = elapsed * 0.35;

      modules.forEach((mod, idx) => {
        const ang = spin + (idx * TWO_PI) / SHIP_MODULES;
        const target = Math.sin(ang) < 0 ? backGroup : frontGroup;
        if (mod.group.parentNode !== target) target.append(mod.group);
        updateShipModule(mod, ang);
      });

      wrapper.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) rotate(${rotDeg.toFixed(2)}deg) scale(${scale.toFixed(4)})`;
      const edgeFade = Math.min(1, cycle / 0.06, (1 - cycle) / 0.08);
      wrapper.style.opacity = String(edgeFade * (1 - smoothstep(0, 1, Math.min(1, state.plunge / 0.8))));
    },
    dispose() {
      resizeObs?.disconnect();
      wrapper.remove();
    },
  };
}

const BlackHoleCanvas = ({
  targetProgress = 0,
  diving = false,
  isRTL = false,
  onHoleCoords,
  onShipClick,
}) => {
  const stageRef = useRef(null);
  const canvasRef = useRef(null);
  const tunnelRef = useRef(null);

  const targetProgressRef = useRef(targetProgress);
  const divingRef = useRef(diving);
  const isRTLRef = useRef(isRTL);
  const onHoleCoordsRef = useRef(onHoleCoords);
  const onShipClickRef = useRef(onShipClick);

  targetProgressRef.current = targetProgress;
  divingRef.current = diving;
  isRTLRef.current = isRTL;
  onHoleCoordsRef.current = onHoleCoords;
  onShipClickRef.current = onShipClick;

  useEffect(() => {
    const stageEl = stageRef.current;
    const canvas = canvasRef.current;
    const tunnelEl = tunnelRef.current;
    if (!stageEl || !canvas) return undefined;

    const reducedMotionQuery =
      typeof window.matchMedia === 'function'
        ? window.matchMedia('(prefers-reduced-motion: reduce)')
        : { matches: false, addEventListener: () => {}, removeEventListener: () => {} };
    const desktopQuery =
      typeof window.matchMedia === 'function'
        ? window.matchMedia('(min-width: 60rem)')
        : { matches: true, addEventListener: () => {}, removeEventListener: () => {} };
    const coarseMobileQuery =
      typeof window.matchMedia === 'function'
        ? window.matchMedia('(pointer: coarse) and (max-width: 47.99rem)')
        : { matches: false };

    let gl = null;
    try {
      gl = canvas.getContext('webgl', {
        alpha: true,
        premultipliedAlpha: true,
        antialias: false,
      });
    } catch {
      gl = null;
    }

    let renderer = null;
    let rafId = 0;
    let lastTs;
    let phase = 0;
    let progress = targetProgressRef.current;
    let velocity = 0;
    let speedMult = 1;
    let targetZoom = TARGET_ZOOM_DEFAULT;
    let disposed = false;
    let isVisible = true;
    let lastCoordKey = '';

    const ship = mountEnduranceShip(stageEl, () => {
      onShipClickRef.current?.();
    });

    const renderFrame = () => {
      if (disposed) return;
      const reduced = reducedMotionQuery.matches;
      const activeP = reduced ? 0 : progress;
      const isDesktop = desktopQuery.matches ? 1 : 0;
      const state = computeCameraState(activeP, targetZoom, isDesktop);
      const sideSign = isRTLRef.current ? -1 : 1;

      if (renderer) {
        renderer.draw(reduced ? 0 : phase, state, sideSign);
      }

      if (tunnelEl) {
        const tunnelOpacity = 0.72 * clamp01((state.plunge - 0.1) / 0.85, 1);
        const tunnelScale = 1.6 - 1.25 * state.plunge;
        tunnelEl.style.opacity = String(tunnelOpacity);
        tunnelEl.style.transform = `scale(${tunnelScale.toFixed(4)})`;
      }

      ship.update(state);

      if (onHoleCoordsRef.current && canvas.width > 0 && canvas.height > 0) {
        const aspect = canvas.width / canvas.height;
        const cropX = Math.max(1, aspect / 1.5);
        const cropY = Math.max(1, 1.5 / aspect);
        const aim = state.aim || [0, 0];
        const openX = desktopQuery.matches
          ? (0.5 - (AIM_X_SIDE * sideSign) / 1.5) * 100
          : (0.5 - aim[0] / (1.5 * cropX)) * 100;
        const openY = desktopQuery.matches
          ? (0.5 - AIM_Y_SIDE) * 100
          : (0.5 + aim[1] / cropY) * 100;
        const holeX = (0.5 - aim[0] / (1.5 * cropX)) * 100;
        const holeY = (0.5 + aim[1] / cropY) * 100;
        const key = `${openX.toFixed(1)}|${openY.toFixed(1)}|${holeX.toFixed(1)}|${holeY.toFixed(1)}|${state.plunge.toFixed(3)}|${activeP.toFixed(3)}`;

        if (key !== lastCoordKey) {
          lastCoordKey = key;
          onHoleCoordsRef.current({
            openX,
            openY,
            holeX,
            holeY,
            plunge: state.plunge,
            progress: activeP,
          });
        }
      }
    };

    const stepSpring = (target, dt) => {
      const substeps = Math.max(1, Math.ceil(dt * 240));
      const h = dt / substeps;
      const stiffness = divingRef.current ? 45 : 11;
      for (let i = 0; i < substeps; i++) {
        const accel = stiffness * stiffness * (target - progress) - 2 * stiffness * velocity;
        velocity += accel * h;
        progress += velocity * h;
      }
      if (Math.abs(target - progress) < 1e-4 && Math.abs(velocity) < 1e-3) {
        progress = target;
        velocity = 0;
      }
    };

    const loop = (ts) => {
      if (disposed) return;
      const dt = lastTs === undefined ? 1 / 60 : Math.min(0.05, (ts - lastTs) / 1000);
      lastTs = ts;

      if (divingRef.current) {
        progress = targetProgressRef.current;
        velocity = 0.9;
      } else {
        stepSpring(targetProgressRef.current, dt);
      }

      const desiredSpeed = 1 + progress * 0.46 + Math.min(0.58, Math.abs(velocity) * 1.6);
      speedMult += (desiredSpeed - speedMult) * (1 - Math.exp(-6 * dt));
      phase += dt * speedMult * TIME_SCALE;

      renderFrame();
      rafId = requestAnimationFrame(loop);
    };

    const startOrStopLoop = () => {
      if (disposed) return;
      cancelAnimationFrame(rafId);
      lastTs = undefined;
      if (!renderer || reducedMotionQuery.matches || !isVisible) {
        renderFrame();
      } else {
        rafId = requestAnimationFrame(loop);
      }
    };

    const updateSize = () => {
      if (disposed) return;
      const w = stageEl.clientWidth || window.innerWidth;
      const h = stageEl.clientHeight || window.innerHeight;
      if (w && h) {
        targetZoom = computeTargetZoom(w, h);
      }
      const isCoarseMobile = coarseMobileQuery.matches;
      const maxPixels = isCoarseMobile ? 450000 : 750000;
      const dprCap = isCoarseMobile ? 1 : 1.6;
      const scale = Math.min(
        dprCap,
        window.devicePixelRatio || 1,
        Math.sqrt(maxPixels / Math.max(1, w * h))
      );
      const bufW = Math.max(1, Math.round(w * scale));
      const bufH = Math.max(1, Math.round(h * scale));
      if (canvas.width !== bufW) canvas.width = bufW;
      if (canvas.height !== bufH) canvas.height = bufH;
      renderer?.resize();
      renderFrame();
    };

    const initWebGL = () => {
      if (!gl || disposed) return;
      renderer = createBlackHoleRenderer(gl);
      if (renderer) {
        canvas.setAttribute('data-rendered', '');
        canvas.removeAttribute('data-webgl-unavailable');
        stageEl.setAttribute('data-animation-ready', '');
      } else {
        canvas.removeAttribute('data-rendered');
        canvas.setAttribute('data-webgl-unavailable', '');
      }
      updateSize();
      startOrStopLoop();
    };

    const handleContextLost = (e) => {
      e.preventDefault();
      renderer = null;
      canvas.removeAttribute('data-rendered');
      canvas.setAttribute('data-webgl-unavailable', '');
      startOrStopLoop();
    };

    const handleContextRestored = () => {
      initWebGL();
    };

    let resizeObserver = null;
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(updateSize);
      resizeObserver.observe(stageEl);
    }

    let intersectionObserver = null;
    if (typeof IntersectionObserver !== 'undefined') {
      intersectionObserver = new IntersectionObserver((entries) => {
        const last = entries[entries.length - 1];
        if (last) {
          isVisible = last.isIntersecting;
          startOrStopLoop();
        }
      });
      intersectionObserver.observe(canvas);
    }

    reducedMotionQuery.addEventListener?.('change', startOrStopLoop);
    desktopQuery.addEventListener?.('change', updateSize);
    canvas.addEventListener('webglcontextlost', handleContextLost);
    canvas.addEventListener('webglcontextrestored', handleContextRestored);

    if (gl) {
      initWebGL();
    } else {
      canvas.setAttribute('data-webgl-unavailable', '');
      updateSize();
    }

    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
      renderer?.dispose();
      renderer = null;
      ship.dispose();
      resizeObserver?.disconnect();
      intersectionObserver?.disconnect();
      reducedMotionQuery.removeEventListener?.('change', startOrStopLoop);
      desktopQuery.removeEventListener?.('change', updateSize);
      canvas.removeEventListener('webglcontextlost', handleContextLost);
      canvas.removeEventListener('webglcontextrestored', handleContextRestored);
    };
  }, []);

  return (
    <div ref={stageRef} className="bh-stage" aria-hidden="true">
      <canvas ref={canvasRef} className="bh-canvas" />
      <div ref={tunnelRef} className="bh-tunnel" />
    </div>
  );
};

export default BlackHoleCanvas;
