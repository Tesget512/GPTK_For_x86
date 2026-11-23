#!/usr/bin/env python3
"""Compare tight RGBA8 readbacks from the pinned 1280x720 DynamicIndexing scene."""
import argparse
import hashlib
import json
from pathlib import Path

WIDTH, HEIGHT = 1280, 720
CLEAR = (0, 51, 102, 255)


def compare(reference, candidate):
    total = WIDTH * HEIGHT
    if len(reference) != total * 4 or len(candidate) != total * 4:
        raise ValueError('Expected two 1280x720 RGBA8 readbacks')
    # Spatial evidence: a fixed 8x6 grid, with RGB means of scene pixels per tile.
    tiles = [[0] * 8 for _ in range(48)]
    clear = bytes(CLEAR)
    ref_visible = cand_visible = mask_diff = rgb_error = above_2 = above_8 = alpha_diff = 0
    matches = 0
    for i in range(total):
        off = i * 4
        a, b = reference[off:off + 4], candidate[off:off + 4]
        va, vb = a != clear, b != clear
        ref_visible += va
        cand_visible += vb
        mask_diff += va != vb
        errors = [abs(a[k] - b[k]) for k in range(3)]
        rgb_error += sum(errors)
        above_2 += max(errors) > 2
        above_8 += max(errors) > 8
        alpha_diff += a[3] != 255 or b[3] != 255
        matches += a == b
        tile = tiles[(i // WIDTH) // 120 * 8 + (i % WIDTH) // 160]
        if va:
            tile[0] += 1
            for k in range(3):
                tile[1 + k] += a[k]
        if vb:
            tile[4] += 1
            for k in range(3):
                tile[5 + k] += b[k]
    regions = []
    for idx, t in enumerate(tiles):
        if t[0] < 1000:
            continue
        a = [t[1 + k] / t[0] for k in range(3)]
        b = [t[5 + k] / t[4] for k in range(3)] if t[4] else [0., 0., 0.]
        regions.append({'xywh': [idx % 8 * 160, idx // 8 * 120, 160, 120],
                        'scene_pixels': [t[0], t[4]], 'ref_rgb_mean': a, 'test_rgb_mean': b,
                        'max_mean_error': max(abs(x - y) for x, y in zip(a, b))})
    contrast = max((max(abs(x - y) for x, y in zip(a['ref_rgb_mean'], b['ref_rgb_mean']))
                    for a in regions for b in regions), default=0.)
    limits = {'rgb_mean_absolute_error': 0.75, 'above_2_fraction': 0.01, 'above_8_fraction': 0.005,
              'clear_mask_diff_fraction': 0.0025, 'max_tile_mean_error': 3., 'min_tiles': 4,
              'min_ref_tile_rgb_contrast': 12., 'min_scene_fraction': 0.10}
    scores = {'rgb_mean_absolute_error': rgb_error / (3 * total), 'above_2_fraction': above_2 / total,
              'above_8_fraction': above_8 / total, 'clear_mask_diff_fraction': mask_diff / total,
              'max_tile_mean_error': max((v['max_mean_error'] for v in regions), default=None)}
    ok = (len(regions) >= limits['min_tiles'] and contrast >= limits['min_ref_tile_rgb_contrast']
          and min(ref_visible, cand_visible) >= limits['min_scene_fraction'] * total
          and alpha_diff == 0 and all(v is not None and v <= limits[k] for k, v in scores.items()))
    return {'pass': ok, 'dimensions': [WIDTH, HEIGHT], 'clear_rgba': CLEAR,
            'reference_sha256': hashlib.sha256(reference).hexdigest(),
            'candidate_sha256': hashlib.sha256(candidate).hexdigest(),
            'scene_pixels': [ref_visible, cand_visible], 'exact_pixel_matches': matches,
            'invalid_alpha_pixels': alpha_diff, 'scores': scores, 'criteria': limits,
            'ref_tile_rgb_contrast': contrast, 'tiles': regions}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('reference', type=Path)
    p.add_argument('candidate', type=Path)
    args = p.parse_args()
    report = compare(args.reference.read_bytes(), args.candidate.read_bytes())
    print(json.dumps(report, indent=2))
    return 0 if report['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
