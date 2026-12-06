// Liquid Glass System v3.0 optical shader.
// Extracted from the MIT-licensed studio by Hasib (HM-dev3 / HM-dev3/liquid-glass).
// Snell refraction, analytical SDF normals, RGB dispersion, Fresnel and caustic rims.
// The site drives these uniforms per surface; the studio demo page is not shipped.
export const VERT_SRC = `
    attribute vec2 a_pos;
    uniform vec4 u_rect;
    varying vec2 v_uv;
    void main() {
      v_uv = a_pos;
      vec2 screenUV = u_rect.xy + a_pos * u_rect.zw;
      gl_Position = vec4(screenUV.x * 2.0 - 1.0, 1.0 - screenUV.y * 2.0, 0.0, 1.0);
    }
  `;

  export const FRAG_SRC = `
    precision highp float;
    varying vec2 v_uv;

    uniform sampler2D u_bg;
    uniform vec4 u_rect;
    uniform vec2 u_size;
    uniform vec2 u_pointer;
    uniform vec2 u_tilt;
    uniform float u_hover;
    uniform float u_press;
    uniform float u_time;
    uniform float u_type;
    uniform float u_ior;
    uniform float u_thickness;
    uniform float u_bevel;
    uniform float u_dispersion;
    uniform float u_frost;
    uniform float u_caustic;
    uniform float u_lensZoom;
    uniform vec3 u_tint;
    uniform float u_tintDensity;
    uniform float u_specular;
    uniform float u_fresnel;
    uniform vec3 u_lightDir;
    uniform float u_radiusNorm;
    uniform float u_liquidMotion;
    uniform vec4 u_ripple;
    uniform float u_quality;
    uniform float u_lightMode;
    uniform float u_edgeBorder;
    uniform float u_minRim;
    uniform float u_veilAlpha;
    uniform float u_contour;

    float smax(float a, float b, float k) {
      float h = max(k - abs(a - b), 0.0) / max(k, 0.0005);
      return max(a, b) + h * h * k * 0.25;
    }

    float sdRoundedBox(vec2 p, vec2 b, float r) {
      vec2 q = abs(p) - b + r;
      return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
    }

    float sdSmoothBox(vec2 p, vec2 b, float r, float k) {
      vec2 q = abs(p) - b + r;
      return min(smax(q.x, q.y, k), 0.0) + length(max(q, 0.0)) - r;
    }

    float shapeSDF(vec2 p, vec2 halfExt, float rad, float inset, float wobble) {
      return sdRoundedBox(p, halfExt - inset, rad) - wobble;
    }

    float shapeSmoothSDF(vec2 p, vec2 halfExt, float rad, float smoothK, float inset, float wobble) {
      return sdSmoothBox(p, halfExt - inset, rad, smoothK) - wobble;
    }

    vec3 sampleBg(vec2 uv, float blurAmt) {
      vec2 cUV = clamp(uv, 0.002, 0.998);
      if (blurAmt < 0.0005) {
        return texture2D(u_bg, cUV).rgb;
      }
      float r = blurAmt;
      if (u_quality > 0.5) {
        vec3 acc = texture2D(u_bg, cUV).rgb * 0.28;
        acc += texture2D(u_bg, clamp(uv + vec2( r,  0.0), 0.002, 0.998)).rgb * 0.12;
        acc += texture2D(u_bg, clamp(uv + vec2(-r,  0.0), 0.002, 0.998)).rgb * 0.12;
        acc += texture2D(u_bg, clamp(uv + vec2( 0.0,  r), 0.002, 0.998)).rgb * 0.12;
        acc += texture2D(u_bg, clamp(uv + vec2( 0.0, -r), 0.002, 0.998)).rgb * 0.12;
        acc += texture2D(u_bg, clamp(uv + vec2( r * 0.7,  r * 0.7), 0.002, 0.998)).rgb * 0.06;
        acc += texture2D(u_bg, clamp(uv + vec2(-r * 0.7,  r * 0.7), 0.002, 0.998)).rgb * 0.06;
        acc += texture2D(u_bg, clamp(uv + vec2( r * 0.7, -r * 0.7), 0.002, 0.998)).rgb * 0.06;
        acc += texture2D(u_bg, clamp(uv + vec2(-r * 0.7, -r * 0.7), 0.002, 0.998)).rgb * 0.06;
        return acc;
      }
      float dOff = r * 0.78;
      vec3 acc = texture2D(u_bg, clamp(uv + vec2( dOff,  dOff), 0.002, 0.998)).rgb * 0.25;
      acc += texture2D(u_bg, clamp(uv + vec2(-dOff,  dOff), 0.002, 0.998)).rgb * 0.25;
      acc += texture2D(u_bg, clamp(uv + vec2( dOff, -dOff), 0.002, 0.998)).rgb * 0.25;
      acc += texture2D(u_bg, clamp(uv + vec2(-dOff, -dOff), 0.002, 0.998)).rgb * 0.25;
      return acc;
    }

    vec3 sampleBgDisp(vec2 uv, float blurAmt) {
      vec2 cUV = clamp(uv, 0.002, 0.998);
      if (blurAmt < 0.0005) {
        return texture2D(u_bg, cUV).rgb;
      }
      if (u_quality > 0.5) {
        return sampleBg(uv, blurAmt);
      }
      float r = blurAmt * 0.85;
      vec3 acc = texture2D(u_bg, clamp(uv + vec2(0.0, r), 0.002, 0.998)).rgb;
      acc += texture2D(u_bg, clamp(uv + vec2( r * 0.866, -r * 0.5), 0.002, 0.998)).rgb;
      acc += texture2D(u_bg, clamp(uv + vec2(-r * 0.866, -r * 0.5), 0.002, 0.998)).rgb;
      return acc * 0.3333333;
    }

    void main() {
      float aspect = max(u_size.x / max(u_size.y, 1.0), 0.05);
      vec2 p = (v_uv - 0.5) * vec2(aspect, 1.0);
      vec2 halfExt = vec2(aspect * 0.5, 0.5);
      vec2 ptrP = (u_pointer - 0.5) * vec2(aspect, 1.0);
      float rad = min(u_radiusNorm, 0.49);
      float isDroplet = (u_type > 0.5 && u_type < 1.5) ? 1.0 : 0.0;

      float inset = 0.01;
      float wobble = 0.0;
      float effRad = rad;
      if (isDroplet > 0.5) {
        effRad = min(rad, 0.45);
        float lm = u_liquidMotion;
        inset = mix(0.010, 0.030, clamp(lm * (0.45 + 0.55 * u_hover), 0.0, 1.0));
        if (lm > 0.002) {
          float ang = atan(p.y, p.x);
          float wave = (0.010 * sin(ang * 3.0 + u_time * 2.1) + 0.006 * cos(ang * 5.0 - u_time * 2.6)) * lm;
          float pressWobble = 0.013 * u_press * sin(ang * 4.0 + u_time * 9.0) * lm;
          float pull = u_hover > 0.002 ? (u_hover * 0.028 * lm * exp(-length(p - ptrP) * 2.6)) : 0.0;
          wobble = wave + pressWobble + pull;
        }
      }

      float d = shapeSDF(p, halfExt, effRad, inset, wobble);
      float aa = max(1.35 / max(u_size.y, 24.0), 0.007);
      float alpha = 1.0 - smoothstep(-aa, aa, d);
      if (alpha <= 0.001) discard;

      float minDim = min(u_size.x, u_size.y);
      float bevelPx = mix(5.0, min(26.0, minDim * 0.44), u_bevel);
      float bevelWidth = bevelPx / max(u_size.y, 1.0);
      float edgeDist = clamp(-d / max(bevelWidth, 0.02), 0.0, 1.0);

      vec2 baseUV = u_rect.xy + v_uv * u_rect.zw;
      float blurR = u_frost * 0.013;
      float thickScale = u_thickness / 16.0;

      if (edgeDist >= 0.995 && u_ripple.w <= 0.001 && isDroplet < 0.5) {
        vec3 col = sampleBg(baseUV, blurR);
        float opticalPath = 0.18 * u_tintDensity * (0.65 + 0.35 * thickScale);
        if (opticalPath > 0.001) {
          col = col * exp(-(vec3(1.0) - u_tint) * opticalPath * 2.8) + u_tint * (opticalPath * 0.22);
        }
        if (u_veilAlpha > 0.001) {
          vec3 veilCol = u_lightMode > 0.5 ? mix(vec3(0.96, 0.96, 0.98), u_tint, 0.14) : mix(vec3(0.04, 0.04, 0.06), u_tint, 0.12);
          col = mix(col, veilCol, u_veilAlpha);
        }
        gl_FragColor = vec4(clamp(col, 0.0, 1.0) * alpha, alpha);
        return;
      }

      float smoothK = max(effRad * (0.30 + 1.20 * u_contour), bevelWidth * 0.90);
      float eps = 0.004;
      float dS0 = shapeSmoothSDF(p, halfExt, effRad, smoothK, inset, wobble);
      vec2 grad = vec2(
        shapeSmoothSDF(p + vec2(eps, 0.0), halfExt, effRad, smoothK, inset, wobble) - dS0,
        shapeSmoothSDF(p + vec2(0.0, eps), halfExt, effRad, smoothK, inset, wobble) - dS0
      );
      float gLen = length(grad);
      grad = gLen > 0.0001 ? (grad / gLen) : vec2(0.0);

      float interiorFade = 1.0 - smoothstep(0.65, 1.0, edgeDist);
      float slope = 0.0;
      if (u_type < 0.5) {
        slope = pow(1.0 - edgeDist, 1.35) * interiorFade * 0.90;
      } else if (u_type < 1.5) {
        slope = pow(1.0 - edgeDist, 1.12) * interiorFade * 0.94;
      } else {
        slope = (1.0 - smoothstep(0.0, 0.85, edgeDist)) * interiorFade * 0.96;
      }

      vec3 N = normalize(vec3(grad * slope, sqrt(max(0.08, 1.0 - slope * slope))));

      if (isDroplet > 0.5 && u_liquidMotion > 0.005) {
        float capX = cos(p.x * 7.5 + u_time * 2.1) * sin(p.y * 6.5 - u_time * 1.7);
        float capY = sin(p.x * 6.5 - u_time * 1.9) * cos(p.y * 7.5 + u_time * 2.0);
        N = normalize(N + vec3(capX, capY, 0.0) * 0.06 * u_liquidMotion);
      }

      if (u_ripple.w > 0.001) {
        vec2 rp = (v_uv - u_ripple.xy) * vec2(aspect, 1.0);
        float rDist = length(rp);
        float wave = sin((rDist - u_ripple.z) * 26.0) * exp(-abs(rDist - u_ripple.z) * 6.0) * u_ripple.w * u_liquidMotion;
        vec2 rDir = normalize(rp + 1e-5);
        N = normalize(N + vec3(rDir * wave * 0.5, 0.0));
      }

      vec3 V = normalize(vec3(u_tilt * 0.34, 1.0));
      float disp = u_dispersion * 0.055;
      float refrStrength = 0.068 * thickScale;

      if (u_lensZoom > 1.005 || isDroplet > 0.5) {
        float pullAmt = clamp((u_lensZoom - 1.0) * 0.24, 0.0, 0.16);
        vec2 centerPull = (v_uv - 0.5) * u_rect.zw * (-pullAmt * (1.0 - edgeDist * 0.38));
        baseUV += centerPull;
      }

      vec3 col;
      if (disp < 0.001 || (edgeDist > 0.82 && isDroplet < 0.5)) {
        vec3 refrG = refract(-V, N, 1.0 / max(1.01, u_ior));
        col = sampleBg(baseUV + refrG.xy * refrStrength, blurR);
      } else {
        vec3 refrR = refract(-V, N, 1.0 / max(1.01, u_ior - disp));
        vec3 refrG = refract(-V, N, 1.0 / max(1.01, u_ior));
        vec3 refrB = refract(-V, N, 1.0 / max(1.01, u_ior + disp));
        col.r = sampleBgDisp(baseUV + refrR.xy * refrStrength, blurR).r;
        col.g = sampleBgDisp(baseUV + refrG.xy * refrStrength, blurR).g;
        col.b = sampleBgDisp(baseUV + refrB.xy * refrStrength, blurR).b;
      }

      float wallFactor = pow(1.0 - edgeDist, 1.45);
      float opticalPath = mix(0.18, 1.0, wallFactor) * u_tintDensity * (0.65 + 0.35 * thickScale);
      if (opticalPath > 0.001) {
        col = col * exp(-(vec3(1.0) - u_tint) * opticalPath * 2.8) + u_tint * (opticalPath * 0.22);
      }

      if (u_veilAlpha > 0.001) {
        vec3 veilCol = u_lightMode > 0.5 ? mix(vec3(0.96, 0.96, 0.98), u_tint, 0.14) : mix(vec3(0.04, 0.04, 0.06), u_tint, 0.12);
        col = mix(col, veilCol, u_veilAlpha);
      }

      if (u_lightMode > 0.5) {
        float edgeShade = (1.0 - smoothstep(0.0, 0.24, edgeDist)) * 0.075;
        col -= vec3(edgeShade);
      }

      vec3 L1 = normalize(u_lightDir);
      vec3 H1 = normalize(L1 + V);
      vec3 L2 = normalize(vec3(-u_lightDir.x, -u_lightDir.y, u_lightDir.z * 0.75));
      vec3 H2 = normalize(L2 + V);

      float effSpec = max(u_specular, u_minRim * 0.55);
      float effFresnel = max(u_fresnel, u_minRim);

      float specPow = u_type > 1.5 ? 110.0 : (isDroplet > 0.5 ? 64.0 : 84.0);
      float spec1 = pow(max(dot(N, H1), 0.0), specPow) * 1.05 * effSpec;
      float spec2 = pow(max(dot(N, H2), 0.0), 34.0) * 0.30 * effSpec;

      float NdotV = max(dot(N, V), 0.0);
      float fresnel = pow(1.0 - NdotV, 3.0) * effFresnel;
      float rimHairline = smoothstep(0.09, 0.0, abs(edgeDist - 0.045));
      float lightBias = clamp(dot(N.xy, normalize(L1.xy)) * 0.5 + 0.55, 0.22, 1.15);
      float borderGlow = max(u_edgeBorder, u_minRim);

      if (u_type < 0.5) {
        col += vec3(0.98, 0.99, 1.0) * fresnel * 0.55;
        col += vec3(1.0) * (spec1 + spec2);
        col += (u_lightMode > 0.5 ? vec3(0.15, 0.15, 0.18) : vec3(1.0)) * rimHairline * lightBias * borderGlow * 0.48;
      } else if (isDroplet > 0.5) {
        float outerMeniscus = smoothstep(0.08, 0.0, abs(edgeDist - 0.06));
        float innerMeniscus = smoothstep(0.11, 0.0, abs(edgeDist - 0.26));
        col += vec3(1.0) * (outerMeniscus * 0.44 + innerMeniscus * 0.24) * effFresnel;
        col += vec3(0.96, 0.97, 1.0) * fresnel * 0.50;
        col += vec3(1.0) * (spec1 * 1.20 + spec2 * 0.50);
        col += (u_lightMode > 0.5 ? vec3(0.16, 0.16, 0.20) : vec3(1.0)) * rimHairline * lightBias * borderGlow * 0.55;
        float causticArc = pow(max(dot(N, normalize(vec3(-L1.xy, 0.45))), 0.0), 6.0) * (1.0 - edgeDist);
        col += mix(vec3(1.0), u_tint, 0.25) * causticArc * 0.28 * u_caustic;
      } else {
        float chamferRidge = smoothstep(0.09, 0.0, abs(edgeDist - 0.78));
        float outerBevel = smoothstep(0.08, 0.0, abs(edgeDist - 0.06));
        float glintSweep = exp(-pow((p.x * 0.75 + p.y * 0.55 - u_tilt.x * 0.6 - u_tilt.y * 0.35) * 5.0, 2.0));
        col += mix(vec3(1.0), u_tint, 0.35) * glintSweep * (0.24 + 0.18 * u_hover) * effSpec;
        col += mix(u_tint, vec3(1.0), 0.55) * fresnel * 0.60;
        col += vec3(1.0) * (chamferRidge * 0.28 + outerBevel * 0.34) * borderGlow;
        col += vec3(1.0, 0.96, 0.97) * (spec1 * 1.12 + spec2 * 0.44);
      }

      col = clamp(col, 0.0, 1.0);
      gl_FragColor = vec4(col * alpha, alpha);
    }
  `;
