# Path of Exile 2 Build Optimizer MCP (форк `SharmanGit/poe2-mcp`)

Локальный MCP-сервер для анализа и оптимизации билдов **Path of Exile 2** с интеграцией **Path of Building (PoE2)** — как с оконным приложением, так и в фоновом `headless`-режиме без окна.

> Форк репозитория [HivemindOverlord/poe2-mcp](https://github.com/HivemindOverlord/poe2-mcp) с доработками стабильности моста PoB, поддержки `port` / `load_timeout`, кэширования замеров и корректной упаковки `pob_addon`.
>
> Проект независимый и фанатский, не связан с Grinding Gear Games.

---

## Что улучшено в этом форке

### 1. Интеграция с PoB и `headless`-режимом
- **Автозапуск `headless` PoB по требованию (`src/mcp_server.py`):** при вызове `pob_load_build` или `pob_attribute_damage` (с кодом/XML), если оконный PoB не запущен, MCP-сервер сам поднимает фоновый `headless` PoB на порту `49100` (отключается через `POB_AUTO_HEADLESS=0`). Все `pob_*` инструменты также автоматически подхватывают уже работающий `headless` на `49100`.
- **Настраиваемый `load_timeout` (`5–300` с):** добавлен в `pob_find_gear_upgrade` и `pob_find_best_supports`; сокет-таймаут клиента автоматически подстраивается (`max(60, load_timeout)`).
- **Устойчивый `LiveMeasurer.load()` (`src/pob/attribution.py`):**
  - уникальные имена билдов (`uuid4`) исключают коллизии при параллельных/быстрых запусках;
  - транзиентные ошибки `ping()` во время пересчёта PoB не обрывают поиск раньше `deadline`;
  - автоматическая повторная отправка `load_build` на половине таймаута с логированием и корректным подсчётом `loads`.
- **Оптимизации `MCPBridge` (`pob_addon/src/Addons/MCPBridge/bridge.lua`):**
  - `POB_BRIDGE_NO_FALLBACK=1` (выставляется `headless.py`) запрещает тихий уход на `PORT + 1..3`, чтобы `headless` не ждал 120 с при занятом порту;
  - гарантированная отправка всех байтов (`sendAll`) защищает крупные JSON-ответы от обрезки;
  - обработка до 8 входящих соединений за кадр вместо 1.
- **Улучшения `PoBClient` (`src/pob/client.py`):**
  - пропуск Windows `frame_pump` для headless-портов (не создаётся лишний поток, ищущий несуществующее окно);
  - буферизованное чтение ответа через `list` + `b"".join()` вместо квадратичной конкатенации.
- **Тихий `headless` (`pob_addon/headless/HeadlessBridge.lua`):**
  - фильтрация спама `minionTypes:` из `stderr` (вернуть можно переменной `POB_HEADLESS_VERBOSE=1`).

### 2. Производительность подбора экипировки
- **Кэширование замеров в `src/optimizer/gear_upgrade.py`:** `_item_measure()` и `search_jewels()` мемоизируют результаты PoB по тексту предмета, убирая повторные перезагрузки одинаковых сборок (в т. ч. финальный пересчёт в `search_rare_ceiling`, `search_reroll`, `search_jewels`).
- **Точный счётчик `tried`:** в `search_jewels` учитываются все реальные оценки PoB, а не только размер пула аффиксов.

### 3. Упаковка (`pyproject.toml` и `MANIFEST.in`)
- В состав пакета добавлен каталог `pob_addon/` (`*.lua`, `*.md`, `*.txt`), необходимый для работы `headless` и установки аддона при сборке wheel/sdist.

---

## Установка (в один клик на Windows)

```powershell
git clone https://github.com/SharmanGit/poe2-mcp.git
cd poe2-mcp
.\setup.ps1
```

Скрипт сам найдёт установленный **Path of Building (PoE2)**, создаст `.venv`, установит пакет (`pip install -e .`) и выведет готовый JSON для `mcp_config.json`.

### Установка вручную

```powershell
git clone https://github.com/SharmanGit/poe2-mcp.git
cd poe2-mcp
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

### Требования
- Python 3.9+ (рекомендуется 3.12)
- Установленный [Path of Building Community (PoE2)](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) (для живых расчётов и `headless`-режима)

---

## Подключение к AI-клиенту (Antigravity / Claude Desktop / Cursor)

Пример конфигурации `mcp_config.json`:

```json
{
  "mcpServers": {
    "poe2-optimizer": {
      "command": "C:\\путь\\до\\poe2-mcp\\.venv\\Scripts\\poe2-mcp.exe",
      "args": [],
      "env": {
        "PYTHONUTF8": "1",
        "POB_PATH": "C:\\Users\\<User>\\AppData\\Roaming\\Path of Building Community (PoE2)"
      }
    }
  }
}
```

После изменения конфига перезапустите клиент MCP.

---

## Работа с Path of Building (GUI и `headless`)

### Вариант A: Оконный PoB (GUI Bridge, порт `49085`)
1. Установите аддон `MCPBridge` из `pob_addon/src/Addons` в папку установки PoB (или используйте `pob_install_addon`).
2. Убедитесь, что в `Launch.lua` подключён загрузчик `Addons/init.lua`.
3. Перезапустите PoB и оставьте окно открытым (если окно свёрнуто, PoB может замедлять `OnFrame`).
4. Проверьте статус инструментом `pob_status`.

### Вариант B: Фоновый `headless` PoB (без окна, порт `49100`)
Не зависит от фокуса окна и не требует вмешательства в `Launch.lua` вашего основного PoB:

```powershell
$env:POB_PATH="C:\Users\<User>\AppData\Roaming\Path of Building Community (PoE2)"
$env:PYTHONUTF8="1"
.\.venv\Scripts\python.exe -m src.pob.headless --port 49100
```

После запуска передавайте `port: 49100` в `pob_status`, `pob_load_build`, `pob_get_calcs`, `pob_get_passive_tree`, `pob_find_gear_upgrade`, `pob_find_best_supports`.

Для подробного лога в `stderr` задайте `POB_HEADLESS_VERBOSE=1`.

---

## Основные MCP-инструменты

- **Импорт / экспорт:** `import_pob`, `export_pob`, `pob_load_build`, `pob_get_build`
- **Расчёты и диагностика:** `pob_status`, `pob_get_calcs`, `pob_get_passive_tree`, `pob_attribute_damage`
- **Проверки и дерево:** `validate_build_constraints`, `reconcile_defensive_stats`, `analyze_passive_tree`, `inspect_passive_node`
- **Камни и навыки:** `inspect_spell_gem`, `inspect_support_gem`, `validate_support_combination`, `pob_find_best_supports`
- **Экипировка и намазки:** `pob_find_gear_upgrade` (режимы `unique`, `rare_ceiling`, `reroll_keep_specials`, `jewel_ceiling`, `runes`, `corruption`), `pob_find_best_anoint` (топ намазок на амулет по DPS и EHP)

---

## Примечания по ограничениям
- **poe.ninja:** эндпоинты персонажей закрыты Cloudflare — для анализа используйте экспорт кода PoB и `import_pob`.
- **Долгие переборы (`rare_ceiling`, `jewel_ceiling`):** на уровне MCP у клиента может быть общий таймаут на вызов (например, 3 минуты). Для тяжёлых прогонов вызывайте `src.optimizer.gear_upgrade.find_gear_upgrade(...)` напрямую через Python к запущенному `headless` PoB.
- **Скиллы восхождения (например, Infiltrator):** PoB может не моделировать часть новых механик восхождения (`Runic Ward`, нулевую резервацию/дубли скиллов восхождения) — сверяйте такие показатели с игровыми данными.

---

## Разработка и проверки

```powershell
# Проверка синтаксиса
.\.venv\Scripts\python.exe -m py_compile src\mcp_server.py src\pob\attribution.py src\pob\client.py src\pob\headless.py src\optimizer\gear_upgrade.py

# Запуск тестов
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

---

## Лицензия
Проект распространяется под лицензией **AGPL-3.0-or-later** (см. [LICENSE](LICENSE) и [NOTICE](NOTICE)).
