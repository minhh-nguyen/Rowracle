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

## Ideas to try (none measured yet)

- **Tiling:** split each image into overlapping tiles, ask about each, and keep the image if any tile
  says yes. More calls, and possibly more false positives.
- **Cascade:** send only the images with small or distant animals to `gpt-6.1-terra`.
- **Detail setting:** check whether the proxy accepts `detail: "high"` for images.

Sending full size instead of 960 px did not recover these images ([history.md](history.md)).

Measure each idea on all 200 images and report false positives too, not only these three.
