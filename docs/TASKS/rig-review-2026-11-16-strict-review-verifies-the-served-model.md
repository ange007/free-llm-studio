---
id: rig-review-2026-11-16-strict-review-verifies-the-served-model
project: free-llm-studio
source: review
severity: moderate
evidence:
  - "devtools-stacks/rig-core/rigcore/common/reviewstrength.py — SAME_FRESH дозволяє зарахувати сильне рев’ю тією ж моделлю в окремому контексті."
  - "devtools-stacks/rig-core/rigcore/review/independence.py — choose_reviewer_lane працює з кандидатом, judged_pick перевіряє модель, що фактично відповіла."
acceptance: "tests/test_strict_review_served_model.py має показати, що в явно ввімкненому строгому режимі reviewer з тією ж canonical model або без підтвердженої ідентичності не дає автоматичного approval, а підтверджена інша модель, що досягла чинного порога якості, може дати approval."
generated_by: agent
proposed_on: 2026-11-16
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/common/reviewstrength.py, devtools-stacks/rig-core/rigcore/review/independence.py, tests/test_strict_review_served_model.py
priority: P1
---

# Суворе рев’ю перевіряє, яка модель фактично надала вердикт

Додай офлайн тест для same-model fallback, невідомої моделі та підтвердженої іншої моделі. Збережи поточну поведінку SAME_FRESH для задач без суворої вимоги. Використай наявну атрибуцію served model і чинний review gate. У строгому режимі залиш статус очікування або відмови з причиною, якщо модель не підтверджена. Для ручної перевірки використай rig/slot-test зі своїм номером слота та шляхом tests/test_strict_review_served_model.py.
