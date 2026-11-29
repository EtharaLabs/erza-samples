# Root cause: timezone offsets in the date parser

The parser read a trailing `Z` as a local time instead of UTC, so every timestamp ending in `Z` was shifted by the host's offset. The fix maps `Z` to a zero offset before the datetime is built, and a regression test covers `2024-03-10T02:30:00Z`.
