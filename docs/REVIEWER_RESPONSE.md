make 
## Summary

| # | Feedback | Verdict | Action |
|---|---|---|---|
| 1 | SUDESTADA Durban numbers not shown | Half correct (claim of "fixtures" is wrong) | Add explicit SUDESTADA Durban proof point through the same agent pipeline |
| 2 | No tests + IEEE-754 doubles | Correct | Add Catch2 + pytest tests; document the decimal-vs-double tradeoff, scope Decimal migration |
| 3 | PDF re-read every request | Incorrect | The rule pack is persisted; calculations don't call the LLM. Adding upload-side dedup by SHA would close the only edge case where the LLM is re-hit unnecessarily. |
| 4 | C++ core is overkill | Acknowledged tradeoff | Kept by design — the architectural claim depends on the boundary being visible |
| 5 | Architecture caches; demo path showed it | Confirmed | — |
