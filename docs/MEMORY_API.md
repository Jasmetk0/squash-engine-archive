# Project Memory pro Work a Codex

Rozhraní v1 čte veřejné indexy v ověřené kopii **squash-engine-archive**. Nevyžaduje API token, model ani vektorovou databázi. Při prvním použití nebo po změně snímků aktualizuj místní reference v kořeni tohoto archivu. Příkaz nic nepublikuje.

~~~powershell
git -c http.followRedirects=false fetch --no-tags https://github.com/Jasmetk0/squash-engine-archive.git "refs/heads/history:refs/remotes/origin/history" "refs/heads/statistics:refs/remotes/origin/statistics" "refs/heads/conversations:refs/remotes/origin/conversations" "refs/heads/events:refs/remotes/origin/events" "refs/heads/attempts:refs/remotes/origin/attempts"
python -B project_memory.py packet --number 2169 --budget 4096 --limit 5
~~~

Každý dotaz vrátí jeden řádek JSON. Pole `source` identifikuje archiv, `evidence` uvádí SHA snímku, soubor a čas dokončení pozorování v UTC. Položka obsahuje tabulku, fyzické číslo řádku a hodnoty původního veřejného řádku jako řetězce. Čas události se může lišit od času snímku. Jednotlivé větve mohou mít různá data pozorování. Ověření SHA-256 proti manifestu v témže commitu kontroluje konzistenci. Používej důvěryhodnou kopii Git a ověřené reference.

## Krátké dotazy

~~~powershell
python -B project_memory.py coverage --budget 8192 --limit 10
python -B project_memory.py daily --since 2026-10-05 --until 2026-10-05
python -B project_memory.py timeline --number 2169
python -B project_memory.py conversations --number 2169 --field kind=review
python -B project_memory.py events --field type=force_push
python -B project_memory.py unmerged --since 2026-11-01
python -B project_memory.py benchmarks --field operation=save --limit 3
python -B project_memory.py reports --field status=unparsed
python -B project_memory.py runs --run 23940300387
python -B project_memory.py expiry --limit 3
python -B project_memory.py refs --field kind=pull_head
python -B project_memory.py commits --limit 4
~~~

- `--sha` přijímá přesně 40 malých hexadecimálních znaků. U běhů porovnává hlavičkové SHA, u událostí oba konce změny, u PR hlavičkové SHA a skutečné začlenění, u reportů a měření commit nebo blob.
- `--field` je jediná přesná podmínka sloupec=hodnota nad vybranou tabulkou. Filtr `--since` a `--until` zahrnuje oba mezní dny UTC. U PR a běhů rozhoduje datum vytvoření, u měření čas zařazení reportu do Git, u expirací datum expirace. Řádky bez data se při časovém filtru vynechají.
- `packet` spojuje PR či Issue s diskusí a událostmi podle čísla. Výběr testů a měření používá pouze shodu uloženého SHA s hlavičkou nebo sloučením PR. Zahrnuje omezenou podmnožinu vazeb. Shoda SHA s reportem sama neurčuje měřenou revizi. Pro konkrétní soubory a změny použij místní `archive.py related` a obnovenou kopii Git.
- `unmerged` vybírá PR zavřená bez zaznamenaného sloučení. Neprokazuje, že nápad nebyl převzat jinou cestou. `coverage` počítá řádky indexu. Stav originálů je neznámý. `runs` zobrazuje poslední pozorovaný pokus. `expiry` vychází z časově omezeného soupisu.
- Pořadí odpovídá řádkům snímků. `--limit` povoluje 1 až 100 řádků, `--budget` 512 až 65 536 bajtů včetně hlavičky a LF. Výchozí hodnoty jsou 5 a 4 096. Další stránku získáš opakováním dotazu s `--cursor` a hodnotou `next`. Hodnota null znamená konec. Po změně snímku nebo filtrů začni od první stránky. Pokud se nevejde ani jeden záznam, program odmítne požadavek bez výpisu dat. Zvětši limit bajtů.

## Soukromá volba code

Volání `project_memory.py code --symbol score --limit 3` vyžaduje sestavený [lokální index Git](GIT_INDEX.md). Spouštěj jej z chráněného obnoveného bare repozitáře s absolutní cestou ke skriptu archivu. Přijímá i `--path`, `--sha`, časový interval a stránkování. Výsledky mohou obsahovat neveřejné názvy cest a symbolů. Nepředávej je automaticky žádné službě. Pro webový Work použij prověřený veřejný JSON nebo konkrétní snímek, soubor a řádky z pole evidence.

## Reprodukovatelné měření

Spusť `python -B memory_measure.py` v kopii archivu s aktuálními pěti referencemi. Pořadí scénářů je PR 2169, balíček pro PR 2169, den 5. října 2026, běh 23940300387, přepisy větví, operace save, zavřená nesloučená PR a pokrytí. `input_bytes` měří úplné TSV příslušných tabulek. `output_bytes` měří přenositelný JSON první stránky včetně LF. Pole `more` upozorňuje na pokračování. `load_us` zahrnuje místní Git, ověření dat a přípravu snímku, `query_us` výběr a serializaci. Jde o bajty, bez převodu na tokeny. Výběr výrazně omezuje objem předávaných dat. Místní proces stále načítá potřebné tabulky celé.

## Předchozí pokusy Actions

Pro jednotlivý běh slož výsledek ze dvou dotazů. Snímek runs obsahuje poslední pozorovaný pokus. Snímek attempts obsahuje dřívější pokusy a u každé položky okamžik vstupní dávky v UTC. Spojuj vždy dvojici id a run_attempt, stejné dvojice započítej jednou. Při různých časech snímků mohou existovat rozdíly.

~~~powershell
python -B project_memory.py runs --run 35592172371
python -B project_memory.py attempts --run 35592172371
~~~

Příkaz `python -B attempt_index.py verify` anonymně načte oba veřejné indexy a ověří jejich integritu. Zkontroluj hodnotu missing. Nulová hodnota se vztahuje pouze ke známým číslům pokusů. Neprokazuje existenci logů.

## Reálné měření prvních stránek

[Integrační zkouška](https://github.com/Jasmetk0/squash-engine-archive/actions/runs/49174904998) přečetla a typově ověřila 114 380 řádků v jedenácti tabulkách pěti veřejných větví. Časy ukazují jeden běh na Linuxu. Sloupec vstup udává součet délek příslušných TSV souborů. Výstup je JSON včetně odkazů na zdroje, časů, stránkování a závěrečného znaku nového řádku.

| Dotaz | Vstup B | Odpověď B | Příprava ms | Dotaz ms |
| --- | ---: | ---: | ---: | ---: |
| PR 2169 v časové ose | 328 691 | 487 | 7,883 | 2,034 |
| Kontext PR 2169, prvních 5 řádků | 10 710 002 | 1 815 | 76,495 | 8,124 |
| 5. říjen 2026 | 22 430 | 893 | 7,081 | 0,694 |
| Actions 23940300387 | 4 595 586 | 493 | 26,263 | 32,172 |
| Přepisy větví, prvních 5 | 4 798 089 | 1 873 | 30,081 | 6,421 |
| Měření Save, prvních 5 | 587 385 | 1 787 | 9,374 | 0,399 |
| Uzavřená PR bez sloučení, prvních 5 | 328 691 | 1 610 | 6,793 | 0,817 |
| Pokrytí, prvních 10 položek | 13 685 899 | 2 173 | 96,932 | 0,234 |

Velikosti nejsou počty tokenů. Dotaz vybere omezenou podmnožinu dat. Místní proces načítá i celé vybrané tabulky. Při používání webového Worku lze požádat o příslušný veřejný balíček pro konkrétní číslo PR a limit bajtů. Bez přístupu ke spustitelnému prostředí může Work použít konektor GitHub a přečíst přímo záznamy v datových větvích. Soukromé indexy, nezkrácené balíky ani přihlašovací údaje do chatu neposílej.

## Project Memory 2.0

Pro rychlou práci bez instalace začni [výběrem veřejného balíčku](../packets/README.md). V důvěryhodném checkoutu archivu fungují tyto příkazy i bez datových větví.

~~~sh
python -B project_memory.py task --topic replay --focus sets
python -B project_memory.py packet --topic masters --as-of 2026-12-29T07:06:03Z
python -B project_memory.py task --topic workers --target-sha ecdf78ffa25f32352c27218dd91f1fd3f3369db0
python -B project_memory.py task --topic five --as-of 2026-12-30T22:29:32Z --limit 20 --budget 8192
python -B project_memory.py task --topic five --as-of 2026-12-30T22:29:32Z --known-by 2026-12-30T22:29:32Z
~~~

`--as-of` je horní mez času zdroje, jinak aktuální UTC. Výchozí režim je zpětná rekonstrukce, pozdější přezkoumání ukazuje `reviewed_later`. Přidáním `--known-by` omezíš i datum ručního přezkoumání. Dostupnost archivu k danému okamžiku navíc vyžaduje kontrolu dobového Git commitu. Pro samostatnou historickou přejímku použij stejnou hodnotu obou mezí a dobovou kopii archivu. Přítomnost commitu v dnešní historii nedokazuje jeho tehdejší zveřejnění.

`--focus` je přesné ID v souboru. `--target-sha` vyžaduje uvedený commit enginu. Neznámou revizi ani SHA publikace nepřiřazuje. Výsledek bez shod nedokládá neexistenci, chybu ani přijetí změny. U vybraného výřezu zkontroluj i celé téma, zejména související neúspěchy. `limits` a `failed_gates` platí pro celou aktuální selekci, i když se první stránka zkrátí. `age_s` měří stáří k řezu. `older_than_day` je mechanická hranice přes 86 400 sekund, nikoli výrok o platnosti nebo provozní lhůtě.

### Přírůstková aktualizace

Po poslední stránce ulož `evidence.packet_id` a SHA archivu. Identifikátor váže obsah, pořadí a rozsah předchozích položek. V novější důvěryhodné revizi archivu použij stejné téma a filtry. Příklad v PowerShellu je reprodukovatelný také na jedné nové revizi.

~~~powershell
$old = python -B project_memory.py task --topic five --as-of 2026-12-30T22:29:32Z --limit 20 --budget 8192 | ConvertFrom-Json
python -B project_memory.py refresh-packet --topic five --previous $old.evidence.packet_id --as-of 2026-12-30T22:39:15Z
~~~

Přírůstek obsahuje nové položky za přesně ověřeným prefixem. Při opravě, změně pořadí, odebrání záznamu nebo nekompatibilním filtru dotaz skončí bez výpisu. Obnov celý výběr. Při stejných položkách je přírůstek prázdný. Přepočítej stáří předchozích položek k novému času i v tomto případě. Program vždy přečte jeden malý místní soubor. Přírůstkový je výstup. Kurzor další stránky se kontroluje proti výběru a snímku. Nenahrazuje token posledního přijatého balíčku.

### Dotazy nad veřejnými indexy

Po načtení pěti referencí výše můžeš pokračovat následujícími příkazy.

~~~sh
python -B project_memory.py context --number 2169 --budget 8192
python -B project_memory.py context --subsystem replay
python -B project_memory.py context --sha a67574fa6f28b89820ff3126b68d9f07d05cae7f
python -B project_memory.py experiments --field operation=save
python -B project_memory.py periods --group week --subsystem storage
python -B measure_memory8.py
~~~

Původní `packet --number` zůstává dostupný. `context` přijímá právě jeden klíč. Číslo spojuje PR či Issue, diskuse a události. Jen hlavička PR, skutečné merge SHA nebo ruční doklad zakládají vazbu na revizi. Vyhledání přes SHA nerozšiřuje dotaz na jiné revize téhož PR. Stejné SHA může patřit více PR. Pokus musí odpovídat číslu běhu, workflow a hlavičce. Neznámé logy se nedopočítávají. Počty chybějících pokusů platí vůči číslu posledního pozorovaného pokusu, zvlášť se hlásí řádky mimo očekávaný rozsah. Přítomnost commitu v grafu všech větví nedokládá přijetí.

`task_topics` doporučuje navazující témata, nikoli další prokázanou vazbu. Všechny tři nové indexové dotazy v CLI počítají stáří pozorování v sekundách. Pro opakování zadej `--age-at` s pevným UTC za posledním pozorováním. Staré veřejné dotazy tuto volbu podporují též. Čas zobrazení nefiltruje historii. Změnu času pozorování mezi zdroji sleduj vždy přímo v evidence. Úplná [historie PR](PR_HISTORY.md) je nákladnější. [Experimenty](CATALOG8.md) odlišují kontrolované výroky od řádků měření a [období](PERIODS8.md) přiznávají hranice přiřazení k subsystému.

### Údržba a soukromí

Všechny veřejné soubory v packets jsou ručně upravené a kontrolované. Přidání vyžaduje revizi polí, veřejného původu a přesného Git blobu v PINS. Zdrojové texty, cesty, neveřejné sestavy, osobní údaje, logy, obsah příloh a chráněná sportovní data nepřebírej. Při změně publikační politiky nejprve předlož návrh vlastníkovi. Nenapojuj automatický export ani privátní index. Zveřejněné označení chyby v experimentu nedokazuje chybu při běžné hře.
