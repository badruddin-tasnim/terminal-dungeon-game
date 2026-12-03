import collections
import pytest
import dungeon.level
from dungeon.level import load_level, count_levels


def reachable(level):
    """Breadth-first search: every tile the player can walk to."""
    seen, queue = {level.player_start}, collections.deque([level.player_start])
    while queue:
        x, y = queue.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if level.grid[ny][nx] != "#" and (nx, ny) not in seen:
                seen.add((nx, ny))
                queue.append((nx, ny))
    return seen


def test_at_least_three_levels_exist():
    assert count_levels() >= 3


def test_every_level_is_rectangular_and_solvable():
    for i in range(count_levels()):
        level = load_level(i)
        assert len({len(row) for row in level.grid}) == 1
        keys = [e for e in level.items if e.kind == "key"]
        exits = [e for e in level.items if e.kind == "exit"]
        assert len(keys) == 1 and len(exits) == 1
        seen = reachable(level)
        assert (keys[0].x, keys[0].y) in seen
        assert (exits[0].x, exits[0].y) in seen
        for item in level.items:
            assert (item.x, item.y) in seen
        for enemy in level.enemies:
            assert (enemy.x, enemy.y) in seen


def test_levels_are_four_times_original_area():
    expected_sizes = [(60, 24), (72, 28), (80, 32)]
    for i, (exp_w, exp_h) in enumerate(expected_sizes):
        level = load_level(i)
        assert (level.width, level.height) == (exp_w, exp_h)


def test_level_without_player_raises_value_error(tmp_path, monkeypatch):
    bad_map = tmp_path / "bad_level.txt"
    bad_map.write_text("#####\n#   #\n#####\n")
    monkeypatch.setattr(dungeon.level, "level_files", lambda: [str(bad_map)])
    with pytest.raises(ValueError, match="no player start '@' found"):
        load_level(0)
