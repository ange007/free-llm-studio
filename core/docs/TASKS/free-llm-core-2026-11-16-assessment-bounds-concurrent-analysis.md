---
id: free-llm-core-2026-11-16-assessment-bounds-concurrent-analysis
project: free-llm-core
status: open
priority: P1
severity: major
source: review
estimate_h: 3
depends_on: [free-llm-core-2026-11-16-assessment-rejects-invalid-bearers-before-analysis]
files: litellm/task_assessment_http.py, tests/task-assessment-inflight.py
check: python3 tests/task-assessment-inflight.py
evidence:
  - "install/manifest.tsv встановлює task-assessment-http, а його CLI імпортує task_assessment_http.main."
  - "litellm/task_assessment_http.py:262 створює новий ThreadPoolExecutor для кожного аналізу. Після таймауту викликається shutdown(wait=False), тому виконання може тривати після відповіді 504."
  - "litellm/task_assessment_http.py:290 використовує ThreadingHTTPServer. У цьому HTTP процесі не знайдено спільного обмеження одночасної роботи рушія."
acceptance: "python3 tests/task-assessment-inflight.py показує, що коли єдиний дозволений worker іще зайнятий після 504, наступний запит отримує 429 без запуску чи постановки аналізу в чергу, а після завершення worker новий запит проходить."
---

# HTTP Task Assessment обмежує кількість одночасних аналізів

Додати спільний для сервера ліміт із конфігурації до запуску нового аналізу. Під час таймауту повернути клієнту 504, зберегти зайнятий слот до завершення роботи та звільняти його рівно один раз. У разі вичерпання ліміту повертати 429. В офлайн тесті синхронізувати підставний аналіз через події й перевірити, що слот повертається також після помилки або невдалої передачі роботи worker.
