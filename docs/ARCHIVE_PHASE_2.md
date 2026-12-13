# Druhá etapa · používání indexů

Všechny operace probíhají v archivu. Přístup ke Squash Enginu je jen pro čtení. Veřejné soubory mají stanovený seznam polí, typové kontroly a SHA-256. Uchovává se také stará verze každého snímku. Časové údaje v exportech jsou v UTC. Čas zdrojové události a čas pořízení snímku se liší.

| Větev a soubor | Význam jednoho řádku | Co je potřeba vědět |
| --- | --- | --- |
| [history / runs.tsv](https://github.com/Jasmetk0/squash-engine-archive/blob/history/runs.tsv) | Jeden známý běh, poslední pozorovaný pokus, stav, čas a hlavičkové SHA | První řádek obsahuje kurzor. Objem původních logů, kroky a artefakty nelze odvodit z počtu běhů. |
| [conversations / conversations.tsv](https://github.com/Jasmetk0/squash-engine-archive/blob/conversations/conversations.tsv) | PR, Issue, komentář, recenze, vlákno, komentář u řádku nebo záznam úpravy | Sloupce row a parent mají význam jen uvnitř jedné verze. Číselné id je identita obsahu, pokud ji GitHub poskytuje. Žádné původní znění. |
| [statistics / daily.tsv](https://github.com/Jasmetk0/squash-engine-archive/blob/statistics/daily.tsv) | Kalendářní den od založení, včetně nulových dnů | Všechny větve jsou součtem unikátních commitů. Sloupce buuk_ tvoří podmnožinu. Nesčítat obě skupiny. |
| [statistics / reports.tsv](https://github.com/Jasmetk0/squash-engine-archive/blob/statistics/reports.tsv) | Unikátní obsah kandidátního reportu | Nenalezené nebo nejednoznačné hodnoty zůstávají bez měření. Status unparsed neprokazuje, že soubor žádné výsledky neobsahuje. |
| [statistics / benchmarks.tsv](https://github.com/Jasmetk0/squash-engine-archive/blob/statistics/benchmarks.tsv) | Jedna číselná hodnota, metrika a jednotka s odkazem na veřejný blob | Identifikátor tvoří blob_sha, line a ordinal. JSON používá řádek 1, JSONL a Markdown skutečné číslo řádku. Viditelný commit je doklad výskytu souboru, měřená revize může být jiná. |
| [events / events.tsv](https://github.com/Jasmetk0/squash-engine-archive/blob/events/events.tsv) | Jedna událost z daného rozhraní | Kategorie se překrývají. Typ other zůstává evidován, bez předpokladu významu. Omezený feed Events má nejvýše 300 událostí z posledních 30 dní. |

## Jak číst denní čísla

Rozhoduje čas committera. Součet výskytů cest v rozdílech jednotlivých commitů je file_touches. Počet různých cest v konkrétním dni je distinct_paths. Součet druhého ukazatele za více dní může stejnou cestu započítat vícekrát. Přejmenování je pro reprodukovatelnost zpracováno jako odstranění a přidání. U binárních souborů se započítává dotčený soubor, bez vymyšlených počtů řádků.

U commitů bez rodiče se porovnává proti prázdnému stromu. Změny řádků a souborů vynechávají merge commity, aby nedošlo k běžnému dvojímu započtení. Tím se vynechávají i samostatné změny z řešení konfliktů. Kopie změny v jiném SHA po rebase může být započtena znovu. Kód určují přípony v daily.CODE včetně testů, komentářů a např. SQL. Celkový text zahrnuje i data, dokumentaci a generované soubory. Čísla nevyjadřují velikost aplikace ani produktivitu.

Otevření PR, jeho uzavření a merge mají vlastní datum. Sloučení patří mezi uzavření. Časy PR mají přednost před samostatným objektem Issue. V průběhu historie mohl být PR několikrát otevřen a uzavřen. Pro tyto případy ověř i historické události.

## Malé výstupy pro Work

Příklady se spouštějí v kódu archivačního repozitáře. Vytvoří jen místní pracovní kopie veřejných souborů. Privátní archiv není potřebný.

~~~sh
git fetch origin history conversations statistics events
git worktree add --detach ../sea-stats origin/statistics
git worktree add --detach ../sea-talk origin/conversations
git worktree add --detach ../sea-runs origin/history
python lookup.py ../sea-stats --day 2026-10-05
python lookup.py ../sea-talk --discussion 2169
python lookup.py ../sea-runs --run 46313646732
python verify_evidence.py ../sea-stats statistics
python verify_evidence.py ../sea-talk conversations
~~~

Podkladové soubory zůstávají na disku. Dotazy vracejí omezený JSON. U příkazu s datem se uvádějí všechna měření za den, u diskuse jen struktura a počty podle stavu. Historická verze vyžaduje příslušný Git commit datové větve. Při srovnání verzí nepoužívej pořadová čísla řádků jako trvalé identity.

## Automatizace a omezení

- Po integraci na buuk proběhne každých šest hodin běžná veřejná inventura a doplnění omezené dávky Actions. Samostatný úplný průchod Actions je naplánován na pondělí 02:23 UTC. Sdílí zámek s běžnou inventurou. Aktuálně pozorovaná ID se porovnávají s hlášeným počtem odděleně od historického sjednocení. Přijde-li více běhů během sběru, znovu se čte začátek seznamu.
- Denní workflow Historical evidence provádí samostatné projekce statistik, konverzací a událostí. Nová verze připojí předchozí commit jako rodiče. Výpadek jedné kategorie neodstraní starší výsledky. Každá větev má vlastní interval pozorování v metrics.json. Sleduj zejména gaps, more, stopped, změny počtů, datum posledního úspěšného běhu a stav Actions.
- Jednorázová rekonstrukce dlouhých konverzací pracovala s přesně určeným prvním snímkem. Vybrala i plné stránky, u kterých nebylo jisté, zda mají pokračování. Druhá nezávislá kontrola přečetla celou množinu kořenů, časy změny a počty. Nové nebo dotčené podstromy se načetly znovu. Změny bez změny času a počtu mohou zůstat do dalšího úplného průchodu neviditelné.
- Po budoucí lokální aktivaci s tokenem a rozpočtem alespoň 500 dotazů dostane úplný soukromý průchod diskusí nejvýše 350 dotazů z nastaveného limitu. Při úspěchu běží nejvýše jednou za 24 hodin. Přesná těla úspěšných odpovědí se ukládají do soukromého deníku. Texty komentářů a dostupných rozdílů dostanou vlastní verze pro FTS5. Nedostupné a redigované texty se nedomýšlejí. Pokud je odpověď omezena nebo skončí stránkování předčasně, nesmí se vydávat za úplný výsledek.
- Pro první záchranu bez plánovače použij [postup ve Windows](../windows/URGENT.md). Hromadné stahování ani dlouhodobá instalace nejsou zapnuté. Soukromá kopie na disku vyžaduje samostatnou ověřenou zálohu.

## Technické zdroje

[GitHub Actions a ruční stažení](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts), [GraphQL limity](https://docs.github.com/en/graphql/overview/rate-limits-and-query-limits-for-the-graphql-api), [recenze a vlákna PR](https://docs.github.com/en/graphql/reference/pulls), [události](https://docs.github.com/en/rest/activity/events), [aktivita repozitáře](https://docs.github.com/en/rest/repos/repos#list-repository-activities) a [historie úprav](https://docs.github.com/en/graphql/reference/users#usercontentedit).
