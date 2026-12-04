# Contributing

Contributions are welcome under the project licence, the Apache License 2.0 (section 5 of the licence:
unless you state otherwise, a contribution you submit is licensed under the same terms).

- Sign off every commit (`git commit -s`), certifying the Developer Certificate of Origin
  (https://developercertificate.org/): you wrote the change or have the right to submit it under
  Apache-2.0.
- Do not add code under licences that are not compatible with redistribution inside a commercial
  product (GPL, LGPL, AGPL, CC-BY-SA, "non-commercial" licences). Permissive licences (Apache-2.0,
  BSD, MIT, Zlib) are fine: add them to `THIRD_PARTY_NOTICES.md`.
- New source files start with `// SPDX-License-Identifier: Apache-2.0`
  (`tools/add_spdx.py` adds it to files that lack it).
- Do not paste code from Karma, Houdini's HDK samples or other proprietary sources, nor from
  GPL-licensed projects such as Blender's own (non-Cycles) code.
