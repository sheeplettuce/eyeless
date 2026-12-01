#version 330

layout(location = 0) in vec2 in_position;
layout(location = 1) in vec2 in_uv;
out vec2 uv;
uniform float fragment_depth;

void main() {
    uv = in_uv;
    gl_Position = vec4(in_position, fragment_depth * 2.0 - 1.0, 1.0);
}
