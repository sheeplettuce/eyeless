from pathlib import Path
import struct

import pygame

from .textures import surface_rgba


class GPUUI:
    def __init__(self, ctx, display_size):
        self.ctx = ctx
        self.display_size = display_size
        shader_dir = Path(__file__).with_name("shaders")
        self.program = ctx.program(
            vertex_shader=(shader_dir / "ui.vert").read_text(encoding="utf-8"),
            fragment_shader=(shader_dir / "ui.frag").read_text(encoding="utf-8"),
        )
        vertices = (
            -1, -1, 0, 0, 1, -1, 1, 0, -1, 1, 0, 1,
            -1, 1, 0, 1, 1, -1, 1, 0, 1, 1, 1, 1,
        )
        self.buffer = ctx.buffer(struct.pack(f"{len(vertices)}f", *vertices))
        self.vao = ctx.vertex_array(
            self.program,
            [(self.buffer, "2f 2f", "in_position", "in_uv")],
        )
        self.texture = ctx.texture((960, 540), 4, data=bytes(960 * 540 * 4))
        self.texture.filter = (ctx.LINEAR, ctx.LINEAR)

    def _viewport(self):
        screen = getattr(self.ctx, "screen", None)
        size = getattr(screen, "size", None) or self.display_size
        width, height = int(size[0]), int(size[1])
        view_width = min(width, int(height * 16 / 9))
        view_height = min(height, int(width * 9 / 16))
        return ((width - view_width) // 2, (height - view_height) // 2,
                view_width, view_height)

    def present(self, surface, clear=False):
        if surface.get_size() != (960, 540):
            surface = pygame.transform.smoothscale(surface, (960, 540))
        if clear:
            self.ctx.clear(0.0, 0.0, 0.0, 1.0)
        self.texture.write(surface_rgba(surface))
        self.ctx.disable(self.ctx.DEPTH_TEST)
        self.ctx.enable(self.ctx.BLEND)
        self.ctx.blend_func = self.ctx.SRC_ALPHA, self.ctx.ONE_MINUS_SRC_ALPHA
        self.ctx.viewport = self._viewport()
        self.texture.use(location=0)
        self.program["ui_texture"].value = 0
        self.vao.render(mode=self.ctx.TRIANGLES)
