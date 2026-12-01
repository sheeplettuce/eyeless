"""
rig.py - rig 2D por huesos (cinematica directa) para pygame / pygame-ce.
Colocalo junto a character.json y la carpeta assets/parts/.
"""
import json
import math
import os

import pygame


class Rig:
    def __init__(self, json_path, scale=1.0):
        """Llamar DESPUES de pygame.display.set_mode() (usa convert_alpha)."""
        base = os.path.dirname(os.path.abspath(json_path))
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)
        self.scale = scale
        self.root = data["root"]
        self.bones = data["bones"]
        self.angles = {n: 0.0 for n in self.bones}  # grados, relativo al padre (+ = horario)
        self.root_offset = [0.0, 0.0]               # desplazamiento extra de la pelvis (px del PNG original)
        self._img = {}
        for n, b in self.bones.items():
            s = pygame.image.load(os.path.join(base, b["image"])).convert_alpha()
            if scale != 1.0:
                s = pygame.transform.smoothscale(
                    s, (max(1, round(s.get_width() * scale)), max(1, round(s.get_height() * scale))))
            self._img[(n, False)] = s
            self._img[(n, True)] = pygame.transform.flip(s, True, False)
        self._order = self._topo()
        self._draw_order = sorted(self.bones, key=lambda n: self.bones[n]["z"])
        self.foot_dy = (1502 - self.bones[self.root]["pivot"][1]) * scale  # pelvis -> suelo

    def _topo(self):
        order, pending = [], dict(self.bones)
        while pending:
            for n, b in list(pending.items()):
                if b["parent"] is None or b["parent"] in order:
                    order.append(n)
                    del pending[n]
        return order

    def pose(self):
        """Devuelve {hueso: (x, y, angulo)} relativo al pivote de la raiz, en px del PNG original."""
        out = {}
        for n in self._order:
            b = self.bones[n]
            if b["parent"] is None:
                out[n] = (self.root_offset[0], self.root_offset[1], self.angles[n])
                continue
            qx, qy, qa = out[b["parent"]]
            ppx, ppy = self.bones[b["parent"]]["pivot"]
            dx, dy = b["pivot"][0] - ppx, b["pivot"][1] - ppy
            c, s = math.cos(math.radians(qa)), math.sin(math.radians(qa))
            out[n] = (qx + dx * c - dy * s, qy + dx * s + dy * c, qa + self.angles[n])
        return out

    def draw(self, surface, pos, flip=False):
        """pos = donde queda la pelvis en pantalla. Para apoyar en el suelo: (x, suelo_y - rig.foot_dy)."""
        P = self.pose()
        sx = -1 if flip else 1
        k = self.scale
        for n in self._draw_order:
            x, y, a = P[n]
            b = self.bones[n]
            img = self._img[(n, flip)]
            w, h = img.get_size()
            lx = (b["pivot"][0] - b["offset"][0]) * k
            ly = (b["pivot"][1] - b["offset"][1]) * k
            if flip:
                lx = w - lx
            ang = -a if flip else a
            rot = pygame.transform.rotate(img, -ang)
            vx, vy = w / 2 - lx, h / 2 - ly  # pivote -> centro del sprite
            c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            cx = pos[0] + sx * x * k + vx * c - vy * s
            cy = pos[1] + y * k + vx * s + vy * c
            surface.blit(rot, rot.get_rect(center=(round(cx), round(cy))))


# ---------- animaciones procedurales de ejemplo (t en segundos) ----------
def idle(rig, t):
    s = math.sin(t * 2.0)
    a = rig.angles
    rig.root_offset[:] = [0, s * 3]
    a["head"] = math.sin(t * 1.3) * 1.5
    a["hat"] = math.sin(t * 1.3 - 0.8) * 2.0
    a["arm_up_l"], a["arm_up_r"] = 3 + s * 1.5, -3 - s * 1.5
    a["arm_lo_l"], a["arm_lo_r"] = 2 + s, -2 - s
    a["hand_l"], a["hand_r"] = math.sin(t * 2.2) * 4, -math.sin(t * 2.2) * 4


def walk(rig, t, speed=6.0):
    p = t * speed
    s, c = math.sin(p), math.cos(p)
    a = rig.angles
    rig.root_offset[:] = [0, -abs(c) * 6]
    a["leg_up_l"], a["leg_up_r"] = 16 * s, -16 * s
    a["leg_lo_l"], a["leg_lo_r"] = 10 * max(0, c), 10 * max(0, -c)
    a["arm_up_l"], a["arm_up_r"] = -10 * s + 4, -10 * s - 4
    a["arm_lo_l"], a["arm_lo_r"] = 8 * max(0, -s), -8 * max(0, -s)
    a["hand_l"], a["hand_r"] = 6 * s, 6 * s
    a["head"] = -2 * s
    a["hat"] = -4 * s
