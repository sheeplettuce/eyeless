#version 330
in vec2 uv;
out vec4 frag_color;
uniform sampler2D ui_texture;
void main() {
    frag_color = texture(ui_texture, uv);
}
