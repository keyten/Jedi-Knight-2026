"""Drive a collision-checked SP route with the ordinary movement commands."""

import math
import re
import time


PLAYER = re.compile(rb"GridStart (\d+) ([0-9a-fA-F]+) 0 ([-.\d]+) ([-.\d]+) ([-.\d]+)")
MOVES = ("forward", "back", "moveleft", "moveright")


def write_program(home, directions, finish=False):
    tmp = home / "rc30_nav.tmp"
    end = "screenshot corridor-end\necho RC30_NAV_FINISHED" if finish else "wait 4\nexec rc30_nav.cfg"
    tmp.write_text("\n".join([*("-" + move for move in MOVES), *("+" + move for move in directions), end, ""]))
    for _ in range(12):
        try:
            tmp.replace(home / "rc30_nav.cfg")
            return
        except PermissionError:
            time.sleep(.01)
    raise RuntimeError("Unable to publish the next input command")


def play(home, process, route):
    log = home / "qconsole.log"
    cursor = 0
    player = None
    index = 0
    directions = ()
    last_progress = time.monotonic()
    deadline = last_progress + 540
    best_distance = math.inf
    with (home.parent / "nav.txt").open("w") as trace:
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(.035)
            if not log.is_file():
                continue
            with log.open("rb") as stream:
                stream.seek(cursor)
                chunk = stream.read()
                newline = chunk.rfind(b"\n")
                if newline < 0:
                    continue
                cursor += newline + 1
                matches = list(PLAYER.finditer(chunk[:newline]))
            if player is None:
                launch = next((m for m in matches if math.dist(tuple(map(float, m.groups()[2:])), route[0]) < 12), None)
                if launch is None:
                    continue
                player = launch[2]
                last_progress = time.monotonic()
            match = next((m for m in reversed(matches) if m[2] == player), None)
            if match is None:
                continue
            x, y, z = map(float, match.groups()[2:])
            here = x, y, z
            while index < len(route) and math.dist(here[:2], route[index][:2]) < 6 and abs(z-route[index][2]) < 55:
                print(index, match[1].decode(), *here, file=trace, flush=True)
                index += 1
                last_progress = time.monotonic()
                best_distance = math.inf
            if index == len(route):
                print("Reached the final waypoint", file=trace, flush=True)
                write_program(home, (), finish=True)
                return
            # Prefer a nearby downstream point when the player has already
            # rounded a corner. Trying to backtrack can press against its wall.
            gap = math.dist(here, route[index])
            for candidate in range(index + 1, min(index + 4, len(route))):
                if math.dist(here, route[candidate]) + 7 < min(gap, 32):
                    print("Adjusted waypoint", index, "to", candidate, *here, file=trace, flush=True)
                    index = candidate
                    last_progress = time.monotonic()
                    best_distance = math.inf
                    break
            dx, dy = route[index][0] - x, route[index][1] - y
            distance = math.hypot(dx, dy)
            if distance + .5 < best_distance:
                best_distance = distance
                last_progress = time.monotonic()
            if time.monotonic() - last_progress > 12:
                print("Stopped at", index, here, "target", route[index], file=trace, flush=True)
                write_program(home, (), finish=True)
                return
            axes = [move for delta, move in zip((dx, -dx, dy, -dy), MOVES) if delta > max(3, distance * .29)]
            if tuple(axes) != directions:
                directions = tuple(axes)
                write_program(home, directions)
        if process.poll() is None:
            print("Replay time limit reached", index, file=trace, flush=True)
            write_program(home, (), finish=True)
