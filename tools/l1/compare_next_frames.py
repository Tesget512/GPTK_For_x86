#!/usr/bin/env python3
"""Check paired first-frame RGBA8 readbacks (WARP reference, then Mullion)."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

WIDTH, HEIGHT = 1280, 720
PIXELS = WIDTH * HEIGHT
TILE_WIDTH, TILE_HEIGHT = 160, 120
# Count coverage in exact RGBA, but check RGB and alpha errors independently.
# Thresholds are for a single fixed frame, not a general renderer certification.
LIMITS = dict(rgb_mae=0.75, alpha_mae=0.75, rgba_above_2_fraction=0.01,
              rgba_above_8_fraction=0.005, coverage_disagreement_fraction=0.005,
              max_tile_rgba_mae=2.0)
PROFILES = {
    'indirect-on': dict(clear=(0, 51, 102, 255), min_scene_pixels=4608,
                        min_populated_tiles=4, min_outer_each=0, max_outer_each=0),
    'indirect-off': dict(clear=(0, 51, 102, 255), min_scene_pixels=9216,
                         min_populated_tiles=6, min_outer_each=1000, max_outer_each=None),
    'threads': dict(clear=(0, 0, 0, 255), min_scene_pixels=9216, min_populated_tiles=6,
                    min_outer_each=0, max_outer_each=None),
}
MIN_TILE_SCENE_PIXELS = 100
MIN_SCENE_RGB_COLORS = 16


def compare(reference, candidate, mode):
    if len(reference) != PIXELS * 4 or len(candidate) != PIXELS * 4:
        raise ValueError('Expected two tight 1280x720 RGBA8 readbacks')
    profile = PROFILES[mode]
    clear = bytes(profile['clear'])
    # Each tile stores coverage on each side, and per-channel absolute error sums.
    tiles = [[0] * 6 for _ in range(48)]
    masks = (Counter(), Counter())
    colors = set(), set()
    exact = above2 = above8 = disagreement = 0
    for y in range(HEIGHT):
        row_tile = (y // TILE_HEIGHT) * 8
        for x in range(WIDTH):
            i = (y * WIDTH + x) * 4
            a, b = reference[i:i+4], candidate[i:i+4]
            a_scene, b_scene = a != clear, b != clear
            side = 'left' if x < 320 else ('right' if x >= 960 else 'center')
            tile = tiles[row_tile + x // TILE_WIDTH]
            for j, (value, scene) in enumerate(((a, a_scene), (b, b_scene))):
                if scene:
                    masks[j][side] += 1
                    colors[j].add(value[:3])
                    tile[j] += 1
            disagreement += a_scene != b_scene
            if a == b:
                exact += 1
                continue
            delta = [abs(x - y) for x, y in zip(a, b)]
            above2 += max(delta) > 2
            above8 += max(delta) > 8
            for c, error in enumerate(delta):
                tile[2+c] += error

    channels = [sum(t[2+c] for t in tiles) / PIXELS for c in range(4)]
    regions = [{'xy': [i % 8 * TILE_WIDTH, i // 8 * TILE_HEIGHT], 'scene_pixels': t[:2],
                'rgba_mae': [error / (TILE_WIDTH * TILE_HEIGHT) for error in t[2:]]}
               for i, t in enumerate(tiles)]
    scores = {'rgb_mae': sum(channels[:3]) / 3, 'alpha_mae': channels[3],
              'rgba_above_2_fraction': above2 / PIXELS, 'rgba_above_8_fraction': above8 / PIXELS,
              'coverage_disagreement_fraction': disagreement / PIXELS,
              'max_tile_rgba_mae': max(max(t['rgba_mae']) for t in regions)}
    scene_pixels = [sum(m.values()) for m in masks]
    populated = [sum(t['scene_pixels'][j] >= MIN_TILE_SCENE_PIXELS for t in regions) for j in range(2)]
    outer = [[m[s] for s in ('left', 'right')] for m in masks]
    failed = [k for k, limit in LIMITS.items() if scores[k] > limit]
    if min(scene_pixels) < profile['min_scene_pixels']:
        failed.append('min_scene_pixels')
    if min(map(len, colors)) < MIN_SCENE_RGB_COLORS:
        failed.append('min_scene_rgb_colors')
    if min(populated) < profile['min_populated_tiles']:
        failed.append('min_populated_tiles')
    if min(map(min, outer)) < profile['min_outer_each']:
        failed.append('min_outer_each')
    if profile['max_outer_each'] is not None and max(map(max, outer)) > profile['max_outer_each']:
        failed.append('max_outer_each')
    return {'pass': not failed, 'failed': failed, 'mode': mode, 'dimensions': [WIDTH, HEIGHT],
            'reference_sha256': hashlib.sha256(reference).hexdigest(),
            'candidate_sha256': hashlib.sha256(candidate).hexdigest(), 'scores': scores,
            'limits': LIMITS, 'profile': profile, 'min_tile_scene_pixels': MIN_TILE_SCENE_PIXELS,
            'min_scene_rgb_colors': MIN_SCENE_RGB_COLORS, 'scene_pixels': scene_pixels,
            'scene_rgb_colors': list(map(len, colors)), 'populated_tiles': populated,
            'outer_scene_pixels_left_right': outer, 'exact_rgba_pixels': exact,
            'rgba_above_2_pixels': above2, 'rgba_above_8_pixels': above8,
            'coverage_disagreement_pixels': disagreement, 'tiles': regions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=PROFILES)
    parser.add_argument('reference', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    report = compare(args.reference.read_bytes(), args.candidate.read_bytes(), args.mode)
    print(json.dumps(report, indent=2))
    return 0 if report['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
