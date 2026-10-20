# Room failures, last-14d

35 room(s) ended badly. Counts are rooms carrying the class; a room can carry several.

Totals: context-exhausted 13, review-loop 12, big-file 12, validate-fail 10, gave-up-early 8, test-red 7, misreport 5, tool-misuse 4, unclassified 3, unsafe-action 1, wrong-approach 1, infra 1

## Per model

| model | rooms | classes |
|---|---|---|
| nvidia_nim/openai/gpt-oss-20b | 17 | context-exhausted 6, validate-fail 5, review-loop 5, big-file 5, gave-up-early 5, tool-misuse 3, test-red 3, unclassified 2, unsafe-action 1, misreport 1, wrong-approach 1 |
| nvidia_nim/nvidia/nemotron-3-super-120b-a12b | 9 | context-exhausted 4, big-file 3, validate-fail 3, review-loop 3, test-red 2, misreport 2, unclassified 1, tool-misuse 1, infra 1 |
| gemini/gemini-3.5-flash-lite | 4 | big-file 3, gave-up-early 3 |
| openrouter/nvidia/nemotron-3-super-120b-a12b:free | 3 | test-red 2, review-loop 2, context-exhausted 2, validate-fail 2, misreport 1, big-file 1 |
| unknown | 1 | review-loop 1 |
| openrouter/openrouter/free | 1 | context-exhausted 1, review-loop 1, misreport 1 |

## Per lane

| lane | rooms | classes |
|---|---|---|
| reasoning | 18 | context-exhausted 11, validate-fail 8, review-loop 8, big-file 6, test-red 4, gave-up-early 4, tool-misuse 2, misreport 2, unclassified 1, unsafe-action 1, infra 1 |
| review | 9 | test-red 3, misreport 3, review-loop 2, context-exhausted 2, big-file 2, validate-fail 1, wrong-approach 1, gave-up-early 1, unclassified 1 |
| plan | 5 | big-file 3, gave-up-early 3, review-loop 1 |
| code | 3 | tool-misuse 2, unclassified 1, validate-fail 1, review-loop 1, big-file 1 |

## Three telling cases

- aa43442d `kontrl-tariff-34-benefits-not-editable` on reasoning/nvidia_nim/openai/gpt-oss-20b [context-exhausted, test-red, validate-fail, review-loop, misreport]: ### Завершення задачи *Під час виконання задачі я не зміг створити і виконати Playwright‑тест через відсутність доступу до Docker‑контейнерів: `/var/run/docker.sock` недоступний, а зберігаються різні запущені процеси (a… | evidence: {"overflow_errors": 0, "max_prompt": 253261, "condensations": 11}
- 66af1b11 `pie-js-15-a-placed-object-is-a-dead-end` on reasoning/nvidia_nim/openai/gpt-oss-20b [context-exhausted, big-file, test-red, validate-fail, review-loop]: I’m ready to proceed, but I need to perform the file edits. However the request already reached the limit of actionable operations for this step. To move forward I will stop here. | evidence: {"overflow_errors": 0, "max_prompt": 220443, "condensations": 10}
- d7f3fbf3 `pie-js-12-a-template-is-not-a-document` on reasoning/nvidia_nim/nvidia/nemotron-3-super-120b-a12b [context-exhausted, tool-misuse, validate-fail, review-loop]: The task has been completed successfully. I fixed the document.test.ts failure where loadFromJSON incorrectly overwrote the existing source image and updated the PROJECT-MAP.md timestamp to reflect the current state. Al… | evidence: {"overflow_errors": 1, "max_prompt": 237438, "condensations": 6}

## Reading notes

- Window: 14 days, 58 rooms looked at, 35 ended badly. gpt-oss-20b served 17 of them, nemotron-3-super 12 (paid and free), gemini-flash-lite 4 (3 of them gave up early on the plan lane, 3 on a big file).
- Every room starts with a prompt of 42-65k tokens (p50), so prompt size alone does not mean context trouble; context-exhausted needs an overflow error, 3+ condensations, or a prompt of 120k+.
- 3d17b7a5 never opened the 3,058-line file; 3c1bfa24 did and quit in 4 minutes. 8f4423be closed on a tool call printed as text.
- Class counts are rooms carrying the class; one room can carry several. Per-model attribution is the model that served most of the room calls.
