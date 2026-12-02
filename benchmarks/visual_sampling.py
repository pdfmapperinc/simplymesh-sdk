"""Offline analysis of the production silhouette metric on controlled and recorded alpha masks."""
import argparse
import json
import sys
from collections import deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"blender_headless"))
from visual_qa import compare, holes, image_array


def fixture(name, size, supersample):
    coordinates = (np.arange(size*supersample)+.5)/(size*supersample)
    x, y = coordinates[None,:], coordinates[:,None]
    square = (abs(x-.5)<.31) & (abs(y-.5)<.31)
    if name == "geometric_hole":
        before = square
        after = square & ((x-.5)**2 + (y-.5)**2 >= .016**2)
    elif name == "thin_surface":
        before = square & ((abs(x-.5)<.0025) | (abs(y-.5)<.021))
        after = square & ((abs(x-.5013)<.0018) | (abs(y-.5)<.021))
    elif name == "subpixel_silhouette":
        before = square
        after = (abs(x-.5012)<.31) & (abs(y-.5)<.31)
    else:
        before = square
        after = square & ~((y>.79) & (abs(x-.5)<.018))
    return [mask.reshape(size,supersample,size,supersample).mean((1,3)) for mask in (before,after)]


def enclosed(mask, connectivity):
    if connectivity == 4:
        return holes(mask)
    # Pixel connectivity is a diagnostic variable. The production gate uses four neighbors.
    exterior = np.zeros_like(mask)
    padded = np.pad(mask, 1, constant_values=False)
    reached = np.pad(exterior, 1, constant_values=False)
    reached[0,0] = True
    queue = deque([(0,0)])
    while queue:
        y,x = queue.popleft()
        for dy in (-1,0,1):
            for dx in (-1,0,1):
                yy,xx = y+dy,x+dx
                if 0 <= yy < padded.shape[0] and 0 <= xx < padded.shape[1] and not (padded[yy,xx] or reached[yy,xx]):
                    reached[yy,xx] = True
                    queue.append((yy,xx))
    return ~mask & ~reached[1:-1,1:-1]


def sample(before, after):
    size = before.shape[0]
    rows = []
    for threshold in (.25,.40,.50,.60,.75):
        a, b = before >= threshold, after >= threshold
        cells = a & enclosed(b,4)
        yx = np.argwhere(cells)
        area = np.count_nonzero(a)
        union = np.count_nonzero(a|b)
        scaled_floor = 4*(size/256)**2
        rows.append({"threshold":threshold,"iou":float(np.count_nonzero(a&b)/union) if union else None,
                     "reference_pixels":int(area), "lost":int(np.count_nonzero(a&~b)),
                     "new_enclosed_4":int(np.count_nonzero(cells)),
                     "new_enclosed_8":int(np.count_nonzero(a&enclosed(b,8))),
                     "scaled_limit":max(scaled_floor,.0005*area),
                     "hotspots":[{"yx_bottom_left":p.tolist(),"original_alpha":float(before[tuple(p)]),
                                   "candidate_alpha":float(after[tuple(p)])} for p in yx[:24]]})
    a,b = (np.repeat(x[...,None],4,axis=2).astype(np.float32) for x in (before,after))
    production, _ = compare(a,b)
    assert production["new_enclosed_background_pixels"] == rows[2]["new_enclosed_4"]
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--historical",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    cases = {}
    for name in ("geometric_hole","thin_surface","subpixel_silhouette","border_notch"):
        rows = {f"{size}px-{aa}x":sample(*fixture(name,size,aa))
                for size in (128,256,512) for aa in (1,4)}
        for values in rows.values():
            if name == "geometric_hole":
                assert values[2]["new_enclosed_4"] > values[2]["scaled_limit"]
            else:
                assert values[2]["new_enclosed_4"] == 0
        cases[name] = rows
    historical = {view:sample(*(image_array(args.historical/folder/f"{view}.png")[...,3]
                              for folder in ("original","candidate")))
                  for view in ("diagonal","lower-diagonal")}
    assert historical["diagonal"][2]["new_enclosed_4"] == 7
    args.out.write_text(json.dumps({"analytic_fixtures":cases,"historical_fish":historical},indent=2)+"\n")


if __name__ == "__main__":
    main()
