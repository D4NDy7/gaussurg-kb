# Приложение И. Схема графа знаний

| Именованный граф | Файл | Триплетов | Что лежит |
|---|---|---|---|
| urn:kb:vocab | kb/vocab.ttl | 519 | словарь отношений: имя, обратное имя, группы, транзитивность |
| urn:kb:semantic | kb/semantic.ttl | 1034 | семантическая сеть: понятия, группы, связи |
| urn:kb:frames | kb/frames.ttl | 1324 | фреймовая модель: классы, слоты, демоны, экземпляры, ситуации |
| urn:kb:rules | kb/rules.ttl | 505 | продукции, стратегии разрешения конфликтов |
| urn:kb:scenarios | kb/scenarios.ttl | 371 | сценарии, сцены, переходы |
| urn:kb:shapes | kb/shapes.ttl | 274 | формы SHACL: типы, диапазоны, обязательность |

## Свойства фреймовой модели

| Свойство | Тип | Домен | Диапазон | Указатель | Демон |
|---|---|---|---|---|---|
| PSNR чемпиона | datatype | Алиас champion | decimal | U | — |
| Версия под алиасом | datatype | Алиас champion | integer | U | — |
| Доля кэшированных стадий прогона | datatype | Артефакт прогона | decimal | U | — |
| Класс кэширования | object | Артефакт прогона | Статусное значение | U | — |
| Ожидаемое время восстановления | datatype | Артефакт прогона | decimal | U | IF-NEEDED: estimate_recovery_time |
| Отпечаток артефакта | datatype | Артефакт прогона | string | U | — |
| Оценка выигрыша кэша | datatype | Артефакт прогона | decimal | U | IF-NEEDED: estimate_cache_effect |
| Путь артефакта | datatype | Артефакт прогона | string | U | — |
| Статус прогона | object | Артефакт прогона | Статусное значение | U | — |
| LPIPS версии | datatype | Версия модели | decimal | U | — |
| PSNR версии | datatype | Версия модели | decimal | U | IF-ADDED: run_inference |
| SSIM версии | datatype | Версия модели | decimal | U | — |
| Версия продвинута | datatype | Версия модели | boolean | U | IF-ADDED: apply_champion_alias |
| Номер версии | datatype | Версия модели | integer | U | — |
| Основание решения | datatype | Версия модели | string | U | — |
| Решение о продвижении | object | Версия модели | Статусное значение | U | — |
| Статус отчёта | object | Версия модели | Статусное значение | U | — |
| Утверждено руководителем | datatype | Версия модели | boolean | U | — |
| Чемпион до решения | datatype | Версия модели | integer | U | — |
| Основание в карточке модели | datatype | Карточка модели | string | U | — |
| Кадров в клипе | datatype | Клип операции | integer | U | — |
| Лицензия клипа | datatype | Клип операции | string | S | — |
| Разрешение клипа | datatype | Клип операции | string | U | — |
| Вычислитель потока | datatype | Конвертация в SCARED-раскладку | string | O | — |
| Контракт данных выполнен | datatype | Конвертация в SCARED-раскладку | boolean | U | — |
| Номер данных | datatype | Конвертация в SCARED-раскладку | string | U | — |
| Номер сцены | datatype | Конвертация в SCARED-раскладку | string | U | — |
| Файлов потока | datatype | Конвертация в SCARED-раскладку | integer | U | IF-ADDED: check_data_contract |
| Точек метрик в файле | datatype | Метрики прогона | integer | U | — |
| Порог денсификации | datatype | Модель поля гауссовых примитивов | decimal | O | — |
| Статус плотности поля | object | Модель поля гауссовых примитивов | Статусное значение | U | — |
| Число гауссовых примитивов | datatype | Модель поля гауссовых примитивов | integer | R | IF-ADDED: run_inference |
| Дрейф позы | datatype | Модуль pose-free инициализации | decimal | U | — |
| Метод инициализации поз | datatype | Модуль pose-free инициализации | string | O | — |
| Статус позы | object | Модуль pose-free инициализации | Статусное значение | U | — |
| Порог прунинга | datatype | Модуль денсификации и прунинга | decimal | O | — |
| Шаг денсификации | datatype | Модуль денсификации и прунинга | integer | O | — |
| Право утверждения | datatype | Научный руководитель | boolean | O | — |
| Время обучения | datatype | Обучение Free-SurGS | decimal | U | — |
| Зерно генератора | datatype | Обучение Free-SurGS | integer | S | — |
| Итераций обучения | datatype | Обучение Free-SurGS | integer | R | — |
| Степень гармоник sh_degree | datatype | Обучение Free-SurGS | integer | O | — |
| Точек оценки достаточно | datatype | Обучение Free-SurGS | boolean | U | — |
| Чекпоинтов сохранено | datatype | Обучение Free-SurGS | integer | U | — |
| Интервал оценки | datatype | Оценка метрик | integer | R | — |
| Метрики пригодны | datatype | Оценка метрик | boolean | U | — |
| Ошибка глубины | datatype | Оценка метрик | decimal | U | IF-ADDED: run_inference |
| Предупреждение сетки оценки | datatype | Оценка метрик | boolean | U | — |
| Точек метрик | datatype | Оценка метрик | integer | U | — |
| Финальный LPIPS | datatype | Оценка метрик | decimal | U | — |
| Финальный PSNR | datatype | Оценка метрик | decimal | U | IF-ADDED: run_inference |
| Финальный SSIM | datatype | Оценка метрик | decimal | U | — |
| Карт глубины | datatype | Оценка монокулярной глубины | integer | U | — |
| Модель глубины | datatype | Оценка монокулярной глубины | string | O | — |
| Всего кадров в клипе | datatype | Подготовка кадров | integer | U | — |
| Кадров в прогоне | datatype | Подготовка кадров | integer | U | IF-ADDED: recompute_fingerprint |
| Отпечаток набора кадров | datatype | Подготовка кадров | string | U | — |
| Предел кадров | datatype | Подготовка кадров | integer | O | — |
| Больше значит лучше | datatype | Регистрация версии модели | boolean | S | — |
| Имя модели в реестре | datatype | Регистрация версии модели | string | S | — |
| Метрика продвижения | datatype | Регистрация версии модели | string | R | — |
| Порог min_delta | datatype | Регистрация версии модели | decimal | R | — |
| Скорость рендера | datatype | Рендерер гауссовой сцены | decimal | U | — |
| Подразделение | datatype | Роль участника | string | S | — |
| ФИО | datatype | Роль участника | string | U | — |
| PSNR ракурса | datatype | Синтезированный ракурс | decimal | U | IF-ADDED: run_inference |
| Статус ракурса | object | Синтезированный ракурс | Статусное значение | U | — |
| Угол ракурса | datatype | Синтезированный ракурс | decimal | U | — |
| Длительность стадии | datatype | Стадия пайплайна | decimal | U | — |
| Кэшируемая стадия | datatype | Стадия пайплайна | boolean | S | — |
| Окружение стадии | datatype | Стадия пайплайна | string | S | — |
| Потребляет артефакт | object | Стадия пайплайна | Артефакт прогона | U | IF-REMOVED: check_dangling_references |
| Предыдущая стадия | object | Стадия пайплайна | Стадия пайплайна | S | — |
| Производит артефакт | object | Стадия пайплайна | Артефакт прогона | U | — |
| Путь манифеста | datatype | Стадия пайплайна | string | U | — |
| Статус стадии | object | Стадия пайплайна | Статусное значение | U | — |
| Таймаут стадии | datatype | Стадия пайплайна | integer | R | — |
| Требует GPU | datatype | Стадия пайплайна | boolean | S | — |
| Каталог входа | datatype | Стадия подготовки данных | string | S | — |
| Клиническая пригодность | object | Учебный кейс операции | Статусное значение | U | — |
| Принято хирургом | datatype | Учебный кейс операции | boolean | U | — |
| Принятых ракурсов | datatype | Учебный кейс операции | integer | U | — |

Семантическая сеть и фреймовая модель связаны явными ссылками
`sg:frame` / `sg:semanticConcept`; правила ссылаются на сцены свойством
`sg:scope`, а на вершину группы «бизнес-правила» — свойством `sg:source`.
