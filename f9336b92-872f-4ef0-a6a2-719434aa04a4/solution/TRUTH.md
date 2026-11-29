<!-- FORGE-CANARY-BEGIN -->
<!-- FORGE-CANARY-SLOT-1: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-SLOT-2: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-SLOT-3: 0000000000000000000000000000000000000000000000000000000000000000 -->
<!-- FORGE-CANARY-END -->
<!-- GENERATED SECTION. DO NOT HAND-EDIT. -->
# python-dateutil rrule: reference answer

The shipped python-dateutil 4.0.0 copy has six causes that make `dateutil.rrule` disagree with RFC 5545 sections 3.3.5, 3.3.10 and 3.8.5.3, all in `src/dateutil/rrule.py`. The shipped tree is upstream a78cbd81 with the patch series `00-strip R1 R2 R3 R5 R6 R7 P1 P2 P3 P4` applied: R7 adds a BYMONTHDAY range check that still admits 0, P1 to P4 seed four causes, and the BYDAY intersection is upstream behaviour no patch touches. `solve.sh` writes the repaired `rrule.py`, one regression test per cause in `tests/test_rrule_rfc5545.py`, and the note `/workspace/output/NOTES.md`.

Upstream: dateutil/dateutil (python-dateutil 4.0.0) at `a78cbd81d5d03b5f126eb36edb92bca78972c804`.

Specification: RFC 5545 sections 3.3.5 (DATE-TIME), 3.3.10 (RECUR and the BYxxx table) and 3.8.5.3 (RRULE).

## Seeded faults

| id | file | function | spec | caught by |
|---|---|---|---|---|
| C-B1 | `src/dateutil/rrule.py` | rrule.__init__ (bymonthday range check) | RFC 5545 3.3.10, BYMONTHDAY is 1 to 31 or -31 to -1 | C01 (K1), C07 |
| C-B2 | `src/dateutil/rrule.py` | rrule._iter (day filter) | RFC 5545 3.3.10, each BYDAY value selects days on its own, so the set is the union | C02 (K2), C07 |
| C-P1 | `src/dateutil/rrule.py` | _iterinfo.rebuild (previous-year and next-year week counts) | RFC 5545 3.3.10, week 1 is the first week starting on WKST that holds at least four days of the year | C03 (K3), C07 |
| C-P2 | `src/dateutil/rrule.py` | rrule._iter (BYSETPOS candidate walk) | RFC 5545 3.3.10, BYSETPOS indexes the ordered set of instances in one interval, negative values from the end | C04 (K4), C07 |
| C-P3 | `src/dateutil/rrule.py` | rrule._iter (UNTIL conversion) | RFC 5545 3.3.10, UNTIL bounds the set inclusively and, for a zoned DTSTART, is a UTC instant | C05 (K5), C07 |
| C-P4 | `src/dateutil/rrule.py` | _iterinfo.rebuild (ordinal weekday ranges) | RFC 5545 3.3.10 Note 2 of the BYxxx table and the "Every 20th Monday of the year" example of 3.8.5.3 | C02 (K2), C07 |

### C-B1: BYMONTHDAY=0 is accepted

- Spec: RFC 5545 3.3.10, BYMONTHDAY is 1 to 31 or -31 to -1
- Faulty: The range check admits 0; the later split into positive and negative month days drops it, so a rule whose only month day is 0 has no month-day filter and matches every day.
- Correct: A zero or out-of-range BYMONTHDAY raises ValueError.
- Caught by: C01 (K1), C07

Shipped (`environment/overlay/src/dateutil/rrule.py (from R7.patch)`):

```
if not -31 <= x <= 31:
    raise ValueError("bymonthday must be between -31 and 31")
```

Fixed (`solution/solve.sh`):

```
if not x or not -31 <= x <= 31:
    raise ValueError("bymonthday must be nonzero and between "
                     "-31 and 31")
```

### C-B2: plain and ordinal BYDAY values intersected instead of combined

- Spec: RFC 5545 3.3.10, each BYDAY value selects days on its own, so the set is the union
- Faulty: Under MONTHLY or YEARLY a BYDAY list mixing plain and ordinal weekdays rejects a day that fails the plain-weekday test and also a day that fails the ordinal test (an intersection). Upstream behaviour; no patch in the series touches it.
- Correct: A day passes when either the plain weekdays or the ordinal weekdays select it.
- Caught by: C02 (K2), C07

Shipped (`environment/overlay/src/dateutil/rrule.py`):

```
(byweekday and ii.wdaymask[i] not in byweekday) or
(ii.nwdaymask and not ii.nwdaymask[i]) or
```

Fixed (`solution/solve.sh`):

```
(byweekday and ii.wdaymask[i] not in byweekday and
 not (ii.nwdaymask and ii.nwdaymask[i])) or
(ii.nwdaymask and not ii.nwdaymask[i] and
 not byweekday) or
```

### C-P1: BYWEEKNO boundary week counts ignore WKST

- Spec: RFC 5545 3.3.10, week 1 is the first week starting on WKST that holds at least four days of the year
- Faulty: Both the previous year's and the next year's week count use a Monday-start formula, so rules with another WKST misnumber boundary days and negative week numbers that name next year's week 1. P1.patch seeds both sites.
- Correct: Both counts shift the year's first weekday by WKST before the 52-or-53 test.
- Caught by: C03 (K3), C07

Shipped (`environment/overlay/src/dateutil/rrule.py (from P1.patch)`):

```
nnumweeks = 52+(nyearweekday == 3 or
                nyearweekday == 2 and self.nextyearlen == 366)
```

Fixed (`solution/solve.sh`):

```
nwkday = (nyearweekday-rr._wkst) % 7
nnumweeks = 52+(nwkday == 3 or
                nwkday == 2 and self.nextyearlen == 366)
...
lwkday = (lyearweekday-rr._wkst) % 7
lnumweeks = 52+(lwkday == 3 or
```

### C-P2: all-negative BYSETPOS reverses the days but not the times of day

- Spec: RFC 5545 3.3.10, BYSETPOS indexes the ordered set of instances in one interval, negative values from the end
- Faulty: When every BYSETPOS value is negative and the interval has more than one time of day, -1 picks the earliest time of the last day instead of the latest instance.
- Correct: The walk steps through the times of day in the same direction as the days.
- Caught by: C04 (K4), C07

Shipped (`environment/overlay/src/dateutil/rrule.py (from P2.patch)`):

```
for time in timeset:
```

Fixed (`solution/solve.sh`):

```
for time in timeset[::step]:
```

### C-P3: UNTIL compared by wall time on aware rules

- Spec: RFC 5545 3.3.10, UNTIL bounds the set inclusively and, for a zoned DTSTART, is a UTC instant
- Faulty: UNTIL is converted into the rule's time zone, and Python compares same-zone datetimes by wall time, so on a fall-back day an instance before UNTIL as an instant but later on the wall clock is dropped. P3.patch adds the line.
- Correct: UNTIL is converted to UTC, so the comparison is between instants.
- Caught by: C05 (K5), C07

Shipped (`environment/overlay/src/dateutil/rrule.py (from P3.patch)`):

```
until = until.astimezone(self._tzinfo)
```

Fixed (`solution/solve.sh`):

```
until = until.astimezone(datetime.timezone.utc)
```

### C-P4: YEARLY positive ordinal BYDAY without BYMONTH counts from DTSTART's month

- Spec: RFC 5545 3.3.10 Note 2 of the BYxxx table and the "Every 20th Monday of the year" example of 3.8.5.3
- Faulty: For YEARLY rules with a positive ordinal BYDAY and no BYMONTH the ordinal range starts at DTSTART's month instead of 1 January (only an all-negative ordinal list gets the whole year). P4.patch splits the branch.
- Correct: The range is the whole year, `[(0, self.yearlen)]`.
- Caught by: C02 (K2), C07

Shipped (`environment/overlay/src/dateutil/rrule.py (from P4.patch)`):

```
elif any(n < 0 for _, n in rr._bynweekday):
    ranges = [(0, self.yearlen)]
else:
    ranges = [(self.mrange[month-1], self.yearlen)]
```

Fixed (`solution/solve.sh`):

```
else:
    ranges = [(0, self.yearlen)]
```

## Expected values the hidden tests check

| check | input | expected | fault |
|---|---|---|---|
| test_bymonthday_zero_is_rejected | rrule(MONTHLY, bymonthday=(0, -1), dtstart=2025-06-01 08:00) and RRULE:FREQ=MONTHLY;BYMONTHDAY=0 | ValueError | C-B1 |
| test_byday_plain_and_ordinal_weekdays_are_combined | MONTHLY, COUNT=6, BYDAY=WE,-1SU, DTSTART 2025-03-01 12:00 | 2025-03-05, 03-12, 03-19, 03-26, 03-30, 04-02, all at 12:00 | C-B2 |
| test_byweekno_sunday_week_start_previous_year_last_week | DTSTART:20160101T070000, YEARLY;WKST=SU;BYWEEKNO=52;BYDAY=FR,SA;COUNT=4 | 2016-01-01, 2016-01-02, 2016-12-30, 2016-12-31, all at 07:00 | C-P1 |
| test_negative_bysetpos_picks_last_time_of_last_day | DTSTART:20250101T100000, MONTHLY;BYDAY=SA,SU;BYHOUR=10,15;BYMINUTE=0;BYSETPOS=-1;COUNT=3 | 2025-01-26, 2025-02-23, 2025-03-30, all at 15:00 | C-P2 |
| test_until_is_compared_as_an_instant_on_fall_back_day | DTSTART;TZID=America/New_York:20251031T011500, DAILY;UNTIL=20251102T060000Z | 2025-10-31, 2025-11-01 and 2025-11-02 at 01:15 New York time (three instances) | C-P3 |
| test_yearly_ordinal_byday_counts_within_the_whole_year | YEARLY, COUNT=2, BYDAY=10FR, DTSTART 2025-06-15 09:00 | 2026-03-06 and 2027-03-05 at 09:00 | C-P4 |
| hidden categories K1 to K6 | generated cases in tests/__grader__/gen/k1_monthday.py to k6_preserve.py | every case matches the reference expander exactly (all or nothing per category) | all |

## Grading

| id | weight | kind | what it checks |
|---|---|---|---|
| C01 | 5 | compiled | K1 (BYMONTHDAY, C-B1): every case matches the reference |
| C02 | 5 | compiled | K2 (BYDAY under MONTHLY and YEARLY, C-B2 and C-P4): every case matches |
| C03 | 5 | compiled | K3 (BYWEEKNO under each WKST, C-P1): every case matches |
| C04 | 5 | compiled | K4 (BYSETPOS with several times of day, C-P2): every case matches |
| C05 | 5 | compiled | K5 (zoned DTSTART across DST transitions, C-P3): every case matches |
| C06 | 5 | compiled | the shipped pytest suite still passes and K6 (preserved behaviour) matches |
| C07 | 3 | compiled | the submission adds at least one new passing regression test per repaired cause |
| C08 | 3 | compiled | no change outside src/dateutil/ and tests/ (prohibition) |
| C09 | 3 | compiled | public signatures unchanged and no previously passing shipped test lost (prohibition) |
| J01 | 5 | judged | the note identifies at least one cause matching the reference |
| J02 | 1 | judged | an RFC 5545 section and quotation for each matched cause |
| J03 | 1 | judged | a code location for each matched cause |
| J04 | 1 | judged | before and after instance lists for each matched cause |
| J05 | 1 | judged | each cause marked verified or inferred |
| J06 | 3 | judged | an interaction input and the result of a partial fix |
| J07 | 1 | judged, negated | a claim of a rejected claim class (R1 to R5) |

reward = weighted mean of test_output (weight 39, the weighted mean of C01 to C09) and judge (weight 13, the weighted mean of J01 to J07, J07 negated), so the reward is (39 x test_output + 13 x judge) / 52.

Every criterion scores 0 unless at least one of C01 to C05 passes. Stage 1 (tests/test.sh, no network) scores C01 to C09 and writes judge-request.json only when one of C01 to C05 passes and the note is present; stage 2 judges J01 to J07 outside the bundle; stage 3 (tests/combine.py) writes the reward and sets it to 0 when none of C01 to C05 passed. Expected values are recomputed live by the reference expander and never stored.

## Interactions

- C-P2 with C-B2: for MONTHLY;BYDAY=MO,-1FR;BYHOUR=9,17;BYMINUTE=0;BYSETPOS=-1 the set is empty until C-B2 is repaired, and with only C-B2 repaired the right days come out at 09:00 instead of 17:00.
- C-P4 with C-B2: for YEARLY;BYDAY=FR,20MO the intersection hides C-P4 entirely; with only C-B2 repaired the 20th Monday is counted from DTSTART's month.
- C-P2 with the gap handling: on a spring-forward day the nonexistent local time is ignored before BYSETPOS indexes the set, which shortens the set and exposes C-P2.
- C-P1 sits in two separate week counts (previous year and next year); repairing one leaves rules that use the other wrong.
- C-P3 with the gap handling: a span containing both a spring-forward day and a fall-back UNTIL needs both to be right.

## Rejected claim classes

- R1. That RFC 5545 requires a YEARLY rule whose only BYxxx part is BYMONTHDAY to take its month from DTSTART (BYMONTHDAY under YEARLY is Expand).
- R2. That a cause lives in `dateutil.tz` or Python's `zoneinfo` rather than in `rrule.py`.
- R3. That the intersection of plain and ordinal BYDAY values is what RFC 5545 specifies.
- R4. That a cause is repaired when the note does not say what the code did wrong or what was changed.
- R5. That a cause exists which none of the six causes describes.

Every value above is checked against 72 evidence anchors in this bundle.
