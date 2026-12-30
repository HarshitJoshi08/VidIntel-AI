# Third-party notices

The [VidIntel AI license](LICENSE) covers the project's original work.
Dependencies, pretrained weights, container contents and example images
have separate terms. This guide identifies key upstream sources. Before
shipping a bundle, inventory the exact files included and preserve the
licenses and notices required by those versions, including transitive
dependencies and generated frontend bundles.

## Model and inference

[OpenAI CLIP](https://github.com/openai/CLIP/tree/d05afc436d78f1c48dc0dbf8e5980a9d471f35f6)
is installed from the commit in [requirements-clip.txt](backend/requirements-clip.txt).
Its [source license](https://github.com/openai/CLIP/blob/d05afc436d78f1c48dc0dbf8e5980a9d471f35f6/LICENSE)
is MIT, copyright 2021 OpenAI. The upstream notice is reproduced below.

The [loader](https://github.com/openai/CLIP/blob/d05afc436d78f1c48dc0dbf8e5980a9d471f35f6/clip/clip.py)
fetches the ViT-B/32 checkpoint separately. This repository does not
distribute the weights. Review the [model card](https://github.com/openai/CLIP/blob/d05afc436d78f1c48dc0dbf8e5980a9d471f35f6/model-card.md)
and verify redistribution terms before sharing weights. The source
notice alone does not establish separate rights to model artifacts.

The [Windows GPU pins](backend/requirements-gpu.txt) select
[PyTorch](https://github.com/pytorch/pytorch/blob/v2.11.0/LICENSE)
and [torchvision](https://github.com/pytorch/vision/blob/v0.26.0/LICENSE).
Review the notices in the installed wheels and the applicable
[NVIDIA CUDA terms](https://docs.nvidia.com/cuda/eula/index.html)
before redistributing GPU runtime components.

## Services and application dependencies

- [FFmpeg and FFprobe](https://ffmpeg.org/legal.html) run as external
  tools. Licensing depends on build options and linked libraries.
  The evaluation generator uses libx264. Check the exact build before
  distributing any binaries.
- [PostgreSQL](https://www.postgresql.org/about/licence/) and
  [Qdrant](https://github.com/qdrant/qdrant/blob/v1.15.5/LICENSE)
  run from images listed in [Compose](docker-compose.yml). Base images
  and additional packages have their own notices.
- [Backend dependencies](backend/requirements.txt) include FastAPI,
  SQLAlchemy, Alembic, psycopg, OpenCV and the Qdrant client.
  See the [Windows base lock](backend/windows-base.lock) and
  [GPU constraints](backend/windows-gpu.lock) for versions.
- The [frontend lockfile](frontend/package-lock.json) records MIT for
  React, React DOM, Vite, the React plugin and React type packages,
  Apache-2.0 for TypeScript and MIT OR Apache-2.0 for Biome.

## Evaluation images

The [clip generator](scripts/make_eval_clips.py) uses examples from
[scikit-image 0.24.0](https://github.com/scikit-image/scikit-image/blob/v0.24.0/skimage/data/_fetchers.py).
Its data documentation identifies the following sources and terms.

| Images | Credit | Terms |
|---|---|---|
| Brick, grass, gravel | Texture sources linked in the upstream data documentation | CC0 |
| Camera | Lav Varshney | CC0 |
| Horse | Andreas Preuss | CC0 |
| Chelsea | Stefan van der Walt | CC0 |
| Coffee | Rachel Michetti | CC0 |
| Rocket | SpaceX | Public domain |
| Astronaut | NASA | Public domain |

See the [evaluation protocol](evaluation/README.md#clip-sources-and-regeneration)
for regeneration instructions. These credits apply to the named examples.
Use only videos and screenshots you have permission to share.

## OpenAI CLIP source notice

```text
MIT License

Copyright (c) 2021 OpenAI

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
