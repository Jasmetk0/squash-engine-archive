# První trvalá kopie Git ve Windows

**Bez výslovného rozhodnutí vlastníka nic nespouštěj s přepínačem -Save.** Toto není instalace plánovače. Git lze zachránit bez tokenu, bez WSL a bez trvale zapnutého počítače.

1. Připrav běžný účet ve Windows, místní pevný disk NTFS se zapnutou ochranou BitLocker, alespoň 2 GiB volného místa pro dnešní malý Git archiv, Git pro Windows a Python 3.11+. Ověř, že místní profil nepodléhá cloudové synchronizaci. Při chybě kontrol ochranu neobcházej.
2. V běžném 64bitovém Windows PowerShellu 5.1 stáhni pouze **archiv**. Po integraci použij následující příkazy. První příkaz předpokládá, že složka squash-engine-archive ještě neexistuje. Do té doby vyčkej na ověřenou verzi v buuk.
   
~~~powershell
git clone --branch buuk --single-branch https://github.com/Jasmetk0/squash-engine-archive.git
Set-Location squash-engine-archive
.\windows\Save-Git.ps1
~~~

3. Poslední příkaz pouze ukáže náhled. Po rozhodnutí vlastníka ulož a zkontroluj originály.

~~~powershell
.\windows\Save-Git.ps1 -Save
$root = Join-Path $env:LOCALAPPDATA 'SquashGitPortable'
python -E -s -S -B archive.py verify --root $root
~~~

V prvním výstupu po -Save ověř verified=true, git.missing=0, baseline_ids=20652 a prázdné failures. Samostatný offline příkaz verify znovu ověří všechny přítomné balíky i známé historické commity; požaduj verified=true, coverage_complete=true, baseline_ids=20652 a git.missing=0. Pokud chybí původní kontrolní soupis (například u starší zálohy), coverage_complete=false, i když integrita balíků prošla. Ulož si otisk git.snapshot samostatně mimo archiv. Ani úplné pokrytí známého soupisu nepotvrzuje existenci všech dříve zveřejněných dat. Příkaz s -Save můžeš později zopakovat. První spuštění vyžaduje internet, ověření hotové kopie funguje i bez něj. Git obsahuje původní jména, adresy a historický obsah. Balíky ani výpisy nikam nevkládej.


## Rozšířený ověřený soupis historie (volitelně)

Po integraci a kontrole schválené verze lze zvolit celý ověřený řetězec veřejné historie namísto pouze původního pevného seznamu. Nejprve v důvěryhodném checkoutu archivu načti veřejnou větev bez checkoutu jejího obsahu:

~~~powershell
git -c http.followRedirects=false fetch --no-tags https://github.com/Jasmetk0/squash-engine-archive.git "refs/heads/history:refs/remotes/origin/history"
.\windows\Save-Git.ps1 -Check
~~~

Až po samostatném rozhodnutí vlastníka spusť:

~~~powershell
.\windows\Save-Git.ps1 -Save -FullHistory
~~~

Přepínač FullHistory je povolen jen spolu se Save. Bez něj se dosavadní režim nezmění. Chybějící nebo neúplný lokální historický řetězec zastaví rozšířený sběr, nikoli tichý návrat k menšímu soupisu. Výchozí hranice auditu jsou 128 snímků a 512 MiB logických dat. Při překročení hranice nejprve prověř další postup; neobcházej kontrolu.

Přesný seznam cílových SHA, ověřený původní baseline, otisk cílové množiny a posloupnost veřejných snímků se uloží přímo v zapečetěném manifestu Git balíku. Ověření a záloha zachovávají všechny tyto soubory. Pozdější běžný režim nezapomíná uložené cíle, ani pokud dosud chybí jejich objekty. Nový rozšířený plán musí být pokračováním předchozího řetězce a nesmí zmenšit jeho množinu identit.

Při samostatném příkazu verify požaduj také git.recovery_plan.coverage_complete=true, missing=0, očekávaný počet candidates, history_tip a target_digest. Po obnově lze tyto hodnoty znovu spočítat offline bez původního checkoutu archivu. Kontrola ověřuje přesný uložený soupis, nikoli automaticky aktuální stav veřejného archivu. Manifest je vázaný stávajícím SHA-256 řetězcem; není nezávislým podpisem proti útočníkovi ovládajícímu všechny kopie. Uchovej poslední otisk odděleně podle stávajících pravidel. Starší zálohy bez rozšířeného důkazu zůstanou čitelné a žádné rozšířené pokrytí se u nich netvrdí.

## Přenositelná záloha

Na nezávislém šifrovaném disku zvol soukromou složku s ACL pouze pro aktuálního uživatele a SYSTEM podle [provozních pravidel](../docs/OPERATIONS.md). Windows kontrola podporuje pevné chráněné NTFS disky. Příklad počítá s už připravenou **prázdnou** složkou E:\\SeaPrivate. Cíle nesmí existovat. Název změň při každé další záloze. Po záloze disk odpoj.

~~~powershell
python -E -s -S -B archive.py backup --root $root --destination E:\SeaPrivate\backup-001
python -E -s -S -B archive.py restore --root E:\SeaPrivate\backup-001 --destination E:\SeaPrivate\check-001
python -E -s -S -B archive.py restore-git --root E:\SeaPrivate\check-001 --destination E:\SeaPrivate\mirror-001.git
~~~

Porovnej manifest_sha256 první dvojice a snapshot se zdrojem. Přenosná jednotka je **celá složka backup-001** včetně CHECKSUMS.json, kontrolního soupisu baseline-20652.tsv (pokud byl získán) a všech navazujících balíků. Po obnově ověř coverage_complete a git.missing; u neúplné zálohy zachovej dosažený stav a mezery eviduj. Přenos samotného posledního souboru objects.bundle může vynechat nezbytné předchůdce. Záloha neobsahuje přístupové údaje plánovače. Ulož ji vždy na šifrovaný disk, její obsah není sám o sobě zašifrovaný. Druhá složka na jednom zařízení nepokrývá selhání zařízení.

## Pravidelný režim

[Pravidelný archiv](PHASE3.md) používá vlastní oddělenou cestu. Vyžaduje samostatné rozhodnutí a pro originály Actions také oprávnění ke čtení. Pokud chceš rovnou aktivovat dlouhodobý sběr, zahrnuje i Git. Jednorázovou kopii ponech mimo pravidelnou instalaci. Před obnovou nejprve zastav běžící zápisy. Části obou archivů nikdy ručně nemíchej.
