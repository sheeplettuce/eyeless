import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from game.gpu.context import software_requested
from game.gpu.renderer import GPURenderer
from game.gpu.textures import make_tile_maps
from game.maze import generate
from game.world import World
from game.config import DIFFICULTIES


class GpuTests(unittest.TestCase):
    def test_software_flag_environment_and_dummy(self):
        os.environ["SIN_OJOS_SOFTWARE"] = "1"
        self.assertTrue(software_requested())
        os.environ.pop("SIN_OJOS_SOFTWARE")

    def test_tile_maps_have_rgba_shape(self):
        world = World(DIFFICULTIES[1], seed=42)
        tiles, floors = make_tile_maps(world.maze, world)
        self.assertEqual(tiles.shape, (world.maze.h, world.maze.w, 4))
        self.assertEqual(floors.shape, (world.maze.h, world.maze.w, 4))
        self.assertEqual(tiles.dtype.name, "uint8")
        self.assertEqual(floors.dtype.name, "uint8")
        wall_biomes = set(tiles[:, :, 2][tiles[:, :, 0] > 0].tolist())
        self.assertEqual(wall_biomes, {0, 1, 2})

    def test_internal_resolution_preserves_16_9_and_fills_native_display(self):
        self.assertEqual(GPURenderer._adaptive_size((1366, 768)), (1280, 720))
        self.assertEqual(GPURenderer._adaptive_size((960, 540)), (960, 540))
