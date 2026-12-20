"""Check isolated SP captures. Does not launch a game or modify assets."""
import re
import statistics
import sys
from pathlib import Path


def log(name):
    path = Path(sys.argv[1]) / name / "home/OpenJK/qconsole.log"
    data = path.read_text(errors="replace")
    assert "TEST_DONE" in data, path
    return data


def windows(name):
    return dict(re.findall(r"BEGIN_(\w+)\s(.*?)END_\1", log(name), re.S))


def measure(data, tag, receiver):
    rows = re.findall(r"%s %s (\d+) (\S+) (\S+)" % (tag, receiver), data)
    rows = [row for row in rows if int(row[0])]
    assert len(rows) >= 5, (tag, receiver, len(rows))
    return tuple(statistics.median(float(row[i])/int(row[0]) for row in rows) for i in (1, 2))


def check():
    stock, live = windows("stock"), windows("test")
    captures = windows("opaque")
    for key in ("kor1_0", "kor2_0", "yavin2_0", "taspir2_0",
                "t3_bounty_0", "t3_bounty_1", "t3_bounty_2"):
        world = model = captures
        if key == "kor2_0":
            world, model = windows("receiverone"), windows("modelone")
        if key == "taspir2_0":
            world = model = windows("pair")
        for mode in ("all", "miss", "filter", "reload", "reset"):
            k = key + "_" + mode
            green = r"charFX .*rgb=0\.000/[1-9]\.000/0\.000"
            assert not re.search(green, stock[k]), k
            assert re.search(green, live[k]), k
            diffuse, specular = measure(world[k], "OPAQUE", 1)
            body, _ = measure(model[k], "FXMASK" if key == "kor2_0" else "OPAQUE", 2)
            assert specular > 0 and body > 0, k
            assert (diffuse == 0) == (mode in ("filter", "reload")), k
            print(k, diffuse, specular, body)
    assert "grid: bad node stride" in log("nestedone")
    child = windows("nestedone")
    assert measure(child["kor1_0_parent"], "FXMASK", 1)[0] > 1e-4
    assert measure(child["kor1_0_filter"], "FXMASK", 1)[0] < 1e-6
    fog = windows("fogone")
    for mode, flags in (("miss", 0), ("filter", 16384)):
        assert set(re.findall(r"FXFOG %d 1 (\d+)" % flags, fog["kor1_0_" + mode])) == {"0", "1"}
    assert "ownership=legacy" in log("uboonelegacy")
    assert measure(windows("uboonelegacy")["kor1_0_filter"], "FXMASK", 1)[0] < 1e-6


if __name__ == "__main__":
    check()
