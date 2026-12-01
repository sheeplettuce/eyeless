"""Benchmark basic for the software and GPU renderer paths."""
import argparse
import math
import os
import statistics
import time

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from game.config import BY_KEY, DIFFICULTIES
from game.render import Renderer
from game.world import World


def percentile(values, fraction):
    if not values:
        return 0.0
    values = sorted(values)
    index = min(len(values) - 1, int(round((len(values) - 1) * fraction)))
    return values[index]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("software", "gpu"), default="software")
    parser.add_argument("--frames", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--difficulty", choices=("facil", "medio", "dificil"),
                        default="medio")
    args = parser.parse_args()

    pygame.init()
    difficulty = BY_KEY[args.difficulty]
    world = World(difficulty, seed=args.seed)
    renderer = Renderer(world.maze)
    surface = pygame.Surface((336, 189))
    timings = []

    for frame in range(args.frames):
        world.angle += 0.002
        start = time.perf_counter()
        renderer.render(surface, world, frame % 5, 0.0)
        timings.append((time.perf_counter() - start) * 1000.0)

    avg = statistics.fmean(timings)
    p50 = percentile(timings, 0.50)
    p95 = percentile(timings, 0.95)
    maximum = max(timings)
    fps = 1000.0 / avg if avg else 0.0
    line = (f"{args.mode}: avg={avg:.3f} ms p50={p50:.3f} ms "
            f"p95={p95:.3f} ms max={maximum:.3f} ms FPS={fps:.1f}\n")
    with open(os.path.join(os.path.dirname(__file__), "resultados_render.txt"),
              "a", encoding="utf-8") as output:
        output.write(line)
    print(line, end="")
    pygame.quit()


if __name__ == "__main__":
    main()
