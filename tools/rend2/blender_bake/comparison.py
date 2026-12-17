"""Make labelled comparison images from the real render outputs."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from inventory import OUT


def pair(left, right, destination, right_label):
    a, b = Image.open(left).convert("RGB"), Image.open(right).convert("RGB")
    assert a.size == b.size
    w, h = a.size
    result = Image.new("RGB", (w * 2 + 16, h + 100), (20, 22, 27))
    result.paste(a, (0, 100))
    result.paste(b, (w + 16, 100))
    draw = ImageDraw.Draw(result)
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 30)
    small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 21)
    draw.text((24, 18), "Исходные lightmaps", font=font, fill="white")
    draw.text((24, 60), "Blender PREVIEW · реконструкция, не кадр из игры", font=small, fill=(170, 177, 190))
    draw.text((w + 40, 18), right_label, font=font, fill="white")
    draw.text((w + 40, 60), "kor1 · та же камера · тот же AgX", font=small, fill=(170, 177, 190))
    result.save(destination)


def main():
    renders = OUT / "renders"
    for i in range(1, 4):
        pair(renders / ("%02d_stock.png" % i), renders / ("%02d_cycles.png" % i),
             renders / ("comparison_%02d.png" % i), "Cycles · полный path tracing")
    baked = renders / "01_baked.png"
    if baked.exists():
        pair(renders / "01_stock.png", baked, renders / "comparison_01_baked.png",
             "Новые lightmaps · HDR readback")
    print("Comparison images saved in", renders)


if __name__ == "__main__":
    main()
