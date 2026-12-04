"""OS concept: Event-Driven Architecture and State Transitions."""

import curses
import logging
import os
import signal
from typing import Any, Callable

from dungeon import rules, save_manager
from dungeon.entities import Player
from dungeon.level import count_levels, load_level
from engine import events as ev
from engine.collision import is_wall
from engine.events import EventManager
from engine.input_manager import InputManager
from engine.renderer import Renderer
from engine.states import State
from engine.timer import FrameClock

log = logging.getLogger("game")

ENEMY_EVERY = 5


class Game:
    """Finite state machine coordinating subsystems, levels, rules, and user interaction."""

    def __init__(self, stdscr: Any) -> None:
        self.stdscr = stdscr
        self.renderer = Renderer(stdscr)
        self.input_mgr = InputManager(stdscr)
        self.clock = FrameClock(fps=10)

        self.bus = EventManager()
        self.tick = 0

        self.state: State = State.MAIN_MENU
        self.current_level_index: int = 0
        self.level = load_level(0)
        self.player = Player(self.level.player_start[0], self.level.player_start[1])
        self.message: str = ""

        self.update_handlers: dict[State, Callable[[str | None], None]] = {
            State.MAIN_MENU: self.update_menu,
            State.PLAYING: self.update_playing,
            State.PAUSED: self.update_paused,
            State.LEVEL_COMPLETE: self.update_level_complete,
            State.GAME_OVER: self.update_game_over,
            State.VICTORY: self.update_victory,
            State.QUIT: self.update_quit,
        }

        self.draw_handlers: dict[State, Callable[[], None]] = {
            State.MAIN_MENU: self.draw_menu,
            State.PLAYING: self.draw_playing,
            State.PAUSED: self.draw_paused,
            State.LEVEL_COMPLETE: self.draw_level_complete,
            State.GAME_OVER: self.draw_game_over,
            State.VICTORY: self.draw_victory,
            State.QUIT: self.draw_quit,
        }

        self.subscribe_events()
        self.install_signal_handlers()

    @property
    def running(self) -> bool:
        """Helper indicating whether the game loop is active."""
        return self.state != State.QUIT

    @running.setter
    def running(self, value: bool) -> None:
        if not value:
            self.state = State.QUIT

    def subscribe_events(self) -> None:
        """Subscribe game event handlers to the event bus."""
        self.bus.subscribe(ev.COIN_COLLECTED, self.on_coin)
        self.bus.subscribe(ev.KEY_COLLECTED, self.on_key)
        self.bus.subscribe(ev.TRAP_TRIGGERED, self.on_trap)
        self.bus.subscribe(ev.ENEMY_HIT, self.on_enemy_hit)
        self.bus.subscribe(ev.EXIT_LOCKED, self.on_exit_locked)
        self.bus.subscribe(ev.LEVEL_COMPLETE, self.on_level_complete)
        self.bus.subscribe(ev.PLAYER_DIED, self.on_player_died)

    def install_signal_handlers(self) -> None:
        """Register signal handlers for graceful shutdown on SIGINT and SIGTERM."""
        signal.signal(signal.SIGINT, self.handle_signal)
        signal.signal(signal.SIGTERM, self.handle_signal)

    def handle_signal(self, signum: int, frame: Any) -> None:
        """Handle termination signals by logging the signal name and quitting."""
        log.info(signal.Signals(signum).name)
        self.state = State.QUIT

    def on_coin(self, score: int = 0) -> None:
        """Handle coin collection event."""
        log.info("Coin collected")
        self.message = "+10 gold (●)!"

    def on_key(self) -> None:
        """Handle key collection event."""
        log.info("Key collected")
        self.message = "Key (★) found! Now reach the Exit (⌂)."

    def on_trap(self, health: int = 0) -> None:
        """Handle trap trigger event."""
        log.info("Trap triggered")
        self.message = "Ouch! Hit a spike trap (▲)!"

    def on_enemy_hit(self, health: int = 0) -> None:
        """Handle enemy collision/hit event."""
        log.info("Enemy hit")
        self.message = "An enemy hit you!"

    def on_exit_locked(self) -> None:
        """Handle exit locked event."""
        self.message = "Exit (⌂) is locked! Find the Key (★) first."

    def on_level_complete(self) -> None:
        """Handle level complete event."""
        log.info("Level complete")
        self.state = State.LEVEL_COMPLETE

    def on_player_died(self) -> None:
        """Handle player death event."""
        log.info("Player died")
        self.state = State.GAME_OVER

    def new_game(self) -> None:
        """Initialize a fresh game session starting at level 0."""
        self.start_level(0, reset_player=True)
        self.message = "Explore the dungeon! Find the Key (★) and reach the Exit (⌂)."

    def continue_game(self) -> None:
        """Load saved game, restore player state, and resume at saved level."""
        data = save_manager.load_game()
        if data is None:
            return
        player = Player()
        player.health = data["health"]
        player.score = data["score"]
        self.player = player
        last_level = max(0, count_levels() - 1)
        self.start_level(min(data["level_index"], last_level))
        self.state = State.PLAYING

    def start_level(self, index: int | None = None, reset_player: bool = False) -> None:
        """Start a level, resetting frame ticks and hit cooldown."""
        if index is not None:
            self.current_level_index = index
        self.load_level(self.current_level_index, reset_player=reset_player)
        self.tick = 0
        if hasattr(self, "player") and self.player is not None:
            self.player.hit_cooldown = 0
        self.message = f"Level {self.level.number}: Find the Key (★) and reach the Exit (⌂)."
        save_manager.save_game(self.current_level_index, self.player.health, self.player.score)

    def load_level(self, index: int, reset_player: bool = False) -> None:
        """Load level by index and position player at player_start."""
        self.current_level_index = index
        self.level = load_level(index)
        if reset_player or not hasattr(self, "player") or self.player is None:
            self.player = Player(self.level.player_start[0], self.level.player_start[1])
        else:
            prev_health = self.player.health
            prev_score = self.player.score
            self.player = Player(self.level.player_start[0], self.level.player_start[1])
            self.player.health = prev_health
            self.player.score = prev_score
        self.tick = 0
        if hasattr(self, "player") and self.player is not None:
            self.player.hit_cooldown = 0
        log.info(f"Level {index} loaded")

    def run(self) -> None:
        """Execute state machine loop while state != QUIT."""
        log.info(f"Game started (pid={os.getpid()})")
        while self.state != State.QUIT:
            action = self.input_mgr.get_action()
            self.update_handlers[self.state](action)
            if self.state == State.QUIT:
                break
            self.draw()
            self.clock.tick()
        log.info("Game stopped")

    def is_terminal_too_small(self) -> bool:
        """Check if terminal dimensions are below the minimum playable size."""
        w, h = self.renderer.size()
        return w < 30 or h < 10

    def get_viewport(self) -> tuple[int, int, int, int]:
        """Compute camera origin (cam_x, cam_y) and viewport size (view_w, view_h)."""
        term_w, term_h = self.renderer.size()
        view_w = min(term_w, self.level.width)
        view_h = min(max(1, term_h - 2), self.level.height)
        cam_x = max(0, min(self.player.x - view_w // 2, self.level.width - view_w))
        cam_y = max(0, min(self.player.y - view_h // 2, self.level.height - view_h))
        return cam_x, cam_y, view_w, view_h

    def draw(self) -> None:
        """Render frame using current state handler or display size warning."""
        self.renderer.begin_frame()
        if self.is_terminal_too_small():
            _, h = self.renderer.size()
            self.renderer.put_center(h // 2, "Terminal too small", color="text")
        else:
            self.draw_handlers[self.state]()
        self.renderer.end_frame()

    # --- State Update Handlers ---

    def update_menu(self, action: str | None) -> None:
        """Handle menu screen input: 1 starts game, 2 continues, 3 or Q quits."""
        if action == "1":
            self.new_game()
            self.state = State.PLAYING
        elif action == "2":
            self.continue_game()
        elif action in ("3", "QUIT"):
            self.state = State.QUIT

    def update_playing(self, action: str | None) -> None:
        """Handle gameplay input: tick update, movement, rules, and enemy updates."""
        if action == "QUIT":
            self.state = State.QUIT
            return
        elif action == "PAUSE":
            self.state = State.PAUSED
            return

        self.tick += 1
        self.player.tick()

        if action in ("UP", "DOWN", "LEFT", "RIGHT"):
            self.move_player(action)

        if self.state == State.PLAYING and self.tick % ENEMY_EVERY == 0:
            rules.update_enemies(self.level, self.player, self.bus)

    def move_player(self, action: str) -> None:
        """Compute target position, reject if wall, else commit and check tile."""
        x, y = self.player.x, self.player.y
        if action == "UP":
            y -= 1
        elif action == "DOWN":
            y += 1
        elif action == "LEFT":
            x -= 1
        elif action == "RIGHT":
            x += 1

        if not is_wall(self.level.grid, x, y):
            self.player.x = x
            self.player.y = y
            rules.check_tile(self.player, self.level, self.bus)

    def update_paused(self, action: str | None) -> None:
        """Handle pause screen input: P resumes, Q quits."""
        if action == "PAUSE":
            self.state = State.PLAYING
        elif action == "QUIT":
            self.state = State.QUIT

    def update_level_complete(self, action: str | None) -> None:
        """Handle level complete screen input: ENTER heals player by 1 and advances level or VICTORY."""
        if action == "ENTER":
            self.player.heal(1)
            next_index = self.current_level_index + 1
            if next_index >= count_levels():
                save_manager.delete_save()
                self.state = State.VICTORY
            else:
                self.start_level(next_index, reset_player=False)
                self.state = State.PLAYING
        elif action == "QUIT":
            self.state = State.QUIT

    def update_game_over(self, action: str | None) -> None:
        """Handle game over screen input: ENTER returns to main menu."""
        if action == "ENTER":
            self.state = State.MAIN_MENU
        elif action == "QUIT":
            self.state = State.QUIT

    def update_victory(self, action: str | None) -> None:
        """Handle victory screen input: ENTER returns to main menu."""
        if action == "ENTER":
            self.state = State.MAIN_MENU
        elif action == "QUIT":
            self.state = State.QUIT

    def update_quit(self, action: str | None) -> None:
        """Handle quit state."""
        pass

    # --- State Draw Handlers ---

    def draw_menu(self) -> None:
        """Render the main menu screen."""
        _, h = self.renderer.size()
        continue_text = (
            "2  Continue"
            if save_manager.load_game() is not None
            else "2  Continue (no save)"
        )
        self.renderer.put_center(h // 2 - 4, "=== DUNGEON ESCAPE ===", color="title")
        self.renderer.put_center(h // 2 - 2, "1. New Game", color="text")
        self.renderer.put_center(h // 2 - 1, continue_text, color="text")
        self.renderer.put_center(h // 2, "3. Quit", color="text")
        self.renderer.put_center(
            h // 2 + 2, "Press 1 to start, 2 to continue, 3 or Q to quit", color="text"
        )
        self.renderer.put_center(
            h // 2 + 4,
            "☻ You | ● Coin | ★ Key | ▲ Trap | ⌂ Exit | ↔ ↕ ☼ ♠ Enemies",
            color="title",
        )

    def draw_playing(self) -> None:
        """Render the active game viewport, player, status line, and message line."""
        term_w, _ = self.renderer.size()
        cam_x, cam_y, view_w, view_h = self.get_viewport()
        self.renderer.draw_level(self.level, cam_x, cam_y, view_w, view_h)
        self.renderer.draw_player(self.player, cam_x, cam_y)

        # Status line under the map viewport
        hearts = "♥" * max(0, self.player.health)
        key_state = "★ Yes" if self.player.has_key else "★ No"
        status = (
            f"HP: {hearts} ({self.player.health}/{self.player.MAX_HEALTH}) | "
            f"● Score: {self.player.score} | {key_state} | "
            f"Level {self.level.number}/{count_levels()}"
        )
        self.renderer.put(0, view_h, status[: max(1, term_w - 1)], color="text")

        # Message line under the status line
        msg = self.message or "Move: WASD/Arrows | P: Pause | Q: Quit"
        self.renderer.put(0, view_h + 1, msg[: max(1, term_w - 1)], color="text")

    def draw_paused(self) -> None:
        """Render pause overlay atop the level viewport."""
        cam_x, cam_y, view_w, view_h = self.get_viewport()
        self.renderer.draw_level(self.level, cam_x, cam_y, view_w, view_h)
        self.renderer.draw_player(self.player, cam_x, cam_y)

        _, h = self.renderer.size()
        self.renderer.put_center(h // 2 - 1, "=== PAUSED ===", color="title")
        self.renderer.put_center(h // 2 + 1, "Press P to resume | Q to quit", color="text")

    def draw_level_complete(self) -> None:
        """Render level complete screen."""
        _, h = self.renderer.size()
        self.renderer.put_center(h // 2 - 2, "=== LEVEL COMPLETE! ===", color="title")
        self.renderer.put_center(h // 2, f"You cleared Level {self.level.number}!", color="player")
        self.renderer.put_center(h // 2 + 2, "Press ENTER to continue", color="text")

    def draw_game_over(self) -> None:
        """Render game over screen."""
        _, h = self.renderer.size()
        self.renderer.put_center(h // 2 - 2, "=== GAME OVER ===", color="enemy")
        self.renderer.put_center(h // 2, f"Final Score: {self.player.score}", color="text")
        self.renderer.put_center(h // 2 + 2, "Press ENTER for Main Menu", color="text")

    def draw_victory(self) -> None:
        """Render victory screen."""
        _, h = self.renderer.size()
        self.renderer.put_center(h // 2 - 2, "=== VICTORY! ===", color="key")
        self.renderer.put_center(h // 2, "Congratulations! You escaped the dungeon!", color="player")
        self.renderer.put_center(h // 2 + 1, f"Final Score: {self.player.score}", color="text")
        self.renderer.put_center(h // 2 + 3, "Press ENTER for Main Menu", color="text")

    def draw_quit(self) -> None:
        """Render quit state."""
        pass
