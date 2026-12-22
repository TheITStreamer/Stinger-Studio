"""Quick checks for the render engine. Run: python tests/check.py

1. Every style covers the whole screen at the transition point, and the first
   and last frames are empty. Horizontal and vertical, every direction.
2. Long, thin images leave no holes.
3. Cancel stops a render and leaves no file behind.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import numpy as np                                                  # noqa: E402
from PIL import Image, ImageDraw                                    # noqa: E402

import effects                                                      # noqa: E402
import engine                                                       # noqa: E402

PX = 54


def picture(folder, name, w, h):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), min(w, h) // 2,
                                         fill=(255, 92, 138, 255))
    path = os.path.join(folder, name)
    im.save(path)
    return path


def alpha(style, t, w, h, image, direction, seed):
    cfg = {"style": style, "width": w, "height": h, "hold": 0.08,
           "in_frac": 0.5, "easing": "smooth", "duration_ms": 5000.0,
           "direction": engine.resolve_direction(style, direction),
           "direction_out": None, "n_frames": 150, "seed": seed,
           "emote_px": PX}
    sprites = []
    if style not in engine.EFFECTS:
        density = 3.0 if style == "downpour" else 2.0
        sprites, _ = engine.make_sprite_layout(
            engine.load_emotes([image], PX), w, h, PX, density, engine.Rng(seed))
    return np.asarray(engine.render_frame(t, sprites, cfg))[..., 3]


def main():
    bad = 0
    with tempfile.TemporaryDirectory() as folder:
        round_ = picture(folder, "round.png", 200, 200)
        wide = picture(folder, "wide.png", 400, 100)
        for w, h in ((640, 360), (360, 640)):
            for style in engine.ALL_STYLES:
                ways = effects.EFFECT_DIRS.get(style) or (
                    engine.DIRECTIONS if style in engine.DIR_OUT_STYLES
                    else ["down", "up"] if style == "downpour" else [None])
                for way in ways:
                    holes = (alpha(style, 0.5, w, h, round_, way, 1) < 250).mean()
                    ends = max((alpha(style, t, w, h, round_, way, 1) > 8).mean()
                               for t in (0.0, 1.0))
                    if holes or ends:
                        bad += 1
                        print(f"FAIL {style} {way} {w}x{h}: {holes:.2%} open at "
                              f"the switch, {ends:.2%} showing at the ends")
        thin = (alpha("burst", 0.5, 640, 360, wide, None, 1) < 250).mean()
        if thin > 0.002:
            bad += 1
            print(f"FAIL wide images leave {thin:.2%} open")

        out = os.path.join(folder, "x.webm")
        seen = [0]
        try:
            engine.build(images=[round_], out=out, width=320, height=180,
                         emote_px=PX, duration=5, seed=1,
                         progress=lambda s, d, t: seen.__setitem__(0, d),
                         cancel=lambda: seen[0] >= 5)
            bad += 1
            print("FAIL cancel did nothing")
        except engine.Cancelled:
            if os.path.exists(out):
                bad += 1
                print("FAIL cancel left a file behind")
    print("All good." if not bad else f"{bad} problem(s).")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
