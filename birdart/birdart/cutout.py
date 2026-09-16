"""Turn a cropped plate region into a transparent, haloed PNG.

This is the mechanical half of `docs/adding-artwork.md`: delete the paper, then
put an #F0ECE5 halo behind what is left. Historical plates sit on flat, pale
paper, which is what makes it tractable without a human tracing the outline.

The background is found by connectivity, not by colour alone: a pixel is paper
only if it is paper-coloured AND reachable from the border without crossing the
bird. That is what stops a white wing patch or a pale breast from being punched
out of the middle of the bird.

Connectivity has one blind spot: a standing bird encloses a pocket between its
legs (body above, legs either side, ground below), and daylight in that pocket
is unreachable from the border too. Filling it prints as a web joining the legs
- the crow, hawk and wren all shipped with one (2026-09-08). So enclosed gaps
are told apart by size: a pinhole inside the plumage is closed so the halo does
not shine through, a pocket the size of a leg gap stays open.

A plate cut before that fix (this frame's early ones, and anything an older
frame sent to the shared library) already has the web baked in, raw gone. It is
still recoverable: what the fill put there is the generator's colour under a
transparent pixel, a smear with no detail in it, while every painted surface,
even a black crow's flank, carries brush texture at plate resolution. `reopen`
finds those smears and cuts them back out.
"""

from __future__ import annotations

import numpy as np
from PIL import Image
from scipy import ndimage

from .config import HALO_PX, PAPER

MAX_SIDE = 1600  # plates arrive far larger than the 1200px the frame keeps
OPEN_ITERS = 2  # ~4px of thin structure removed: needles and grass, not legs
MAX_FILL = 0.75  # cleanly cut birds sit near 50%; foliage-bound ones exceed 90%
TOLERANCES = (30, 42, 55, 70, 88)  # widened until the background actually lifts
# Share of the bird's area above which an enclosed gap is daylight, not a pinhole.
# Measured on the generated plates: pinholes are under 50px, the pocket between
# a bird's legs 8,000-35,000px, against 500,000-770,000px of bird. Anything the
# halo can bridge (narrower than two halo widths) closes up regardless.
POCKET_FRAC = 0.002
# Mean deviation from a 4x-downsampled copy, over a 15px window, below which a
# region has no painted detail. Measured on the generated plates: the smear the
# fill leaves in a pocket sits at 0.4-1.2 grey levels, the least textured
# plumage (a white egret, a black crow) starts above 3.4.
SMEAR_DETAIL = 1.5


class CutoutError(RuntimeError):
    """The image does not look like a bird on pale paper."""


def _paper_colour(a: np.ndarray) -> np.ndarray:
    """Median of a border band - robust to a signature or a plate number."""
    b = max(2, min(a.shape[0], a.shape[1]) // 100)
    edge = np.concatenate(
        [
            a[:b].reshape(-1, 3),
            a[-b:].reshape(-1, 3),
            a[:, :b].reshape(-1, 3),
            a[:, -b:].reshape(-1, 3),
        ]
    )
    return np.median(edge, axis=0)


def _is_chroma(paper: np.ndarray) -> bool:
    """A saturated green backdrop (what Gemini is asked for, since it cannot
    return transparency), as opposed to any shade of paper."""
    r, g, b = (float(v) for v in paper)
    return g - max(r, b) > 100


def _despill(a: np.ndarray, paper: np.ndarray, fg: np.ndarray) -> np.ndarray:
    """Return the bird's pixels with the backdrop's green taken out of them.

    Anti-aliased edges blend the plumage with the backdrop, and a small pocket
    the silhouette encloses is pure backdrop that pinhole-filling made part of
    the bird (the large ones were cut open before this runs). On an ivory plate
    both simply look like paper, so that is what they become here: a remaining
    backdrop pocket is painted the halo's paper colour, and a green-tinged edge
    pixel has its green pulled down to its other channels. Natural greens
    (grass, olive plumage) have far less green dominance than a blend with
    #00FF00 and are left alone.
    """
    rgb = a.copy()
    pocket = fg & (np.sqrt(((a - paper) ** 2).sum(axis=2)) < 120)
    rgb[pocket] = PAPER
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    other = np.maximum(r, b)
    spill = fg & ~pocket & (g - other > 60)
    rgb[spill, 1] = other[spill]
    return rgb


def _cut_open(fg: np.ndarray, gaps: np.ndarray) -> np.ndarray:
    """Return `fg` with every connected piece of `gaps` at least POCKET_FRAC of
    the bird's area removed from it. Smaller pieces are left as they are."""
    lab, n = ndimage.label(gaps & fg)
    if n == 0:
        return fg
    sizes = ndimage.sum(gaps & fg, lab, range(1, n + 1))
    big = [i + 1 for i, s in enumerate(sizes) if s >= POCKET_FRAC * fg.sum()]
    return fg & ~np.isin(lab, big) if big else fg


def _fill_pinholes(fg: np.ndarray) -> np.ndarray:
    """Close the pinholes inside the bird so the halo does not shine through it,
    but leave real daylight - the pocket between the legs - open."""
    filled = ndimage.binary_fill_holes(fg)
    return _cut_open(filled, filled & ~fg)


def cut(img: Image.Image, tol: int | None = None, halo_px: int = HALO_PX) -> Image.Image:
    """RGB crop in, RGBA cut-out with halo out.

    Paper is not one colour across sources: a clean gallery scan is near-white
    and uniform, while a century-old book plate is yellowed, mottled and printed
    on a page the scanner lit unevenly. A single tolerance therefore either
    leaves the background attached on the tired scans or eats into the bird on
    the clean ones, so widen it step by step and keep the first cut that has a
    bird's silhouette rather than the plate's rectangle.
    """
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)

    # A generated plate can arrive already cut out. Its own alpha is exact, so
    # guessing at a background colour could only make it worse - take the mask
    # as given and go straight to the halo.
    if _has_real_alpha(img):
        return _halo_only(img, halo_px)

    img = img.convert("RGB")
    a = np.asarray(img).astype(np.int16)

    tolerances = [tol] if tol is not None else TOLERANCES
    last: Exception = CutoutError("no tolerance tried")
    for t in tolerances:
        try:
            return _attempt(a, int(t), halo_px)
        except CutoutError as e:
            last = e
    raise last


def _has_real_alpha(img: Image.Image) -> bool:
    """True when the image carries a genuine cut-out, not a token alpha channel.

    A fully opaque RGBA (which is what a normal PNG plate looks like) must go
    down the paper-removal path; only an image that is actually transparent
    somewhere has a mask worth trusting.
    """
    if img.mode not in ("RGBA", "LA", "PA"):
        return False
    alpha = np.asarray(img.convert("RGBA"))[:, :, 3]
    clear = float((alpha < 32).mean())
    return 0.02 < clear < 0.98


def _halo_only(img: Image.Image, halo_px: int) -> Image.Image:
    """Put the paper-coloured halo behind an existing cut-out."""
    rgba = np.asarray(img.convert("RGBA"))
    fg = rgba[:, :, 3] > 128
    fg = _fill_pinholes(fg)

    flab, fn = ndimage.label(fg)
    if fn > 1:  # drop stray specks the generator left floating
        sizes = ndimage.sum(fg, flab, range(1, fn + 1))
        keep = {i + 1 for i, s in enumerate(sizes) if s >= 0.02 * sizes.max()}
        fg = np.isin(flab, list(keep))

    halo = ndimage.binary_dilation(fg, ndimage.generate_binary_structure(2, 2), iterations=halo_px)
    out = np.zeros((*fg.shape, 4), dtype=np.uint8)
    out[halo] = (*PAPER, 255)
    out[fg, :3] = rgba[fg, :3]
    out[fg, 3] = 255
    result = Image.fromarray(out, "RGBA")
    box = result.getbbox()
    return result.crop(box) if box else result


def _attempt(a: np.ndarray, tol: int, halo_px: int) -> Image.Image:
    paper = _paper_colour(a)
    papery = np.sqrt(((a - paper) ** 2).sum(axis=2)) < tol

    # Background = paper-coloured regions connected to the image border.
    lab, n = ndimage.label(papery)
    if n == 0:
        raise CutoutError("no paper-coloured region found")
    border = set(lab[0].tolist()) | set(lab[-1].tolist())
    border |= set(lab[:, 0].tolist()) | set(lab[:, -1].tolist())
    border.discard(0)
    if not border:
        raise CutoutError("paper does not reach the border")
    background = np.isin(lab, list(border))

    fg = ~background
    if fg.mean() < 0.02:
        raise CutoutError("almost nothing left after removing paper")
    if fg.mean() > 0.92:
        raise CutoutError("background removal kept nearly the whole frame")

    # Strip thin structure before choosing a blob. Pine needles, grass and twigs
    # are a few pixels wide and touch the bird, so without this the "largest
    # component" is the whole thicket and the cut-out is a rectangle again. A
    # bird's body survives an opening this small; its legs and beak may thin,
    # which the closing below puts back.
    solid = ndimage.binary_opening(fg, structure=np.ones((3, 3)), iterations=OPEN_ITERS)
    if solid.sum() > 0.01 * fg.size:
        fg = solid

    # Keep only the bird's own blob. Detached foliage, the plate number and the
    # engraver's signature are all separate components; taking just the largest
    # is what turns "a piece of the plate" into "a bird".
    flab, fn = ndimage.label(fg)
    if fn > 1:
        sizes = ndimage.sum(fg, flab, range(1, fn + 1))
        fg = flab == (int(np.argmax(sizes)) + 1)

    fg = ndimage.binary_closing(fg, structure=np.ones((3, 3)), iterations=OPEN_ITERS)

    if _is_chroma(paper):
        # On chroma green an enclosed backdrop-coloured region is unambiguously
        # backdrop - no plumage is #00FF00 - so the connectivity rule that
        # protects a white wing patch on paper can be relaxed here: a pocket of
        # green the size of a leg gap is cut open rather than painted.
        fg = _cut_open(fg, np.sqrt(((a - paper) ** 2).sum(axis=2)) < 120)

    # Close pinholes inside the bird so the halo does not shine through it.
    fg = _fill_pinholes(fg)

    halo = ndimage.binary_dilation(fg, ndimage.generate_binary_structure(2, 2), iterations=halo_px)

    # The honest test of a cut-out: does it have a bird's silhouette, or does it
    # fill its own bounding box like a crop of the plate? Measured on the haloed
    # shape, because that is what actually lands on the page. Cleanly cut birds
    # sit near 50%; a bird buried in foliage comes out above 90%. Failing here
    # is right - the caller then tries a cleaner plate rather than installing a
    # rectangle.
    ys, xs = np.nonzero(halo)
    if len(xs) == 0:
        raise CutoutError("nothing left to cut")
    bbox_area = (ys.max() - ys.min() + 1) * (xs.max() - xs.min() + 1)
    fill = halo.sum() / max(1, bbox_area)
    if fill > MAX_FILL:
        raise CutoutError(f"silhouette fills {fill:.0%} of its box - a rectangle, not a bird")

    if _is_chroma(paper):
        a = _despill(a, paper, fg)

    out = np.zeros((*fg.shape, 4), dtype=np.uint8)
    out[halo] = (*PAPER, 255)  # halo ring, opaque paper colour
    out[fg, :3] = a[fg]  # the bird itself, original pixels
    out[fg, 3] = 255

    rgba = Image.fromarray(out, "RGBA")
    box = rgba.getbbox()
    return rgba.crop(box) if box else rgba


def _detail(rgb: np.ndarray, win: int = 15) -> np.ndarray:
    """How much of each neighbourhood a 4x-downsampled copy fails to explain -
    near zero on a blur or a gradient, several grey levels on brushwork."""
    g = rgb.astype(np.float32)
    small = ndimage.zoom(g, (0.25, 0.25, 1), order=1)
    back = ndimage.zoom(
        small, (g.shape[0] / small.shape[0], g.shape[1] / small.shape[1], 1), order=1
    )
    back = back[: g.shape[0], : g.shape[1]]
    return ndimage.uniform_filter(np.abs(g - back).mean(axis=2), win)


def _smear_pockets(rgb: np.ndarray, fg: np.ndarray) -> np.ndarray:
    """The parts of `fg` that are a filled pocket: detail-free regions at least
    POCKET_FRAC of the bird, grown back out to the edge that bounds them (the
    window blurs a boundary inward by half its width)."""
    detail = _detail(rgb)
    smooth = ndimage.binary_opening(
        fg & (detail < SMEAR_DETAIL), structure=np.ones((3, 3)), iterations=3
    )
    lab, n = ndimage.label(smooth)
    if n == 0:
        return np.zeros_like(fg)
    sizes = ndimage.sum(smooth, lab, range(1, n + 1))
    big = [i + 1 for i, s in enumerate(sizes) if s >= POCKET_FRAC * fg.sum()]
    if not big:
        return np.zeros_like(fg)
    pocket = np.isin(lab, big)
    return ndimage.binary_dilation(pocket, iterations=7) & fg & (detail < 4 * SMEAR_DETAIL)


def _halo_width(halo: np.ndarray, fg: np.ndarray) -> int:
    """How wide the halo already on a plate is, so a repair draws it the same."""
    if not halo.any():
        return HALO_PX
    # The halo is a chessboard dilation, so measure it in chessboard steps.
    dist = ndimage.distance_transform_cdt(~fg, metric="chessboard")
    return max(1, int(np.percentile(dist[halo], 99.5)))


def reopen(img: Image.Image) -> Image.Image:
    """Cut the filled pockets back out of an already-haloed plate.

    The halo is stripped (it is the one exactly paper-coloured region), the
    smear pockets are removed from the bird, and a halo of the same width is
    drawn again so the pocket gets the ring a fresh cut would give it. A plate
    with no pocket comes back unchanged apart from that redraw.
    """
    rgba = np.asarray(img.convert("RGBA"))
    opaque = rgba[:, :, 3] > 128
    paper = (rgba[:, :, :3] == np.array(PAPER, dtype=np.uint8)).all(axis=2)
    fg = ndimage.binary_opening(opaque & ~paper, structure=np.ones((3, 3)), iterations=1)
    flab, fn = ndimage.label(fg)
    if fn > 1:  # specks the opening left, and paper-coloured motes in the halo
        sizes = ndimage.sum(fg, flab, range(1, fn + 1))
        fg = np.isin(flab, [i + 1 for i, s in enumerate(sizes) if s >= 0.02 * sizes.max()])
    width = _halo_width(opaque & paper, fg)
    fg &= ~_smear_pockets(rgba[:, :, :3], fg)

    halo = ndimage.binary_dilation(fg, ndimage.generate_binary_structure(2, 2), iterations=width)
    out = np.zeros((*fg.shape, 4), dtype=np.uint8)
    out[halo] = (*PAPER, 255)
    out[fg, :3] = rgba[fg, :3]
    out[fg, 3] = 255
    result = Image.fromarray(out, "RGBA")
    box = result.getbbox()
    return result.crop(box) if box else result


def has_web(img: Image.Image) -> bool:
    """Whether `reopen` would find a filled pocket on this plate."""
    rgba = np.asarray(img.convert("RGBA"))
    paper = (rgba[:, :, :3] == np.array(PAPER, dtype=np.uint8)).all(axis=2)
    fg = ndimage.binary_opening(
        (rgba[:, :, 3] > 128) & ~paper, structure=np.ones((3, 3)), iterations=1
    )
    return bool(_smear_pockets(rgba[:, :, :3], fg).any())


def cut_file(src: str, dest: str, box: dict | None = None) -> str:
    """Crop to `box` (fractional x0/y0/x1/y1) if given, then cut out."""
    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(src)
    if box:
        w, h = im.size
        im = im.crop(
            (int(box["x0"] * w), int(box["y0"] * h), int(box["x1"] * w), int(box["y1"] * h))
        )
    cut(im).save(dest)
    return dest


def main() -> int:
    """`python -m birdart.cutout reopen PLATE...` rewrites each plate in place
    with its leg pockets cut back out, reporting which ones had any."""
    import sys

    if len(sys.argv) < 3 or sys.argv[1] != "reopen":
        print("usage: python -m birdart.cutout reopen PLATE.png [PLATE.png ...]", file=sys.stderr)
        return 2
    for path in sys.argv[2:]:
        img = Image.open(path)
        if not has_web(img):
            print(f"{path}: no filled pocket")
            continue
        reopen(img).save(path)
        print(f"{path}: pocket cut open")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
