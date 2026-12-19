# Py5e

**Py5e** is an interactive character sheet for the fifth edition of *Dungeons & Dragons*, built to be used at the table. It tracks ability uses, spell slots, equipment, items, and hit points during a session, and stores each character in a single plain-text file.

It is written in Python with the Qt (PySide6) toolkit and ships as a fully self-contained, portable Windows executable - no installation, runtime, or dependencies required.

## Features

- **Core statistics** - Hit Points, temporary HP, Armor Class, movement speed, the six ability scores, and proficiency bonus, with saving throws and automatic skill modifiers.
- **Skills** - proficiency and expertise markers, passive Perception/Insight/Investigation and initiative values, support for the Jack of All Trades feature, and custom skills: add your own (Edit > Custom Skills...), each bound to the ability score it scales with and treated exactly like a builtin - training marks, bonuses, equipment and feature modifiers, and ability maximums.
- **Abilities** - track limited-use abilities and expend or reset them on a Short Rest, Long Rest, or daily. Maximum uses can be a fixed number or derived from a skill or ability score (for example, your Charisma modifier for Bardic Inspiration).
- **Equipment** - equip and unequip gear with a click. Every item is a weapon, armor, or other: armor replaces your base AC and caps your Dexterity bonus (only one armor may be worn at a time), weapons show an attack bonus and damage that account for proficiency and independent to-hit/damage ability scaling, and everything else grants flat bonuses. Stat bonuses apply immediately.
- **Features** - passively grant stat modifiers and carry a description.
- **Inventory** - items with quantities, plus gold.
- **Spells** - a spellbook organized by level (cantrips through 9th) with spell-slot tracking, prepared-spell toggles, and full descriptions pulled automatically from the 5e.tools database.
- **Rests** - Short Rest, Long Rest, and Next Day reset the right abilities and hit points in one click.
- **Notes** - a free-form notes page per character.
- **Quality of life** - an unsaved-changes indicator, Ctrl+S to save, a confirmation prompt before closing, per-sheet font size and color themes, and right-click menus to edit, delete, or reorder abilities, equipment, features, items, and spells.

## Getting started

Py5e is a standalone executable. Place it in a folder you can write to and run it - that's all there is to it.

> **Keep Py5e in a writable folder.** At startup Py5e downloads current spell data and, when a newer version is available, the update itself into the folder Py5e is installed in. Running it from a protected location such as *Program Files* will break automatic updates.

## Using Py5e

On launch, Py5e checks for updates and then shows a **character selection** screen listing the `.5e` files in its folder. Choose **New Character** to start a sheet, or select an existing file to open it.

The main window is organized into four tabs:

| Tab | Contents |
| --- | --- |
| **Character** | Name, class, HP and temp HP, AC, speed, ability scores, skills, languages, proficiencies, abilities, equipment, and features. |
| **Spells** | The character's spellbook and spell slots, by level. |
| **Inventory** | Carried items and their quantities. |
| **Notes** | Free-form session notes. |

The menu bar provides:

- **File** - Save, Save As..., Save and Quit, Quit
- **Add** - Ability..., Equipment..., Feature..., Item..., Spell...
- **Edit** - Character... (name, class, scores, skills, and other details), Custom Skills... (add, edit, or remove the character's own skills, each bound to the ability score it scales with), and Remove... (a reminder that deleting is done by right-click)
- **Display** - Colors... (the sheet's background and font colors, which theme the whole session), and Display Options... (the sheet's font size, and how the ability/skills column is laid out: a flat list in which every skill names the ability that drives it, or each skill grouped under its ability score)
- **Rest** - Short Rest, Long Rest, Next Day

Right-click any ability, piece of equipment, feature, item, or spell to **Edit**, **Delete**, or **Move Up / Move Down** it.

## Character files

Each character lives in a single `.5e` file - a plain-text, human-readable TOML document: character details, then abilities, equipment, features, spells, inventory, and custom skills as tables, plus a notes block. Because they're just text, you can back them up, keep them in version control, or hand-edit them in any text editor. Older `.5e` files in the previous format keep loading, and upgrade themselves the first time you save them. Sheets are saved to the folder Py5e lives in; Save As... proposes that folder (or the current sheet's folder) by default.

## Technical notes

- **Automatic updates** - Py5e queries the GitHub releases API once at startup. The request is unauthenticated and subject to GitHub's rate limit (60 requests per hour per IP), which ordinary use stays well below. Any downloaded update is verified against its published SHA-256 checksum before it is used.
- **Spell data** - spell descriptions come from the 5e.tools database, downloaded automatically on first run and refreshed by updates.
- **Crash log** - if something unexpected happens, the details are written to a log file in your system's temporary folder and its path is shown, so a problem can be reported with full context.

## Building from source

See [BUILDING.md](BUILDING.md) for the full guide. In short: `python scripts/build.py`
builds `dist/Py5e_<tag>.exe` and stops - nothing is tagged, pushed, or published - so
the binary can be tested by hand first. `python scripts/build.py --release` then reuses
that exact binary (proven by a build sidecar) and publishes the GitHub release. The
version is generated at build time from the release tag; the source tree never
hardcodes it.

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

## Attribution

Py5e is an unofficial, fan-made tool. *Dungeons & Dragons* fifth edition is a product of Wizards of the Coast. Spell data is sourced from the 5e.tools project.

Py5e was created by Anthony Taylor, who wrote the program from July 2021 through November 2026. Since November 2026, it has been maintained and updated by Anthony Taylor with assistance from Qwen3.8:27B and Qwen4-35B-A3B.