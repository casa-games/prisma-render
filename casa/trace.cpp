// Casa still renderer. All geometry and radiometry enter through stdin in metres.
#include <prisma/photoreal.hpp>
#include <prisma/render.hpp>
#include <iostream>

namespace {
using namespace prisma;

template <typename T> T read() {
  T x;
  if (!std::cin.read(reinterpret_cast<char *>(&x), sizeof x))
    throw std::runtime_error("truncated scene packet");
  return x;
}

int count(int limit) {
  auto n = read<int>();
  if (n < 0 || n > limit)
    throw std::runtime_error("invalid scene count");
  return n;
}

struct Finish {
  V color;
  float rough, metal;
  Finish operator+(Finish b) const { return {color + b.color, rough + b.rough, metal + b.metal}; }
  Finish operator-(Finish b) const { return {color - b.color, rough - b.rough, metal - b.metal}; }
  Finish operator*(float a) const { return {color * a, rough * a, metal * a}; }
};

struct Material {
  V emission, extent;
  float alpha;
  int dim;
  std::vector<Finish> table;
  Finish sample(V p) const {
    if (dim == 1)
      return table.front();
    V uvw = vmin(vmax(p / extent + .5f, 0), 1) * (dim - 1);
    int i = min(int(uvw.x), dim - 2), j = min(int(uvw.y), dim - 2), k = min(int(uvw.z), dim - 2);
    auto line = [&](int y, int z) {
      int u = i + dim * (y + dim * z);
      return mix(table[u], table[u + 1], uvw.x - i);
    };
    auto layer = [&](int z) { return mix(line(j, z), line(j + 1, z), uvw.y - j); };
    return mix(layer(k), layer(k + 1), uvw.z - k);
  }
};

struct Light {
  V p, color;
  float power, size;
};
struct Pixel {
  V linear;
  float distance;
  V normal;
  float id;
  V position;
};

static_assert(sizeof(Finish) == 20 && sizeof(Light) == 32 && sizeof(Pixel) == 44);

// World-locked sky radiance. Camera translation leaves the sky stationary.
// The celestial body is a distant sphere with a separately inclined annulus.
V atmosphere(V d, V sky) {
  const float h = d.y;
  V c = mix(V(.63f, .157f, .085f), sky * .55f, ease(-.045f, .215f, h));
  float n = noise(d * 12) + .47f * noise(d * 24) + .24f * noise(d * 47) + .13f * noise(d * 90);
  float band = bell((h - .26f - .15f * d.x + .045f * n) * 14);
  float wisp = n + .12f * noise(d * 162) + .07f * noise(d * 320);
  c += V(.095f, .028f, .24f) * (band * sat(.35f + .67f * wisp));
  c += V(.23f, .074f, .34f) * bell((h - .26f - .15f * d.x + .031f * wisp) * 92) * sat(wisp + .38f);
  c += V(.018f, .009f, .051f) * wisp * .4f;
  for (int i = 0; i < 2; i++) {
    V p = d * (i ? 325.f : 175.f);
    float star = u01(hash32(grid(int(floorf(p.x)), int(floorf(p.y)), int(floorf(p.z)))));
    if (star > .94f) {
      V q = V(fract(p.x), fract(p.y), fract(p.z)) - .5f;
      c += V(.9f, .92f, 1.f) * (expf(-dot(q, q) * 44) * (star - .94f) * 18);
    }
  }
  V axis = unit({.145f, .25f, -1});
  V u = unit(cross(axis, V(0, 1, 0))), v = cross(u, axis);
  float x = dot(d, u) * 9.3f, y = dot(d, v) * 9.3f;
  float r = sq(x) + sq(y);
  if (dot(d, axis) > 0) {
    if (r < 1) {
      float z = sqrtf(1 - r);
      float line =
          y + .22f * x - .12f * z + .092f * n + .03f * noise(d * 72) + .012f * noise(d * 235);
      float cloud = .5f + .27f * sinf(48 * line) + .14f * sinf(107 * line + .6f * n) +
                    .07f * sinf(216 * line);
      V albedo = mix(V(.012f, .027f, .1f), V(.33f, .208f, .48f), sat(cloud));
      float sun = sat(-.53f * x + .74f * y - .16f * z);
      c = albedo * (.15f + 1.8f * sun) + V(.09f, .38f, .88f) * expf(-7 * z) +
          V(.012f, .13f, .47f) * bell((x + .45f) * 2) * sat(y);
    }
    if (r >= 1)
      c += V(.016f, .16f, .42f) * expf(-9 * (r - 1));
    float a = x * .966f + y * .259f, b = (-x * .259f + y * .966f) * 5.2f;
    float ring = sqrtf(a * a + b * b);
    if (ring > 1.19f && ring < 2.17f && (r > 1 || b < 0)) {
      float ropes =
          .5f + .19f * sinf(56 * ring) + .11f * cosf(113 * ring) + .15f * sinf(204 * ring);
      float gap = 1 - ease(1.68f, 1.71f, ring) + ease(1.76f, 1.78f, ring);
      c = mix(c, V(.39f, .38f, .74f), sat(ropes * gap));
    }
  }
  // Layered ridge silhouettes in the far field.
  for (int i = 0; i < 3; ++i) {
    V p = V(d.x, 4.7f + i, d.z) * 8;
    float top = .101f - .037f * i + .047f * noise(p) + .023f * noise(p * 2.8f) +
                .008f * noise(p * 11) + .004f * noise(p * 25) + .0018f * noise(p * 49);
    if (h < top)
      c = (V(.068f, .043f, .115f) * (1 - .45f * i) + V(.006f, .009f, .022f)) *
          (1 + .38f * n + .24f * noise(p * V(4, 9, 6)));
  }
  return vmax(c, .002f);
}

struct Scene {
  Mesh mesh;
  V sky, ambient, sun, sunlight;
  std::vector<Material> materials;
  std::vector<Light> lights;
  void load() {
    sky = read<V>();
    ambient = read<V>();
    sun = unit(read<V>());
    sunlight = read<V>();
    lights.resize(count(256));
    for (auto &l : lights)
      l = read<Light>();
    materials.resize(count(2048));
    if (materials.empty())
      throw std::runtime_error("missing materials");
    for (auto &m : materials) {
      m.emission = read<V>();
      m.alpha = read<float>();
      m.extent = read<V>();
      m.dim = count(64);
      if (!m.dim)
        throw std::runtime_error("empty material volume");
      m.table.resize(m.dim * m.dim * m.dim);
      for (auto &s : m.table)
        s = read<Finish>();
    }
    int parts = count(65535);
    for (int id = 1; id <= parts; id++) {
      int mat = count(int(materials.size()) - 1), nv = count(1000000), nt = count(2000000);
      int start = int(mesh.points.size());
      if (!nv)
        throw std::runtime_error("empty primitive");
      for (int i = 0; i < nv; i++) {
        V p = read<V>(), n = read<V>(), local = read<V>();
        mesh.put(Vertex(p, n, local, {float(mat), float(id), 0}));
      }
      for (int i = 0; i < nt; i++) {
        int a = count(nv - 1), b = count(nv - 1), c = count(nv - 1);
        mesh.face(start + a, start + b, start + c,
                  materials[mat].alpha < 1
                      ? Crystal
                      : (length(materials[mat].emission) > 0 ? Accent : Solid));
      }
    }
    mesh.build();
  }

  // Six cosine-weighted hemispheres integrate a shared spherical quadrature.
  // Discrete lamps and distant key are evaluated explicitly so tiny sources
  // cannot disappear between quadrature directions.
  V incident(V p, V n) const {
    V result;
    if (dot(n, sun) > 0 && mesh.trace<true>({p, sun}, solid).id < 0)
      result += sunlight * dot(n, sun);
    for (auto &l : lights) {
      V delta = l.p - p, d = unit(delta);
      float r = length(delta), cosine = dot(n, d);
      if (cosine <= 0 || l.power <= 0)
        continue;
      if (mesh.trace<true>({p, d}, solid & ~(1u << Accent), max(0.f, r - l.size * .6f)).id < 0)
        result +=
            l.color * (l.power * cosine / (4 * pi * max(sq(r), max(.04f, sq(l.size) * .25f))));
    }
    return result;
  }

  void bake() const {
    constexpr V axes[6] = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
    std::vector<V> probes(count(4096)), ground(count(262144));
    for (auto &p : probes)
      p = read<V>();
    for (auto &p : ground)
      p = read<V>();
    std::vector<V> values(probes.size() * 6 + ground.size());
    detail::parallelRows(int(probes.size()), defaultWorkers(), [&](int i) {
      V p = probes[i];
      for (int j = 0; j < 6; j++)
        values[i * 6 + j] = incident(p, axes[j]);
      constexpr int N = 128;
      Stream rng{hash32(i)};
      for (int k = 0; k < N; k++) {
        float y = 1 - 2 * (k + .5f) / N, r = sqrtf(1 - y * y), theta = k * 2.39996323f;
        V wi = {r * cosf(theta), y, r * sinf(theta)};
        V L = vmin(radiance({p, wi}, rng, nullptr, 0, true), 4);
        for (int j = 0; j < 6; j++)
          values[i * 6 + j] += L * (4 * pi / N * max(0.f, dot(wi, axes[j])));
      }
    });
    detail::parallelRows(int(ground.size()), defaultWorkers(), [&](int i) {
      // Virtual horizontal receiver. Record direct light, sky visibility,
      // and the contribution of occluding, illuminated objects.
      V p = ground[i], sum = incident(p, {0, 1, 0});
      Stream rng{hash32(i)};
      constexpr int N = 64;
      for (int k = 0; k < N; k++) {
        float rr = (k + .5f) / N, r = sqrtf(rr), theta = k * 2.39996323f;
        V wi = {r * cosf(theta), sqrtf(1 - rr), r * sinf(theta)};
        sum += vmin(radiance({p, wi}, rng, nullptr, 0, true), 2) * (pi / N);
      }
      values[probes.size() * 6 + i] = sum;
    });
    std::cout.write(reinterpret_cast<const char *>(values.data()), values.size() * sizeof(V));
  }

  V radiance(Ray ray, Stream &rng, Pixel *first, int windows = 0, bool opaqueOnly = false) const {
    Hit h = mesh.trace(ray, opaqueOnly ? solid : visible);
    if (h.id < 0)
      return atmosphere(ray.d, sky);
    Vertex s = mesh.sample(h);
    auto &mat = materials[int(s.attr.x + .5f)];
    V n = dot(s.n, ray.d) > 0 ? -s.n : s.n;
    if (first) {
      first->position = s.p;
      first->normal = n;
      first->distance = h.t;
      first->id = roundf(s.attr.y);
    }
    auto f = mat.sample(s.local);
    V p = s.p + n * .0004f;
    V reflection = reflect(ray.d, n);
    if (mat.alpha < 1 && windows < 10) {
      V behind = radiance({s.p + ray.d * .0005f, ray.d}, rng, nullptr, windows + 1);
      // The reflected branch sees the nearest opaque surface, including
      // local emitters. Skip glass interfaces to bound recursive work.
      V light = windows == 0 ? radiance({p, reflection}, rng, nullptr, 0, true)
                             : atmosphere(reflection, sky);
      float fresnel = .045f + .8f * p5(1 + dot(ray.d, n));
      return mix(mix(behind, f.color * ambient, mat.alpha), light, fresnel) + mat.emission;
    }
    V tangent = perp(n);
    photo::BSDF bsdf(n, tangent, -ray.d, f.color, f.metal, max(.16f, f.rough), 0, 0);
    V aoDir = unit(n + unit(rng.rnd() - .5f));
    float ao = mesh.trace<true>({p, aoDir}, solid, 1.25f).id < 0 ? 1.f : .53f;
    V color = mat.emission + f.color * ambient * (ao * (.82f + .18f * n.y) * (1 - .52f * f.metal));
    if (f.metal > .05f || f.rough < .38f) {
      V reflected = mix(atmosphere(reflection, sky), ambient, ease(.025f, .5f, f.rough));
      color += reflected * bsdf.fresnel(-dot(n, ray.d)) * (ao * (1 - .36f * f.rough));
    }
    V d = unit(sun + (rng.rnd() - .5f) * .038f);
    if (dot(n, d) > 0 && mesh.trace<true>({p, d}, solid).id < 0)
      color += bsdf.eval(d).value * sunlight;
    for (auto &lamp : lights) {
      V towards = lamp.p - p;
      float r2 = dot(towards, towards);
      if (r2 > lamp.power * 4 || lamp.power <= 0)
        continue;
      V direction = towards + (rng.rnd() - .5f) * lamp.size;
      float len = length(direction);
      V wi = unit(direction);
      if (dot(n, wi) <= 0 ||
          mesh.trace<true>({p, wi}, solid & ~(1u << Accent), max(0.f, len - lamp.size * .6f)).id >=
              0)
        continue;
      color += bsdf.eval(wi).value * lamp.color * (lamp.power / (4 * pi * max(.04f, r2)));
    }
    return mix(color, sky, sat(1 - expf(-.0015f * h.t)));
  }
};
} // namespace

int main() try {
  int w = count(4096), h = count(4096), spp = count(64);
  if (!w || !h)
    throw std::runtime_error("invalid frame dimensions");
  V eye = read<V>(), fwd = unit(read<V>() - eye), right = unit(cross(fwd, V(0, 1, 0))),
    up = cross(right, fwd);
  float step = 2 * tanf(rad(read<float>()) * .5f) / h;
  Scene scene;
  scene.load();
  if (spp == 0) {
    scene.bake();
    return std::cout ? 0 : 1;
  }
  std::vector<Pixel> frame(w * h);
  detail::parallelRows(h, defaultWorkers(), [&](int y) {
    for (int x = 0; x < w; x++) {
      int i = y * w + x;
      auto &pixel = frame[i];
      for (int k = 0; k < spp; k++) {
        Samples sample{unsigned(i), k};
        Stream rng{hash32(unsigned(i) + unsigned(k) * 2654435761u)};
        float u = x - w * .5f + (k ? sample.at(0) : .5f),
              v = y - h * .5f + (k ? sample.at(1) : .5f);
        V d = unit(fwd + (right * u - up * v) * step);
        pixel.linear += vmin(scene.radiance({eye, d}, rng, k ? nullptr : &pixel), 16) * (1.f / spp);
      }
    }
  });
  std::cout.write(reinterpret_cast<const char *>(frame.data()), frame.size() * sizeof(Pixel));
  return std::cout ? 0 : 1;
} catch (const std::exception &error) {
  std::cerr << error.what() << "\n";
  return 1;
}
