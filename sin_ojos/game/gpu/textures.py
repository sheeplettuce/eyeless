from pathlib import Path

import numpy as np
import pygame


def surface_rgba(surface):
    return pygame.image.tostring(surface, "RGBA", True)


def surface_rgb(surface):
    return pygame.image.tostring(surface, "RGB", True)


def load_texture_array(ctx, surfaces):
    if not surfaces:
        return None
    width, height = surfaces[0].get_size()
    pixels = b"".join(surface_rgb(pygame.transform.smoothscale(s, (width, height)))
                      for s in surfaces)
    texture = ctx.texture_array((width, height, len(surfaces)), 3, pixels)
    texture.build_mipmaps()
    texture.filter = (ctx.NEAREST_MIPMAP_LINEAR, ctx.LINEAR)
    return texture


def make_tile_maps(maze, world, window_light_tiles=None):
    w, h = maze.w, maze.h
    tiles = np.zeros((h, w, 4), dtype=np.uint8)
    floors = np.zeros((h, w, 4), dtype=np.uint8)

    for y in range(h):
        for x in range(w):
            solid = bool(maze.grid[y][x])
            door = (x, y) in maze.doors
            window = 0
            if solid and (x, y) in maze.window_tiles:
                window = sorted(maze.window_tiles).index((x, y)) % 3 + 1
            tiles[y, x] = (
                255 if solid else 0,
                255 if door else 0,
                maze.wall_biomes.get((x, y), 0),
                window,
            )
            floor_tile = (x, y)
            darkness = getattr(world, "floor_darkness", {}).get(floor_tile, 0.0)
            noisy = 255 if floor_tile in getattr(world, "noisy", ()) else 0
            window_light = (window_light_tiles if window_light_tiles is not None
                            else getattr(world, "window_light_tiles", {}))
            floors[y, x] = (
                min(255, int(max(0.0, darkness) * 255)),
                noisy,
                min(255, int(window_light.get(floor_tile, 0.0) * 255)),
                0,
            )
    return np.ascontiguousarray(tiles), np.ascontiguousarray(floors)
