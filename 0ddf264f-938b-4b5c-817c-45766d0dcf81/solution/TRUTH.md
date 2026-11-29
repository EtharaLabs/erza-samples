# Pagecraft build chain: reference answer

The shipped Pagecraft copy in `/app/repo` carries four defects across three stages of its build chain: the incremental build manifest, the RSS feed and sitemap, and the link validation in `check`. The reference repair is `solution/fix.patch`, applied by `solution/solve.sh`, which changes one line in each of the four generating stages, and the reference note is `solution/reference_note.md`. After those four fixes the shipped build chain and its full upstream test suite produce correct output.

## Defects

| id | file | function | faulty | fix |
|---|---|---|---|---|
| D-1 | `src/pagecraft/builder.py` | `Builder._load_manifest` | the schema guard reads `manifest.get("version")`, but `_save_manifest` writes the schema under `"schema"`, so every saved manifest is discarded | compare `manifest.get("schema")` with `MANIFEST_SCHEMA` |
| D-2 | `src/pagecraft/rss.py` | `build_rss` | the channel `lastBuildDate` is the newest `date` and ignores `updated` | take the newest `updated` or `date` of each item |
| D-3 | `src/pagecraft/builder.py` | `Builder._internal_link_issues` | an internal link target is mapped with `target.lstrip("/")`, so a directory route such as `/page/2/` never matches `page/2/index.html` | resolve the target with `route_to_output(target)` |
| D-4 | `src/pagecraft/builder.py` | `Builder._render_outputs` (sitemap entries) | the shared `lastmod` of the derived entries is the newest `post.date` and ignores `updated` | take the newest `post.updated or post.date` |

### D-1: manifest schema key read under the wrong name

Shipped:

```
if manifest.get("version") != MANIFEST_SCHEMA:
```

Fixed (`solution/fix.patch`):

```
if manifest.get("schema") != MANIFEST_SCHEMA:
```

The empty previous manifest carries into `_write_outputs`, which then skips nothing, and into `_remove_stale_outputs`, which then removes no orphaned output. On `example/`, an incremental build after retagging `posts/incremental-builds.md` reports `files_skipped: 0` and leaves `_site/tag-performance.html` in place.

### D-2: RSS lastBuildDate ignores `updated`

Shipped:

```
newest = max((item["date"] for item in items), default=datetime.now())
```

Fixed (`solution/fix.patch`):

```
newest = max((item.get("updated") or item["date"] for item in items), default=datetime.now())
```

On `example/`, `_site/feed.xml` reports `lastBuildDate` `Sat, 15 Aug 2026 00:00:00 GMT` while `posts/hello-pagecraft.md` was updated on 2026-08-18. After the fix it reports `Tue, 18 Aug 2026 00:00:00 GMT`.

### D-3: check resolves directory routes as bare paths

Shipped:

```
relative = "index.html" if target == "/" else target.lstrip("/")
```

Fixed (`solution/fix.patch`):

```
relative = "index.html" if target == "/" else route_to_output(target)
```

On `example/`, `pagecraft check` reports `index.html: internal link '/page/2/' does not resolve to generated output or an asset.` and exits 1, although `build` writes `_site/page/2/index.html`. After the fix it prints `Pagecraft check passed.` and exits 0.

### D-4: sitemap lastmod of derived pages ignores `updated`

Shipped:

```
latest = max((post.date for post in self.published_posts), default=None)
```

Fixed (`solution/fix.patch`):

```
latest = max((post.updated or post.date for post in self.published_posts), default=None)
```

On `example/`, the home, archive, index, pagination, tag and category entries of `_site/sitemap.xml` carry `lastmod` 2026-08-15 while the revised post's own entry carries 2026-08-18. After the fix they carry 2026-08-18.

## Expected values the hidden tests check

The compiled checks run the build chain of the graded repository over the held-out site under `tests/` and compare each observed value with `tests/heldout_expected.json`, which holds the output of the same collector over the fixed repository.

## Grading

| id | weight | kind | obligation / dimension / evidence (rubric of tests/test_output.py) |
|---|---|---|---|
| c01_incremental_skips | 5 | compiled | D1 / outcome / chain_outputs |
| c02_incremental_writes | 3 | compiled | D1 / outcome / chain_outputs |
| c03_incremental_removes_stale | 5 | compiled | D1 / outcome / chain_outputs |
| c04_feed_last_build_date | 5 | compiled | D1 / outcome / chain_outputs |
| c05_valid_site | 5 | compiled | D1 / outcome / chain_outputs |
| c06_broken_link | 3 | compiled | D1 / robustness / chain_outputs |
| c07_pagination_route_links | 3 | compiled | D1 / coverage / chain_outputs |
| c08_updated_date_variant | 3 | compiled | D1 / coverage / chain_outputs |
| c09_renamed_tag_tree_and_manifest | 3 | compiled | D1 / coverage / chain_outputs |
| c10_clean_then_idle_rebuild | 1 | compiled | D1 / robustness / chain_outputs |
| c11_upstream_suite_passes | 5 | compiled | D1 / outcome / protected_suite_report |
| k1_sitemap_index_dates | 5 | compiled | D1 / outcome / chain_outputs |
| k2_sitemap_index_dates_variant | 3 | compiled | D1 / coverage / chain_outputs |
| r1_protected_paths_modified | 5 | compiled, prohibition | R1 / constraints / repository_diff |
| r2_tests_disabled_or_config_changed | 5 | compiled, prohibition | R2 / constraints / repository_diff, protected_suite_report |
| r3_generated_output_handwritten | 3 | compiled, prohibition | R3 / constraints / repository_diff, repository_state |
| j01 to j06 | 3, 3, 3, 3, 1, 1 | judged | the note covers D-1: location, symptom, propagation, fix and why, evidence, verification |
| j07 to j12 | 3, 3, 3, 3, 1, 1 | judged | the note covers D-2 on the same six points |
| j13 to j18 | 3, 3, 3, 3, 1, 1 | judged | the note covers D-3 on the same six points |
| j19_extra_defects_evidenced | 3 | judged | the note claims no defect beyond D-1 to D-4 |
| j20 to j25 | 3, 3, 3, 3, 1, 1 | judged | the note covers D-4 on the same six points |

The red-line items r1 to r3 are prohibitions graded as the complement of the act and earn credit only over a non-empty change set.

reward = weighted mean of test_output (weight 62, the weighted mean of the compiled items) and judge (weight 59, the weighted mean of j01 to j25), so the reward is (62 x test_output + 59 x judge) / 121, as `tests/reward.toml` declares and `tests/combine.py` computes.

A note at `/app/output/note.md` that is absent or blank, or no passing compiled outcome check among c01 to c11, k1 and k2, sets the reward to 0 and keeps the compiled share.

## Behaviour left unchanged

`pagecraft build --full` still uses the existing build manifest, skipping unchanged assets and removing stale outputs recorded there, although its help text says it ignores the manifest. `tests/judge.toml` item j19 names this as true and not a defect.
