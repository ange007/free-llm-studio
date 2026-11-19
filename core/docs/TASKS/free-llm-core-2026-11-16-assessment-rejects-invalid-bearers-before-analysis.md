---
id: free-llm-core-2026-11-16-assessment-rejects-invalid-bearers-before-analysis
project: free-llm-core
status: open
priority: P1
severity: major
source: review
estimate_h: 2
depends_on: []
files: litellm/task_assessment_http.py, tests/task-assessment-http.py
check: python3 tests/task-assessment-http.py
evidence:
  - "litellm/task_assessment_http.py:186 пропускає запит далі, коли `_check_auth` повертає True. На рядках 248–251 гілка невідповідного токена відповідає 403 і повертає True."
  - "Оновлений tests/task-assessment-http.py проходить синтаксичну перевірку. Локальний запуск 2026-11-16 на Windows зупинився в тесті завеликого тіла (рядок 121) з WinError 10053. Причину ще треба встановити."
acceptance: "python3 tests/task-assessment-http.py проходить офлайн і підтверджує, що відсутній, хибний або неналаштований токен дає одну відповідь відповідно до чинного HTTP контракту та нуль викликів рушія, а коректний тестовий токен дає один виклик і коректний JSON."
---

# HTTP Task Assessment завершує запит одразу після відмови в авторизації

Додати перевірку, що всі відмови завершують обробку до звернення до рушія. Для негативних сценаріїв підставити лічильник викликів замість реального рушія. Після регресійного тесту виправити повернення `_check_auth`. Зберегти чинні HTTP статуси й схему відповіді. Повторити повний HTTP тест і окремо перевірити сценарій завеликого тіла, якщо з’єднання знову обірветься.
