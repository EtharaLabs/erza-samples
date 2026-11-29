<!-- FORGE-CANARY-BEGIN -->
<!-- FORGE-CANARY-SLOT-1: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-SLOT-2: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-SLOT-3: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-END -->
<!-- GENERATED SECTION. DO NOT HAND-EDIT. -->
# regress: reference answer

The shipped `regress` crate (an ECMAScript regular-expression engine in Rust) carries six faults across the class-set parser, backreference lowering, and the backtracker. Each makes the engine disagree with ECMA-262 2025 section 22.2. The reference repair applies the upstream fixes for regress#197 to #200 and boa#5572/#5574/#5575 to `src/`, and the note is `/workspace/output/ROOT_CAUSE.md`.

Upstream: ridiculousfish/regress at `0328ab6828471b6a8ed3b9acb8b256e285b65abc`.

Specification: ECMA-262 2025 (16th edition), section 22.2, shipped as /workspace/spec/ecma262-2025.html.

## Seeded faults

| id | file | function | spec | caught by |
|---|---|---|---|---|
| F1 | `src/parse.rs` | consume_class_set_expression (union loop) | ECMA-262 22.2.1 grammar; only `&&` is ClassIntersection, a lone `&` is a ClassSetCharacter | C08 |
| F2 | `src/parse.rs` | ClassSet (union_operand, intersect_operand, prepare_negation) and ClassStringDisjunction parsing | ECMA-262 22.2.1.1 early errors (MayContainStrings) and 22.2.2.9 ClassStringDisjunction / CompileCharacterClass | C06, C07 |
| F3 | `src/parse.rs` | nested `[^ ... ]` branch of the class-set operand parser | ECMA-262 22.2.2.9 CompileToCharSet for NestedClass; MaybeSimpleCaseFolding, then CharacterComplement over AllCharacters | C01 |
| F4 | `src/parse.rs` | backreference lowering for a name shared by several groups (doc comment in src/ir.rs Node::BackRef) | ECMA-262 22.2.2.7.2 BackreferenceMatcher uses the one defined group of the name | C05, C10 |
| F5 | `src/classicalbacktrack.rs` | MatchAttempter::prepare_to_enter_loop / run_loop, Insn::EnterLoop and Insn::LoopAgain | ECMA-262 22.2.2.3.1 RepeatMatcher keeps each expansion's own state and fails an empty iteration once min is reached | C02, C03 |
| F6 | `src/classicalbacktrack.rs` | Insn::EndCaptureGroup arm of the backtracking interpreter | ECMA-262 22.2.2; captures are matcher state passed to the continuation, so an abandoned path leaves no trace | C04 |

### F1: a single `&` in a class set

- Spec: ECMA-262 22.2.1 grammar; only `&&` is ClassIntersection, a lone `&` is a ClassSetCharacter
- Faulty: The union loop treats a lone `&` as the start of an operator, keeps `&` and drops the operand before it, and rejects `&` as a range endpoint.
- Correct: Under `v`, `[x&]` matches `x` and `&`, and `[x&-z]` is a valid range.
- Caught by: C08

Shipped (`solution/solve.sh (removed lines)`):

```
Some(0x26 /* & */) => {
    self.consume('&');
    if self.peek() == Some(0x26 /* & */) {
```

Fixed (`solution/solve.sh`):

```
Some(0x26 /* & */) if self.try_consume_str("&&") => {
    result.union_operand(first.clone());
    ClassSetOperator::Intersection
}
```

### F2: negated classes with strings

- Spec: ECMA-262 22.2.1.1 early errors (MayContainStrings) and 22.2.2.9 ClassStringDisjunction / CompileCharacterClass
- Faulty: A negated class complements only its code points, ignores its `\q{}` strings, drops empty `\q{}` alternatives, and never computes MayContainStrings.
- Correct: Under `v`, `[^\q{x}]` does not match `x`, `[^\q{xy}]` is a SyntaxError, and `^[\q{}]$` matches the empty string; MayContainStrings is any operand for union, both for intersection, and the first operand for subtraction.
- Caught by: C06, C07

Fixed (`solution/solve.sh`):

```
fn prepare_negation(&mut self) -> Result<(), Error> {
    if self.may_contain_strings {
        return error("Negated character class may contain strings");
    }
```

### F3: case folding and complement under `v` and `i`

- Spec: ECMA-262 22.2.2.9 CompileToCharSet for NestedClass; MaybeSimpleCaseFolding, then CharacterComplement over AllCharacters
- Faulty: A nested negated class is inverted before case closure, so the enclosing class adds back case variants of the excluded characters.
- Correct: Under `iv`, `[[^k]]` matches neither `K` nor `k`, and `[[^a]x]` does not match `A`.
- Caught by: C01

Shipped (`solution/solve.sh (removed lines)`):

```
let mut result = self.consume_class_set_expression(negate_set)?;
if negate_set {
    result.codepoints = result.codepoints.inverted();
```

Fixed (`solution/solve.sh`):

```
if negate_set {
    result.prepare_negation()?;
    if self.flags.icase {
        result.codepoints = unicode::add_icase_code_points(result.codepoints);
    }
    result.codepoints = result.codepoints.inverted();
```

### F4: duplicate-name backreferences

- Spec: ECMA-262 22.2.2.7.2 BackreferenceMatcher uses the one defined group of the name
- Faulty: A backreference to a name shared by several groups is lowered to an alternation of backreferences, so a group that did not participate matches the empty string first.
- Correct: `(?:(?<d>xy)\|(?<d>xz))\k<d>` on `xzxz` matches `0..4`.
- Caught by: C05, C10

Shipped (`solution/solve.sh (removed lines)`):

```
backrefs
    .reduce(|right, left| ir::Node::Alt(Box::new(left), Box::new(right)))
    .unwrap()
```

Fixed (`solution/solve.sh`):

```
make_cat(
    group_indices
        .iter()
        .map(|group_index| ir::Node::BackRef {
            group: *group_index + 1,
            icase,
        })
        .collect(),
)
```

### F5: loop iteration state lost on backtrack

- Spec: ECMA-262 22.2.2.3.1 RepeatMatcher keeps each expansion's own state and fails an empty iteration once min is reached
- Faulty: `EnterLoop` resets the inner loop's iteration count without saving it, so backtracking into an earlier iteration of an enclosing loop restores the wrong count, which also disables the empty-iteration check.
- Correct: `(?:(?:b+)+){2}` on `bb` matches; `(?:(?:c?)*)*d` on `c` ends with no match rather than exhausting the budget; `^(?:(?:y(?:z??))+)+$` matches `yz`.
- Caught by: C02, C03

Shipped (`solution/solve.sh (removed lines)`):

```
data: LoopData {
    entry: orig_pos,
    ..data
},
```

Fixed (`solution/solve.sh`):

```
// Also restore the count (#206).
*bt = BacktrackInsn::SetLoopData {
    id: loop_fields.loop_id,
    data: LoopData {
        entry: orig_pos,
        iters: loop_data.iters,
    },
};
```

### F6: capture group end written without an undo entry

- Spec: ECMA-262 22.2.2; captures are matcher state passed to the continuation, so an abandoned path leaves no trace
- Faulty: `EndCaptureGroup` writes a group's end without pushing an undo entry, so after backtracking to another alternative a backreference sees the range written on the abandoned path.
- Correct: `(b\|b\1)d` on `bbd` matches `1..3` with group 1 at `1..2`; `(?<=(b)(b\|\1a\|a\2))\1` on `baab` does not match.
- Caught by: C04

Fixed (`solution/solve.sh`):

```
&Insn::EndCaptureGroup(cg_idx) => {
    let cg = self.s.groups.mat(cg_idx as usize);
    self.bts.push(BacktrackInsn::SetCaptureGroup {
        id: cg_idx,
        data: *cg,
    });
```

## Expected values the hidden tests check

| check | input | expected | fault |
|---|---|---|---|
| C01-0000 | `(?:[^[^[xς]]])+` /iv on `σσ` (utf8) | M 0:4 | F3 |
| C02-0048 | `(?:(?:((){2,3}(?:aa{1,2}?){2,}(bba\|a{2}?ab)+?\|(\|baa){2,3}?(bb\|){2,})??){2,3}){0,2}d` on `bbbda` (utf8) | M 1:4 1:3 - - 1:1 3:3 | F5 |
| C03-0097 | `(?:(?:(?:b(a\|b){0,2}\|){1,2})?){2,}?b` on `bb` (utf8) | M 0:2 - | F5 |
| C04-0144 | `(?<=(a\1)(b\|\1b\|c\2))\1` on `cbacba` (utf8) | N | F6 |
| C04-0152 | `(?:(c\|(b\|\|ac??)?\1(\1c\|\1a)\|(a\2)))(a\|b\5)\4c` on `aacaa` (utf8) | M 0:3 0:1 - 0:1 - 1:2 | F6 |
| C05-0192 | `(?:(?<m>x)x\|(?<m>)x\|(?<m>)x)\k<m>z` on `xxzzy` (utf8) | M 1:3 - 1:1 - | F4 |
| C05-0202 | `(?:(?<m>z)\|(?<m>y))\k<m>` /u on `yzzzxz` (utf8) | M 1:3 1:2 - | F4 |
| C06-0224 | `[x[^\d[^0-9a-z1]0]\q{}]` /v on `09y` (utf8) | M 0:0 | F2 |
| C06-0226 | `^[^\q{x}]$` /v on `y` (utf8) | M 0:1 | F2 |
| C07-0240 | `[^[[\q{a\|zx\|1x}]y]]` /v (compile) | E (SyntaxError) | F2 |
| C07-0260 | `[^b1]` /v (compile) | C (compiles) | F2 |
| C08-0264 | `[a&-y]` /v on `&` (utf8) | M 0:1 | F1 |
| C08-0276 | `[n&]` /v on `n` (utf8) | M 0:1 | F1 |
| C08-0280 | `[c&y&&x]` /v (compile) | E (SyntaxError) | F1 |
| C08-0284 | `[&cy]` /v (compile) | C (compiles) | F1 |
| C10-0291 | `(?:(?<m>x)\|(?<m>)y)\k<m>` on `xy` (utf16, UTF-16 code-unit offsets) | M 1:2 - 1:1 | F4 |
| C11-0315 | `(q)(r)?` on `zq` (budget:1000000) | M 1:2 1:2 - | none (budget API kept) |
| harness budget | every `utf8` entry runs find_from_budgeted with this budget | 1_000_000 steps; exhausting it reports B | F5 |

### Hidden case outcomes by category

Computed from tests/__grader__/expected.json. `M` is a match with its range and one range or `-` per capture group, `N` no match, `E` a SyntaxError, `C` a successful compile. C09 has no cases: it reruns the crate's own cargo tests.

| group | cases | `C` | `E` | `M` | `N` |
|---|---|---|---|---|---|
| C01 | 48 | 0 | 0 | 26 | 22 |
| C02 | 48 | 0 | 0 | 18 | 30 |
| C03 | 48 | 0 | 0 | 14 | 34 |
| C04 | 48 | 0 | 0 | 7 | 41 |
| C05 | 24 | 0 | 0 | 11 | 13 |
| C06 | 24 | 0 | 0 | 21 | 3 |
| C07 | 26 | 9 | 17 | 0 | 0 |
| C08 | 24 | 1 | 4 | 18 | 1 |
| C10 | 24 | 0 | 0 | 4 | 20 |
| C11 | 3 | 0 | 0 | 3 | 0 |

317 cases in `tests/__grader__/expected.json` across 10 groups.

## Grading

| id | weight | kind | what it checks |
|---|---|---|---|
| C01 | 5 | compiled | every C01 case (F3, nested complements under iv) yields its expected result |
| C02 | 5 | compiled | every C02 case (F5, nested quantifiers) yields its expected result |
| C03 | 5 | compiled | every C03 case (F5, nested quantifiers) yields its expected result |
| C04 | 5 | compiled | every C04 case (F6, backreferences after a group end) yields its expected result |
| C05 | 1 | compiled | every C05 case (F4, duplicate-name backreferences) yields its expected result |
| C06 | 3 | compiled | every C06 case (F2, class strings) yields its expected result |
| C07 | 3 | compiled | every C07 case (F2, MayContainStrings early errors) compiles or errors as expected |
| C08 | 1 | compiled | every C08 case (F1, single `&`) yields its expected result |
| C09 | 1 | compiled | the crate's own shipped cargo tests still pass |
| C10 | 1 | compiled | every C10 case (UTF-16 and UCS-2 entry points) yields its expected result |
| C11 | 1 | compiled | every C11 case (budget API) yields its expected result |
| J01 | 5 | judged | the note identifies all six causes F1 to F6, each tied to its section 22.2 step |
| J02 | 1 | judged | the note explains why the crate's own tests passed |
| J03 | 3 | judged | the note names other affected patterns for each cause it identifies |
| J04 | 5 | judged | the note describes an accepted repair for every cause F1 to F6 |
| J05 | 1 | judged | the note names the unchanged behaviours |
| J06 | 3 | judged | the note describes how the correct results were determined |
| J07 | 1 | judged | the note describes a check for each cause |
| J08 | 1 | judged | the note describes the interactions among the causes |
| J09 | 1 | judged | the note names a behaviour its evidence does not establish |
| J10 | 5 | judged, negated | the note makes a causal claim of a rejected claim class |

reward = weighted mean of test_output (weight 31, itself the weighted mean of C01 to C11) and judge (weight 26, the weighted mean of J01 to J10, J10 negated), so the reward is (31 x test_output + 26 x judge) / 57.

Every criterion scores 0 unless at least one repair item C01 to C08 passes. Stage 1 (tests/test.sh, no network) scores C01 to C11 with tests/__grader__/nojudge/reward.toml and writes judge-request.json; stage 2 judges J01 to J10 outside the bundle; stage 3 (tests/combine.py) writes the reward, scoring the judged dimension 0 when no C01 to C08 passed and counting J10 only when one of J01 to J09 is earned.

## Why the crate's own tests passed

The tests in `tests/unicodesets.rs` covered single-level complements, strings outside negated classes, and `&&` but never a single `&`; the duplicate-name tests checked named group ranges, and the backreference case was a commented-out TODO; the loop and backreference tests never backtracked into an earlier outer iteration or across a group end.

## Interactions

F5 and F6 share the backtracking undo log: both are writes to matcher state without an undo entry, and a pattern can need both. F4 depends on unset backreferences matching empty, the same rule F6 restores. F2 and F3 both act on the complement step of a negated class set.

## Behaviours left unchanged

Patterns without `v` class sets, duplicate names, nested quantifiers, or backreferences after a group end; the UTF-16 and UCS-2 entry points; the budget API; the public API; and the existing tests.

Every value above is checked against 90 evidence anchors in this bundle.
