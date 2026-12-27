# Animals Q1: the three images missed in every run

The model answered "no zebra" for these three images in all 3 runs of 2026-12-27
([results.md](results.md)). Their label is `IMPALA, ZEBRA`. The prompt was
`Does this image contain a zebra? {ImagePath:image}`, with images downscaled to at most 960 px.

All three are 1280 x 720 frames from the same camera, a few minutes apart. The animals are on the far
edge of the field, roughly 15 to 20 px tall in the original and smaller after downscaling.

The full images are read from the local SemBench data, which is not in git, so they show only on a
machine that has the data. The crops (region x 820-1240, y 370-460, enlarged 3x) are stored in `images/`.

## 2021-12-23-17-28-33.jpg (Kisumu / Station_A)

Path: `SemBench/files/animals/data/sf_200/DSAIL-Porini Annotated camera trap images of wildlife species from a conservancy in Kenya/RaspberryPi_images/29th-deployment/2021-12-23-17-28-33.jpg`

![2021-12-23-17-28-33.jpg](<../../SemBench/files/animals/data/sf_200/DSAIL-Porini Annotated camera trap images of wildlife species from a conservancy in Kenya/RaspberryPi_images/29th-deployment/2021-12-23-17-28-33.jpg>)

Crop around the animals:

![crop of 2021-12-23-17-28-33.jpg](images/2021-12-23-17-28-33-crop.jpg)

The rightmost animal in the crop shows stripes. This is the easiest of the three.

## 2021-12-23-17-30-30.jpg (Eldoret / Station_A)

Path: `SemBench/files/animals/data/sf_200/DSAIL-Porini Annotated camera trap images of wildlife species from a conservancy in Kenya/RaspberryPi_images/29th-deployment/2021-12-23-17-30-30.jpg`

![2021-12-23-17-30-30.jpg](<../../SemBench/files/animals/data/sf_200/DSAIL-Porini Annotated camera trap images of wildlife species from a conservancy in Kenya/RaspberryPi_images/29th-deployment/2021-12-23-17-30-30.jpg>)

Crop around the animals:

![crop of 2021-12-23-17-30-30.jpg](images/2021-12-23-17-30-30-crop.jpg)

No animal in the crop shows stripes that can be told apart by eye.

## 2021-12-23-17-31-31.jpg (Eldoret / Station_C)

Path: `SemBench/files/animals/data/sf_200/DSAIL-Porini Annotated camera trap images of wildlife species from a conservancy in Kenya/RaspberryPi_images/29th-deployment/2021-12-23-17-31-31.jpg`

![2021-12-23-17-31-31.jpg](<../../SemBench/files/animals/data/sf_200/DSAIL-Porini Annotated camera trap images of wildlife species from a conservancy in Kenya/RaspberryPi_images/29th-deployment/2021-12-23-17-31-31.jpg>)

Crop around the animals:

![crop of 2021-12-23-17-31-31.jpg](images/2021-12-23-17-31-31-crop.jpg)

No animal in the crop shows stripes that can be told apart by eye.

## Effect on Animals Q10

The misses at `Eldoret/Station_A` and `Kisumu/Station_A`, the two gold stations, lower their zebra counts.
This, with false positives at Mombasa, makes Q10 return the wrong station.

## Probe: can a model see the zebras on an enlarged crop? (2026-12-27)

One real request per image and model, same prompt as Q1. The inputs are the three crops above
(enlarged 3x, then downscaled to 960 px wide by the engine) and two control crops of the same region
from `IMPALA`-only frames (`17-26-07`, `17-37-03`).

| Image                | `gpt-6-luna` | `gpt-6.1-terra` |
| -------------------- | ------------ | --------------- |
| `17-28-33` (zebra)   | no           | **yes**         |
| `17-30-30` (zebra)   | no           | no              |
| `17-31-31` (zebra)   | no           | no              |
| `17-26-07` (control) | no           | no              |
| `17-37-03` (control) | no           | no              |

Cost: $0.0002 (`luna`), $0.0024 (`terra`). This is one run at temperature 1.

A crop is far more zoomed than a tile of a 2x2 grid, so this is close to the best case for tiling.
`luna` sees none of the three, so tiling with `luna` is not worth building. `terra` with tiles could
at most be expected to recover the easiest image, at several calls per image and a higher price
(estimate). Tiling is dropped.

## Probe: tight crops around each animal (2026-12-27)

Boxes were drawn by hand around all 23 animals in the three missed images and the two controls, padded by
6 px, upscaled so that the longest side is 512 px, and asked about with the Q1 prompt. One run.

All 23 crops, named `<time>_<animal number, left to right>` (the first three images are the zebra images,
`17-26-07` and `17-37-03` are the controls). `17-28-33_7` is the only one `terra` called a zebra.

![the 23 tight crops](images/tight-crops-sheet.jpg)

| Model           | Animals called zebra (of 23)        | Cost (USD) |
| --------------- | ----------------------------------- | ---------: |
| `gpt-6-luna`    | none                                |     0.0012 |
| `gpt-6.1-terra` | 1: the striped animal in `17-28-33` |     0.0102 |

- This is the best case for tiling: a real plan does not know where the animals are. `luna` still sees no
  zebra, so grid tiling with `luna` cannot help.
- `terra` finds the same single image as with the wider crop, with no false positive on the other 22 crops.
  `17-30-30` and `17-31-31` stay invisible to both.
- For Q10 (counts of the last logged run): finding `17-30-30` alone would make `Eldoret/Station_A` win, but
  neither model can. Finding `17-28-33` helps only if the 4 false positives are also removed; then
  `Kisumu/Station_A` wins alone. That needs a `terra` grid over all 200 images plus a re-check of the
  positives; neither was measured, and the grid would cost far more than the query does now.

## Probe: SpeciesNet, a camera-trap model (2026-12-27)

[SpeciesNet](https://github.com/google/cameratrapai) (`speciesnet` 5.0.7, default model, MegaDetector
plus species classifier) run locally on the three zebra images and the controls `17-26-07` and
`17-37-03`, with `--country KEN`. One run, no API calls.

- **The detector finds the small animals.** Every image got several `animal` boxes; in the three zebra
  images the best ones had a confidence of 0.54 to 0.65.
- **The classifier never says zebra.** 29 boxes got a species classification, and zebra was in neither of
  the two raw labels of any of them. The labels were mainly `blank`, `impala` and `domestic cattle`
  (also `bird`, `elk`). The country filter does not change the raw labels.
- Not run on the other 195 images, since it found none of the three.
- `speciesnet` needs Python below 3.15, so it cannot be installed in this project's environment.
  In a Docker image it would need its own environment.

## Ideas to try (not measured, except as noted above)

- **Tiling:** split each image into overlapping tiles, ask about each, and keep the image if any tile
  says yes. More calls, and possibly more false positives.
- **Cascade:** send only the images with small or distant animals to `gpt-6.1-terra`.
- **Detail setting: tried, no effect.** The proxy accepts `detail: "high"`, but on the three images above and
  the two controls (`luna`, one run, 960 px) the prompt tokens (675 per image) and all five answers (False)
  were the same as without it. So either `high` is already the default or the proxy drops the field.

Sending full size instead of 960 px did not recover these images ([history.md](history.md)).

Measure each idea on all 200 images and report false positives too, not only these three.
