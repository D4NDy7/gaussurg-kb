# Протокол перестроения базы знаний

Демонстрация выполнена скриптом `scripts/run_defense_demo.py` на копии базы
знаний. Ниже — шаги раздела 11 задания с фактическими результатами прогона.

## 1. Прямой вывод от данных

Перед прогоном удалено выведенных триплетов: 31. Сработало правил: 19; цепочка: R15, R18, R32, R17, R26, R30, R04, R07, R09, R11, R01, R03, R06, R12, R19, R21, R22, R08, R29.


## 2. Добавлена вершина сети и связь

Введено понятие «Модуль формирования отчёта» в группе «система». Связь «создаёт» к «Отчёт по переходным процессам» прошла проверку по словарю отношений: допустима. Программа сама создала фрейм-прототип «Модуль формирования отчёта» с AKO → «MLOps-контур» и перестроила обе модели.

1. **Проверка SHACL** — ok. нарушений нет
2. **Ризонер owlrl** — ok. добавлено выводов о классах: 56
   - `http://example.org/gaussurg#DEPTH-QUICK — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#REG-FULL — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#TRAIN-FULL — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#REG-QUICK — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#PREP-QUICK — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#EVAL-FULL — a — http://example.org/gaussurg#Stage`
3. **Прямой вывод по продукциям** — ok. сработало правил: 0; новых заключений: 0
4. **Пересчёт сценария** — ok. исполняемых сценариев нет
5. **Сохранение базы знаний** — ok. изменения сброшены в файлы Turtle

## 3. Добавлен фрейм-экземпляр

Создана версия v4 через форму, построенную из слотов класса. Наследование подставило значения по умолчанию, SHACL пропустил запись, IF-ADDED запустил вывод: политика продвижения вынесла решение «продвинуть версию».

1. **Проверка SHACL** — ok. нарушений нет
2. **Ризонер owlrl** — ok. добавлено выводов о классах: 57
   - `http://example.org/gaussurg#DEPTH-QUICK — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#REG-FULL — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#TRAIN-FULL — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#REG-QUICK — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#PREP-QUICK — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#EVAL-FULL — a — http://example.org/gaussurg#Stage`
3. **Прямой вывод по продукциям** — ok. сработало правил: 0; новых заключений: 0
4. **Пересчёт сценария** — ok. исполняемых сценариев нет
5. **Сохранение базы знаний** — ok. изменения сброшены в файлы Turtle

## 4. Изменено значение слота с проверкой SHACL

min_delta = 2.5 отклонён формой SHACL, значение в базе не изменилось; min_delta = 0.5 сохранён, IF-ADDED пересчитал вывод.


## 5. Добавлено правило с проверкой синтаксиса и конфликтов

Ядро прошло проверку синтаксиса SPARQL (синтаксис и ссылки на свойства корректны). Программа нашла 2 правил(а), пишущих тот же слот, и предложила задать приоритет. Правило R25 добавлено, вывод перезапущен.

1. **Проверка SHACL** — ok. нарушений нет
2. **Ризонер owlrl** — ok. добавлено выводов о классах: 57
   - `http://example.org/gaussurg#DEPTH-QUICK — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#REG-FULL — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#TRAIN-FULL — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#REG-QUICK — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#PREP-QUICK — a — http://example.org/gaussurg#Stage`
   - `http://example.org/gaussurg#EVAL-FULL — a — http://example.org/gaussurg#Stage`
3. **Прямой вывод по продукциям** — ok. сработало правил: 0; новых заключений: 0
4. **Пересчёт сценария** — ok. исполняемых сценариев нет
5. **Сохранение базы знаний** — ok. изменения сброшены в файлы Turtle

## 6. Исполнение фрейм-сценария

Сценарий «Сквозной прогон эксперимента» пройден по шагам: 11 шагов, состояние «finished». Ветвление на сцене регистрации выбрало правило по приоритету, а сцена сверки задала вопрос и записала ответ в слот.


## 6a. Рекомендация и её основание

«Кэш холодный: проверить зависимости стадий перед повторным прогоном». Кому: DevOps-инженер. Основание: правило R22 — ЕСЛИ доля кэшированных стадий меньше 0.8 ТО кэш холодный; факты: Прогон быстрого профиля — Класс кэширования — кэш холодный.


## 6b. Исполнение сценария метода реконструкции

Сценарий «Реконструкция и клиническая приёмка кейса» пройден по шагам: плотность поля, дрейф позы, синтез ракурсов, клиническая приёмка и приёмка хирурга. Решения вынесли R26–R33.


## 7. Обратный вывод от гипотезы

Гипотеза «Версия v3 — Статус отчёта — отчёт ждёт утверждения» доказана; дерево разбора цели и названные правила — в traces/07_backward.txt.

