# Obnova zdrojové historie a dohledání důkazů

Soukromé originály patří na šifrovaný disk vlastníka. Veřejný repozitář obsahuje kód, ověřitelné identifikátory a číselné projekce. [Aktivace Windows](../windows/PHASE3.md) vyžaduje samostatné rozhodnutí. Žádné původní výpisy nepřenášej do veřejného CI ani chatu.

## Jak vzniká seznam commitů

- Základem je [graf 20 652 commitů](https://github.com/Jasmetk0/squash-engine-archive/blob/49c0954d7801f53fa2b9f410601c28a0d39c3c23/commits.tsv). První synchronizace ho přečte z pevného commitu archivu a ověří připnutý SHA-256. Další cykly použijí místní kopii. Neshoda hlásí git_baseline a běžné kopírování současných referencí pokračuje.
- [Události](https://github.com/Jasmetk0/squash-engine-archive/blob/6d80b7e564a3ec39d8099e13de5ba91c0ebec382/events.tsv) obsahují 432 dalších nenulových identifikátorů před změnou nebo po ní. Z nich 382 bylo pozorovaných před 13. 12. 2026 20:01 UTC. Nejprve se zkusí 23 dřívějších špiček před přepisem, poté zbývající kandidáti. Vstup je přímo v history_targets.py a obsahuje pouze veřejně doložené SHA.
- Další kandidáti pocházejí ze všech verzí lokálních odpovědí včetně PR, review, běhů, artefaktů a předchozích referencí. Synchronizace porovná kandidáty s dostupným grafem včetně dřívějších balíků. Přenosy po nejvýše 24 SHA využívají společné rodiče. Odmítnutou skupinu skript dělí až do vyčerpání rozpočtu 32 doplňujících Git požadavků. Nevyřešený seznam se vrací do dalšího cyklu, ve kterém se pořadí mezer střídá.
- Původní reference zůstávají oddělené od lokálních ochranných referencí refs/sea-objects. Při obnově se kontroluje SHA-256 každého balíku, návaznost manifestů, Git bundle verify, shoda referencí a git fsck --full --strict. Identifikátor Git SHA-1 určuje objekt v původním formátu. Neukládej pracovní adresář do veřejného Git repozitáře.
- V reportu git.candidates zahrnuje i revize mimo aktuální větve. git.recovered_now je počet dodatečně získaných kandidátů v daném cyklu. git.missing značí nevyřešené případy. Nenulový počet vyžaduje další šetření. Prázdný výsledek nepokrývá neznámou minulost.

## Lokální dotazy

Použij pouze vlastní privátní kopii po kontrole podle [provozního návodu](OPERATIONS.md). Následující příklady používají cestu k nezávisle obnovenému bare repozitáři z tohoto návodu. Adresář musí být ověřený a nesmí obsahovat cizí konfiguraci. Nikdy nespouštěj obsah obnoveného enginu.

~~~powershell
$app = Join-Path $env:LOCALAPPDATA 'SquashArchiveV1\app'
$vault = Join-Path $env:LOCALAPPDATA 'SquashArchiveV1\vault'
python -E -s -S -B "$app\archive.py" related --root $vault 2169 --limit 3
Set-Location -LiteralPath 'E:\SeaPrivate\mirror-001.git'
$rev = git rev-parse HEAD
python -E -s -S -B "$app\git_trace.py" README.md --limit 5
python -E -s -S -B "$app\git_trace.py" README.md --revision $rev --lines 1,3
python -E -s -S -B "$app\git_trace.py" README.md --revision $rev --evidence
~~~

Pro konkrétní funkci použij místo README.md cestu ke zdrojovému souboru a přidej `--function jmeno_funkce`. Výběr najde změněné řádky s přesným identifikátorem, včetně volání. Bez revize hledá ve všech obnovených větvích pod zadanou cestou. S plným SHA sleduje přejmenování podle Git --follow. Při výběru řádků použije Git -L, vrací nejvýše 100 řádků, každý do 400 bajtů s indikací zkrácení. Náhled textu je omezen na 8 MiB.

`related` vrátí omezený počet verzí v každé kategorii, včetně starších SHA. Rozliší identitu souboru v PR, číslo pokusu, krok, shodu SHA a přímou vazbu na PR. Kategorie podle cesty jsou pouze vodítka. `--evidence` načte soubor z přesného commitu do velikosti 2 MiB. U podporovaných benchmarků je pořadí údajů řádek, pořadí, operace, metrika, hodnota, jednotka, hráči a týden. Značky rozhodnutí v dokumentaci jsou vodítkem k přečtení konkrétního řádku. Samy neprokazují schválení ani implementaci.

## Ověření a omezení

[Matice pokrytí](COVERAGE.md) uvádí dva dočasné testy bez checkoutu. Skript trial_git.py spouštěj výhradně v odděleném jednorázovém prostředí Linux bez soukromých údajů. Anonymně čte veřejné Git objekty, po testu zruší pracovní složky a vrátí počty. Na počítači vlastníka tento skript k uložení dat nepoužívej.

Po nasazení na buuk je očekávaný cyklus history v 00:17, 06:17, 12:17 a 18:17 UTC. Evidence má běžet denně v 03:49 UTC a kontrola Actions v pondělí 02:23 UTC. CI kontroluje podmínky, příkazy a přehrání dostupných dat. Živý časovač a zápis se potvrzují až podle události schedule, úspěšného výsledku a nového navazujícího snímku. Nespouštěj zdrojová workflow.
