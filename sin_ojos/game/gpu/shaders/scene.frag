#version 330

in vec2 uv;
out vec4 frag_color;

uniform vec2 resolution;
uniform vec2 player_pos;
uniform vec2 view_dir;
uniform vec2 camera_plane;
uniform float horizon;
uniform float time;
uniform float light;
uniform float fog;
uniform int sandbox;
uniform sampler2D tile_map;
uniform sampler2D floor_map;
uniform sampler2DArray wall_textures;
uniform sampler2DArray floor_textures;

bool tile_solid(ivec2 p) {
    if (p.x < 0 || p.y < 0) return false;
    ivec2 size = textureSize(tile_map, 0);
    if (p.x >= size.x || p.y >= size.y) return false;
    return texelFetch(tile_map, p, 0).r > 0.5;
}

void main() {
    vec2 frag = gl_FragCoord.xy;
    float screenY = resolution.y - frag.y;
    vec2 pos = player_pos;
    float cam = 2.0 * frag.x / resolution.x - 1.0;
    vec2 ray = view_dir + camera_plane * cam;
    ivec2 map = ivec2(floor(pos));
    vec2 delta = abs(1.0 / max(abs(ray), vec2(0.0001)));
    vec2 stepv = sign(ray);
    vec2 sideDist;
    sideDist.x = (stepv.x > 0.0) ? (float(map.x) + 1.0 - pos.x) * delta.x
                                  : (pos.x - float(map.x)) * delta.x;
    sideDist.y = (stepv.y > 0.0) ? (float(map.y) + 1.0 - pos.y) * delta.y
                                  : (pos.y - float(map.y)) * delta.y;

    float perp = 0.0;
    int side = 0;
    bool hit = false;
    ivec2 hitMap = map;
    for (int i = 0; i < 96; i++) {
        if (sideDist.x < sideDist.y) {
            sideDist.x += delta.x;
            map.x += int(stepv.x);
            side = 0;
        } else {
            sideDist.y += delta.y;
            map.y += int(stepv.y);
            side = 1;
        }
        if (tile_solid(map)) {
            hit = true;
            hitMap = map;
            perp = (side == 0) ? (sideDist.x - delta.x) : (sideDist.y - delta.y);
            break;
        }
    }

    vec3 color;
    float depth;
    bool wallPixel = false;
    float wallTop = 0.0;
    float wallBottom = 0.0;
    float lineHeight = 0.0;
    if (hit) {
        perp = max(perp, 0.05);
        lineHeight = resolution.y / perp;
        wallTop = horizon - lineHeight * 0.5;
        wallBottom = horizon + lineHeight * 0.5;
        wallPixel = screenY >= wallTop && screenY < wallBottom;
    }

    if (wallPixel) {
        float wallX = (side == 0) ? pos.y + perp * ray.y : pos.x + perp * ray.x;
        wallX = fract(wallX);
        if ((side == 0 && ray.x > 0.0) || (side == 1 && ray.y < 0.0)) {
            wallX = 1.0 - wallX;
        }
        float wallV = clamp((screenY - wallTop) / lineHeight, 0.0, 1.0);
        vec4 tile = texelFetch(tile_map, hitMap, 0);
        int layer = int(tile.b * 255.0 + 0.5);
        if (tile.g > 0.5) layer = 3;
        else if (tile.a > 0.5) layer = 3 + int(tile.a * 255.0 + 0.5);
        vec3 tex = texture(wall_textures, vec3(wallX, 1.0 - wallV, float(layer))).rgb;
        float f = light > 0.0 ? max(0.0, 1.0 - perp / light) : 0.0;
        f *= f * (0.94 + 0.04 * sin(time * 13.0) * sin(time * 4.7));
        if (side == 1) f *= 0.72;
        if (tile.a > 0.5) f += 0.22 * max(0.0, 1.0 - perp / 12.0);
        color = tex * clamp(f, 0.0, 1.0);
        depth = clamp((perp - 0.05) / 63.95, 0.0, 1.0);
    } else {
        float rowDist = (resolution.y * 0.5) / max(abs(screenY - horizon), 0.0001);
        vec2 worldPos = pos + rowDist * ray;
        ivec2 mapSize = textureSize(floor_map, 0);
        ivec2 mp = ivec2(floor(worldPos));
        bool inMap = mp.x >= 0 && mp.y >= 0 && mp.x < mapSize.x && mp.y < mapSize.y;
        if (!hit || !inMap) {
            float k = screenY / resolution.y;
            color = mix(vec3(0.004, 0.004, 0.008), vec3(0.04, 0.05, 0.06), k);
            depth = 1.0;
        } else {
            vec4 fm = texelFetch(floor_map, mp, 0);
            vec2 local = fract(worldPos);
            bool ceiling = screenY < horizon;
            int layer = (mp.x % 4) + (mp.y % 4) * 4;
            if (fm.g > 0.5 && !ceiling) layer = 16;
            if (ceiling) layer = 17;
            vec3 tex = texture(
                floor_textures, vec3(local.x, 1.0 - local.y, float(layer))).rgb;
            float baseLit = pow(max(0.0, 1.0 - rowDist / max(light, 0.0001)), 2.0);
            float lit = min(1.0, baseLit + fm.b);
            float factor = ceiling
                ? (sandbox == 1 ? 0.22 + 0.38 * lit : 0.025 + 0.10 * lit)
                : (sandbox == 1 ? 0.30 + 0.60 * lit : 0.035 + 0.20 * lit);
            float shade = min(0.55, fm.r + (fm.g > 0.5 ? 0.055 : 0.0));
            color = tex * factor * (1.0 - shade);
            depth = clamp((rowDist - 0.05) / 63.95, 0.0, 1.0);
        }
    }

    if (fog > 0.02) {
        float noise = 0.5 + 0.5 * sin(frag.x * 0.09 + time * 0.7)
                               * sin(frag.y * 0.071 - time * 0.31);
        color = mix(color, vec3(0.09, 0.10, 0.11), fog * (0.18 + 0.12 * noise));
    }
    float vignette = smoothstep(1.1, 0.25, length((uv - 0.5) * vec2(0.85, 1.0)));
    color *= mix(0.72, 1.0, vignette);
    gl_FragDepth = depth;
    frag_color = vec4(color, 1.0);
}
