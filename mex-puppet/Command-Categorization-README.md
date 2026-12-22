# Command Categorization Guide (`mex-puppet`)

The `GET /api/commands` and `GET /api/commands/{command_name}` REST endpoints build their
response dynamically from annotations on the command classes and parameter models in:

- [`src/control/commands.py`](./src/control/commands.py)

Every command's `name` (the identifier sent over WebSocket) stays unchanged regardless of 
how you categorize, order, or label it for the GUI.

---

## Current Categories

Categories are defined in `CommandCategory` and `CATEGORY_METADATA` at the top 
of [`src/control/commands.py`](./src/control/commands.py):

| Enum Member | Category `id` | Default `order` | Default `label` |
| :--- | :--- | :---: | :--- |
| `CommandCategory.SESSION` | `session` | `10` | Session |
| `CommandCategory.SETTINGS` | `settings` | `20` | Folder & Runtime Settings |
| `CommandCategory.EXPORTS` | `exports` | `30` | Company & Warehouse Exports |
| `CommandCategory.ARCHIVES` | `archives` | `40` | CSV Archives |
| `CommandCategory.REPORTS` | `reports` | `50` | Reports & Messaging |
| `CommandCategory.UTILITY` | `utility` | `60` | Utility & Flow Control |

---

## 1. Move a Command to Another Category

1. Open [`src/control/commands.py`](./src/control/commands.py) and find the command class 
   (for example, `SendTelegramMessageCommand`).
2. Update the `category=` argument (and optionally `order=`) in its `@command_meta(...)` decorator:

```python
@command_meta(
  label="Send Telegram Message",
  description="Send a custom text message via the configured Telegram bot.",
  category=CommandCategory.UTILITY,  # moved from CommandCategory.REPORTS
  order=30,                          # position inside the new category
  ui_variant="accent",
)
class SendTelegramMessageCommand(Command):
  name = "send_telegram_message"
  ...
```

> **Note:** Do **not** change `name = "..."` unless you also update all WebSocket callers, 
because `name` is the protocol command identifier.

---

## 2. Change Command Order, `advanced` Flag, Label, or Style

Inside `@command_meta(...)` on any `Command` subclass, you can adjust:

- **`order: int`** — Controls display order within the command's category (lower numbers appear 
first; ties break alphabetically by `name`). Using increments of `10` (`10`, `20`, `30`, ...) 
leaves room to insert items later.
- **`advanced: bool`** — Defaults to `False`. Set `advanced=True` to mark low-level or rarely 
used commands (currently `get_download_dir` and `set_download_dir`). Clients can either filter 
them out via `GET /api/commands?include_advanced=false` or render them behind an "Advanced" toggle.
- **`label: str`** — Human-readable English button/title text shown in the GUI.
- **`description: str`** — Brief English description shown as tooltip or helper text.
- **`ui_variant: str`** — Visual style hint (`"primary"`, `"secondary"`, `"success"`, `"danger"`, or `"accent"`).

Example:

```python
@command_meta(
  label="Set Download Directory",
  description="Set the active download directory using an explicit path within the base download folder.",
  category=CommandCategory.SETTINGS,
  order=50,
  advanced=True,
  ui_variant="secondary",
)
class SetDownloadDirCommand(Command):
  name = "set_download_dir"
  ...
```

---

## 3. Add, Rename, or Reorder a Category

Categories are registered in two places right next to each other near the top of 
[`src/control/commands.py`](./src/control/commands.py):

1. Add a member to `CommandCategory`:

```python
class CommandCategory(str, Enum):
  SESSION = "session"
  SETTINGS = "settings"
  EXPORTS = "exports"
  ARCHIVES = "archives"
  REPORTS = "reports"
  UTILITY = "utility"
  MESSAGING = "messaging"  # new category ID
```

2. Add its display metadata to `CATEGORY_METADATA`:

```python
  CommandCategory.MESSAGING: CommandCategoryDefinition(
    id=CommandCategory.MESSAGING.value,
    label="Messaging",
    description="Send notifications and messages via Telegram.",
    order=55,  # controls section position relative to other categories
  ),
```

3. Assign one or more commands to `category=CommandCategory.MESSAGING` in 
their `@command_meta(...)` decorator.

> `CommandRegistry.register()` validates at startup that every command references a 
valid `CommandCategory` present in `CATEGORY_METADATA` and has a non-empty `description`. 
Empty categories (with no matching commands) are omitted from `GET /api/commands` unless 
explicitly requested via `?category=<id>`.

---

## 4. Edit Parameter Labels, Descriptions, or GUI Hints

Parameter definitions (both the normalized `params` array and the raw `params_schema` JSON
Schema) are introspected directly from the Pydantic `params_model` class associated with 
each command in [`src/control/commands.py`](./src/control/commands.py):

```python
class ExportWarehouseJournalParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  ref_date: str | None = Field(
    default=None,
    title="Reference Date",
    description="Target date (defaults to today). Supports YYYY-MM-DD, DD/MM/YYYY, or YYYYMMDD.",
    json_schema_extra={"format": "date", "placeholder": "YYYY-MM-DD"},
  )
```

- `title` -> `param.label`
- `description` -> `param.description`
- `ge`, `le`, `min_length`, `max_length`, `pattern` -> `param.constraints` (and JSON Schema keywords)
- `json_schema_extra={"format": "...", "placeholder": "..."}` -> `param.format` and `param.placeholder`

---

## 5. Applying & Verifying Changes

`src/control/commands.py` is part of the control server (it is **not** hot-reloaded by `DEVELOP=1`, 
which only reloads `MexalPupet`, `pages`, and `utils`). After editing `commands.py`, restart the 
`mex-puppet` service/container and verify the API output:

```bash
# List all categories and commands
curl -s http://localhost:8080/api/commands | jq .

# List only non-advanced commands in a specific category
curl -s "http://localhost:8080/api/commands?category=settings&include_advanced=false" | jq .

# Inspect a single command definition
curl -s http://localhost:8080/api/commands/export_warehouse_journal | jq .
```
