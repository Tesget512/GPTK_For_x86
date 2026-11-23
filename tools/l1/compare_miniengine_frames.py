#!/usr/bin/env python3
"""Check two SDR ModelViewer frame-32 captures before comparing their RGB10 pixels."""
import argparse
from array import array
import hashlib
import json
from pathlib import Path
import re
import sys

WIDTH, HEIGHT, FRAME = 1920, 1080, 32
LIMITS = {'rgb_mae_10bit': 4.0, 'pixels_over_32_fraction': .02, 'max_tile_rgb_mean_error': 12.0,
          'min_spatial_contrast': 48.0, 'min_non_dark_fraction': .25}


def read_capture(path):
    if (path / 'exit.txt').read_text().strip() != '0' or (path / 'l1-mini-error.txt').exists():
        raise ValueError(f'unsuccessful observer: {path}')
    meta = re.fullmatch(r'frame=32 width=1920 height=1080 row_pitch=(\d+) format=R10G10B10A2_UNORM color=SDR',
                        (path / 'l1-mini-frame.txt').read_text().strip())
    if not meta or int(meta[1]) < WIDTH * 4 or int(meta[1]) % 256:
        raise ValueError(f'bad capture metadata: {path}')
    present = (path / 'l1-mini-present.txt').read_text().splitlines()
    if present != [f'frame={i} hr=0x00000000' for i in range(FRAME + 1)]:
        raise ValueError(f'missing or unsuccessful Present: {path}')
    raw = (path / 'l1-mini-frame.bin').read_bytes()
    if len(raw) != WIDTH * HEIGHT * 4:
        raise ValueError(f'invalid capture length: {path}')
    words = array('I', raw)
    if words.itemsize != 4:
        raise ValueError('expected 32-bit unsigned array')
    if sys.byteorder != 'little':
        words.byteswap()
    return raw, words


def compare(left, right):
    raw_a, a = left
    raw_b, b = right
    tile_w, tile_h = WIDTH // 8, HEIGHT // 6
    tiles = [[0] * 6 for _ in range(48)]
    mask = 0x3fffffff
    rgb_a, rgb_b = array('I'), array('I')
    rgb_error = over = exact = diff_alpha = bright_a = bright_b = 0
    for y in range(HEIGHT):
        start = y * WIDTH
        row_tile = (y // tile_h) * 8
        for x, (pa, pb) in enumerate(zip(a[start:start + WIDTH], b[start:start + WIDTH])):
            ma, mb = pa & mask, pb & mask
            rgb_a.append(ma)
            rgb_b.append(mb)
            exact += ma == mb
            diff_alpha += (pa >> 30) != (pb >> 30)
            ra, ga, ba = ma & 1023, (ma >> 10) & 1023, ma >> 20
            rb, gb, bb = mb & 1023, (mb >> 10) & 1023, mb >> 20
            bright_a += max(ra, ga, ba) > 16
            bright_b += max(rb, gb, bb) > 16
            dr, dg, db = abs(ra-rb), abs(ga-gb), abs(ba-bb)
            rgb_error += dr + dg + db
            over += max(dr, dg, db) > 32
            tile = tiles[row_tile + x // tile_w]
            tile[0] += ra
            tile[1] += ga
            tile[2] += ba
            tile[3] += rb
            tile[4] += gb
            tile[5] += bb
    means = [[v / (tile_w * tile_h) for v in tile] for tile in tiles]
    contrast = [max(max(t[k] for t in means) - min(t[k] for t in means) for k in span)
                for span in (range(3), range(3, 6))]
    total = WIDTH * HEIGHT
    scores = {'rgb_mae_10bit': rgb_error / (3 * total), 'pixels_over_32_fraction': over / total,
              'max_tile_rgb_mean_error': max(abs(t[k]-t[k+3]) for t in means for k in range(3)),
              'min_spatial_contrast': min(contrast), 'min_non_dark_fraction': min(bright_a, bright_b) / total}
    ok = all((scores[k] >= v if k.startswith('min_') else scores[k] <= v) for k, v in LIMITS.items())
    if sys.byteorder != 'little':
        rgb_a.byteswap()
        rgb_b.byteswap()
    return {'pass': ok, 'frame': FRAME, 'dimensions': [WIDTH, HEIGHT], 'format': 'R10G10B10A2_UNORM',
            'raw_sha256': [hashlib.sha256(r).hexdigest() for r in (raw_a, raw_b)],
            'rgb10_masked_sha256': [hashlib.sha256(d).hexdigest() for d in (rgb_a, rgb_b)],
            'equal_rgb_pixels': exact, 'alpha_different_pixels': diff_alpha, 'non_dark_pixels': [bright_a, bright_b],
            'tile_rgb_means': means, 'scores': scores, 'limits': LIMITS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = compare(read_capture(args.reference), read_capture(args.candidate))
    with args.output.open('x') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
    print(json.dumps({k: result[k] for k in ('pass', 'equal_rgb_pixels', 'scores')}))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
