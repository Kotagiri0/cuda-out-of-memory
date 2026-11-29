CUDA Out of Memory — сбор данных и исправление Qwen

Распакуйте архив в Downloads. Из терминала macOS:
cd /Users/alex/cuda-out-of-memory
mkdir -p src
cp ~/Downloads/cuda_dataset_tools/collect_dataset.py src/
bash ~/Downloads/cuda_dataset_tools/run_collect.sh --limit 20000 --correct 20 --incorrect 100 --tests 100

Для проверки начните с --limit 10. Повторный запуск повторно читает поток с начала,
но не дублирует строки SQLite. Лимит — верхняя граница, не гарантия числа задач.
Выход: data/training/dataset.sqlite3 и code_contests.jsonl (вторая копия данных).
Сборщик не запускает сторонний код, не вызывает Qwen и не обучает модель.
Используется только train. Тесты не размечены как контрпримеры к конкретному коду.
Источники и условия использования: https://github.com/google-deepmind/code_contests
https://huggingface.co/datasets/deepmind/code_contests
Проверьте условия исходных материалов перед распространением данных.

Исправление харнеса (отдельно, необязательно):
cd /Users/alex/cuda-out-of-memory
/opt/homebrew/bin/python3 ~/Downloads/cuda_dataset_tools/patch_harness.py src/final_harness.py

Патч останавливает прогон после исчерпания HTTP-повторов при 429 и сохраняет
результаты; при наличии архивов и --submit-client существующая логика отправит их.
Он не увеличивает квоту. Перед отправкой проверьте конкурсные правила.
Патч рассчитан на ранее просмотренный исходник, при несовпадении не изменяет файл.
Сохраняет .py.bak. Если уже применено более старое частичное изменение, патч
может потребовать ручного согласования.
