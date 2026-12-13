# Záchrana místních souborů a pokračování přenosu

Soukromou synchronizaci zapíná pouze vlastník podle [návodu pro Windows](PHASE3.md). Příkazy níže spouštěj **až po prvním úspěšném místním sběru metadat**. Pracují bez sítě a bez tokenu. Zastav plánovanou úlohu a počkej na dokončení aktivního přenosu. Zachovej původní soubory v soukromé složce mimo Git a cloud na šifrovaném disku.

## ZIPy uložené v prohlížeči

V PowerShellu v ověřené kopii **squash-engine-archive** zvol příslušnou vstupní složku. Tato ukázka používá první ruční dávku.

~~~powershell
$vault = Join-Path $env:LOCALAPPDATA 'SquashArchiveV1\vault'
$files = Join-Path $env:LOCALAPPDATA 'SquashZachrana-46313646732'
python -E -s -S -B -X utf8 .\urgent.py --root $vault --into-vault --import-dir $files
~~~

Skript vezme v úvahu jednotlivé běžné soubory přímo ve složce. Přeskočí odkazy, vícenásobně odkazované soubory a podadresáře. Nikdy nic nerozbaluje. Páruje podle velikosti a SHA-256 uloženého dříve v místní inventuře. Názvu souboru nevěří. Lze tak doplnit i dříve expirované položky. Pokud archiv ještě neviděl použitelný otisk, uchovej ZIP odděleně. Nulu importovaných položek nelze považovat za potvrzení jejich integrity.

## Přenos z jednorázové záchrany

Nahraď ID skutečným identifikátorem své jednorázové složky. Zvol v ní adresář vault, nikoli složku objects. Použij jen vlastní ověřené soukromé úložiště.

~~~powershell
$vault = Join-Path $env:LOCALAPPDATA 'SquashArchiveV1\vault'
$source = Join-Path $env:LOCALAPPDATA 'SquashRescue-ID\vault'
python -E -s -S -B -X utf8 .\urgent.py --root $vault --into-vault --from-rescue --import-dir $source --max-mib 16384
python -E -s -S -B -X utf8 .\archive.py verify --root $vault
~~~

Import z nouzové sady vyžaduje kontrolu deníku a shodu zachráněných bajtů s inventurou původní odpovědi. Každý úspěšný přenos se ihned zapíše do hlavního deníku s otiskem, původem a odkazem na stav nouzové sady. Původní nouzové úložiště zachovej i s těly odpovědí. Program přenáší spárované artefakty, nikoli celý nouzový archiv. Protokol má původ manual, emergency, github nebo object při opětovném použití již ověřeného objektu.

Výchozí rozpočet offline importu je 5 120 MiB. Výsledek imported je počet nově spárovaných identifikátorů, copied_bytes počet přenesených bajtů, stored_bytes celková ověřená jedinečná velikost binárních objektů. remaining_known v ručním režimu zahrnuje i další známé položky mimo vstupní složku. U nouzové sady ukazuje nevyřízené položky ze sady s dostupným otiskem. Pole orphans uvádí osiřelé objekty. Po přerušení opakuj stejný příkaz. Pro aktuální výsledek hned po importu použij verify, pravidelný report se aktualizuje při další synchronizaci. Nezapomeň [ověřit zálohu](../docs/OPERATIONS.md) a obnovit plánování.

## Chování při výpadku

Při síťové synchronizaci se lze vrátit k částečnému artefaktu s předem známou velikostí a SHA-256. Nový požadavek si vždy vyžádá novou dočasnou adresu. Pokračování vyžaduje přesný rozsah, shodu velikosti a kontrolní součet celého souboru. Při ignorování rozsahu se obsah stáhne znovu od začátku, až se vejde do rozpočtu. Do té doby zůstává stav range_unavailable. U logů bez důvěryhodného otisku se opakuje celý nedokončený soubor.

Rozpracované bajty uvádí unverified_partial_bytes. Nejsou součástí ověřených uložených originálů ani studené zálohy. Fronta dává při shodné expiraci přednost vazbě na dříve identifikovaná historická SHA a menším přenosům. Na začátku další fáze vyhrazuje první příležitost nejdéle odloženému artefaktu. U souborů větších než zbylý rozpočet ponechává část prostoru na další položky. Nedostatek kapacity celého disku, zákaz rozsahů na serveru a expiraci před skončením přenosu nemůže vyřešit pořadí ve frontě.
