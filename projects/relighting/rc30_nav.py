"""Drive a collision-checked SP route with the ordinary movement commands."""

import math
import re
import time


COORD = rb"(-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
PLAYER = re.compile(rb"(?:GridStart|GridLegacy) (\d+) (?:0x)?([0-9a-fA-F]+) 0 " + b" ".join((COORD,) * 3))
MOVES = ("forward", "back", "moveleft", "moveright")


def initialize(home):
    # Keep the command loop immutable while replacing its input file. A
    # transient Windows sharing violation then misses only one input update.
    (home / "rc30_nav_tick.cfg").write_text("exec rc30_nav.cfg\nwait 1\nvstr rc30_nav_continue\n")
    (home / "rc30_nav_turn.cfg").write_text('screenshot corridor-turn\nset rc30_nav_turnshot ""\n')
    write_program(home, ())


def write_program(home, directions, finish=None, turn=False):
    tmp = home / "rc30_nav.tmp"
    commands = [*("-" + move for move in MOVES), *("+" + move for move in directions)]
    if turn:
        commands.append("vstr rc30_nav_turnshot")
    if finish:
        commands += ["screenshot corridor-end", f'set rc30_nav_continue "echo RC30_NAV_{finish}"']
    tmp.write_text("\n".join(commands) + "\n")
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
    ready = False
    last_frame = -1
    low_frames = 0
    turn_waypoint = len(route) // 2 if route[0] == route[-1] else None
    last_progress = time.monotonic()
    deadline = last_progress + 540
    best_distance = math.inf
    with (home.parent / "nav.txt").open("w") as trace, (home.parent / "nav-poses.tsv").open("w") as poses:
        print("frame\tx\ty\tz\ttarget", file=poses)
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(.015)
            if not log.is_file():
                continue
            with log.open("rb") as stream:
                stream.seek(cursor)
                chunk = stream.read()
                newline = chunk.rfind(b"\n")
                if newline < 0:
                    continue
                cursor += newline + 1
                text = chunk[:newline]
                if not ready:
                    _, marker, text = text.partition(b"RC30_NAV_READY")
                    if not marker:
                        continue
                    ready = True
                    last_progress = time.monotonic()
                matches = list(PLAYER.finditer(text))
            if player is None:
                launch = next((m for m in matches if int(m[2], 16) and
                               math.dist(tuple(map(float, m.groups()[2:])), route[0]) < 12), None)
                if launch is None:
                    if time.monotonic() - last_progress > 12:
                        print("No player pose at the start anchor", route[0], file=trace)
                        write_program(home, (), finish="BLOCKED")
                        return
                    continue
                player = launch[2]
                last_progress = time.monotonic()
            samples = []
            for match in matches:
                frame = int(match[1])
                if match[2] == player and frame > last_frame:
                    here = tuple(map(float, match.groups()[2:]))
                    print(frame, *here, index, sep="\t", file=poses)
                    samples.append((frame, here))
                    last_frame = frame
            if not samples:
                if time.monotonic() - last_progress > 12:
                    print("Player trace disappeared near waypoint", index, file=trace)
                    write_program(home, (), finish="BLOCKED")
                    return
                continue
            turn = False
            for frame, here in samples:
                x, y, z = here
                goal = route[index]
                lowest_expected = min(goal[2], route[max(0, index - 1)][2])
                low_frames = low_frames + 1 if z < lowest_expected - 24 else 0
                if low_frames >= 4:
                    print("Dropped below route at", index, frame, here, "target", goal, file=trace)
                    write_program(home, (), finish="DROPPED")
                    return
                if math.dist(here[:2], goal[:2]) <= 6 and abs(z - goal[2]) <= 18:
                    print(index, frame, *here, file=trace, flush=True)
                    turn |= index == turn_waypoint
                    index += 1
                    last_progress = time.monotonic()
                    best_distance = math.inf
                    if index == len(route):
                        break
            if index == len(route):
                print("Reached the final waypoint", file=trace, flush=True)
                write_program(home, (), finish="REACHED")
                return
            dx, dy = route[index][0] - x, route[index][1] - y
            distance = math.hypot(dx, dy)
            if distance + .5 < best_distance:
                best_distance = distance
                last_progress = time.monotonic()
            if time.monotonic() - last_progress > 12:
                print("Stopped at", index, here, "target", route[index], file=trace, flush=True)
                write_program(home, (), finish="BLOCKED")
                return
            axes = [move for delta, move in zip((dx, -dx, dy, -dy), MOVES) if delta > max(3, distance * .29)]
            if tuple(axes) != directions or turn:
                directions = tuple(axes)
                write_program(home, directions, turn=turn)
        if process.poll() is None:
            print("Replay time limit reached", index, file=trace, flush=True)
            write_program(home, (), finish="TIMEOUT")
