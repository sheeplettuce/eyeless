"""Raycaster en primera persona (estilo Wolfenstein) con linterna y sprites."""
import math
import random
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pygame

from .config import (RENDER_W, RENDER_H, RENDER_SCALE, FOV, LIGHT_DIST,
                     FOG_LIGHT_LOSS)
from .monster_rig import Rig, idle, walk

TEX = 64
PLANE_TEX = 128
SHADES = 32
PLANE_SAMPLE_STEP = 2
FLOOR_TEXTURE_REPEATS = 1


class AtlasFrame:
    __slots__ = ("surface", "offset", "canvas_size")

    def __init__(self, surface, offset, canvas_size):
        self.surface = surface
        self.offset = offset
        self.canvas_size = canvas_size


class Renderer:
    def __init__(self, maze):
        self.grid = maze.grid
        self.doors = maze.doors
        self.room_tiles = maze.room_tiles
        self.wall_biomes = maze.wall_biomes
        self.window_tiles = maze.window_tiles
        image_dir = Path(__file__).with_name("assets") / "IMAGES"
        self.wall_shades = [
            self._build_shades(self._load_texture(image_dir / filename, brightness))
            for filename, brightness in (
                ("WALLS1.jpeg", 0.32),
                ("WALLS2.jpeg", 0.42),
                ("WALLS3.jpeg", 0.60),
            )
        ]
        self.floor_textures = self._load_floor_textures(image_dir / "FLOOR.jpeg")
        self.floor_texture = self.floor_textures[0]
        self.sound_floor_texture = self._load_texture(
            image_dir / "SOUND_FLOOR.jpeg", 0.8, size=PLANE_TEX)
        self.ceiling_texture = self._load_texture(
            image_dir / "ROOF.jpeg", 0.29, columns=2, rows=2, size=PLANE_TEX)
        self._plane_texture_pixels = np.stack([
            pygame.surfarray.array3d(texture)
            for texture in (*self.floor_textures, self.sound_floor_texture,
                            self.ceiling_texture)
        ])
        self.door_shades = self._build_shades(
            self._load_texture(image_dir / "DOOR.png", 0.42))
        window_files = ("WINDOW.jpeg", "WINDOW2.jpeg", "WINDOW3.jpeg")
        window_brightness = (0.20, 0.32, 0.22)
        self.window_shades = {
            tile: self._build_shades(self._load_texture(
                image_dir / window_files[index % len(window_files)],
                window_brightness[index % len(window_files)]))
            for index, tile in enumerate(sorted(self.window_tiles))
        }
        self.window_light_tiles = self._build_window_light()
        self.backdrop = self._build_backdrop()
        self.vignette = self._build_vignette()
        rig_path = Path(__file__).with_name("monster_rig") / "character.json"
        self.monster_rig = Rig(rig_path, scale=0.2)
        self.monster_frame = pygame.Surface((180, 330), pygame.SRCALPHA)
        self.pebble_sprite = self._build_pebble()
        self.weapon_sprite = self._build_weapon()
        self.lantern_sprite = self._build_lantern(image_dir / "LANTERN.png")
        self.lantern_sprite_flipped = pygame.transform.flip(
            self.lantern_sprite, True, False)
        self.battery_sprite = self._build_battery(image_dir / "BATTERY.png")
        self.exit_sprite = self._build_exit(image_dir / "EXIT_DOOR.jpeg")
        self.hand_fps = 12
        self.hand_frames = self._load_atlas("hand_atlas.png", 60)
        self.hold_frames = self._load_atlas("hold_atlas.png", 60)
        self.idlegun_frames = self._load_atlas("idlegun_atlas.png", 60)
        self.gunshot_frames = self._load_atlas("gunshot_atlas.png", 18)
        self._left_hand_cache = OrderedDict()
        assets = Path(__file__).with_name("assets")
        throw_sprite = pygame.image.load(
            str(assets / "throw_bw.png")).convert_alpha()
        self.throw_sprite = pygame.transform.smoothscale(
            throw_sprite, (round(throw_sprite.get_width() * RENDER_SCALE),
                           round(throw_sprite.get_height() * RENDER_SCALE)))
        self.muzzle_glow = self._build_muzzle_glow()
        self.fog_layers = self._build_fog()
        self.camera_overlay = self._build_camera_overlay()
        self.zbuf = [0.0] * RENDER_W
        self._wall_column_cache = OrderedDict()
        self._wall_column_cache_limit = 8192
        self.plane_samples = pygame.Surface(
            ((RENDER_W + PLANE_SAMPLE_STEP - 1) // PLANE_SAMPLE_STEP,
             (RENDER_H + PLANE_SAMPLE_STEP - 1) // PLANE_SAMPLE_STEP),
            pygame.SRCALPHA).convert_alpha()
        self._plane_rgb = np.zeros(
            (self.plane_samples.get_height(), self.plane_samples.get_width(), 3),
            dtype=np.uint8)
        self._plane_alpha = np.zeros(
            (self.plane_samples.get_height(), self.plane_samples.get_width()),
            dtype=np.uint8)
        self._plane_maps_key = None
        self.floor_layer = pygame.Surface((RENDER_W, RENDER_H), pygame.SRCALPHA).convert_alpha()
        self._plane_key = None
        self.horizon = RENDER_H // 2

    # ---------------------------------------------------------- recursos
    def _load_atlas(self, filename, frame_count):
        atlas = pygame.image.load(
            str(Path(__file__).with_name("assets") / filename)).convert_alpha()
        frames = []
        frame_size = (round(128 * RENDER_SCALE), round(230 * RENDER_SCALE))
        for index in range(frame_count):
            cell = atlas.subsurface(
                ((index % 6) * 128, (index // 6) * 230, 128, 230))
            cell = pygame.transform.smoothscale(cell, frame_size)
            bounds = cell.get_bounding_rect()
            if bounds.width and bounds.height:
                bounds = bounds.inflate(2, 2).clip(cell.get_rect())
                image = cell.subsurface(bounds).copy()
            else:
                image = pygame.Surface((1, 1), pygame.SRCALPHA)
            frames.append(AtlasFrame(image, bounds.topleft, frame_size))
        return frames

    def _build_muzzle_glow(self):
        size = round(80 * RENDER_SCALE)
        glow = pygame.Surface((size, size), pygame.SRCALPHA)
        center = (size // 2, size // 2)
        for y in range(size):
            for x in range(size):
                distance = math.hypot(x - center[0], y - center[1]) / (size * 0.5)
                alpha = int(max(0.0, 1.0 - distance) ** 2 * 210)
                glow.set_at((x, y), (218, 24, 18, alpha))
        return glow

    def _load_texture(self, path, brightness, columns=1, rows=1, size=TEX):
        image = pygame.image.load(str(path)).convert()
        cell_w, cell_h = image.get_width() // columns, image.get_height() // rows
        image = image.subsurface((0, 0, cell_w, cell_h))
        image = pygame.transform.smoothscale(image, (size, size))
        if brightness < 1.0:
            level = int(255 * brightness)
            image.fill((level, level, level), special_flags=pygame.BLEND_RGB_MULT)
        return image

    def _load_floor_textures(self, path):
        atlas = pygame.image.load(str(path)).convert()
        cell_w, cell_h = atlas.get_width() // 4, atlas.get_height() // 4
        textures = []
        for row in range(4):
            for column in range(4):
                cell = atlas.subsurface((column * cell_w, row * cell_h, cell_w, cell_h))
                cell = pygame.transform.smoothscale(cell, (PLANE_TEX, PLANE_TEX))
                cell.fill((112, 112, 112), special_flags=pygame.BLEND_RGB_MULT)
                textures.append(cell)
        return textures

    def _build_window_light(self):
        light = {}
        for x, y in self.window_tiles:
            if x == 0:
                inward = (1, y)
                further = (2, y)
            elif x == len(self.grid[0]) - 1:
                inward = (x - 1, y)
                further = (x - 2, y)
            elif y == 0:
                inward = (x, 1)
                further = (x, 2)
            else:
                inward = (x, y - 1)
                further = (x, y - 2)
            if not self.grid[inward[1]][inward[0]]:
                light[inward] = max(light.get(inward, 0.0), 0.13)
            if (0 <= further[0] < len(self.grid[0])
                    and 0 <= further[1] < len(self.grid)
                    and not self.grid[further[1]][further[0]]):
                light[further] = max(light.get(further, 0.0), 0.05)
        return light

    def _floor_texture_for(self, world, tile):
        if tile in world.noisy:
            return self.sound_floor_texture
        index = (tile[0] % 4) + (tile[1] % 4) * 4
        return self.floor_textures[index]

    def _build_shades(self, base):
        shades = []
        for i in range(SHADES):
            f = i / (SHADES - 1)
            s = base.copy()
            s.fill((int(255 * f * 0.95), int(255 * f * 0.98), int(255 * f)),
                   special_flags=pygame.BLEND_MULT)
            shades.append(s)
        return shades

    def _build_backdrop(self):
        s = pygame.Surface((RENDER_W, RENDER_H))
        half = RENDER_H // 2
        for y in range(RENDER_H):
            if y < half:
                k = 1 - y / half
                c = (int(1 + 6 * k), int(1 + 6 * k), int(2 + 8 * k))
            else:
                k = (y - half) / half
                c = (int(1 + 24 * k), int(1 + 21 * k), int(2 + 19 * k))
            pygame.draw.line(s, c, (0, y), (RENDER_W, y))
        return s.convert()

    def _build_vignette(self):
        w, h = 96, 54
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(h):
            for x in range(w):
                dx, dy = (x / w - 0.5) * 2, (y / h - 0.5) * 2
                r = math.sqrt(dx * dx * 0.8 + dy * dy * 1.1)
                a = int(max(0.0, min(1.0, (r - 0.3) * 1.35)) * 235)
                s.set_at((x, y), (0, 0, 0, a))
        return pygame.transform.smoothscale(s, (RENDER_W, RENDER_H)).convert_alpha()

    def _build_camera_overlay(self):
        overlay = pygame.Surface((RENDER_W, RENDER_H), pygame.SRCALPHA)
        for y in range(2, RENDER_H, 4):
            pygame.draw.line(overlay, (0, 0, 0, 18), (0, y), (RENDER_W, y))
        color = (190, 195, 190, 75)
        inset, length = 8, 12
        for x, direction in ((inset, 1), (RENDER_W - inset - 1, -1)):
            for y, vertical in ((inset, 1), (RENDER_H - inset - 1, -1)):
                pygame.draw.line(overlay, color, (x, y), (x + direction * length, y), 1)
                pygame.draw.line(overlay, color, (x, y), (x, y + vertical * length), 1)
        pygame.draw.circle(overlay, (220, 48, 42, 220), (18, 19), 3)
        overlay.blit(pygame.font.Font(None, 14).render("REC", True, (220, 48, 42)), (25, 13))
        pygame.draw.rect(overlay, color, (RENDER_W - 37, 14, 23, 10), 1)
        pygame.draw.rect(overlay, color, (RENDER_W - 14, 17, 2, 4))
        pygame.draw.rect(overlay, (190, 195, 190, 125), (RENDER_W - 34, 17, 14, 4))
        return overlay

    def _build_fog(self):
        """Niebla: un degradado centrado en el horizonte + dos capas de nubes que se desplazan."""
        W, H = RENDER_W, RENDER_H
        rng = random.Random(11)
        grad = pygame.Surface((W, H), pygame.SRCALPHA)
        for y in range(H):
            k = (y - H / 2) / (H * 0.30)
            a = int(255 * (0.30 + 0.70 * math.exp(-k * k)))
            pygame.draw.line(grad, (78, 82, 90, a), (0, y), (W, y))
        clouds = []
        for cw, ch in ((13, 5), (27, 9)):
            small = pygame.Surface((cw, ch), pygame.SRCALPHA)
            for y in range(ch):
                for x in range(cw):
                    small.set_at((x, y), (118, 122, 130, int(rng.random() ** 1.4 * 255)))
            clouds.append(pygame.transform.smoothscale(small, (W * 2, H)).convert_alpha())
        return grad.convert_alpha(), clouds

    def _draw_fog(self, surf, fog, t):
        if fog < 0.02:
            return
        W, H = RENDER_W, RENDER_H
        grad, clouds = self.fog_layers
        grad.set_alpha(int(150 * fog))
        surf.blit(grad, (0, 0))
        # nubes que van y vienen a distinta velocidad (sin saltos al reiniciar)
        for i, (cl, spd) in enumerate(zip(clouds, (0.11, 0.19))):
            off = int(W * 0.5 * (1 + math.sin(t * spd + i * 2.1)))
            cl.set_alpha(int((105 + 55 * i) * fog))
            surf.blit(cl, (0, 0), (off, 0, W, H))

    def _monster_image(self, world):
        rig = self.monster_rig
        for bone in rig.angles:
            rig.angles[bone] = 0.0
        speed = world.monster.current_speed()
        if speed > 0.0:
            walk(rig, world.time, speed=max(3.0, speed * 1.1))
        else:
            idle(rig, world.time)

        mx, my = world.monster.pos
        if world.monster.cur != world.monster.nxt:
            face_x = world.monster.nxt[0] - world.monster.cur[0]
            face_y = world.monster.nxt[1] - world.monster.cur[1]
        else:
            face_x, face_y = world.px - mx, world.py - my
        to_camera_x, to_camera_y = world.px - mx, world.py - my
        flip = face_x * to_camera_y - face_y * to_camera_x < 0.0

        self.monster_frame.fill((0, 0, 0, 0))
        rig.draw(self.monster_frame,
                 (self.monster_frame.get_width() / 2,
                  self.monster_frame.get_height() - rig.foot_dy),
                 flip=flip)
        if world.sandbox:
            self.monster_frame.fill((24, 24, 24), special_flags=pygame.BLEND_RGB_ADD)
        if world.time < world.monster.incapacitated_until:
            image = self.monster_frame.copy()
            image.fill((150, 190, 255, 255), special_flags=pygame.BLEND_RGBA_MULT)
            return image
        return self.monster_frame

    def _build_pebble(self):
        s = pygame.Surface((32, 32), pygame.SRCALPHA)
        pygame.draw.ellipse(s, (8, 9, 13, 110), (3, 22, 26, 7))
        pygame.draw.ellipse(s, (76, 80, 90, 255), (5, 6, 22, 20))
        pygame.draw.ellipse(s, (139, 143, 151, 255), (9, 8, 12, 9))
        pygame.draw.line(s, (39, 42, 49, 255), (11, 12), (15, 20), 2)
        pygame.draw.line(s, (39, 42, 49, 255), (15, 20), (22, 15), 2)
        pygame.draw.circle(s, (184, 188, 195, 220), (11, 10), 2)
        return s

    def _build_weapon(self):
        path = Path(__file__).with_name("assets") / "handgun.png"
        image = pygame.image.load(str(path)).convert_alpha()
        bounds = image.get_bounding_rect(min_alpha=8)
        return image.subsurface(bounds).copy()

    def _build_lantern(self, path):
        image = pygame.image.load(str(path)).convert_alpha()
        image = pygame.transform.grayscale(image)
        image.fill((170, 170, 170), special_flags=pygame.BLEND_RGB_MULT)
        return pygame.transform.smoothscale(
            image, (round(200 * RENDER_SCALE), round(100 * RENDER_SCALE)))

    def _build_battery(self, path):
        image = pygame.image.load(str(path)).convert_alpha()
        image.fill((155, 155, 155), special_flags=pygame.BLEND_RGB_MULT)
        return pygame.transform.smoothscale(
            image, (round(112 * RENDER_SCALE), round(64 * RENDER_SCALE)))

    def _build_exit(self, path):
        image = pygame.image.load(str(path)).convert()
        image = pygame.transform.smoothscale(image, (64, 96))
        image.fill((82, 82, 82), special_flags=pygame.BLEND_RGB_MULT)
        return image

    # ---------------------------------------------------------- dibujo
    def render(self, surf, world, selected_slot=0, look_pitch=0.0):
        surf.blit(self.backdrop, (0, 0))
        t = world.time
        flick = 0.94 + 0.04 * math.sin(t * 13.0) * math.sin(t * 4.7) + 0.02 * math.sin(t * 31.0)
        if int(t * 2.3) % 17 == 0 and (t * 2.3) % 1 < 0.12:       # parpadeo ocasional
            flick *= 0.55
        px, py = world.px, world.py
        dx, dy = math.cos(world.angle), math.sin(world.angle)
        plx, ply = -dy * FOV, dx * FOV
        grid, z = self.grid, self.zbuf
        W, H = RENDER_W, RENDER_H
        self.horizon = max(24, min(H - 24, int(
            H * 0.5 + math.tan(look_pitch) * H * 0.65)))
        fog = 0.0 if world.sandbox else getattr(world, "fog", 0.0)
        light = (float("inf") if world.sandbox else
                 LIGHT_DIST * (1.0 - FOG_LIGHT_LOSS * fog)
                 if world.lantern_on else 0.0)

        for x in range(W):
            cam = 2.0 * x / W - 1.0
            rdx, rdy = dx + plx * cam, dy + ply * cam
            mx, my = int(px), int(py)
            ddx = abs(1.0 / rdx) if rdx else 1e30
            ddy = abs(1.0 / rdy) if rdy else 1e30
            if rdx < 0:
                sx, sdx = -1, (px - mx) * ddx
            else:
                sx, sdx = 1, (mx + 1.0 - px) * ddx
            if rdy < 0:
                sy, sdy = -1, (py - my) * ddy
            else:
                sy, sdy = 1, (my + 1.0 - py) * ddy
            while True:
                if sdx < sdy:
                    sdx += ddx
                    mx += sx
                    side = 0
                else:
                    sdy += ddy
                    my += sy
                    side = 1
                if grid[my][mx]:
                    break
            perp = (sdx - ddx) if side == 0 else (sdy - ddy)
            if perp < 0.05:
                perp = 0.05
            z[x] = perp
            f = 1.0 - perp / light if light else -1.0
            is_window = (mx, my) in self.window_tiles
            window_ambient = (0.22 * max(0.0, 1.0 - perp / 12.0)
                              if is_window else 0.0)
            if f <= 0 and window_ambient <= 0:
                continue
            f = (max(0.0, f) ** 2 + window_ambient) * flick * (0.72 if side else 1.0)
            idx = min(SHADES - 1, int(f * (SHADES - 1) + 0.5))
            if idx <= 0:
                continue
            wx = (py + perp * rdy) if side == 0 else (px + perp * rdx)
            wx -= math.floor(wx)
            tx = int(wx * TEX)
            if (side == 0 and rdx > 0) or (side == 1 and rdy < 0):
                tx = TEX - 1 - tx
            line_h = int(H / perp)
            y0 = self.horizon - line_h // 2
            v0, v1 = max(y0, 0), min(y0 + line_h, H)
            if v1 <= v0:
                continue
            s0 = int((v0 - y0) * TEX / line_h)
            s1 = int((v1 - y0) * TEX / line_h)
            if (mx, my) in self.doors:
                wall = self.door_shades
            elif is_window:
                wall = self.window_shades[(mx, my)]
            else:
                wall = self.wall_shades[self.wall_biomes.get((mx, my), 0)]
            wall_shade = wall[idx]
            cache_key = (id(wall_shade), tx, s0, s1, v1 - v0)
            col = self._wall_column_cache.get(cache_key)
            if col is None:
                source = wall_shade.subsurface((tx, s0, 1, max(1, s1 - s0)))
                col = pygame.transform.scale(source, (1, v1 - v0))
                self._wall_column_cache[cache_key] = col
                if len(self._wall_column_cache) > self._wall_column_cache_limit:
                    self._wall_column_cache.popitem(last=False)
            else:
                self._wall_column_cache.move_to_end(cache_key)
            surf.blit(col, (x, v0))

        floor_key = (px, py, dx, dy, light, look_pitch, tuple(sorted(self.doors.items())))
        if floor_key != self._plane_key:
            self.plane_samples.fill((0, 0, 0, 0))
            self._draw_floor(self.plane_samples, world, px, py, dx, dy, plx, ply, light)
            pygame.transform.smoothscale(
                self.plane_samples, (RENDER_W, RENDER_H), self.floor_layer)
            self._plane_key = floor_key
        surf.blit(self.floor_layer, (0, 0))
        if world.sandbox:
            surf.fill((18, 18, 18), special_flags=pygame.BLEND_RGB_ADD)
        self._draw_fog(surf, fog, t)                  # la niebla va delante de las paredes...
        sprites = []
        mx_, my_ = world.monster.pos
        monster_ambient = self.window_light_tiles.get(
            (math.floor(mx_), math.floor(my_)), 0.0)
        if math.isinf(light) or light > 0.0 or monster_ambient > 0.0:
            monster_frame = self._monster_image(world)
            sprites.append((math.hypot(mx_ - px, my_ - py), "m",
                            mx_, my_, 0.0, monster_frame, 1.0))
        if not world.sandbox:
            exit_x, exit_y = world.exit[0] + 0.5, world.exit[1] + 0.5
            sprites.append((math.hypot(exit_x - px, exit_y - py), "e", exit_x, exit_y, 0.0,
                            self.exit_sprite, 1.0))
        for pebble in world.pebble_projectiles:
            progress = min(1.0, pebble["elapsed"] / pebble["duration"])
            start, end = pebble["start"], pebble["end"]
            sx_ = start[0] + (end[0] - start[0]) * progress
            sy_ = start[1] + (end[1] - start[1]) * progress
            arc = math.sin(math.pi * progress) * 0.75 if not pebble["landed"] else 0.0
            age = max(0.0, pebble["elapsed"] - pebble["duration"])
            opacity = max(0.0, 1.0 - age / 8.0) if pebble["landed"] else 1.0
            sprites.append((math.hypot(sx_ - px, sy_ - py), "p", sx_, sy_, arc,
                            self.pebble_sprite, opacity))
        for tile in world.stone_pickups:
            sx_, sy_ = tile[0] + 0.5, tile[1] + 0.5
            sprites.append((math.hypot(sx_ - px, sy_ - py), "s", sx_, sy_, 0.0,
                            self.pebble_sprite, 1.0))
        for tile in world.weapon_pickups:
            sx_, sy_ = tile[0] + 0.5, tile[1] + 0.5
            sprites.append((math.hypot(sx_ - px, sy_ - py), "w", sx_, sy_, 0.0,
                            self.weapon_sprite, 1.0))
        for tile in world.battery_pickups:
            sx_, sy_ = tile[0] + 0.5, tile[1] + 0.5
            sprites.append((math.hypot(sx_ - px, sy_ - py), "b", sx_, sy_, 0.0,
                            self.battery_sprite, 1.0))
        for _, kind, sx_, sy_, vertical_offset, image, opacity in sorted(
                sprites, key=lambda sprite: sprite[0], reverse=True):
            if kind == "m":
                self._sprite(surf, image, sx_, sy_, px, py, dx, dy, plx, ply,
                             1.65 if world.sandbox else 1.35,
                             math.inf, 1.0, light=light)
            elif kind == "e":
                self._sprite(surf, image, sx_, sy_, px, py, dx, dy, plx, ply,
                             0.9, 2.2, 1.0, light=light)
            elif kind in ("s", "w", "b"):
                self._sprite(surf, image, sx_, sy_, px, py, dx, dy, plx, ply,
                             0.3 if kind != "b" else 0.45, 1.8, 1.0, light=light)
            else:
                self._sprite(surf, image, sx_, sy_, px, py, dx, dy, plx, ply,
                             0.17, 1.8, 1.0, vertical_offset, opacity,
                             light=light)
        self._draw_fog(surf, fog * 0.3, t)            # ...y una pasada ligera sobre el monstruo
        surf.blit(self.vignette, (0, 0))
        self._draw_hand(surf, world, t, selected_slot)
        surf.blit(self.camera_overlay, (0, 0))

    def _ping_pong_frame(self, frames, time):
        last_frame = len(frames) - 1
        phase = int(time * self.hand_fps) % (last_frame * 2)
        frame_index = phase if phase <= last_frame else last_frame * 2 - phase
        return frames[frame_index]

    def _blit_hand(self, surf, frame):
        x_offset = round(4 * RENDER_SCALE)
        y_offset = round(20 * RENDER_SCALE)
        if isinstance(frame, AtlasFrame):
            surf.blit(frame.surface,
                      (RENDER_W - frame.canvas_size[0] - x_offset + frame.offset[0],
                       RENDER_H - frame.canvas_size[1] + y_offset + frame.offset[1]))
        else:
            surf.blit(frame, (RENDER_W - frame.get_width() - x_offset,
                              RENDER_H - frame.get_height() + y_offset))

    def _left_hand_image(self, frame):
        key = id(frame)
        image = self._left_hand_cache.get(key)
        if image is not None:
            self._left_hand_cache.move_to_end(key)
            return image
        if isinstance(frame, AtlasFrame):
            source = pygame.Surface(frame.canvas_size, pygame.SRCALPHA)
            source.blit(frame.surface, frame.offset)
        else:
            source = frame
        image = pygame.transform.flip(source, True, False)
        image = pygame.transform.smoothscale(
            image, (round(image.get_width() * 1.15),
                    round(image.get_height() * 1.15)))
        self._left_hand_cache[key] = image
        if len(self._left_hand_cache) > 4:
            self._left_hand_cache.popitem(last=False)
        return image

    def _draw_hand(self, surf, world, time, selected_slot):
        reload_active = (world.hand_action == "lantern_reload"
                         and time < world.hand_action_until)
        if reload_active:
            frame = self._ping_pong_frame(self.hand_frames, time)
        elif world.hand_action == "throw" and time < world.hand_action_until:
            frame = self.throw_sprite
        elif world.hand_action == "gunshot" and time < world.hand_action_until:
            duration = world.hand_action_until - world.hand_action_started
            progress = (time - world.hand_action_started) / duration
            frame_index = min(len(self.gunshot_frames) - 1,
                              int(progress * len(self.gunshot_frames)))
            frame = self.gunshot_frames[frame_index]
        elif selected_slot == 0 and world.pebbles > 0:
            frame = self._ping_pong_frame(self.hold_frames, time)
        elif selected_slot == 1:
            frame = self._ping_pong_frame(self.idlegun_frames, time)
        else:
            frame = self._ping_pong_frame(self.hand_frames, time)
        lantern_in_right_hand = selected_slot == 2 or reload_active
        if lantern_in_right_hand:
            left_hand = self._left_hand_image(frame)
            surf.blit(left_hand, (round(4 * RENDER_SCALE),
                                  RENDER_H - left_hand.get_height()
                                  + round(20 * RENDER_SCALE)))
            lantern = self.lantern_sprite_flipped
            lantern_position = (
                RENDER_W - lantern.get_width() + round(12 * RENDER_SCALE),
                RENDER_H - lantern.get_height() + round(8 * RENDER_SCALE))
        else:
            self._blit_hand(surf, frame)
            lantern = self.lantern_sprite
            lantern_position = (-round(12 * RENDER_SCALE),
                                RENDER_H - lantern.get_height()
                                + round(8 * RENDER_SCALE))
        surf.blit(lantern, lantern_position)
        if selected_slot == 3 and world.battery_reserve > 0 and not reload_active:
            surf.blit(self.battery_sprite,
                      (RENDER_W - self.battery_sprite.get_width()
                       - round(8 * RENDER_SCALE),
                       RENDER_H - self.battery_sprite.get_height()
                       + round(10 * RENDER_SCALE)))
        if reload_active:
            surf.blit(self.battery_sprite,
                      (round(8 * RENDER_SCALE),
                       RENDER_H - self.battery_sprite.get_height()
                       + round(12 * RENDER_SCALE)))
        if time < world.muzzle_flash_until:
            intensity = min(1.0, (world.muzzle_flash_until - time) / 0.06)
            self.muzzle_glow.set_alpha(int(230 * intensity))
            surf.blit(self.muzzle_glow,
                      (RENDER_W - round(146 * RENDER_SCALE),
                       RENDER_H - round(166 * RENDER_SCALE)))

    def _ensure_plane_maps(self, world):
        key = (id(world), tuple(sorted(self.doors.items())))
        if key == self._plane_maps_key:
            return

        height, width = len(self.grid), len(self.grid[0])
        self._plane_open = np.asarray(self.grid, dtype=np.uint8) == 0
        self._plane_shade = np.zeros((height, width), dtype=np.float32)
        self._plane_noisy = np.zeros((height, width), dtype=bool)
        self._plane_window_light = np.zeros((height, width), dtype=np.float32)
        for (x, y), shade in world.floor_darkness.items():
            self._plane_shade[y, x] = shade
        for x, y in world.noisy:
            self._plane_noisy[y, x] = True
        for (x, y), amount in self.window_light_tiles.items():
            self._plane_window_light[y, x] = amount
        self._plane_maps_key = key

    def _draw_floor(self, surf, world, px, py, dx, dy, plx, ply, light):
        """Proyecta piso y techo en bloque para evitar muestrear píxeles en Python."""
        self._ensure_plane_maps(world)
        sample_w, sample_h = surf.get_size()
        step = PLANE_SAMPLE_STEP
        screen_x = np.arange(sample_w, dtype=np.int32) * step + step // 2
        screen_y = np.arange(sample_h, dtype=np.int32) * step + step // 2
        screen_x[-1] = min(screen_x[-1], RENDER_W - 1)
        screen_y[-1] = min(screen_y[-1], RENDER_H - 1)
        vertical_offset = screen_y.astype(np.float32) - self.horizon
        row_valid = vertical_offset != 0
        row_dist = np.zeros(sample_h, dtype=np.float32)
        row_dist[row_valid] = (RENDER_H * 0.5) / np.abs(vertical_offset[row_valid])
        is_ceiling = vertical_offset < 0
        cam = 2.0 * screen_x.astype(np.float32) / RENDER_W - 1.0

        world_x = px + row_dist[:, None] * (dx + plx * cam[None, :])
        world_y = py + row_dist[:, None] * (dy + ply * cam[None, :])
        fx = world_x.astype(np.int32)
        fy = world_y.astype(np.int32)
        map_h, map_w = self._plane_open.shape
        in_bounds = (fx >= 0) & (fx < map_w) & (fy >= 0) & (fy < map_h)
        safe_x = np.clip(fx, 0, map_w - 1)
        safe_y = np.clip(fy, 0, map_h - 1)
        open_tiles = self._plane_open[safe_y, safe_x]
        window_light = self._plane_window_light[safe_y, safe_x]
        noisy_tiles = self._plane_noisy[safe_y, safe_x]
        visible = (
            in_bounds
            & open_tiles
            & row_valid[:, None]
            & (row_dist[:, None] < np.asarray(self.zbuf, dtype=np.float32)[screen_x])
            & ((row_dist[:, None] < light) | (window_light > 0.0))
        )

        self._plane_rgb.fill(0)
        self._plane_alpha.fill(0)
        visible_rows = np.nonzero(visible)[0]
        if visible_rows.size:
            visible_world_x = world_x[visible]
            visible_world_y = world_y[visible]
            visible_noisy = noisy_tiles[visible]
            visible_ceiling = is_ceiling[visible_rows]
            visible_window_light = window_light[visible]
            visible_row_dist = row_dist[visible_rows]

            if math.isinf(light):
                base_lit = np.ones(visible_rows.size, dtype=np.float32)
            elif light > 0.0:
                base_lit = np.where(
                    visible_row_dist < light,
                    (1.0 - visible_row_dist / light) ** 2, 0.0)
            else:
                base_lit = np.zeros(visible_rows.size, dtype=np.float32)
            lit = np.minimum(1.0, base_lit + visible_window_light)

            texture_index = ((fx[visible] & 3) + (fy[visible] & 3) * 4)
            texture_index = np.where(visible_noisy, 16, texture_index)
            texture_index = np.where(visible_ceiling, 17, texture_index)
            texture_step = PLANE_TEX * FLOOR_TEXTURE_REPEATS
            texture_mask = PLANE_TEX - 1
            tx = (visible_world_x * texture_step).astype(np.int32) & texture_mask
            ty = (visible_world_y * texture_step).astype(np.int32) & texture_mask
            texture_color = self._plane_texture_pixels[texture_index, tx, ty]

            visible_shade = np.minimum(
                0.55,
                self._plane_shade[safe_y[visible], safe_x[visible]]
                + visible_noisy * 0.055)
            if world.sandbox:
                floor_factor = 0.3 + 0.6 * lit
                ceiling_factor = 0.22 + 0.38 * lit
            else:
                floor_factor = 0.035 + 0.20 * lit
                ceiling_factor = 0.025 + 0.10 * lit
            factor = np.where(
                visible_ceiling, ceiling_factor, floor_factor) * (1.0 - visible_shade)
            self._plane_rgb[visible] = (texture_color * factor[:, None]).astype(np.uint8)
            self._plane_alpha[visible] = 255

        pygame.surfarray.blit_array(surf, self._plane_rgb.transpose(1, 0, 2))
        alpha = pygame.surfarray.pixels_alpha(surf)
        alpha[:] = self._plane_alpha.T
        del alpha

    def _sprite(self, surf, img, sx, sy, px, py, dx, dy, plx, ply, hscale, fade_reach, flick,
                vertical_offset=0.0, opacity=1.0, light=math.inf):
        rx, ry = sx - px, sy - py
        inv = 1.0 / (plx * dy - dx * ply)
        tx = inv * (dy * rx - dx * ry)
        ty = inv * (-ply * rx + plx * ry)
        if ty <= 0.15:
            return
        W, H = RENDER_W, RENDER_H
        sh = int(H / ty * hscale)
        if sh < 2 or sh > 1800:
            return
        sw = max(1, int(sh * img.get_width() / img.get_height()))
        x0 = int(W / 2 * (1 + tx / ty)) - sw // 2
        y0 = self.horizon + int(H / ty / 2) - sh - int(H * vertical_offset / ty)
        z = self.zbuf
        left, right = max(0, x0), min(W, x0 + sw)
        if left >= right or not any(z[c] > ty for c in range(left, right)):
            return
        ambient = self.window_light_tiles.get(
            (math.floor(sx), math.floor(sy)), 0.0)
        if math.isinf(light):
            brightness = (1.0 if math.isinf(fade_reach) else
                          max(0.0, min(1.0, 1.0 - ty / (LIGHT_DIST * fade_reach))) ** 1.3)
        elif light > 0.0:
            reach = min(light, LIGHT_DIST * fade_reach)
            brightness = max(0.0, min(1.0, 1.0 - ty / reach)) ** 1.3
            brightness = max(brightness, ambient)
        else:
            brightness = ambient
        a = brightness * flick * opacity
        if a <= 0.02:
            return
        scaled = pygame.transform.scale(img, (sw, sh))
        scaled.set_alpha(int(255 * min(1.0, a)))
        run_start = None
        for column in range(left, right):
            if z[column] > ty:
                if run_start is None:
                    run_start = column
            elif run_start is not None:
                surf.blit(scaled, (run_start, y0),
                          (run_start - x0, 0, column - run_start, sh))
                run_start = None
        if run_start is not None:
            surf.blit(scaled, (run_start, y0),
                      (run_start - x0, 0, right - run_start, sh))
