# Soukromá historie kódu

Pracuj pouze v důvěryhodném bare repozitáři vytvořeném [obnovou](OPERATIONS.md) na soukromém šifrovaném disku. Příkazy níže předpokládají již ověřenou instalaci archivu a cestu z příkladu obnovy. Repozitář musí být přístupný jen vlastníkovi a systémovému účtu. Kontrolu BitLockeru a ACL zajišťuje postup obnovy. Indexátor samostatně kontroluje formát repozitáře, odkazy, vedlejší soubory databáze a na POSIX vlastnictví a režim adresáře. Index i všechny odpovědi včetně názvů, ukázek a rozdílů jsou soukromé.

~~~powershell
$code = Join-Path $env:LOCALAPPDATA 'SquashArchiveV1\app\git_index.py'
Set-Location -LiteralPath 'E:\SeaPrivate\mirror-001.git'
python -E -s -S -B $code build
$rev = git rev-parse HEAD
python -E -s -S -B $code query --revision $rev --limit 20
python -E -s -S -B $code query --path README.md --since 2026-03-29 --until 2026-12-13
python -E -s -S -B $code query --symbol Engine.save
python -E -s -S -B $code version $rev README.md --size 4096
python -E -s -S -B $code blame $rev README.md 1
$previous = git rev-parse HEAD^
python -E -s -S -B $code compare $previous README.md $rev
~~~

V příkladech nahraď název symbolu, cesty a revize podle konkrétního projektu. Při změně cesty doplň u porovnání `--other-path`. Pro propojení s PR nejdřív najdi konkrétní SHA dotazem `archive.py related` podle [návodu](PRESERVATION.md). Dostupnost commitů v obou zdrojích prověř zvlášť.

## Význam odpovědí

- `build` vytvoří lokální odvoditelnou SQLite databázi sea-code.sqlite ve složce obnoveného repozitáře. Ukládá metadata a ukazatele na původní objekty. Nová historie se zpracuje po dávkách 96 commitů. Parametr `--max-commits 500` omezí jeden průchod. Opakování přeskočí hotové commity. Po přerušení se opakuje nedokončená transakce. Úplný průchod potvrzuje `remaining=0`. Změny hlav větví vyžadují nový průchod. Při obnově do nového adresáře index znovu sestav. Stejnou databázi nelze použít na užší množinu commitů.
- `query` používá UTC datum committera včetně obou mezí a plné SHA. Čas pozorování znamená dobu indexace. Každý commit má jedinou identitu bez ohledu na počet referencí. Kořeny se porovnávají s prázdným stromem, merge s prvním rodičem. Při agregaci činnosti vynech merge commity, aby se práce na vedlejší větvi nezapočítala znovu. Porovnání s druhým rodičem umožňuje `compare`. `added` a `removed` jsou počty podle Git numstat, binární změna má null. Git vyjadřuje úpravu řádku odstraněním a přidáním. Změny názvu R se skóre jsou odhad podobnosti Git od 50 %, se stropem 500 kandidátů pro nákladnou fázi. Hledej podle staré i nové cesty. Další stránka stejného neměnného snímku používá `--offset` s hodnotou `next_offset`.
- `--symbol` vyhledá přesný název nebo kvalifikované jméno přes FTS5 a AST. Předchozí a následující definice mají samostatný otisk řádků včetně dekorátorů. Změna souboru se stejnou definicí se také zobrazí. Strany `before` a `after` dovolují rozlišit přidání, úpravu a odstranění porovnáním dvojice otisků. Parser pracuje s běžnými soubory .py a .pyi v UTF-8 do 2 MiB jednou pro každý obsah. Nečitelný, větší nebo syntakticky nekompatibilní blob je v počtu `unparsed`. Ostatní jazyky zůstávají dohledatelné přes cesty a textové změny [git_trace.py](PRESERVATION.md). Žádný archivovaný modul se nespouští.
- `version` vrací přesnou stránku bajtů v base64 pro soubory do 16 MiB. `compare` používá diff dvojice objektů bez externích převodníků s limitem výstupu 32 MiB, stránkovaný po znacích. Obě operace podporují `--offset` a `--size` až 65536. Větší obsah zůstává v Git objektech pro offline čtení. `blame` vrací připsání řádku podle Git včetně SHA a původního čísla řádku. Nepotvrzuje autorství myšlenky. Objektové ukazatele Git LFS a submoduly samy neobsahují navázaná externí data.

Prohlížení nevyžaduje síť, AI ani pracovní checkout. Indexování používá lokální Git bez povolené síťové přepravy. Při chybě ponech původní balíky nedotčené, ověř jejich integritu a pro další pokus použij nové izolované pracovní místo.
