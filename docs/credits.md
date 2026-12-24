# Credits and licences

## Loghi-studio
MIT, see [LICENSE](../LICENSE). Idea, design and testing: Johan Dijkstra. The code was written by Claude Fable 5.2
(Anthropic), working with him. Thanks to everyone who reported a trial or sent a proposal; the [changes](../CHANGELOG.md)
name them.

## Loghi
[Loghi](https://github.com/knaw-huc/loghi) is made by the KNAW Humanities Cluster. Loghi-studio is not a product of, and not
connected with, the KNAW Humanities Cluster. It holds no code of Loghi and no reading models; it calls the official Docker
images (`loghi/docker.laypa`, `loghi/docker.htr`, `loghi/docker.loghi-tooling`, version 2.3.2) as they are. Their licences:

- [laypa](https://github.com/knaw-huc/laypa): MIT, copyright (c) 2022 Stefan Klut.
- [loghi-htr](https://github.com/knaw-huc/loghi-htr) and [loghi-tooling](https://github.com/knaw-huc/loghi-tooling): MIT,
  copyright (c) 2022 Rutger van Koert; loghi-tooling uses [prima-core-libs](https://github.com/knaw-huc/prima-core-libs)
  (Apache-2.0).
- The laypa image also holds third-party libraries with their own licences, among them
  [ultralytics](https://github.com/ultralytics/ultralytics) (AGPL-3.0) and detectron2 (Apache-2.0). Loghi-studio does not
  change or pass on these images. Whoever builds and shares a changed image, or offers one as a service to others, must follow
  those licences.

## Models
Reading models are fetched separately; each comes with its own licence.

- The Laypa model `baseline2` (Stefan Klut) and the HTR models `republic-recommended-batch-8-2024-06-16`,
  `generic_new_17_2023_05_25_4channel` and `float32-generic-2023-02-15` (Rutger van Koert): MIT, see the `LICENSE` file in the
  folder of each model. Keep that file with the model, also with a model fine-tuned from it.
- The GLOBALISE model of August 2023 (`globalise-2023-08`): R. van Koert, S. Klut and M. Maas, KNAW Humanities Cluster,
  *GLOBALISE Loghi Handwritten Text Recognition Model - August 2023*, doi:[10.34894/HHM4TE](https://doi.org/10.34894/HHM4TE),
  licence [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/). Whoever shares this model, or a model fine-tuned from it,
  must name these makers and this source, link the licence and say what was changed.
- Public training sets have their own terms, for example the GLOBALISE ground truth
  (doi:[10.34894/IQ0YMT](https://doi.org/10.34894/IQ0YMT), CC-BY-SA-4.0). Name the sets a shared model was trained on, with
  their licences.

## Data, pictures and video
- `reading_errors.json` was learned from the index of names of AlleFriezen, fetched through Open Archives.
- The scan in the pictures is from the archive of the VOC at the Nationaal Archief (The Hague, 1.04.02); its text is from the
  GLOBALISE ground truth (doi:[10.34894/IQ0YMT](https://doi.org/10.34894/IQ0YMT), CC-BY-SA-4.0). Because of that text the
  pictures in `docs/screenshots/` are under [CC-BY-SA-4.0](https://creativecommons.org/licenses/by-sa/4.0/), not under the MIT
  licence.
- The [tour on YouTube](https://youtu.be/SSV0_vSq7M4) shows pages of court books of Het Bildt, kept at Tresoar in Leeuwarden
  (archive 13-07). The voice is the maker's own, copied by a computer (ElevenLabs). The video is not under the MIT licence.
- The faint map behind the page is the map of Friesland from the Schotanus atlas of 1718 (Rijksmuseum, RP-P-AO-2-12-1, public
  domain).

## Your own scans
Whether scans may be shared is up to the archive or website they come from. Scans from FamilySearch are for personal use only.
