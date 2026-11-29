# Root cause

The wrong results come from the Unicode tables and the optimizer. The case-folding table is out of date, so `[[^k]]` under `iv` readmits `K`, and the optimizer rewrites nested quantifiers and backreferences incorrectly. The UTF-8 decoder also mis-splits class-set strings, which breaks `[^\q{x}]`.
