# Squash Engine Archive 1.0

Historie vývoje [Squash Enginu](https://github.com/Jasmetk0/squash-tour-beta) se skládá ze dvou částí. Veřejný přehled odpovídá na otázky o vývoji bez kopírování osobních údajů, diskusí nebo surových artefaktů. Po samostatné aktivaci může zabezpečený počítač uchovávat originály pro obnovu.

[Veřejné snímky](https://github.com/Jasmetk0/squash-engine-archive/tree/history) · [Stáhnout dashboard](https://github.com/Jasmetk0/squash-engine-archive/raw/refs/heads/history/index.html) · [Expirace v UTC](https://github.com/Jasmetk0/squash-engine-archive/blob/history/expiry.tsv) · [Běhy archivace](https://github.com/Jasmetk0/squash-engine-archive/actions/workflows/history.yml)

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
