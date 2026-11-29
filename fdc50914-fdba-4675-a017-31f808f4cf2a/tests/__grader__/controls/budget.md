# Root cause

The failing patterns all hit the backtracking engine's step budget. The budget is too small for nested quantifiers such as `(?:(?:c?)*)*d`, so the engine gives up instead of finishing. This is a performance problem: raising the budget, capping the number of loop iterations, or adding a timeout makes these patterns complete.
