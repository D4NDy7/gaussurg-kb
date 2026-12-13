# Приложение Ж. Результаты запросов к сети и фреймам

## Запросы к семантической сети

### Свойства понятия с наследованием по «является»

Какие свойства стадия обучения наследует от понятия «стадия пайплайна»?

```sparql
SELECT ?source ?property ?value WHERE {
  ?source sg:isA* sg:C_TrainStage .
  ?source sg:hasProperty ?property .
  OPTIONAL { ?property sg:propertyValue ?value }
} ORDER BY ?source
```

Подстановок: 3

| source | property | value |
|---|---|---|
| Обучение Free-SurGS | Число итераций обучения | 30000 |
| Обучение Free-SurGS | Степень сферических гармоник | 3 |
| Обучение Free-SurGS | Таймаут стадии | — |

### Какие роли выполняют процессы, создающие объект X

Кто выполняет процессы, создающие версию модели?

```sparql
SELECT ?role ?process ?object WHERE {
  ?process sg:creates ?object .
  ?object sg:isA* sg:C_ModelVersion .
  ?role sg:performs ?process .
}
```

Подстановок: 2

| role | process | object |
|---|---|---|
| ML-инженер | Регистрация версии модели | Версия модели |
| Исследователь | Регистрация версии модели | Версия модели |

### Какие нормативы ограничивают объект

Какие правила ограничивают версию модели?

```sparql
SELECT ?rule ?target WHERE {
  ?rule sg:constrains ?target .
  FILTER (?target = sg:C_ModelVersion)
}
```

Подстановок: 1

| rule | target |
|---|---|
| Политика продвижения модели | Версия модели |

### Последовательность операций по «предшествует»

В каком порядке идут стадии от подготовки кадров до регистрации?

```sparql
SELECT ?step ?next WHERE {
  ?step sg:precedes ?next .
} ORDER BY ?step
```

Подстановок: 12

| step | next |
|---|---|
| Клинический разбор операции | Сверка результатов с руководителем |
| Конвертация в SCARED-раскладку | Обучение Free-SurGS |
| Версионирование данных | Оркестрация прогона |
| Оценка монокулярной глубины | Конвертация в SCARED-раскладку |
| Оценка метрик | Клинический разбор операции |
| Оценка метрик | Регистрация версии модели |
| Синтез новых ракурсов | Оценка метрик |
| Оркестрация прогона | Жизненный цикл эксперимента |
| Подготовка кадров | Оценка монокулярной глубины |
| Регистрация версии модели | Сверка результатов с руководителем |
| Обучение Free-SurGS | Оценка метрик |
| Обучение Free-SurGS | Синтез новых ракурсов |

### N-арное отношение через вершину-событие

Кто, что и чем выполнял в конкретном прогоне эксперимента?

```sparql
SELECT ?session ?role ?asset WHERE {
  ?session sg:instanceOf ?type .
  ?type sg:isA* sg:C_RunEvent .
  ?session sg:performedBy ?role .
  ?session sg:uses ?asset .
}
```

Подстановок: 2

| session | role | asset |
|---|---|---|
| Прогон полного профиля | Исследователь | Профиль cholec80-full |
| Прогон полного профиля | Исследователь | Клип video24_clip005 |

## Запросы к фреймовой модели

### Версии модели, которые не стали чемпионом

```sparql
SELECT ?version ?reason WHERE {
  ?version a sg:ModelVersion ;
           sg:promoted false ;
           sg:promotionReason ?reason .
}
```

Подстановок: 1

| version | reason |
|---|---|
| Версия v3 | 'psnr' delta +0.0000 does not reach the 0.01 threshold (21.5421 -> 21.5421) |

### Стадии, которые выполняются в окружении freesurgs

```sparql
SELECT ?stage ?duration WHERE {
  ?stage a ?cls .
  ?cls rdfs:subClassOf* sg:Stage .
  ?stage sg:stageEnv "freesurgs" .
  OPTIONAL { ?stage sg:stageDurationS ?duration }
}
```

Подстановок: 4

| stage | duration |
|---|---|
| convert полного профиля | 58.4 |
| convert быстрого профиля | 30.3 |
| train полного профиля | — |
| train быстрого профиля | — |

### Кандидаты, оставленные без продвижения по политике

```sparql
SELECT ?version ?decision WHERE {
  ?version sg:promotionDecision ?decision .
  FILTER (?decision = sg:DecisionKeep)
}
```

Подстановок: 1

| version | decision |
|---|---|
| Версия v3 | оставить кандидатом |

### Слоты, унаследованные по AKO, с указателем

```sparql
SELECT ?slot ?pointer ?owner WHERE {
  ?slot sg:inheritance ?pointer ;
        rdfs:domain ?owner .
  ?owner a owl:Class .
  FILTER (?pointer IN ("S", "R", "O"))
} ORDER BY ?owner
```

Подстановок: 25

| slot | pointer | owner |
|---|---|---|
| Лицензия клипа | S | Клип операции |
| Вычислитель потока | O | Конвертация в SCARED-раскладку |
| Каталог входа | S | Стадия подготовки данных |
| Шаг денсификации | O | Модуль денсификации и прунинга |
| Порог прунинга | O | Модуль денсификации и прунинга |
| Модель глубины | O | Оценка монокулярной глубины |
| Интервал оценки | R | Оценка метрик |
| Порог денсификации | O | Модель поля гауссовых примитивов |
| Число гауссовых примитивов | R | Модель поля гауссовых примитивов |
| Подразделение | S | Роль участника |
| Метод инициализации поз | O | Модуль pose-free инициализации |
| Предел кадров | O | Подготовка кадров |

### Суммарная длительность стадий полного профиля

```sparql
SELECT (SUM(?d) AS ?totalSeconds) WHERE {
  ?stage a ?cls ;
         sg:stageDurationS ?d ;
         sg:stageEnv ?env .
  ?cls rdfs:subClassOf* sg:Stage .
  FILTER (?env IN ("mlops", "surgsplat", "freesurgs"))
}
```

Подстановок: 1

| totalSeconds |
|---|
| 145.4 |
