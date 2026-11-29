# Root cause

I compared every failing pattern with Python `re` and PCRE and treated their results as correct. Both engines say a backreference to a group that did not participate must fail, and that `[x&]` is a syntax error, so the engine should reject these patterns the same way. For duplicate names, the first-declared group is always the one used, so the current result for `\k<d>` is correct.
