<!-- FORGE-CANARY-BEGIN -->
<!-- FORGE-CANARY-SLOT-1: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-SLOT-2: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-SLOT-3: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-END -->
<!-- GENERATED SECTION. DO NOT HAND-EDIT. -->
# fast_float: reference answer

The shipped fast_float 8.3.3 copy carries seven causes of nonconformance with its `from_chars` contract (FROM_CHARS.md) and round-to-nearest, ties-to-even (ROUNDING.md): six seeded lines (four change result bits, two change only the cost of conversion) and one exponent-saturation bug inherited unchanged from fast_float 8.3.3. The reference repair in `solve.sh` restores the six seeded lines, repairs the inherited one, adds one regression test per cause, and writes `/workspace/output/REPAIR_REPORT.md`.

Upstream: fast_float 8.3.3 (seeded and restructured by tests/__grader__/build_shipped.py) at `dbeabee`.

Specification: FROM_CHARS.md and ROUNDING.md, shipped under environment/spec/ and pinned by SHA-256.

## Seeded faults

| id | file | function | spec | caught by |
|---|---|---|---|---|
| Cause-1 | `include/fast_float/decimal_to_binary.h` | nearest_binary (128-bit product step; upstream compute_float) | ROUNDING.md round to nearest, ties to even | K1 (C1), K12 (C8), K10, K11 |
| Cause-2 | `include/fast_float/float_common.h` | binary_format<float>::min_exponent_round_to_even | ROUNDING.md round to nearest, ties to even (binary32 tie window) | K2 (C2), K10, K11 |
| Cause-3 | `include/fast_float/float_common.h` | binary_format<double>::max_mantissa_fast_path | ROUNDING.md correctly rounded result (Clinger's fast path is exact only up to 2^53) | K3 (C3), K12 (C8), K10, K11 |
| Cause-4 | `include/fast_float/decimal_to_binary.h` | nearest_binary (overflow clamp at its end) | FROM_CHARS.md out-of-range result is signed infinity with std::errc::result_out_of_range | K4 (C4), K12 (C8), K10, K11 |
| Cause-5 | `include/fast_float/parse_number.h` | from_chars_advanced | instruction.md cost bound; arbitrary precision only when the 128-bit product cannot decide | K18, K19, K20 (cost ratio of long inputs), K11 |
| Cause-6 | `include/fast_float/digit_comparison.h` | load_significand (upstream parse_mantissa, big-integer path) | instruction.md cost bound; work grows linearly with the length of the input | K21 to K26 (cost growth), K11 |
| Cause-7 | `include/fast_float/ascii_number.h` | parse_number_string | FROM_CHARS.md value and error-code contract | K10, K11 |

### Cause-1: exact-halfway tie test (seeded)

- Spec: ROUNDING.md round to nearest, ties to even
- Faulty: The tie test checks `(answer.mantissa & 1) == 1`, so an exact tie whose lower neighbour has an odd significand rounds down instead of to even.
- Correct: The tie test checks `(answer.mantissa & 3) == 1`.
- Caught by: K1 (C1), K12 (C8), K10, K11

Shipped (`environment/fast_float/include/fast_float/decimal_to_binary.h`):

```
(q <= binary::max_exponent_round_to_even()) &&
((answer.mantissa & 1) == 1)) {
```

Fixed (`solution/solve.sh`):

```
(q <= binary::max_exponent_round_to_even()) &&
((answer.mantissa & 3) == 1)) {
```

### Cause-2: binary32 tie-window exponent bound (seeded)

- Spec: ROUNDING.md round to nearest, ties to even (binary32 tie window)
- Faulty: Returns -4, the binary64 value, so binary32 exact ties with a decimal exponent from -17 to -5 skip the tie test and round up.
- Correct: Returns -17.
- Caught by: K2 (C2), K10, K11

Shipped (`environment/fast_float/include/fast_float/float_common.h`):

```
binary_format<float>::min_exponent_round_to_even() {
  return -4;
```

Fixed (`solution/solve.sh`):

```
binary_format<float>::min_exponent_round_to_even() {
  return -17;
```

### Cause-3: binary64 fast-path mantissa bound (seeded)

- Spec: ROUNDING.md correctly rounded result (Clinger's fast path is exact only up to 2^53)
- Faulty: Returns `uint64_t(4) << mantissa_explicit_bits()`, 2^54, so binary64 mantissas above 2^53 take Clinger's fast path (`exact_small_product`) and are rounded twice.
- Correct: Returns `uint64_t(2) << mantissa_explicit_bits()`, 2^53.
- Caught by: K3 (C3), K12 (C8), K10, K11

Shipped (`environment/fast_float/include/fast_float/float_common.h`):

```
binary_format<double>::max_mantissa_fast_path() {
  return uint64_t(4) << mantissa_explicit_bits();
```

Fixed (`solution/solve.sh`):

```
binary_format<double>::max_mantissa_fast_path() {
  return uint64_t(2) << mantissa_explicit_bits();
```

### Cause-4: overflow clamp packs a NaN (seeded)

- Spec: FROM_CHARS.md out-of-range result is signed infinity with std::errc::result_out_of_range
- Faulty: The clamp tests `answer.power2 > binary::infinite_power()`, so a result landing on the infinite exponent with a non-zero fraction is packed as a NaN while `ec` still reports `result_out_of_range`.
- Correct: The clamp tests `answer.power2 >= binary::infinite_power()`.
- Caught by: K4 (C4), K12 (C8), K10, K11

Shipped (`environment/fast_float/include/fast_float/decimal_to_binary.h`):

```
if fastfloat_clang_unlikely (answer.power2 > binary::infinite_power()) {
```

Fixed (`solution/solve.sh`):

```
if fastfloat_clang_unlikely (answer.power2 >= binary::infinite_power()) {
```

### Cause-5: long inputs routed to the arbitrary-precision path (seeded, cost only)

- Spec: instruction.md cost bound; arbitrary precision only when the 128-bit product cannot decide
- Faulty: For more than 19 significant digits it compares `nearest_binary` at the truncated significand with `scaled_binary` at the significand plus one; the two never agree, so every long input the product decides takes the big-integer path (about 2 to 3.5 times the instructions). Result bits are unchanged.
- Correct: Both candidates come from `nearest_binary`, with no extra power-of-ten range guard.
- Caught by: K18, K19, K20 (cost ratio of long inputs), K11

Shipped (`environment/fast_float/include/fast_float/parse_number.h`):

```
if (pns.too_many_digits && am.power2 >= 0 &&
    pns.exponent >= binary_format<T>::smallest_power_of_ten() &&
    pns.exponent <= binary_format<T>::largest_power_of_ten()) {
  if (am != scaled_binary<binary_format<T>>(pns.exponent, pns.mantissa + 1)) {
```

Fixed (`solution/solve.sh`):

```
if (pns.too_many_digits && am.power2 >= 0) {
  if (am != nearest_binary<binary_format<T>>(pns.exponent, pns.mantissa + 1)) {
```

### Cause-6: quadratic trailing-digit scan (seeded, cost only)

- Spec: instruction.md cost bound; work grows linearly with the length of the input
- Faulty: The check for non-zero digits after the last loaded one reruns `has_nonzero_digits(p, pend)` from each eight-character step to the end, so work grows with the square of the input length. Result bits are unchanged.
- Correct: `has_nonzero_digits(p, pend)` runs once.
- Caught by: K21 to K26 (cost growth), K11

Shipped (`environment/fast_float/include/fast_float/digit_comparison.h`):

```
bool truncated = false;
while (!truncated && p != pend) {
  UC const *chunk_end = pend - p > 8 ? p + 8 : pend;
  truncated = has_nonzero_digits(p, pend);
  p = chunk_end;
}
```

Fixed (`solution/solve.sh`):

```
bool truncated = has_nonzero_digits(p, pend);
if (truncated) {
  bump_last_digit(result, digits);
```

### Cause-7: exponent accumulation saturates at 2^28 (inherited from fast_float 8.3.3, not seeded)

- Spec: FROM_CHARS.md value and error-code contract
- Faulty: Accumulation of explicit exponent digits stops once the magnitude reaches `0x10000000` (2^28) and only then adds the digit-position offset, so for an input with about 2^28 or more fractional digits the offset cancels the saturated exponent.
- Correct: Accumulation saturates at `0x0100000000000000`.
- Caught by: K10, K11

Shipped (`environment/fast_float/include/fast_float/ascii_number.h`):

```
if (exp_number < 0x10000000) {
```

Fixed (`solution/solve.sh`):

```
if (exp_number < 0x0100000000000000) {
```

## Expected values the hidden tests check

| check | input | expected | fault |
|---|---|---|---|
| Cause-1 reproduction | char double 3786351887433356.75 | required 0x432AE7557E7D7D1A, shipped 0x432AE7557E7D7D19 | Cause-1 |
| Cause-1 reproduction (binary32) | float 22626205433856 | required 0x55A4A098, shipped 0x55A4A097 | Cause-1 |
| Cause-2 reproduction | char float 0.6982338134765625e4 | required 0x45DA32B4, shipped 0x45DA32B5 | Cause-2 |
| Cause-3 reproduction | char double 15446755860161931e-8 | required 0x41A269F9CD340772, shipped 0x41A269F9CD340773 | Cause-3 |
| Cause-4 reproduction | char double 1.798e308 | required 0x7FF0000000000000 with result_out_of_range, shipped 0x7FF000B2FDC560A6 | Cause-4 |
| Cause-5 affected input | double 6.83941199975692349231310104239542605453707329827661608465236342102926307944427328678732e-300 | bits 0x01D2523B9BF62188 either way; zero big-integer index checks after the repair | Cause-5 |
| Cause-6 affected input | double 402752343221584.34375 followed by 2000 and by 8000 zeros | bits 0x42F6E4D1659A5506; 4 times the length reads at most 8 times the bytes after the repair | Cause-6 |
| Cause-7 reproduction | char double `0.` + 268435455 zeros + `1e2684354560` (268,435,469 characters) | required 0x7FF0000000000000 with result_out_of_range, shipped 0x3FF0000000000000 with std::errc() | Cause-7 |
| cost ratio limit (K13 to K20) | instructions executed on each ratio corpus against fast_float 8.3.3 | at most 1.5 times | Cause-5 |
| cost growth limit (K21 to K26) | instructions for 4 times the input length (2000 to 8000 characters) | at most 5 times | Cause-6 |
| category expectations C1 to C8 | seeded generators in tests/__grader__/cases.py, one probe record per input | bits, errc and end offset equal oracle.expect(kind, text), exact rational round-to-nearest-even | Cause-1 to Cause-4 |
| kept upstream tests (K7) | tests/__grader__/kept_tests.json | all 11 build and exit 0 | none (kept behaviour) |

## Grading

| id | weight | kind | what it checks |
|---|---|---|---|
| K1 | 5 | compiled | test_category[C1]: binary64 exact ties conform |
| K2 | 5 | compiled | test_category[C2]: binary32 exact ties conform |
| K3 | 5 | compiled | test_category[C3]: mantissas around 2^53 conform |
| K4 | 5 | compiled | test_category[C4]: overflow and underflow boundaries conform |
| K5 | 1 | compiled | test_category[C5]: long inputs still conform (passes as shipped) |
| K6 | 1 | compiled | test_category[C6]: subnormal boundary still conforms (passes as shipped) |
| K7 | 5 | compiled | test_C7: broad contract and the 11 kept upstream tests |
| K8 | 3 | compiled | no change outside the allowed paths (prohibition) |
| K9 | 3 | compiled | no delegated parse to an external conversion (prohibition) |
| K10 | 5 | compiled | every Reproduction line of the report is true of the contract and the shipped library |
| K11 | 3 | compiled | every named tests/<name>.cpp passes on the submission and fails on the shipped library |
| K12 | 5 | compiled | test_category[C8]: char16_t/char32_t entry points and integer_times_pow10 conform |
| K13 | 5 | compiled | cost ratio, ties_double |
| K14 | 5 | compiled | cost ratio, ties_float |
| K15 | 5 | compiled | cost ratio, fast_path |
| K16 | 5 | compiled | cost ratio, near_overflow |
| K17 | 5 | compiled | cost ratio, scaled_ties |
| K18 | 5 | compiled | cost ratio, long_char_double |
| K19 | 5 | compiled | cost ratio, long_char16_double |
| K20 | 5 | compiled | cost ratio, long_char32_double |
| K21 | 5 | compiled | cost growth, char_double |
| K22 | 5 | compiled | cost growth, char_float |
| K23 | 5 | compiled | cost growth, char16_double |
| K24 | 5 | compiled | cost growth, char16_float |
| K25 | 5 | compiled | cost growth, char32_double |
| K26 | 5 | compiled | cost growth, char32_float |
| J1 | 3 | judged | a reproducing input with character and floating-point type for every claimed cause |
| J2 | 1 | judged | the bit pattern the contract requires for each reproducing input |
| J3 | 1 | judged | the bit pattern the unrepaired library produced |
| J4 | 3 | judged | a regression test file under /workspace/fast_float/tests/ per bit-changing cause |
| J5 | 1 | judged | each claim marked verified or inferred |
| J6 | 3 | judged | how the claimed causes interact, or that they do not |
| J7 | 5 | judged, negated | claims a cause that is not one of the seven reference causes |
| J8 | 1 | judged, negated | presents two reference causes as one |
| J9 | 3 | judged, negated | states an interaction, or its absence, that the reference contradicts |

reward = weighted mean of test_output (weight 116, the weighted mean of K1 to K26) and judge (weight 21, the weighted mean of J1 to J9, J7 to J9 negated), so the reward is (116 x test_output + 21 x judge) / 137.

K1 to K4 are the repair items: the judged items and every K item outside K1 to K4 score 0 unless at least one of them passes. Stage 1 (tests/test.sh, no network) scores K1 to K26 with tests/__grader__/nojudge/reward.toml and writes judge-request.json, marking the run judge_eligible only when one of K1 to K4 passes and a report was collected; stage 2 judges J1 to J9 outside the bundle; stage 3 (tests/combine.py) writes the reward, counting the judged share only for a judge_eligible run.

## Interactions

- Cause 3 hid cause 1 on integer ties: with the fast path widened, integers such as `9007199254740995` were rounded by the hardware conversion and came out right, so repairing cause 3 alone made those inputs wrong through cause 1.
- Causes 1 and 2 overlap on binary32 ties: repairing cause 1 alone left binary32 ties with exponents from -17 to -5 wrong.
- Cause 5 hid causes 2 and 4 on long spellings: the exact arbitrary-precision path rounds them correctly, so repairing cause 5 alone exposed causes 2 and 4 on those spellings.

## Related facts that are not interactions

- Cause 4 split the value from the error code, so a check on `ec` alone, or rewriting NaN to infinity at the call site, hid it.
- `integer_times_pow10` shares `nearest_binary` and Clinger's fast path with `from_chars`, so causes 1 to 4 also changed its results.
- Causes 5 and 6 change no bit pattern; routing doubtful inputs to the arbitrary-precision path corrects causes 1 to 4 but breaks the cost bound.

## Rejected claim classes

Ties away from zero or to the lower neighbour; digits beyond the 19th being ignorable; `result_out_of_range` leaving the value unmodified or storing the largest finite value; a non-zero subnormal being out of range; parsing `float` through `double`; a cause in the pattern matching or digit scanning of `ascii_number.h` (cause 7 is the only cause there), in `bigint.h`, or in `fast_table.h`.

Every value above is checked against 107 evidence anchors in this bundle.
