---
id: rig-dispatch-2026-11-16-required-plan-failure-defers-the-room
project: free-llm-studio
source: review
severity: moderate
evidence:
  - "devtools-stacks/rig-core/rigcore/roomplan.py — wanted визначає потребу в плані за розміром та складністю; run_plan повертає unavailable, empty або truncated."
  - "devtools-stacks/rig-core/rigcore/dispatcher/scouting.py:218 — після FAILED_STATUSES before_room повідомляє, що кімната стартує без плану; у кінці повертає дозвіл на старт."
acceptance: "tests/test_dispatch_requires_plan.py має показати, що задача з явною вимогою плану відкладається після unavailable, truncated або незаписаного плану, запускається після появи збереженого плану та що звичайна задача з необов’язковим планом зберігає попередню поведінку."
generated_by: agent
proposed_on: 2026-11-16
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/dispatcher/scouting.py, devtools-stacks/rig-core/rigcore/roomplan.py, tests/test_dispatch_requires_plan.py
priority: P1
---

# Диспетчер відкладає задачу, якщо обов’язкового плану ще немає

Зроби явний opt-in для задач, яким потрібен план ще до старту кімнати. Правило before_room допускає таку задачу лише зі збереженим авторським або успішно підготовленим чинним планом. Повідомляй причину відкладення і дотримуйся наявної паузи перед повторним зверненням до planner. Використай існуючі roomplan і before_room та офлайн тест із підставним planner. Цей opt-in підготує шлях для майбутньої risk policy без зміни типових дозволів. Додай pytest тест за зразком tests/test_scout_triage.py. Для ручної перевірки використай rig/slot-test зі своїм номером слота і шляхом tests/test_dispatch_requires_plan.py.
