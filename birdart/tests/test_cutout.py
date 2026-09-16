"""The cut-out on a synthetic standing bird: a body on two legs on a bar of
ground, which encloses a pocket of daylight between the legs, plus a pinhole in
the plumage. The pocket must stay open - a filled one prints as a web joining
the legs - and the pinhole must close so the halo does not shine through.

Pure image arithmetic, no network, no API credit: `uv run pytest tests`."""

from __future__ import annotations

import numpy as np
from birdart.cutout import cut
from PIL import Image

W, H = 400, 520
BROWN = (120, 80, 40)
GREEN = (0, 255, 0)
IVORY = (240, 236, 229)


def _silhouette() -> np.ndarray:
    """True where the bird (and its ground) is."""
    m = np.zeros((H, W), dtype=bool)
    yy, xx = np.mgrid[0:H, 0:W]
    m |= ((xx - 200) / 95) ** 2 + ((yy - 200) / 75) ** 2 <= 1  # body
    m |= ((xx - 290) / 28) ** 2 + ((yy - 90) / 28) ** 2 <= 1  # head
    m[100:170, 255:285] = True  # neck
    m[270:400, 150:175] = True  # left leg
    m[270:400, 235:260] = True  # right leg
    m[395:425, 120:290] = True  # ground bar, closing the pocket from below
    m[190:193, 200:203] = False  # a pinhole in the plumage
    return m


POCKET = (340, 205)  # (y, x) in the daylight between the legs
PINHOLE = (191, 201)
LEFT_LEG, RIGHT_LEG = (340, 162), (340, 247)


def _on_alpha() -> Image.Image:
    m = _silhouette()
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[..., :3] = (30, 30, 30)  # what a generator leaves under transparent pixels
    rgba[m, :3] = BROWN
    rgba[m, 3] = 255
    return Image.fromarray(rgba, "RGBA")


def _on_backdrop(colour: tuple[int, int, int]) -> Image.Image:
    m = _silhouette()
    rgb = np.empty((H, W, 3), dtype=np.uint8)
    rgb[...] = colour
    rgb[m] = BROWN
    return Image.fromarray(rgb, "RGB")


def _alpha_at(out: Image.Image, src: Image.Image, yx: tuple[int, int]) -> int:
    """The output is cropped to its halo, so map a source pixel into it."""
    a = np.asarray(out.convert("RGBA"))[..., 3]
    # Both images share the silhouette; align on the bounding boxes.
    src_a = np.asarray(src.convert("RGBA"))[..., 3] if src.mode == "RGBA" else _silhouette()
    ys, xs = np.nonzero(src_a)
    oys, oxs = np.nonzero(a)
    # The halo is symmetric, so the centre of mass of the two boxes coincides.
    dy = (oys.min() + oys.max()) // 2 - (ys.min() + ys.max()) // 2
    dx = (oxs.min() + oxs.max()) // 2 - (xs.min() + xs.max()) // 2
    return int(a[yx[0] + dy, yx[1] + dx])


def test_generated_alpha_keeps_the_gap_between_the_legs_open():
    src = _on_alpha()
    out = cut(src)
    assert _alpha_at(out, src, POCKET) == 0, "the pocket between the legs was filled"
    assert _alpha_at(out, src, PINHOLE) == 255, "a pinhole in the plumage was left open"
    assert _alpha_at(out, src, LEFT_LEG) == 255 and _alpha_at(out, src, RIGHT_LEG) == 255


def test_chroma_green_backdrop_is_cut_out_of_the_gap_between_the_legs():
    src = _on_backdrop(GREEN)
    out = cut(src)
    assert _alpha_at(out, src, POCKET) == 0, "enclosed green between the legs was kept"
    assert _alpha_at(out, src, PINHOLE) == 255
    rgb = np.asarray(out.convert("RGBA"))[..., :3]
    opaque = np.asarray(out.convert("RGBA"))[..., 3] == 255
    assert not (
        (rgb[..., 1].astype(int) - np.maximum(rgb[..., 0], rgb[..., 2]) > 60) & opaque
    ).any(), "green spill survived"


def test_ivory_paper_keeps_the_connectivity_rule():
    """On paper an enclosed pale region could be a white breast, so it is not
    cut open; it is filled and shows as the halo's own paper, as before."""
    src = _on_backdrop(IVORY)
    out = cut(src)
    assert _alpha_at(out, src, POCKET) == 255


def _legacy_webbed() -> Image.Image:
    """A plate as the pre-fix pipeline shipped it: the pocket between the legs
    filled with the generator's smear (a flat gradient), the plumage painted
    with brush texture, an exact paper-coloured halo around the lot."""
    from birdart.cutout import HALO_PX, PAPER
    from scipy import ndimage

    m = _silhouette()
    filled = ndimage.binary_fill_holes(m)
    pocket = filled & ~m
    rng = np.random.default_rng(7)
    rgb = np.zeros((H, W, 3), dtype=np.float64)
    rgb[...] = BROWN
    rgb += rng.normal(0, 18, size=rgb.shape)  # brushwork: detail everywhere on the bird
    yy = np.mgrid[0:H, 0:W][0]
    smear = np.stack([80 + yy * 0.1, 70 + yy * 0.05, 60 + yy * 0.02], axis=-1)
    rgb[pocket] = smear[pocket]
    halo = ndimage.binary_dilation(
        filled, ndimage.generate_binary_structure(2, 2), iterations=HALO_PX
    )
    out = np.zeros((H, W, 4), dtype=np.uint8)
    out[halo] = (*PAPER, 255)
    out[filled, :3] = np.clip(rgb[filled], 0, 255)
    out[filled, 3] = 255
    return Image.fromarray(out, "RGBA")


def test_reopen_cuts_the_filled_pocket_out_of_a_legacy_plate():
    from birdart.cutout import has_web, reopen

    src = _legacy_webbed()
    assert has_web(src)
    out = reopen(src)
    assert _alpha_at(out, src, POCKET) == 0, "the smear between the legs survived"
    assert _alpha_at(out, src, LEFT_LEG) == 255 and _alpha_at(out, src, RIGHT_LEG) == 255
    assert _alpha_at(out, src, PINHOLE) == 255, "textured plumage was cut"
    assert not has_web(out)
    x0, y0, x1, y1 = src.getbbox()
    assert abs(out.width - (x1 - x0)) <= 2 and abs(out.height - (y1 - y0)) <= 2, (
        "the halo should come back at its old width"
    )
