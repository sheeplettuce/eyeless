#version 330

in vec2 uv;
out vec4 frag_color;
uniform sampler2D sprite_texture;
uniform float alpha;

void main() {
    vec4 color = texture(sprite_texture, uv);
    if (color.a * alpha <= 0.02) discard;
    frag_color = vec4(color.rgb, color.a * alpha);
}
