# Evidence experimentů a srovnatelnost měření

~~~powershell
python -B project_memory.py experiments --number 2488
python -B project_memory.py experiments --subsystem replay --field outcome=failed
python -B project_memory.py experiments --sha ecdf78ffa25f32352c27218dd91f1fd3f3369db0
python -B project_memory.py experiments --field operation=save --limit 3
python -B project_memory.py experiments --field players=1040 --budget 4096
python -B project_memory.py experiments --comparable 2
~~~

## Dva druhy dokladů

`reviewed` obsahuje ručně prověřená veřejná tvrzení. Při čtení se ověřuje formát. Kvalita `reported` znamená, že autor zdroje uvedl výsledek. Archiv v této fázi nepřehrál experiment. O výsledku rozhoduje konkrétní zkouška, o přijetí změny samostatný doklad. Stav `recommend_against` je doporučení. Hodnoty `accepted` a `rejected` vyžadují výslovné rozhodnutí oprávněného vlastníka. Značky jako `DECIDED` popisují stav v dokumentaci. Merge ani dosažitelnost z buuk se z nich neodvozují.

| ID | Veřejné pozorování z 30. 12. 2026 | Hranice |
| --- | --- | --- |
| 1 | [CP-031](https://github.com/Jasmetk0/squash-tour-beta/issues/2488#issuecomment-8232536303) na ecdf78ffa úspěšně vyexportoval Compact po Fork a Restore, následná validace selhala. | Jedna kombinace historie. |
| 2 a 3 | [CP-039](https://github.com/Jasmetk0/squash-tour-beta/issues/2488#issuecomment-8234386942) uvádí dvě nezachycené změny při injekci do paměti. Pro kombinaci 1+2 platil HOLD, pro přidání 3 doporučení nepřijímat. | Selhala kontrola integrity, i když Replay hlásil úspěch. O spontánním výskytu při hraní ani rozhodnutí vlastníka to nevypovídá. |
| 4 | [CP-038](https://github.com/Jasmetk0/squash-tour-beta/issues/2488#issuecomment-8234277679) popisuje alternativu k 1+2, která obě injekce zachytila. | Bez důkazu zrychlení. U ID 2 až 4 chybí přesné veřejné SHA testované sestavy. |

Jde o malý výběr k uvedeným časům pozorování. Novější rozhodnutí doplň dalším záznamem. Číslo PR nebo Issue, autorovo `updated_at` a čas čtení `observed_at` mají odlišný význam. Odkaz na komentář může později ukázat upravený text. Veřejný katalog neuchovává jeho originál.

`benchmarks` vrací řádky z místního snímku statistics po kontrole manifestu a vazeb s reports pomocí benchmark_readiness. Číslo řádku tabulky patří odkazu na snímek. Trojice blob, řádek a pořadí uvnitř `record` odkazuje na původní měření podle [metodiky](EXPERIMENTS4.md). SHA vydavatele reportu nesmí nahradit SHA testovaného enginu. Žádné automatické propojení podle blízkosti data nebo názvu. Nula v hráčích či týdnu označuje neznámou hodnotu. `public_gaps` posuzuje jen operaci, hráče a týden.

Přesné filtry `--number`, `--subsystem`, `--sha`, `--field outcome=…`, `--field decision=…` a `--comparable` pracují pouze s ruční evidencí. `--sha` vybírá testovaný commit. Filtry `operation`, `metric`, `unit` a `players` vybírají měření. Bez omezení se nejdřív vypíšou ruční záznamy, poté veřejná měření. Platí stránkování a rozpočet [Project Memory](MEMORY_API.md). Kurzor se váže i na SHA-256 obsahu evidence. Používej stejný commit archivu. Dotaz vyžaduje 0 žádostí do sítě. Neomezený výběr načítá oba soubory TSV celé, i při krátké první stránce. Počet měření a počet pokusů nesčítej.

## Kdy lze hledat shodu

`--comparable ID` požaduje různé komentáře, různá plná SHA testovaného enginu, stejný subsystém a úplnou shodu všech polí kontextu kromě hodnoty. U ID 2 očekávej prázdnou stránku s `anchor_eligible=false`. Výchozí čtyři doklady neobsahují srovnatelný benchmark. Ani shoda podmínek neprokazuje nezávislost vzorků či významnost zrychlení. Program nepočítá procenta.

- Vyžaduje se `verified` po kontrole původního měření a parametrů nebo `replicated` po nezávislé reprodukci. Ulož jen dokončené měření s výslovně známou jednotkou a metrikou z dvojic benchmark_index.FIELDS. Timeout, zrušení, nedostupný výsledek a chybu eviduj odděleně bez číselné náhrady.
- Uveď platformu, operaci, počet hráčů, počáteční a koncovou sezonu i týden včetně, počet vzorků, způsob agregace a zahřátí. Neúplný kontext ponech v původním indexu. Konverze jednotek ani dopočty nejsou součástí výběru.
- Pro hardware, konfiguraci, scénář, testovací nástroj a sadu seedů použij samostatné SHA-256 výhradně z veřejných deklarovaných parametrů. Předem domluv stejné schéma, úplnost a pořadí hodnot. Otisk počítej z `project_memory.encode` nad shodně verzovaným slovníkem bez floatů. Zahrň model CPU, limity prostředků, OS, runtime, kompilaci a přepínače, vstupní data, režim měření a pořadí seedů podle kategorie. Nezahrnuj jména, identifikátory zařízení, přístupy ani soukromé hodnoty. Stejná třída runneru sama shodu hardwaru nezaručuje.

## Údržba

Nové veřejné pozorování přidej po ruční kontrole do REVIEWED v [experiment_catalog.py](../experiment_catalog.py) s novým kladným ID. Používej uzavřené slovníky, skutečné číslo a ID běžného komentáře Issue či PR. Za identitu pozorování považuj komentář, čas pozorování, variantu, zkoušku a měřenou revizi. Alternativa odkazuje na dřívější ID téhož subsystému. Více pozorování může popisovat jediný běh. Zákaz doplňování soukromých identifikátorů platí i pro příklady. Znovu spusť `python -B -m unittest discover -s tests -p test_experiment_catalog.py`. Referenční příklady syntetických dvojic a odmítnutí jsou v [testech](../tests/test_experiment_catalog.py). Obnova vyžaduje daný commit archivu a pro měření příslušný snímek statistics. Změny v evidenci nemění datové větve ani časovače.
