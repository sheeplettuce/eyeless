"""Pruebas rápidas sin ventana:  python -m unittest discover tests"""
import os
import math
import random
import sys
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from game.config import (DIFFICULTIES, PROXIMA_DOS_MOVE_RANGE, SCREEN_H, SCREEN_W,
                         AMMO_PICKUP_AMOUNT, STARTING_BATTERY_RESERVE,
                         STARTING_RESERVE_AMMO, STEP_HEAR_RANGE)
from game.maze import generate, sandbox_arena
from game.monster import INVESTIGATE, SEARCH
from game.pathfinding import bfs, dfs, astar
from game.world import World, PLAYING


def _finish_startup(app):
    if app._generation_future is not None:
        app._generation_future.result(timeout=60)
        app._finish_generation()


class Tests(unittest.TestCase):
    def test_maze_connected(self):
        m = generate(10, 0.3, random.Random(1))
        self.assertEqual(len(m.bfs_dist((1, 1))), len(m.floor))
        self.assertEqual(len(m.doors), 5)
        self.assertEqual(len(m.rooms), 5)
        self.assertGreater(len({len(room) for room in m.rooms}), 1)

    def test_sandbox_arena_is_open_except_for_border(self):
        maze = sandbox_arena()
        self.assertFalse(maze.doors)
        self.assertFalse(maze.room_tiles)
        for y, row in enumerate(maze.grid):
            for x, cell in enumerate(row):
                edge = x in (0, maze.w - 1) or y in (0, maze.h - 1)
                self.assertEqual(cell, int(edge))

    def test_biomas_y_ventanas_del_perimetro(self):
        maze = generate(10, 0.3, random.Random(19))
        self.assertEqual(set(maze.wall_biomes.values()), {0, 1, 2})
        self.assertEqual(len(maze.window_tiles), 4)
        for x, y in maze.window_tiles:
            self.assertTrue(x in (0, maze.w - 1) or y in (0, maze.h - 1))
            self.assertEqual(maze.grid[y][x], 1)
            self.assertIn(maze.wall_biomes[(x, y)], (0, 1, 2))
            if x == 0:
                inside = (x + 1, y)
            elif x == maze.w - 1:
                inside = (x - 1, y)
            elif y == 0:
                inside = (x, y + 1)
            else:
                inside = (x, y - 1)
            self.assertEqual(maze.grid[inside[1]][inside[0]], 0)

    def test_puertas_abren_salones_y_evitan_atrapar_al_jugador(self):
        world = World(DIFFICULTIES[1], seed=31)
        door = next(iter(world.maze.doors))
        entrance = next(tile for tile in ((door[0] + dx, door[1] + dy)
                                          for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                        if tile in world.maze.floor)

        def face(from_tile, to_tile):
            world.px, world.py = from_tile[0] + 0.5, from_tile[1] + 0.5
            world.player_tile = from_tile
            world.angle = math.atan2(to_tile[1] - from_tile[1], to_tile[0] - from_tile[0])

        face(entrance, door)
        self.assertTrue(world.interact_door())
        self.assertIn(("open_door", 1.0, 0.0), world.events)
        world.events.clear()
        room_tile = next(tile for tile in world.maze.room_tiles
                         if abs(tile[0] - door[0]) + abs(tile[1] - door[1]) == 1)
        self.assertIn(room_tile, world.maze.floor)

        world.px, world.py = door[0] + 0.5, door[1] + 0.5
        world.player_tile = door
        world.angle = 0.0
        self.assertFalse(world.interact_door())
        self.assertTrue(world.maze.doors[door])
        self.assertIn(door, world.maze.adj)

        face(room_tile, door)
        self.assertFalse(world.interact_door())
        self.assertTrue(world.maze.doors[door])

        corridor = next(tile for tile in world.maze.adj[door]
                        if tile != room_tile and tile in world.maze.floor)
        world.px, world.py = door[0] + 0.05, door[1] + 0.5
        world.player_tile = corridor
        world.angle = math.atan2(corridor[1] - door[1], corridor[0] - door[0])
        self.assertFalse(world.interact_door())
        self.assertTrue(world.maze.doors[door])
        self.assertFalse(any(event[0] in ("open_door", "close_door")
                             for event in world.events))

        face(entrance, door)
        self.assertTrue(world.interact_door())
        self.assertIn(("close_door", 1.0, 0.0), world.events)
        self.assertNotIn(room_tile, world.maze.floor)

    def test_paths_valid_and_optimal(self):
        rng = random.Random(2)
        m = generate(10, 0.3, rng)
        for _ in range(50):
            a, b = rng.sample(m.floor, 2)
            rb, ra, rd = bfs(m, a, b), astar(m, a, b), dfs(m, a, b, rng, greedy=False)
            self.assertEqual(rb.cost, ra.cost)
            self.assertGreaterEqual(rd.cost, rb.cost)
            for r in (rb, ra, rd):
                self.assertEqual((r.path[0], r.path[-1]), (a, b))
                for p, q in zip(r.path, r.path[1:]):
                    self.assertIn(q, m.adj[p])

    def test_world_runs(self):
        for d in DIFFICULTIES:
            w = World(d, seed=3)
            for _ in range(600):
                w.update(0.05)
                if w.state != PLAYING:
                    break

    def test_sandbox_is_safe_and_only_chases_after_click(self):
        w = World(DIFFICULTIES[1], seed=9, sandbox=True)
        self.assertFalse(w.lantern_on)
        self.assertTrue(all(not cell for row in w.maze.grid[1:-1] for cell in row[1:-1]))
        self.assertEqual((len(w.stone_pickups), len(w.weapon_pickups),
                          len(w.battery_pickups)), (6, 2, 6))
        monster_start = w.monster.pos
        w.emit_noise(w.player_tile, len(w.maze.floor), "disparo")
        self.assertFalse(w._sandbox_hunt)
        self.assertFalse(w.noise_log[-1].heard)
        w.update(0.1)
        self.assertEqual(w.monster.pos, monster_start)

        self.assertTrue(w.shoot_weapon())
        self.assertEqual(w.ammo, 2)
        self.assertGreater(w.monster.incapacitated_until, w.time)
        self.assertEqual(w.state, PLAYING)

        w.monster.cur = w.monster.nxt = w.player_tile
        w.update(0.05)
        self.assertEqual(w.state, PLAYING)
        w.monster.cur = w.monster.nxt = (w.maze.w // 2, w.start[1])
        w.monster.idle = math.inf
        w.monster.incapacitated_until = 0.0
        w._monster_incapacitation_active = False

        self.assertTrue(w.toggle_sandbox_hunt())
        self.assertTrue(w.monster.track_player)
        self.assertTrue(math.isinf(w.monster.focus_until))
        self.assertGreater(w.monster.current_speed(), 0.0)
        self.assertTrue(w.toggle_sandbox_hunt())
        self.assertFalse(w.monster.track_player)
        self.assertEqual(w.monster.current_speed(), 0.0)

    def test_menu_starts_sandbox_and_right_click_toggles_chase(self):
        import pygame
        from game.app import App, MENU, PLAY
        pygame.init()
        menu = App.__new__(App)
        menu.scene = MENU
        menu.sel = 0
        menu.start_game = Mock()
        menu.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_4))
        self.assertEqual(menu.sel, 3)
        menu.start_game.assert_called_once_with()

        app = App.__new__(App)
        app.sel = 3
        app.seed_arg = None
        app._generation_executor = Mock()
        app._sync_window = Mock()
        app.grab = Mock()
        app.audio = Mock()
        app.start_game()
        args, kwargs = app._generation_executor.submit.call_args
        self.assertIs(args[0], World)
        self.assertTrue(kwargs["sandbox"])

        app.scene = PLAY
        app.world = World(DIFFICULTIES[1], seed=11, sandbox=True)
        app.handle(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, button=3, pos=(0, 0)))
        self.assertTrue(app.world._sandbox_hunt)
        app.handle(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, button=3, pos=(0, 0)))
        self.assertFalse(app.world._sandbox_hunt)

    def test_collecting_each_sandbox_item_emits_loot(self):
        w = World(DIFFICULTIES[1], seed=10, sandbox=True)
        tile = w.player_tile
        w.stone_pickups = {tile}
        w.weapon_pickups = {tile}
        w.battery_pickups = {tile}
        w.events.clear()

        w._collect_pickups()

        self.assertEqual([event[0] for event in w.events], ["loot", "loot", "loot"])
        self.assertEqual(w.pebbles, DIFFICULTIES[1].pebbles + 1)
        self.assertEqual(w.ammo_reserve, STARTING_RESERVE_AMMO + AMMO_PICKUP_AMOUNT)
        self.assertEqual(w.battery_reserve, STARTING_BATTERY_RESERVE + 1)

    def test_pasos_del_jugador_cambian_al_correr(self):
        w = World(DIFFICULTIES[1], seed=30)
        w._blocked = lambda *_: False

        w.move_player(1, 0, False, 0.5)
        self.assertIn(("player_steps_start", "steps"), w.events)
        w.events.clear()

        w.move_player(1, 0, True, 0.5)
        self.assertIn(("player_steps_start", "running_steps"), w.events)
        w.events.clear()

        w.update(0.5)
        self.assertFalse(any(event[0] == "player_breath" for event in w.events))
        w.events.clear()

        w.move_player(0, 0, False, 0.05)
        self.assertIn(("player_steps_stop",), w.events)

    def test_sombras_perlin_deterministas(self):
        first = World(DIFFICULTIES[1], seed=27).floor_darkness
        second = World(DIFFICULTIES[1], seed=27).floor_darkness
        self.assertEqual(first, second)
        self.assertGreater(max(first.values()), 0.1)
        self.assertLessEqual(max(first.values()), 0.48)
        self.assertGreater(len(set(first.values())), 1)

    def test_ruido_interrumpe_busqueda_activa(self):
        w = World(DIFFICULTIES[1], seed=8)
        monster = w.monster
        monster.deaf_until = 0.0
        monster.diff = replace(monster.diff, hear_error=0)
        monster.state = SEARCH
        monster.search_left = 0.1
        monster.idle = 0.8
        origin = monster.here
        next_tile = w.maze.adj[origin][0]
        monster.cur, monster.nxt, monster.t = origin, next_tile, 0.35
        monster.goal = w.maze.adj[next_tile][0]
        monster.path = [monster.goal]
        target = origin
        previous_replans = monster.replans

        with patch.object(monster.rng, "random", return_value=0.0):
            heard = monster.hear(target, 3, w.time)

        self.assertTrue(heard)
        self.assertEqual(monster.state, INVESTIGATE)
        self.assertEqual(monster.goal, target)
        self.assertEqual(monster.idle, 0.0)
        self.assertEqual(monster.search_left, monster.diff.search_time)
        self.assertEqual(monster.replans, previous_replans + 1)
        self.assertEqual((monster.cur, monster.nxt), (next_tile, origin))
        self.assertAlmostEqual(monster.t, 0.65)

    def test_piso_ruidoso_emite_evento_para_variantes_de_ruido(self):
        w = World(DIFFICULTIES[1], seed=31)
        tile = next(iter(w.noisy))

        w._on_enter_tile(tile)

        self.assertIn("noise_floor", [event[0] for event in w.events])

    def test_correr_no_amplifica_el_ruido_del_piso(self):
        w = World(DIFFICULTIES[1], seed=32)
        tile = next(iter(w.noisy))

        with patch.object(w, "emit_noise") as emit_noise:
            w.sprinting = False
            w._on_enter_tile(tile)
            walking_radius = emit_noise.call_args.args[1]
            w.sprinting = True
            w._on_enter_tile(tile)
            running_radius = emit_noise.call_args.args[1]

        self.assertEqual(running_radius, walking_radius)

    def test_ruido_fija_y_actualiza_posicion_exacta_por_cinco_segundos(self):
        w = World(DIFFICULTIES[1], seed=13)
        monster = w.monster
        monster.deaf_until = 0.0
        monster.idle = 10.0
        player_tile = sorted(t for t, d in w.maze.bfs_dist(monster.here).items() if d == 5)[0]
        w.player_tile = player_tile
        w.emit_noise(player_tile, 30, "paso")

        self.assertEqual(monster.goal, player_tile)
        self.assertEqual(monster.focus_target, player_tile)
        self.assertAlmostEqual(monster.focus_until, w.time + 5.0)
        moved_tile = w.maze.adj[player_tile][0]
        monster.update(0.1, 0.1, moved_tile)
        self.assertEqual(monster.goal, moved_tile)
        self.assertEqual(monster.focus_target, moved_tile)
        monster.update(0.1, 5.1, moved_tile)
        self.assertIsNone(monster.focus_target)
        self.assertNotEqual(monster.state, INVESTIGATE)

    def test_oido_alcanza_el_radio_y_sprint_gasta_resistencia(self):
        w = World(DIFFICULTIES[1], seed=14)
        monster = w.monster
        monster.deaf_until = 0.0
        far_tile = sorted(t for t, d in w.maze.bfs_dist(monster.here).items()
                          if d == w.diff.hear_radius)[0]
        self.assertTrue(monster.hear(far_tile, w.diff.hear_radius, 0.0))

        neighbor = w.maze.adj[w.start][0]
        w.px, w.py = w.start[0] + 0.5, w.start[1] + 0.5
        before = (w.px, w.py)
        w.move_player(neighbor[0] - w.start[0], neighbor[1] - w.start[1], True, 0.1)
        self.assertTrue(w.sprinting)
        self.assertLess(w.stamina, 100.0)
        self.assertGreater(math.dist(before, (w.px, w.py)), 0.2)
        spent = w.stamina
        w.move_player(1, 0, False, 0.5)
        self.assertGreater(w.stamina, spent)

    def test_sprint_supera_al_monstruo_en_todas_las_dificultades(self):
        for diff in DIFFICULTIES:
            with self.subTest(dificultad=diff.key):
                w = World(diff, seed=25)
                neighbor = w.maze.adj[w.start][0]
                direction = (neighbor[0] - w.start[0], neighbor[1] - w.start[1])
                before = (w.px, w.py)
                w.move_player(*direction, True, 0.05)
                speed = math.dist(before, (w.px, w.py)) / 0.05
                self.assertGreater(speed, diff.monster_speed)

    def test_piedras_y_armas_se_recogen_y_desaparecen(self):
        w = World(DIFFICULTIES[1], seed=26)
        self.assertEqual(len(w.weapon_pickups), 2)
        self.assertEqual((w.ammo, w.ammo_reserve), (3, 3))
        self.assertTrue(all(room & (w.stone_pickups | w.weapon_pickups)
                            for room in w.maze.rooms))
        self.assertTrue(w.reload_weapon())
        self.assertEqual((w.ammo, w.ammo_reserve), (6, 0))
        self.assertIn(("reload", 1.0, 0.0), w.events)
        self.assertFalse(w.reload_weapon())

        stone = next(iter(w.stone_pickups))
        stones_before = w.pebbles
        w.px, w.py = stone[0] + 0.5, stone[1] + 0.5
        w.update(0.01)
        self.assertEqual(w.pebbles, stones_before + 1)
        self.assertNotIn(stone, w.stone_pickups)

        weapon = next(iter(w.weapon_pickups))
        reserve_before = w.ammo_reserve
        w.px, w.py = weapon[0] + 0.5, weapon[1] + 0.5
        w.update(0.01)
        self.assertEqual(w.ammo_reserve, reserve_before + 6)
        self.assertNotIn(weapon, w.weapon_pickups)

    def test_arma_incapacita_sin_matar_segun_dificultad(self):
        expected = {"facil": 60.0, "medio": 40.0, "dificil": 25.0}
        for diff in DIFFICULTIES:
            with self.subTest(dificultad=diff.key):
                w = World(diff, seed=27)
                w.monster.deaf_until = 0.0
                w.monster.idle = 0.0
                neighbor = w.maze.adj[w.start][0]
                w.monster.cur, w.monster.nxt = w.start, neighbor
                w.monster.t = 0.25
                w.px, w.py = w.start[0] + 0.5, w.start[1] + 0.5
                w.player_tile = w.start
                w.angle = math.atan2(neighbor[1] - w.start[1],
                                     neighbor[0] - w.start[0])
                w.ammo = 1
                monster_pos = w.monster.pos
                self.assertGreater(w.monster.current_speed(), 0.0)

                self.assertTrue(w.shoot_weapon())
                self.assertEqual(w.ammo, 0)
                self.assertAlmostEqual(
                    w.hand_action_until - w.hand_action_started, 0.7)
                self.assertEqual(w.monster.incapacitated_until, expected[diff.key])
                self.assertEqual(w.noise_log[-1].kind, "disparo")
                self.assertTrue(any(event[0] == "gunshot" for event in w.events))
                self.assertTrue(any(event[0] == "monster_hit" for event in w.events))
                self.assertTrue(w._monster_incapacitation_active)
                w.update(0.1)
                self.assertEqual(w.monster.pos, monster_pos)
                self.assertEqual(w.state, PLAYING)
                w.monster.update(0.1, expected[diff.key] - 0.1, w.player_tile)
                self.assertEqual(w.monster.pos, monster_pos)
                w.monster.update(0.1, expected[diff.key] + 0.1, w.player_tile)
                self.assertNotEqual(w.monster.pos, monster_pos)

    def test_disparo_fallido_no_genera_sollozo(self):
        w = World(DIFFICULTIES[1], seed=27)
        w.monster.idle = 1000.0
        w.angle = math.pi
        w.ammo = 1
        self.assertTrue(w.shoot_weapon())
        self.assertTrue(any(event[0] == "gunshot" for event in w.events))
        self.assertFalse(any(event[0] == "monster_hit" for event in w.events))

    def test_paneo_estereo_distingue_frente_espalda_e_lados(self):
        w = World(DIFFICULTIES[1], seed=16)
        front = w._bearing_pan(w.px + math.cos(w.angle), w.py + math.sin(w.angle))
        back = w._bearing_pan(w.px - math.cos(w.angle), w.py - math.sin(w.angle))
        right = w._bearing_pan(w.px - math.sin(w.angle), w.py + math.cos(w.angle))
        left = w._bearing_pan(w.px + math.sin(w.angle), w.py - math.cos(w.angle))
        self.assertAlmostEqual(front[0], 0.0, places=5)
        self.assertGreater(front[1], 0.99)
        self.assertAlmostEqual(back[0], 0.0, places=5)
        self.assertLess(back[1], -0.99)
        self.assertGreater(right[0], 0.99)
        self.assertAlmostEqual(right[1], 0.0, places=5)
        self.assertLess(left[0], -0.99)

    def test_piedra_visible_hasta_caer(self):
        w = World(DIFFICULTIES[1], seed=17)
        self.assertTrue(w.throw_pebble())
        self.assertEqual(len(w.pebble_projectiles), 1)
        projectile = w.pebble_projectiles[0]
        self.assertFalse(projectile["landed"])
        w._update_pebbles(projectile["duration"])
        self.assertTrue(projectile["landed"])
        self.assertTrue(any(event[0] == "pebble" for event in w.events))
        self.assertEqual(w.noise_log[-1].kind, "piedra")
        self.assertFalse(w.monster.track_player)

    def test_grito_es_mas_lejano_que_un_paso_y_da_la_posicion_exacta(self):
        w = World(DIFFICULTIES[1], seed=19)
        with patch.object(w.monster, "hear", return_value=True) as hear:
            self.assertTrue(w.shout())
        radius = w.noise_log[-1].radius
        self.assertEqual(w.noise_log[-1].kind, "grito")
        self.assertGreater(radius, round(w.diff.hear_radius * 1.3))
        hear.assert_called_once_with(w.player_tile, radius, w.time,
                                     exact_target=w.player_tile)
        self.assertEqual(w.events[-1][0], "shout")

    def test_hint_de_salida_indica_distancia_y_direccion(self):
        w = World(DIFFICULTIES[1], seed=20)
        next_tile = min(w.maze.adj[w.player_tile],
                        key=w.exit_distances.__getitem__)
        w.angle = math.atan2(next_tile[1] - w.player_tile[1],
                             next_tile[0] - w.player_tile[0])
        self.assertEqual(w.exit_hint(),
                         f"Salida: {w.exit_distances[w.player_tile]} pasos, al frente")
        w.player_tile = w.exit
        self.assertEqual(w.exit_hint(), "¡La salida está aquí!")

    def test_respiracion_y_banco_de_sonidos(self):
        import pygame
        from game.audio import (Audio, HEY_VOICES, MONSTER_VOICES, NOISE_VARIANTS,
                                SOUND_BANK)
        self.assertIn("grunido", MONSTER_VOICES)
        pygame.init()
        pygame.mixer.init(22050, -16, 2, 512, allowedchanges=0)
        audio = Audio()
        self.assertEqual(pygame.mixer.get_init(), (22050, -16, 2))
        self.assertAlmostEqual(audio.sounds["breath"].get_length(), 1.25, places=2)
        self.assertAlmostEqual(audio.sounds["creak"].get_length(), 0.3, places=2)
        custom_sounds = ("steps", "running_steps", "noise1", "noise2", "noise3",
                         "turn_lantern", "reload", "battery_insert", "loot",
                         "open_door", "close_door")
        for name in ("breath", "gunshot", *custom_sounds):
            self.assertIn(name, audio.sounds)
            self.assertGreater(len(audio.sounds[name].get_raw()), 0)
        for name in SOUND_BANK:
            self.assertNotIn(name, audio.sounds)
            self.assertGreater(len(audio._get_sound(name).get_raw()), 0)
        self.assertLessEqual(len(audio._voice_cache), audio._voice_cache_limit)
        actual_gunshot_channel = audio._gunshot_channel
        gunshot_channel, gunshot_sound = Mock(), Mock()
        audio._gunshot_channel = gunshot_channel
        with patch.object(audio, "_get_sound", return_value=gunshot_sound):
            self.assertIs(audio._play("gunshot", 0.8, 0.0), gunshot_channel)
        gunshot_channel.play.assert_called_once_with(gunshot_sound, loops=0)
        gunshot_channel.set_volume.assert_called_once()
        audio._gunshot_channel = actual_gunshot_channel
        audio.handle(("gunshot", 1.0, 0.0, 1.0))
        self.assertTrue(audio._gunshot_channel.get_busy())

        original_breath = audio.sounds["breath"]
        channel = Mock()
        audio.sounds["breath"] = Mock()
        audio.sounds["breath"].play.return_value = channel
        audio.set_monster_volume(0.2)
        audio._play("breath", 1.0, 0.0, front=1.0)
        left, right = channel.set_volume.call_args.args
        self.assertAlmostEqual(left, math.sqrt(0.5) * 0.2)
        self.assertAlmostEqual(right, math.sqrt(0.5) * 0.2)
        audio.sounds["breath"] = original_breath
        audio.set_monster_volume(1.0)
        self.assertGreater(audio._pan_gains(-1.0, 0.0)[0],
                           audio._pan_gains(-1.0, 0.0)[1])
        self.assertGreater(audio._pan_gains(1.0, 0.0)[1],
                           audio._pan_gains(1.0, 0.0)[0])
        audio.handle(("monster_breath", 0.8, 0.0, 1.0))
        with patch.object(audio, "_play") as play:
            audio.handle(("step", 0.0, 0.0, 1.0))
            play.assert_called_once_with("step2", 0.19, 0.0, front=1.0)
        for kind, sound in (("turn_lantern", "turn_lantern"),
                            ("reload", "reload"),
                            ("battery_insert", "battery_insert"),
                            ("loot", "loot"),
                            ("open_door", "open_door"),
                            ("close_door", "close_door")):
            with patch.object(audio, "_play") as play:
                audio.handle((kind, 0.6, 0.0, 1.0))
                play.assert_called_once_with(sound, 0.6)
        for sound in NOISE_VARIANTS:
            with patch("game.audio.random.choice", return_value=sound):
                with patch.object(audio, "_play") as play:
                    audio.handle(("noise_floor", 0.6, 0.0))
                    play.assert_called_once_with(sound, 0.6)
        for sound in ("steps", "running_steps"):
            channel = Mock()
            with patch.object(audio, "_play", return_value=channel) as play:
                audio.handle(("player_steps_start", sound))
                play.assert_called_once_with(
                    sound, 0.5, 0.0, loops=-1, front=1.0)
                audio.handle(("player_steps_stop",))
                channel.stop.assert_called_once_with()
        with patch("game.audio.random.choice", side_effect=lambda choices: choices[0]):
            with patch.object(audio, "_play") as play:
                audio.handle(("monster_voice", 0.4, 1.0, 0.0))
                audio.handle(("monster_near", 1.0, 0.0))
                audio.handle(("shout", 1.0, 0.0, 1.0))
                audio.handle(("jumpscare", 1.0, 0.0))
        self.assertEqual([call.args[0] for call in play.call_args_list],
                         [MONSTER_VOICES[0], "proxima_dos_move",
                          HEY_VOICES[0], "scream"])
        self.assertTrue(pygame.mixer.get_busy())
        audio.stop()

    def test_sobbing_bloquea_todos_los_sonidos_hasta_recuperacion(self):
        import pygame
        from game.audio import Audio

        class ShotChannel:
            busy = True

            def get_busy(self):
                return self.busy

        pygame.init()
        pygame.mixer.init(22050, -16, 2, 512, allowedchanges=0)
        audio = Audio()
        shot_channel = ShotChannel()
        with patch.object(pygame.mixer, "stop") as stop_audio:
            with patch.object(audio, "_play", return_value=shot_channel) as play:
                audio.handle(("monster_hit", 0.0, 1.0))
                audio.handle(("gunshot", 1.0, 0.0, 1.0))
                audio.handle(("monster_voice", 0.4, 1.0, 0.0))
                audio.handle(("shout", 1.0, 0.0, 1.0))
                play.assert_called_once_with("gunshot", 1.0, 0.0, front=1.0)
                self.assertTrue(audio._exclusive_sobbing)
                self.assertIsNotNone(audio._pending_sobbing)
                shot_channel.busy = False
                audio.handle(("monster_voice", 0.4, 1.0, 0.0))
                self.assertEqual(play.call_args_list[-1].args[0], "sobbing")
                self.assertEqual(play.call_args_list[-1].kwargs,
                                 {"loops": -1, "front": 1.0})
                audio.handle(("monster_recovered",))
                self.assertFalse(audio._exclusive_sobbing)
        self.assertEqual(stop_audio.call_count, 2)
        self.assertEqual(play.call_args.args[0], "drone")
        audio.stop()

    def test_sobbing_se_detiene_cuando_el_monstruo_se_recupera(self):
        world = World(DIFFICULTIES[2], seed=27)
        world.monster.incapacitated_until = world.time + 0.1
        world._monster_incapacitation_active = True
        world.update(0.06)
        self.assertFalse(any(event[0] == "monster_recovered" for event in world.events))
        world.update(0.06)
        self.assertEqual(sum(event[0] == "monster_recovered" for event in world.events), 1)
        world.update(0.06)
        self.assertEqual(sum(event[0] == "monster_recovered" for event in world.events), 1)

    def test_jumpscare_al_perder_y_scream_solo_al_perder(self):
        import types
        import pygame
        from unittest.mock import patch
        from game.app import App, END

        app = App(types.SimpleNamespace(dificultad="facil", semilla=9,
                                        debug=False, silencio=True))
        _finish_startup(app)
        app.world.state = "lost"
        with patch.object(app.audio, "handle") as play_sound:
            app.update_play(0.01)
        self.assertEqual(app.scene, END)
        self.assertTrue(app._jumpscare_played)
        play_sound.assert_called_once_with(("jumpscare", 1.0, 0.0))

        app.world.end_time = 0.3
        app.screen.fill((0, 0, 0))
        app.draw_end()
        self.assertEqual(app.jumpscare_image.get_size(), (SCREEN_W, 540))
        self.assertEqual(app.screen.get_at((0, 0)), app.jumpscare_image.get_at((0, 0)))

    def test_menu_oscuro_muestra_menusito_a_la_derecha(self):
        import types
        from game.app import App

        app = App(types.SimpleNamespace(dificultad=None, semilla=None,
                                        debug=False, silencio=True))
        app.draw_menu()
        self.assertEqual(app.screen.get_at((0, 0))[:3], (0, 0, 0))
        image_rect = app.menu_image.get_rect(topright=(SCREEN_W - 38, 40))
        self.assertGreater(image_rect.left, SCREEN_W // 2)
        self.assertEqual(image_rect.right, SCREEN_W - 38)
        self.assertGreater(max(app.menu_image.get_at((180, 180))[:3]), 0)

    def test_monster_voice_sounds_even_beyond_step_hearing_range(self):
        w = World(DIFFICULTIES[2], seed=21)
        distances = w.maze.bfs_dist(w.player_tile)
        far_tile = max(distances, key=distances.__getitem__)
        self.assertGreater(distances[far_tile], STEP_HEAR_RANGE)
        w.monster.cur = w.monster.nxt = far_tile
        w.monster.t = 0.0
        w.monster.idle = 1000.0
        w._voice_timer = 0.0
        w.update(0.05)
        voice = next(event for event in w.events if event[0] == "monster_voice")
        self.assertGreaterEqual(voice[1], 0.24)
        self.assertLessEqual(voice[1], 0.64)
        self.assertTrue(-1.0 <= voice[2] <= 1.0)
        self.assertTrue(-1.0 <= voice[3] <= 1.0)

    def test_frase_periodica_tambien_suena_cerca_y_fuera_de_patrulla(self):
        w = World(DIFFICULTIES[2], seed=21)
        distances = w.maze.bfs_dist(w.player_tile)
        near_tile = next(tile for tile, distance in distances.items() if distance == 1)
        w.monster.cur = w.monster.nxt = near_tile
        w.monster.t = 0.0
        w.monster.idle = 1000.0
        w.monster.state = "INVESTIGA"
        w._voice_timer = 0.0
        w.update(0.05)
        self.assertTrue(any(event[0] == "monster_voice" for event in w.events))
        self.assertTrue(any(event[0] == "monster_near" for event in w.events))

    def test_proxima_dos_move_solo_suena_a_diez_pasos_o_menos(self):
        w = World(DIFFICULTIES[2], seed=21)
        distances = w.maze.bfs_dist(w.player_tile)
        near_tile = next(tile for tile, distance in distances.items()
                         if distance == PROXIMA_DOS_MOVE_RANGE)
        w.monster.cur = w.monster.nxt = near_tile
        w.monster.t = 0.0
        w.monster.idle = 1000.0
        w._voice_timer = 0.0
        w.update(0.05)
        self.assertTrue(any(event[0] == "monster_near" for event in w.events))
        self.assertTrue(any(event[0] == "monster_voice" for event in w.events))

        far_tile = next(tile for tile, distance in distances.items()
                        if distance == PROXIMA_DOS_MOVE_RANGE + 1)
        w.monster.cur = w.monster.nxt = far_tile
        w.monster.idle = 1000.0
        w._voice_timer = 0.0
        w.events.clear()
        w.update(0.05)
        self.assertFalse(any(event[0] == "monster_near" for event in w.events))

    def test_audio_panea_sin_construir_buffers_por_direccion(self):
        import pygame
        from game.audio import Audio
        pygame.init()
        pygame.mixer.init(22050, -16, 2, 512, allowedchanges=0)
        audio = Audio()
        front = audio._pan_gains(0.0, 1.0)
        rear = audio._pan_gains(0.0, -1.0)
        self.assertGreater(front[0], rear[0])
        self.assertGreater(front[1], rear[1])
        audio.handle(("step", 0.8, -1.0, 0.0))
        audio.stop()

    def test_puntos_azules_aparecen_y_se_reponen(self):
        for diff in DIFFICULTIES:
            w = World(diff, seed=18)
            initial = len(w.blue_points)
            self.assertEqual(initial, {"facil": 2, "medio": 3, "dificil": 4}[diff.key])
            self.assertTrue(w.blue_points.isdisjoint(w.noisy))
            w.monster.deaf_until = 1000.0
            w.update(120.0)
            self.assertGreater(len(w.blue_points), initial)

    def test_render_frame(self):
        import pygame
        from game.config import FOV, RENDER_SCALE, RENDER_W, RENDER_H
        from game.render import PLANE_SAMPLE_STEP, Renderer
        pygame.init()
        pygame.display.set_mode((RENDER_W, RENDER_H))
        w = World(DIFFICULTIES[1], seed=4)
        renderer = Renderer(w.maze)
        assets = os.path.join(os.path.dirname(__file__), "..", "game", "assets")
        atlas_specs = (
            ("hold_atlas.png", renderer.hold_frames),
            ("hand_atlas.png", renderer.hand_frames),
            ("idlegun_atlas.png", renderer.idlegun_frames),
            ("gunshot_atlas.png", renderer.gunshot_frames),
        )
        original_bytes = 0
        trimmed_bytes = 0
        for filename, frames in atlas_specs:
            atlas = pygame.image.load(os.path.join(assets, filename)).convert_alpha()
            original_bytes += atlas.get_pitch() * atlas.get_height()
            trimmed_bytes += sum(frame.surface.get_pitch() * frame.surface.get_height()
                                 for frame in frames)
            raw_frame = pygame.transform.smoothscale(
                atlas.subsurface((128, 0, 128, 230)),
                (round(128 * RENDER_SCALE), round(230 * RENDER_SCALE)))
            frame = frames[1]
            canvas = pygame.Surface(frame.canvas_size, pygame.SRCALPHA)
            canvas.blit(frame.surface, frame.offset)
            actual = pygame.Surface(frame.canvas_size)
            expected = actual.copy()
            actual.fill((19, 23, 27))
            expected.fill((19, 23, 27))
            actual.blit(canvas, (0, 0))
            expected.blit(raw_frame, (0, 0))
            self.assertEqual(pygame.image.tostring(actual, "RGB"),
                             pygame.image.tostring(expected, "RGB"))
            if filename == "hand_atlas.png":
                actual_left = renderer._left_hand_image(frame)
                expected_left = pygame.transform.smoothscale(
                    pygame.transform.flip(raw_frame, True, False),
                    (round(frame.canvas_size[0] * 1.15),
                     round(frame.canvas_size[1] * 1.15)))
                actual = pygame.Surface(expected_left.get_size())
                expected = actual.copy()
                actual.fill((19, 23, 27))
                expected.fill((19, 23, 27))
                actual.blit(actual_left, (0, 0))
                expected.blit(expected_left, (0, 0))
                self.assertEqual(pygame.image.tostring(actual, "RGB"),
                                 pygame.image.tostring(expected, "RGB"))
        self.assertLess(trimmed_bytes, original_bytes * 0.6)
        self.assertEqual(renderer.monster_frame.get_size(), (180, 330))
        self.assertEqual(renderer.plane_samples.get_size(), (
            (RENDER_W + PLANE_SAMPLE_STEP - 1) // PLANE_SAMPLE_STEP,
            (RENDER_H + PLANE_SAMPLE_STEP - 1) // PLANE_SAMPLE_STEP))
        idle_pose = renderer._monster_image(w).copy()
        w.monster.idle = 0.0
        w.monster.cur = w.monster.here
        w.monster.nxt = w.maze.adj[w.monster.cur][0]
        w.monster.t = 0.2
        w.time = 0.25
        first_walk_pose = renderer._monster_image(w).copy()
        w.time = 0.5
        second_walk_pose = renderer._monster_image(w).copy()
        self.assertNotEqual(pygame.image.tostring(idle_pose, "RGBA"),
                            pygame.image.tostring(first_walk_pose, "RGBA"))
        self.assertNotEqual(pygame.image.tostring(first_walk_pose, "RGBA"),
                            pygame.image.tostring(second_walk_pose, "RGBA"))
        noisy_tile = next(iter(w.noisy))
        quiet_tile = next(tile for tile in w.maze.floor if tile not in w.noisy)
        self.assertIs(renderer._floor_texture_for(w, noisy_tile),
                      renderer.sound_floor_texture)
        self.assertIn(renderer._floor_texture_for(w, quiet_tile),
                      renderer.floor_textures)
        self.assertEqual(renderer.floor_textures[0].get_size(), (128, 128))
        self.assertEqual(renderer.sound_floor_texture.get_size(), (128, 128))
        self.assertEqual(renderer.ceiling_texture.get_size(), (128, 128))
        lantern_color = renderer.lantern_sprite.get_at((80, 40))
        self.assertEqual(lantern_color.r, lantern_color.g)
        self.assertEqual(lantern_color.g, lantern_color.b)

        class BlitRecorder:
            def __init__(self):
                self.calls = []

            def blit(self, image, position):
                self.calls.append((image, position))

        recorder = BlitRecorder()
        left_position = (-round(12 * RENDER_SCALE),
                         RENDER_H - renderer.lantern_sprite.get_height()
                         + round(8 * RENDER_SCALE))
        right_position = (
            RENDER_W - renderer.lantern_sprite.get_width() + round(12 * RENDER_SCALE),
            RENDER_H - renderer.lantern_sprite.get_height() + round(8 * RENDER_SCALE))
        renderer._draw_hand(recorder, w, w.time, 0)
        self.assertTrue(any(image is renderer.lantern_sprite and position == left_position
                            for image, position in recorder.calls))
        recorder.calls.clear()
        renderer._draw_hand(recorder, w, w.time, 2)
        self.assertTrue(any(image is renderer.lantern_sprite_flipped
                            and position == right_position
                            for image, position in recorder.calls))

        w.hand_action = "lantern_reload"
        w.hand_action_until = w.time + 1.0
        w.battery_reserve = 1
        recorder.calls.clear()
        renderer._draw_hand(recorder, w, w.time, 2)
        self.assertTrue(any(image.get_width() > round(128 * RENDER_SCALE)
                            and image.get_height() > round(230 * RENDER_SCALE)
                            and position[0] == round(4 * RENDER_SCALE)
                            for image, position in recorder.calls))

        self.assertTrue(w.throw_pebble())
        w.pebble_projectiles[0]["elapsed"] = w.pebble_projectiles[0]["duration"] * 0.4
        w.toggle_lantern()
        sprite_calls = []
        draw_sprite = renderer._sprite

        def record_sprite(*args, **kwargs):
            if args[1] is renderer.monster_frame:
                sprite_calls.append(args)
            return draw_sprite(*args, **kwargs)

        with patch.object(renderer, "_sprite", side_effect=record_sprite):
            renderer.render(pygame.Surface((RENDER_W, RENDER_H)), w)
        monster_call = sprite_calls[0]
        self.assertTrue(math.isinf(monster_call[11]))
        self.assertEqual(monster_call[12], 1.0)

        sandbox = World(DIFFICULTIES[1], seed=4, sandbox=True)
        sandbox_renderer = Renderer(sandbox.maze)
        sandbox_renderer.render(pygame.Surface((RENDER_W, RENDER_H)), sandbox)
        self.assertFalse(sandbox.lantern_on)
        sandbox_renderer.zbuf = [float("inf")] * RENDER_W
        sandbox_renderer.plane_samples.fill((0, 0, 0, 0))
        sandbox_renderer._plane_maps_key = None
        dx, dy = math.cos(sandbox.angle), math.sin(sandbox.angle)
        sandbox_renderer._draw_floor(
            sandbox_renderer.plane_samples, sandbox, sandbox.px, sandbox.py,
            dx, dy, -dy * FOV, dx * FOV, 0.0)
        self.assertEqual(int(sandbox_renderer._plane_alpha.sum()), 0)

        sprite = pygame.Surface((8, 8), pygame.SRCALPHA)
        sprite.fill((255, 255, 255, 255))
        sprite_surface = pygame.Surface((RENDER_W, RENDER_H), pygame.SRCALPHA)
        sandbox_renderer._sprite(
            sprite_surface, sprite, 6.5, 1.5, 1.5, 1.5, 1.0, 0.0,
            0.0, -0.66, 0.3, 1.8, 1.0, light=0.0)
        self.assertEqual(int(pygame.surfarray.array_alpha(sprite_surface).sum()), 0)
        sandbox_renderer._sprite(
            sprite_surface, sprite, 6.5, 1.5, 1.5, 1.5, 1.0, 0.0,
            0.0, -0.66, 0.3, 1.8, 1.0, light=float("inf"))
        self.assertGreater(int(pygame.surfarray.array_alpha(sprite_surface).sum()), 0)
        self.assertGreater(len(renderer._wall_column_cache), 0)
        self.assertLessEqual(len(renderer._wall_column_cache),
                             renderer._wall_column_cache_limit)

    def test_linterna_y_pilas_se_agotan_y_recargan(self):
        w = World(DIFFICULTIES[1], seed=28)
        self.assertEqual(w.battery_reserve, STARTING_BATTERY_RESERVE)
        self.assertEqual(len(w.battery_pickups), 6)
        battery = next(iter(w.battery_pickups))
        w.px, w.py = battery[0] + 0.5, battery[1] + 0.5
        w.player_tile = battery
        w.update(0.01)
        self.assertEqual(w.battery_reserve, STARTING_BATTERY_RESERVE + 1)
        self.assertNotIn(battery, w.battery_pickups)

        w.lantern_charge = 0.4
        self.assertTrue(w.toggle_lantern())
        self.assertIn(("turn_lantern", 1.0, 0.0), w.events)
        w.update(1.0)
        self.assertEqual(w.lantern_charge, 0)
        self.assertFalse(w.lantern_on)
        self.assertFalse(w.toggle_lantern())
        self.assertTrue(w.recharge_lantern())
        self.assertEqual(w.lantern_charge, 100.0)
        self.assertEqual(w.battery_reserve, STARTING_BATTERY_RESERVE)
        self.assertIn(("battery_insert", 1.0, 0.0), w.events)
        self.assertFalse(w.recharge_lantern())

    def test_click_con_linterna_recarga_y_r_solo_recarga_arma(self):
        import pygame
        from game.app import App, PLAY

        w = World(DIFFICULTIES[1], seed=29)
        w.lantern_charge = 20
        w.battery_reserve = 1
        w.ammo = 0
        w.ammo_reserve = 3
        app = App.__new__(App)
        app.scene, app.world, app.selected_slot = PLAY, w, 2

        app.handle(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, button=1, pos=(0, 0)))

        self.assertEqual(w.lantern_charge, 100.0)
        self.assertEqual(w.battery_reserve, 0)
        self.assertEqual(w.hand_action, "lantern_reload")

        w.lantern_charge = 20
        w.battery_reserve = 1
        app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r))
        self.assertEqual(w.ammo, 3)
        self.assertEqual(w.ammo_reserve, 0)
        self.assertEqual(w.lantern_charge, 20)
        self.assertEqual(w.battery_reserve, 1)

    def test_mouse_capturado_mira_y_el_scroll_cambia_slot(self):
        import types
        import pygame
        from game.app import App, PLAY
        from game.config import SCREEN_H, SCREEN_W

        app = App.__new__(App)
        app.scene = PLAY
        app.selected_slot = 0
        app.world = types.SimpleNamespace(angle=0.0)
        app.look_pitch = 0.0
        app.display = pygame.Surface((SCREEN_W, SCREEN_H))
        app.handle(pygame.event.Event(
            pygame.MOUSEMOTION, rel=(20, -20), pos=(500, 250), buttons=(0, 0, 0)))
        self.assertAlmostEqual(app.world.angle, 0.05)
        self.assertAlmostEqual(app.look_pitch, 0.05)
        app.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=-1))
        self.assertEqual(app.selected_slot, 1)

    def test_pantalla_completa_se_puede_alternar(self):
        import types
        import pygame
        from game.app import App
        from game.config import SCREEN_H, SCREEN_W

        app = App(types.SimpleNamespace(dificultad=None, semilla=None,
                                        debug=False, silencio=True))
        self.assertTrue(app.fullscreen)
        self.assertTrue(app.display.get_flags() & pygame.FULLSCREEN)
        self.assertEqual(app.screen.get_size(), (SCREEN_W, SCREEN_H))
        app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
        self.assertFalse(app.fullscreen)
        self.assertFalse(app.display.get_flags() & pygame.FULLSCREEN)
        app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
        self.assertTrue(app.fullscreen)
        try:
            self.assertTrue(app.display.get_flags() & pygame.FULLSCREEN)
            self.assertEqual(app.screen.get_size(), (SCREEN_W, SCREEN_H))
        finally:
            app._generation_executor.shutdown(wait=True, cancel_futures=True)
            pygame.quit()

    # ---------------------------------------------------------------- novedades
    def _near_monster(self, w, steps):
        dm = w.maze.bfs_dist(w.monster.here)
        t = sorted(t for t, d in dm.items() if d == steps)[0]
        w.px, w.py, w.player_tile = t[0] + .5, t[1] + .5, t
        return t

    def test_pasos_se_oyen_varias_veces_por_tile(self):
        w = World(DIFFICULTIES[1], seed=3)
        w.monster.deaf_until, w.time = 0.0, 30.0
        self._near_monster(w, 5)
        w.monster.idle = 0.0
        w.monster._new_patrol()
        steps = 0
        for _ in range(120):                       # 6 s
            w.update(0.05)
            steps += sum(1 for e in w.events if e[0] == "step")
            w.events.clear()
            if w.state != PLAYING:
                break
        self.assertGreaterEqual(steps, 3)

    def test_niebla_sube_cerca_y_baja_lejos(self):
        w = World(DIFFICULTIES[2], seed=5)
        w.monster.deaf_until, w.time = 0.0, 30.0
        w.monster.idle = 999.0                     # quieto, para medir solo la niebla
        self._near_monster(w, 3)
        for _ in range(80):
            w.update(0.05)
        self.assertGreater(w.fog, 0.4)
        self._near_monster(w, 14)
        for _ in range(120):
            w.update(0.05)
        self.assertLess(w.fog, 0.05)

    def test_efectos_sonoros_aparecen_cerca_del_monstruo(self):
        w = World(DIFFICULTIES[1], seed=6)
        w.monster.deaf_until, w.time = 0.0, 30.0
        w.monster.idle = 999.0
        tile = sorted(t for t, d in w.maze.bfs_dist(w.monster.here).items() if d == 3)[0]
        w.px, w.py, w.player_tile = tile[0] + 0.5, tile[1] + 0.5, tile
        w._fx_timer = 0.0

        w.update(0.05)

        self.assertTrue(any(event[0] in ("monster_breath", "scrape") for event in w.events))
        self.assertFalse(any(event[0] == "monster_roar" for event in w.events))

    def test_traza_de_busqueda(self):
        rng = random.Random(9)
        m = generate(10, 0.3, rng)
        a, b = rng.sample(m.floor, 2)
        for fn in (bfs, astar):
            r = fn(m, a, b)
            self.assertEqual(len(r.order), r.expanded)
            self.assertEqual(r.order[0], a)
            self.assertIn(b, r.tree)
        w = World(DIFFICULTIES[2], seed=1)
        w.monster.deaf_until = 0.0
        w.monster._new_patrol()
        self.assertIsNotNone(w.monster.last_plan)
        self.assertEqual(w.monster.last_plan["algo"], "astar")

    def test_modo_dev_f1_global_y_boton_solo_en_menu(self):
        import pygame
        from game.app import App, MENU, PAUSE, PLAY
        app = App.__new__(App)
        app.dev = False
        app.scene = PLAY
        app.selected_slot = 4
        app.dev_box = pygame.Rect(10, 10, 20, 20)
        app.display = pygame.Surface((SCREEN_W, SCREEN_H))

        app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F1))
        self.assertTrue(app.dev)
        app.handle(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, button=1, pos=app.dev_box.center))
        self.assertTrue(app.dev)
        app.scene = PAUSE
        app.handle(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, button=1, pos=app.dev_box.center))
        self.assertTrue(app.dev)
        app.scene = MENU
        app.handle(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, button=1, pos=app.dev_box.center))
        self.assertFalse(app.dev)
        app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F1))
        self.assertTrue(app.dev)

    def test_partida_larga_sin_errores(self):
        import types
        from game.app import App
        for d in ("facil", "medio", "dificil"):
            app = App(types.SimpleNamespace(dificultad=d, semilla=11, debug=True, silencio=True))
            _finish_startup(app)
            app.world.monster.deaf_until = 0.0
            for i in range(480):                    # ~8 s simulados
                if i % 120 == 0:
                    app.world.emit_noise(app.world.player_tile, app.world.diff.hear_radius, "paso")
                app.update_play(1 / 60)
                app.draw_play()
                if app.world.state != PLAYING:
                    break


if __name__ == "__main__":
    unittest.main()
