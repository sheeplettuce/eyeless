import math
from pathlib import Path

import numpy as np
import pygame

from ..config import FOV, LIGHT_DIST, FOG_LIGHT_LOSS
from .textures import load_texture_array, surface_rgba, make_tile_maps


class GPURenderer:
    def __init__(self, ctx, maze, software_renderer, display_size=(960, 540)):
        self.ctx = ctx
        self.maze = maze
        self.software_renderer = software_renderer
        self.display_size = self._drawable_size(display_size)
        self.internal_size = self._adaptive_size(self.display_size)
        self._tile_key = None
        self._tile_map = None
        self._floor_map = None
        self._load_resources()

    def _drawable_size(self, fallback=None):
        screen = getattr(self.ctx, "screen", None)
        size = getattr(screen, "size", None)
        if size and size[0] > 0 and size[1] > 0:
            return int(size[0]), int(size[1])
        return fallback or self.display_size

    @staticmethod
    def _adaptive_size(display_size):
        dw, dh = display_size
        w = min(1280, max(960, dw))
        h = round(w * 9 / 16)
        if h > min(720, dh):
            h = min(720, dh)
            w = round(h * 16 / 9)
        return w, h

    def resize(self, display_size):
        self.display_size = self._drawable_size(display_size)
        new_size = self._adaptive_size(self.display_size)
        if new_size != self.internal_size:
            self.internal_size = new_size
            self._create_scene_target()

    def recreate_resources(self):
        self._load_resources()

    def _load_resources(self):
        shader_dir = Path(__file__).with_name("shaders")
        scene_vert = (shader_dir / "scene.vert").read_text(encoding="utf-8")
        scene_frag = (shader_dir / "scene.frag").read_text(encoding="utf-8")
        sprite_vert = (shader_dir / "sprite.vert").read_text(encoding="utf-8")
        sprite_frag = (shader_dir / "sprite.frag").read_text(encoding="utf-8")
        ui_vert = (shader_dir / "ui.vert").read_text(encoding="utf-8")
        ui_frag = (shader_dir / "ui.frag").read_text(encoding="utf-8")
        self.scene_program = self.ctx.program(vertex_shader=scene_vert, fragment_shader=scene_frag)
        self.sprite_program = self.ctx.program(vertex_shader=sprite_vert, fragment_shader=sprite_frag)
        self.ui_program = self.ctx.program(vertex_shader=ui_vert, fragment_shader=ui_frag)

        full = np.array([[-1, -1], [1, -1], [-1, 1],
                         [-1, 1], [1, -1], [1, 1]], dtype="f4")
        self.scene_vbo = self.ctx.buffer(full.tobytes())
        self.scene_vao = self.ctx.vertex_array(
            self.scene_program, [(self.scene_vbo, "2f", "in_position")])

        sprite_data = np.array([[-1, -1, 0, 0], [1, -1, 1, 0],
                                [-1, 1, 0, 1], [-1, 1, 0, 1],
                                [1, -1, 1, 0], [1, 1, 1, 1]], dtype="f4")
        self.sprite_vbo = self.ctx.buffer(sprite_data.tobytes())
        self.sprite_vao = None

        ui_quad = np.array([[-1, -1, 0, 0], [1, -1, 1, 0],
                            [-1, 1, 0, 1], [-1, 1, 0, 1],
                            [1, -1, 1, 0], [1, 1, 1, 1]], dtype="f4")
        self.ui_vbo = self.ctx.buffer(ui_quad.tobytes())
        self.ui_vao = self.ctx.vertex_array(
            self.ui_program, [(self.ui_vbo, "2f 2f", "in_position", "in_uv")])
        self.ui_texture = self.ctx.texture((960, 540), 4, data=b"\0" * (960 * 540 * 4))
        self.ui_texture.filter = (self.ctx.LINEAR, self.ctx.LINEAR)

        image_dir = Path(__file__).resolve().parents[1] / "assets" / "IMAGES"
        wall_surfaces = []
        for filename, brightness in (
                ("WALLS1.jpeg", 0.32), ("WALLS2.jpeg", 0.42),
                ("WALLS3.jpeg", 0.60)):
            wall_surfaces.append(self._colored_image(image_dir / filename, brightness))
        wall_surfaces.append(self._colored_image(image_dir / "DOOR.png", 0.42))
        for filename, brightness in (
                ("WINDOW.jpeg", 0.20), ("WINDOW2.jpeg", 0.32),
                ("WINDOW3.jpeg", 0.22)):
            wall_surfaces.append(self._colored_image(image_dir / filename, brightness))
        self.wall_textures = load_texture_array(self.ctx, wall_surfaces)

        atlas = pygame.image.load(str(image_dir / "FLOOR.jpeg")).convert()
        cw, ch = atlas.get_width() // 4, atlas.get_height() // 4
        floor_surfaces = []
        for row in range(4):
            for column in range(4):
                cell = atlas.subsurface((column * cw, row * ch, cw, ch)).copy()
                cell = pygame.transform.smoothscale(cell, (128, 128))
                cell.fill((112, 112, 112), special_flags=pygame.BLEND_RGB_MULT)
                floor_surfaces.append(cell)
        noisy = self._colored_image(image_dir / "SOUND_FLOOR.jpeg", 0.8, size=128)
        floor_surfaces.append(noisy)
        roof_atlas = pygame.image.load(str(image_dir / "ROOF.jpeg")).convert()
        rcw, rch = roof_atlas.get_width() // 2, roof_atlas.get_height() // 2
        roof = roof_atlas.subsurface((0, 0, rcw, rch)).copy()
        roof = pygame.transform.smoothscale(roof, (128, 128))
        roof.fill((74, 74, 74), special_flags=pygame.BLEND_RGB_MULT)
        floor_surfaces.append(roof)
        self.floor_textures = load_texture_array(self.ctx, floor_surfaces)
        self._create_scene_target()

    def _create_scene_target(self):
        if hasattr(self, "scene_fbo"):
            self.scene_fbo.release()
            self.scene_color.release()
            self.scene_depth.release()
        self.scene_color = self.ctx.texture(self.internal_size, 4)
        self.scene_color.filter = (self.ctx.LINEAR, self.ctx.LINEAR)
        self.scene_depth = self.ctx.depth_texture(self.internal_size)
        self.scene_fbo = self.ctx.framebuffer(
            color_attachments=[self.scene_color],
            depth_attachment=self.scene_depth,
        )

    def _colored_image(self, path, brightness, size=256):
        image = pygame.image.load(str(path)).convert()
        image = pygame.transform.smoothscale(image, (size, size))
        level = int(255 * brightness)
        if brightness < 1.0:
            image.fill((level, level, level), special_flags=pygame.BLEND_RGB_MULT)
        return image

    def _update_maps(self, world):
        door_key = tuple(sorted(world.maze.doors.items()))
        key = (world.seed if hasattr(world, "seed") else id(world),
               door_key)
        if key == self._tile_key:
            return
        tiles, floors = make_tile_maps(
            world.maze, world, self.software_renderer.window_light_tiles)
        h, w, _ = tiles.shape
        if self._tile_map is not None:
            self._tile_map.release()
            self._floor_map.release()
        self._tile_map = self.ctx.texture((w, h), 4, tiles.tobytes())
        self._floor_map = self.ctx.texture((w, h), 4, floors.tobytes())
        self._tile_map.filter = (self.ctx.NEAREST, self.ctx.NEAREST)
        self._floor_map.filter = (self.ctx.NEAREST, self.ctx.NEAREST)
        self._tile_key = key

    def _letterbox_viewport(self):
        dw, dh = self._drawable_size(self.display_size)
        self.display_size = (dw, dh)
        iw, ih = self.internal_size
        scale = min(dw / iw, dh / ih)
        vw, vh = int(iw * scale), int(ih * scale)
        vx, vy = (dw - vw) // 2, (dh - vh) // 2
        return vx, vy, vw, vh

    def render_world(self, world, selected_slot=0, look_pitch=0.0):
        self._update_maps(world)
        iw, ih = self.internal_size
        vx, vy, vw, vh = self._letterbox_viewport()
        self.ctx.disable(self.ctx.BLEND)
        self.ctx.enable(self.ctx.DEPTH_TEST)
        self.ctx.depth_func = "<"
        self.ctx.depth_mask = True
        self.scene_fbo.use()
        self.ctx.viewport = (0, 0, iw, ih)
        self.ctx.clear(0.0, 0.0, 0.0, 1.0, depth=1.0)

        dx = math.cos(world.angle)
        dy = math.sin(world.angle)
        plx, ply = -dy * FOV, dx * FOV
        light = (float("inf") if world.sandbox else
                 LIGHT_DIST * (1.0 - FOG_LIGHT_LOSS * getattr(world, "fog", 0.0))
                 if world.lantern_on else 0.0)
        flicker = 0.94 + 0.04 * math.sin(world.time * 13.0) * math.sin(world.time * 4.7)
        horizon = max(24.0, min(ih - 24.0,
                                ih * 0.5 + math.tan(look_pitch) * ih * 0.65))
        self.horizon = horizon
        uniforms = self.scene_program
        uniforms["resolution"].value = (iw, ih)
        uniforms["player_pos"].value = (world.px, world.py)
        uniforms["view_dir"].value = (dx, dy)
        uniforms["camera_plane"].value = (plx, ply)
        uniforms["horizon"].value = horizon
        uniforms["time"].value = world.time
        uniforms["light"].value = light if not math.isinf(light) else 1000.0
        uniforms["fog"].value = 0.0 if world.sandbox else getattr(world, "fog", 0.0)
        uniforms["sandbox"].value = 1 if world.sandbox else 0
        self._tile_map.use(location=0)
        self._floor_map.use(location=1)
        self.wall_textures.use(location=2)
        self.floor_textures.use(location=3)
        uniforms["tile_map"].value = 0
        uniforms["floor_map"].value = 1
        uniforms["wall_textures"].value = 2
        uniforms["floor_textures"].value = 3
        self.scene_vao.render(mode=self.ctx.TRIANGLES)

        self._render_sprites(world)
        self.ctx.depth_mask = True
        self.ctx.disable(self.ctx.DEPTH_TEST)
        self.ctx.disable(self.ctx.BLEND)
        self.ctx.screen.use()
        self.ctx.viewport = (0, 0, *self._drawable_size(self.display_size))
        self.ctx.clear(0.0, 0.0, 0.0, 1.0)
        self.ctx.viewport = (vx, vy, vw, vh)
        self.scene_color.use(location=0)
        self.ui_program["ui_texture"].value = 0
        self.ui_vao.render(mode=self.ctx.TRIANGLES)

    def _render_sprites(self, world):
        sprites = []
        mx, my = world.monster.pos
        light = (float("inf") if world.sandbox else
                 LIGHT_DIST * (1.0 - FOG_LIGHT_LOSS * getattr(world, "fog", 0.0))
                 if world.lantern_on else 0.0)
        ambient = getattr(self.software_renderer, "window_light_tiles", {}).get(
            (math.floor(mx), math.floor(my)), 0.0)
        if math.isinf(light) or light > 0.0 or ambient > 0.0:
            image = self.software_renderer._monster_image(world)
            sprites.append((math.hypot(mx - world.px, my - world.py),
                            image, mx, my, 1.35 if not world.sandbox else 1.65, 1.0))
        if not world.sandbox:
            ex, ey = world.exit[0] + 0.5, world.exit[1] + 0.5
            sprites.append((math.hypot(ex - world.px, ey - world.py),
                            self.software_renderer.exit_sprite, ex, ey, 0.9, 1.0))
        for tile in world.stone_pickups:
            sx, sy = tile[0] + 0.5, tile[1] + 0.5
            sprites.append((math.hypot(sx - world.px, sy - world.py),
                            self.software_renderer.pebble_sprite, sx, sy, 0.3, 1.0))
        for tile in world.weapon_pickups:
            sx, sy = tile[0] + 0.5, tile[1] + 0.5
            sprites.append((math.hypot(sx - world.px, sy - world.py),
                            self.software_renderer.weapon_sprite, sx, sy, 0.3, 1.0))
        for tile in world.battery_pickups:
            sx, sy = tile[0] + 0.5, tile[1] + 0.5
            sprites.append((math.hypot(sx - world.px, sy - world.py),
                            self.software_renderer.battery_sprite, sx, sy, 0.45, 1.0))
        for pebble in getattr(world, "pebble_projectiles", []):
            progress = min(1.0, pebble["elapsed"] / pebble["duration"])
            start, end = pebble["start"], pebble["end"]
            sx = start[0] + (end[0] - start[0]) * progress
            sy = start[1] + (end[1] - start[1]) * progress
            arc = math.sin(math.pi * progress) * 0.75 if not pebble["landed"] else 0.0
            age = max(0.0, pebble["elapsed"] - pebble["duration"])
            opacity = max(0.0, 1.0 - age / 8.0) if pebble["landed"] else 1.0
            sprites.append((math.hypot(sx - world.px, sy - world.py),
                            self.software_renderer.pebble_sprite, sx, sy,
                            0.17, opacity, arc))

        iw, ih = self.internal_size
        dx, dy = math.cos(world.angle), math.sin(world.angle)
        plx, ply = -dy * FOV, dx * FOV
        horizon = self.horizon
        for distance, image, sx, sy, hscale, opacity, *offset in sorted(
                sprites, key=lambda s: s[0], reverse=True):
            rx, ry = sx - world.px, sy - world.py
            inv = 1.0 / (plx * dy - dx * ply)
            tx = inv * (dy * rx - dx * ry)
            ty = inv * (-ply * rx + plx * ry)
            if ty <= 0.15:
                continue
            sh = ih / ty * hscale
            sw = max(1.0, sh * image.get_width() / image.get_height())
            x0 = iw / 2 * (1 + tx / ty) - sw / 2
            vertical_offset = offset[0] if offset else 0.0
            y0 = horizon + ih / ty / 2 - sh - ih * vertical_offset / ty
            x1 = 2 * (x0 + sw) / iw - 1
            x0 = 2 * x0 / iw - 1
            y_top = 1 - 2 * y0 / ih
            y_bottom = 1 - 2 * (y0 + sh) / ih
            sprite_data = np.array(
                [[x0, y_bottom, 0, 0], [x1, y_bottom, 1, 0],
                 [x0, y_top, 0, 1], [x0, y_top, 0, 1],
                 [x1, y_bottom, 1, 0], [x1, y_top, 1, 1]], dtype="f4")
            vbo = self.ctx.buffer(sprite_data.tobytes())
            vao = self.ctx.vertex_array(
                self.sprite_program, [(vbo, "2f 2f", "in_position", "in_uv")])
            texture = self.ctx.texture(image.get_size(), 4, surface_rgba(image))
            texture.filter = (self.ctx.LINEAR, self.ctx.LINEAR)
            texture.use(location=0)
            self.sprite_program["sprite_texture"].value = 0
            self.sprite_program["alpha"].value = opacity
            self.sprite_program["fragment_depth"].value = max(
                0.0, min(1.0, (ty - 0.05) / 63.95))
            self.ctx.enable(self.ctx.BLEND)
            self.ctx.enable(self.ctx.DEPTH_TEST)
            self.ctx.depth_mask = False
            self.ctx.blend_func = self.ctx.SRC_ALPHA, self.ctx.ONE_MINUS_SRC_ALPHA
            vao.render(mode=self.ctx.TRIANGLES)
            vao.release()
            vbo.release()
            texture.release()
        self.ctx.depth_mask = True

    def present_ui(self, surface):
        if surface.get_size() != (960, 540):
            surface = pygame.transform.smoothscale(surface, (960, 540))
        pixels = pygame.image.tostring(surface, "RGBA", True)
        self.ui_texture.write(pixels)
        self.ctx.disable(self.ctx.DEPTH_TEST)
        self.ctx.enable(self.ctx.BLEND)
        self.ctx.blend_func = self.ctx.SRC_ALPHA, self.ctx.ONE_MINUS_SRC_ALPHA
        self.ctx.viewport = (0, 0, *self._drawable_size(self.display_size))
        self.ui_texture.use(location=0)
        self.ui_program["ui_texture"].value = 0
        self.ui_vao.render(mode=self.ctx.TRIANGLES)
