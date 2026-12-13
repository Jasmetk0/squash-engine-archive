# Matice pokrytí historie

Měření z 13. prosince 2026 jsou výchozí kontrolní body. Aktuální hodnoty jsou ve [snímcích](https://github.com/Jasmetk0/squash-engine-archive/tree/history). U konkrétního commitu čti vždy společně metrics.json, census.json a SHA256SUMS. Lokální archiv na počítači vlastníka není aktivován. Ve sloupci originálů je proto nula, i pokud se při testu podařilo obsah obnovit.

První úplné vyhodnocení veřejné projekce se eviduje odděleně podle ID běhu. Úspěch testu před zveřejněním se do trvalého pokrytí nepočítá.

## Co dokáže aktuální kód

| Kategorie | Veřejná část | Soukromé originály trvale | Meze a způsob ověření |
| --- | --- | --- | --- |
| Git, tagy, boční větve, PR head a test merge | SHA, rodiče, čas a mapy refů | 0 B | Bare obnova ověřena na aktuálně inzerovaných objektech. Bez důkazu o referencích odstraněných před sběrem. |
| Souborové verze, historie řádků a změny architektury | Topologie bez obsahu | 0 B | Stromy a bloby v balíku. Ověřit konkrétní cesty proti rodičům. Vývoj dokumentů a balíčků vyžaduje jejich obsah. |
| PR včetně draftů a uzavření bez merge, Issues | Časy, ID, stav a počty diskusních komentářů | 0 záznamů | PR jsou výrazně odlišené od Issues. Rozdíly lifecycle obou zdrojů počítá samostatná metrika. Zamítnutí nelze odvodit jen z uzavření. |
| Komentáře, reakce, recenze, schválení, inline diskuse | Počty vybraných typů | 0 záznamů | Detailní úlohy REST se doplňují průběžně. Uzavření vláken, skryté a odstraněné verze nemají kompletní pokrytí. |
| Úpravy textů a události | Bez textů | 0 záznamů | GraphQL vrací dostupné souhrny úprav. Čas poslední úpravy není důkazem původního znění. Omezený feed Events je doplněn aktivitou a časovými osami. |
| Actions, běhy a workflow | Stavové řádky a souhrny | 0 záznamů | Průběžné stránkování od nejstarších a nejnovějších běhů. Staré položky mohou zmizet, než se dostanou na řadu. |
| Joby, kroky, logy pokusů, checks, anotace, stavy | Bez textů | 0 B | Detailní REST fronta a karanténa vyžadují první skutečný místní průchod. Chybějící pokus nebo přístup se nesmí vydávat za úspěch. |
| Artefakty a důkazy testů | ID, běh, velikost, expirace | 0 B potvrzeno v místním archivu | Expirované položky nemusí API vůbec vrátit. Skutečné stažení, ověření a druhá kopie jsou samostatné cíle. |
| Benchmarky a regrese | Stav workflow bez publikace měření | 0 B | Git dokumenty a binární přílohy je třeba propojit. Katalog normalizovaných měření dosud není vytvořený. |
| Releases, milníky, štítky | Souhrnné počty | 0 záznamů | Čtení metadat podporováno. Binární přílohy releases potřebují zvláštní přenos. |
| Nastavení a další metadata | Jen bezpečné příznaky a počty | 0 záznamů | Repozitář, forks, rulesets, deployments, environments a čtení retence podle oprávnění. Auditní protokoly ani tajemství nejsou součástí veřejného archivu. |
| Wiki, Projects, Discussions, LFS, submoduly | Neověřený rozsah | 0 B | Příznak povolené funkce neprokazuje existenci obsahu. Nutné oddělené adaptéry a kontrola datového přenosu. |

## Kontrolní vzorek a riziko ztráty

Při prvním auditu v 19:43 UTC hlásil zdroj 14 557 commitů na buuk, 2 317 větví, 2 148 PR, 36 389 běhů a 8 775 artefaktů. Seznam artefaktů se při procházení změnil. Při dalším průchodu v 19:47 UTC bylo ověřeno 8 800 různých aktivních položek o velikosti 127 496 468 613 B. První expirace byla 13. 12. ve 22:04:10 UTC. Mezi průchody nelze předpokládat stejné jmenovatele.

[Samostatný test obnovy](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49155254055) zpracoval 4 675 referencí, 20 645 commitů a 149 854 objektů. Obnovil 59 012 790 B v jednom Git balíku na dočasném disku. Do větve history nepatří žádný bundle.

Ve vzorku osmi běhů bylo na prvních stránkách posledních pokusů 42 jobů, 325 kroků a pět artefaktů. V dostupných souborech workflow byly nalezeny lhůty 2, 7, 14 a 30 dnů. Ty neurčují globální nastavení retence. Čísla se aktualizují novým snímkem, výchozí měření se nepřepisují.
