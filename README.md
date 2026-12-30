# Squash Engine Archive 1.0

Historie vývoje [Squash Enginu](https://github.com/Jasmetk0/squash-tour-beta) se skládá ze dvou částí. Veřejný přehled odpovídá na otázky o vývoji bez kopírování osobních údajů, diskusí nebo surových artefaktů. Po samostatné aktivaci může zabezpečený počítač uchovávat originály pro obnovu.

[Veřejné snímky](https://github.com/Jasmetk0/squash-engine-archive/tree/history) · [Stáhnout dashboard](https://github.com/Jasmetk0/squash-engine-archive/raw/refs/heads/history/index.html) · [Expirace v UTC](https://github.com/Jasmetk0/squash-engine-archive/blob/history/expiry.tsv) · [Běhy archivace](https://github.com/Jasmetk0/squash-engine-archive/actions/workflows/history.yml)


## Paměť pro vývojáře

[Začít bez Pythonu](packets/README.md) · [Project Memory API](docs/MEMORY_API.md) · [Experimenty](docs/CATALOG8.md) · [Analytika období](docs/PERIODS8.md) · [Stav dat](docs/AUDIT8.md) · [Přejímka](docs/ACCEPTANCE8.md)

## Druhá etapa

[Urgentní stažení ve Windows](windows/URGENT.md) · [Prioritní běhy](windows/PRIORITY.md) · [Metodika a dotazy](docs/ARCHIVE_PHASE_2.md)

| Hledám | Otevřít |
| --- | --- |
| Počty po dnech, soubory a změny řádků | [Denní historie od 29. března 2026](https://github.com/Jasmetk0/squash-engine-archive/blob/statistics/daily.tsv) |
| Dostupné běhy Actions | [Index běhů](https://github.com/Jasmetk0/squash-engine-archive/blob/history/runs.tsv) |
| PR, recenze, komentáře a úpravy | [Přehled diskusí](https://github.com/Jasmetk0/squash-engine-archive/tree/conversations) |
| Naměřené hodnoty a doklady | [Měření](https://github.com/Jasmetk0/squash-engine-archive/blob/statistics/benchmarks.tsv) a [katalog reportů](https://github.com/Jasmetk0/squash-engine-archive/blob/statistics/reports.tsv) |
| Pohyby větví a historie událostí | [Události a mezery](https://github.com/Jasmetk0/squash-engine-archive/tree/events) |

Každá větev je samostatný časový řez. Počet indexovaných identit a počet zálohovaných originálů jsou odlišné ukazatele. Místní úložiště zůstává bez aktivace vypnuté.

## Jak číst historii

- **Co přibylo v projektu** ukazují měsíční grafy a časová osa. Dashboard stáhni jako HTML a otevři v prohlížeči. Funguje offline.
- **Kde změna vznikla** ukazuje graf commitů včetně nedokončených větví. Jednotlivé verze indexů lze porovnat přes historii větve history.
- **Co je ohrožené** ukazuje expiry.tsv seřazený podle expirace. Záznam o artefaktu neznamená, že je jeho obsah v bezpečí.
- **Co bylo skutečně uloženo** rozlišují [matice pokrytí](docs/COVERAGE.md), metrics.json a místní výsledek ověření. Aktivní zdroj se mění i v průběhu jediného čtení.

## Dokumentace

| Dokument | Účel |
| --- | --- |
| [Master](docs/MASTER.md) | Rozsah, odpovědnosti, pravidla pro originály a citlivá data |
| [Architektura](docs/ARCHITECTURE.md) | Tok dat, formáty, výpadky a integrita |
| [Provoz](docs/OPERATIONS.md) | Krátké dotazy pro Work a Codex, zálohování a obnova |
| [Windows](windows/README.md) | Neaktivní instalátor, předpoklady budoucího zapojení bez WSL |
| [Technické podklady](docs/RESEARCH.md) | Dokumentace GitHubu, Gitu a srovnání otevřených nástrojů |
| [Plán](docs/ROADMAP.md) | Neověřené kroky, mezery a další etapy |

Automatizace využívá Python, jeho standardní knihovnu a Git. Zdroj je výhradně pro čtení. Plánovaná veřejná synchronizace vyžaduje workflow na výchozí větvi archivu. Místní sběr a přístup k originálům vyžadují zvláštní aktivaci vlastníkem. Běžné běhy nevolají AI.
