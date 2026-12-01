import os

import moderngl
import pygame


def software_requested(args=None):
    if os.environ.get("SIN_OJOS_SOFTWARE") == "1":
        return True
    if os.environ.get("SDL_VIDEODRIVER", "").strip().lower() == "dummy":
        return True
    return bool(args is not None and getattr(args, "software", False))


def try_create_context():
    try:
        return moderngl.create_context(require=330)
    except Exception as error:
        raise RuntimeError(f"No se pudo crear el contexto OpenGL 3.3: {error}") from error

