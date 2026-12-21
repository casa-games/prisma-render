#include <metal_stdlib>
using namespace metal;

struct View {
    float4 eye, right, up, forward, clip;
    float4 ambient, sky, sunlight, sun;
};
struct Surface {
    packed_float3 position, normal;
    float2 uv;
    float4 glow;
};
struct Sky {
    float4 clip [[position]];
    float3 ray;
};
struct Pixel {
    float4 clip [[position]];
    float3 world, normal;
    float2 uv;
    float4 glow;
};

float hash(float2 point) {
    float3 q = fract(point.xyx * float3(.1031,.103,.0973));
    q += dot(q,q.yzx+33.33);
    return fract((q.x+q.y)*q.z);
}
float noise(float2 p) {
    float2 cell = floor(p), u = smoothstep(0.f,1.f,fract(p));
    return mix(mix(hash(cell),hash(cell+float2(1,0)),u.x),
               mix(hash(cell+float2(0,1)),hash(cell+1),u.x),u.y);
}
float3 film(float3 x) {
    x = max(x,0.f);
    return pow(saturate(x*(2.51*x+.03)/(x*(2.43*x+.59)+.14)),1.f/2.2f);
}

vertex Sky skyVertex(uint i [[vertex_id]], constant View& v [[buffer(0)]]) {
    float2 p = float2(i==1 ? 3:-1, i==2 ? 3:-1);
    return {float4(p,1,1),v.forward.xyz + v.right.xyz*p.x/v.clip.x + v.up.xyz*p.y/v.clip.y};
}

float3 horizon(float3 ray, constant View& v) {
    float h = ray.y;
    float3 light = mix(float3(.63,.157,.085),v.sky.xyz*.55,smoothstep(-.045,.215,h));
    float2 p = ray.xy;
    float wisp = noise(p*19)+.47*noise(p*39)+.21*noise(p*91)+.11*noise(p*184)-.7;
    float band = h-.26-.15*ray.x+.045*wisp;
    light += float3(.095,.028,.24)*exp(-190*band*band)*saturate(.35+.67*wisp);
    float line = band-.014*wisp;
    light += float3(.23,.074,.34)*exp(-8400*line*line)*saturate(wisp+.38);
    for(int j=0;j<2;++j) {
        float3 stars = ray*(j ? 325 : 175);
        float3 s = fract(stars)-.5;
        light += saturate((hash(floor(stars.xy)+floor(stars.z)*float2(81,13))-.94)*18)*exp(-dot(s,s)*36)*float3(.9,.92,1);
    }

    // Same angular diameter and ecliptic as the CPU sky. Dawn Z runs forward.
    float3 axis = normalize(float3(.145,.25,1));
    if(dot(ray,axis)>0) {
        float3 u = normalize(cross(float3(0,1,0),axis)), up = cross(axis,u);
        float x = dot(ray,u)*9.3, y = dot(ray,up)*9.3;
        float r = x*x+y*y;
        if(r<1) {
            float z = sqrt(1-r);
            float q = y+.22*x-.12*z+.092*wisp+.03*noise(p*72)+.012*noise(p*235);
            float t = .5+.27*sin(48*q)+.14*sin(107*q+.6*wisp)+.07*sin(216*q);
            float3 base = mix(float3(.012,.027,.1),float3(.33,.208,.48),saturate(t));
            float sun = saturate(-.53*x+.74*y-.16*z);
            light = base*(.15+1.8*sun)+float3(.09,.38,.88)*exp(-7*z)
                    + float3(.012,.13,.47)*exp(-4*(x+.45)*(x+.45))*saturate(y);
        } else {
            light += float3(.016,.16,.42)*exp(-9*(r-1));
        }
        float a = x*.966+y*.259, b = (-x*.259+y*.966)*5.2;
        float ring = length(float2(a,b));
        if(ring>1.19 && ring<2.17 && (r>1 || b<0)) {
            float ropes = .5+.19*sin(56*ring)+.11*cos(113*ring)+.15*sin(204*ring);
            float gap = 1-smoothstep(1.68,1.71,ring)+smoothstep(1.76,1.78,ring);
            light = mix(light,float3(.39,.38,.74),saturate(ropes*gap));
        }
    }
    return light;
}

fragment float4 skyColor(Sky in [[stage_in]],constant View& v [[buffer(0)]]) {
    float3 ray = normalize(in.ray);
    float3 light = horizon(ray,v);
    // Lateral movement in the foothills follows the same camera as the foreground.
    for (int j=0;j<3;++j) {
        float d = 330.f/(1+j*j);
        float x = ray.z + v.eye.z/d;
        float crest = (.065+.075*noise(float2(x*6,j))+.033*noise(float2(x*20,j))
                       + .008*noise(float2(x*91,j)))/(1+j*.63);
        if(ray.y<crest) light = mix(float3(.137,.078,.156),float3(.017,.023,.055),float(j)/2);
    }
    return float4(film(light),1);
}

float3 sunSpace(float3 p, float3 sun) {
    float3 x = normalize(cross(sun,abs(sun.y)>.99 ? float3(1,0,0):float3(0,1,0)));
    float3 y = cross(x,sun);
    return float3(dot(p,x)/24,dot(p,y)/24,.5-dot(p,sun)/64);
}
vertex float4 shadowVertex(uint i [[vertex_id]], constant float4& direction [[buffer(0)]],
                           const device Surface* world [[buffer(1)]]) {
    return float4(sunSpace(world[i].position,normalize(direction.xyz)),1);
}
vertex Pixel worldVertex(uint i [[vertex_id]],constant View& v [[buffer(0)]],
                         const device Surface* world [[buffer(1)]]) {
    Surface s = world[i];
    float3 rel = s.position - v.eye.xyz;
    float d = dot(rel,v.forward.xyz);
    float4 clip = float4(dot(rel,v.right.xyz)*v.clip.x,dot(rel,v.up.xyz)*v.clip.y,d*v.clip.z+v.clip.w,d);
    return {clip,s.position,s.normal,s.uv,s.glow};
}

fragment float4 worldColor(Pixel in [[stage_in]],constant View& v [[buffer(0)]],
                           const device float4* lights [[buffer(1)]],
                           texture2d<float> atlas [[texture(0)]], texture2d<float> surface [[texture(1)]],
                           depth2d<float> shadow [[texture(2)]]) {
    constexpr sampler s(filter::linear,mip_filter::linear,max_anisotropy(4));
    float3 paint = atlas.sample(s,in.uv).rgb;
    float2 rm = surface.sample(s,in.uv).gb;
    float3 n = normalize(in.normal);
    float3 eye = normalize(v.eye.xyz-in.world);
    if (dot(n,eye)<0) n=-n;
    float3 sun = normalize(v.sun.xyz);
    float3 lightPos = sunSpace(in.world+n*.024,sun);
    float2 uv = .5 + lightPos.xy*float2(.5,-.5);
    constexpr sampler depth(filter::linear, address::clamp_to_edge, compare_func::less_equal);
    float visible = shadow.sample_compare(depth,uv,lightPos.z-.0003);
    visible = mix(visible,1.f,smoothstep(.88,1.,max(abs(lightPos.x),abs(lightPos.y))));
    float3 irradiance = v.ambient.xyz*(.7+.3*n.y) + visible*v.sunlight.xyz*max(dot(n,sun),0.f);
    // Low-angle diffuse sky becomes occluded toward the ground.
    irradiance *= .4+.6*smoothstep(-.6,9.f,in.world.y);
    float3 spec = 0;
    for(uint i=0;i<uint(lights[0].x);++i) {
        float4 lamp = lights[2*i+1], tint = lights[2*i+2];
        float3 delta = lamp.xyz-in.world;
        float3 radiance = tint.xyz*tint.w/(12.56*(dot(delta,delta)+lamp.w*lamp.w+.01));
        float3 l = normalize(delta);
        irradiance += radiance*max(0.f,dot(n,l));
        spec += radiance*pow(saturate(dot(n,normalize(l+eye))),mix(75.f,6.f,rm.x));
    }
    float f = pow(1-saturate(dot(n,eye)),5.f);
    float3 reflected = reflect(-eye,n);
    float3 env = mix(horizon(reflected,v),v.ambient.xyz,rm.x);
    float3 color = paint*irradiance*(1-.7*rm.y) + (spec+env)*mix(float3(.04+f*.96*(1-rm.x)),paint,rm.y)
                   + in.glow.xyz;
    float alpha = in.glow.w;
    if(alpha<1) {
        color += env*.35;
        alpha = mix(alpha,.95f,f);
    }
    float d = distance(v.eye.xyz,in.world);
    float haze = saturate(1-exp(-.035*max(d-14.f,0.f)));
    color = mix(color,float3(.081,.059,.135),haze*.72);
    return float4(film(color),alpha);
}
