# Ruční archiv metadat a Git bez plánovače

Volitelná alternativa k pravidelné instalaci. **Výchozí stav je vypnuto.** Nezachraňuje binární logy ani ZIPy; na ně slouží samostatná [nouzová záchrana](URGENT.md). Používá existující sběrač se stropem binárního přenosu nula. Uchovává dostupné odpovědi API (PR, issues, diskuse, recenze, historie, metadata běhů), jejich dostupné verze a Git historii; konkrétní pokrytí závisí na API, oprávněních, rozpočtu a čase. Nejde pouze o malý veřejný index. Obsah je soukromý.

## 1. Příprava

Běžný 64bitový Windows PowerShell 5.1, Git pro Windows, skutečný Python 3.11+, aktivní šifrování BitLocker, NTFS, místní profil mimo Git, sdílení a cloud. Minimálně 2 GiB volného místa je pouze vstupní kontrola, nikoli odhad úplné kapacity; doporučujeme mít podstatnou rezervu i pro obnovu. Používej schválený čistý checkout archivačního repozitáře. Nepoužívej zdrojový engine.

```powershell
.\windows\Manual-Metadata.ps1
```

Bez parametrů jen náhled: nevytváří soubory, nepřenáší data a nevyžaduje token.

## 2. Až po rozhodnutí vlastníka

```powershell
.\windows\Manual-Metadata.ps1 -Collect
```

Toto je omezený anonymní sběr s rozpočtem 45 požadavků REST. Pro větší dávku a zpřístupněné historie úprav lze výslovně zvolit:

```powershell
.\windows\Manual-Metadata.ps1 -Collect -WithToken
```

Vytvoř krátkodobý fine-grained token pouze pro čtení jediného zdrojového repozitáře (Contents, Metadata, Pull requests, Issues, Actions a další jen pokud jsou nutné). Vkládá se pouze do skryté výzvy na vlastním počítači, nikdy do příkazu nebo chatu. Rozpočet sběrače je 750 požadavků včetně jeho vyhrazených částí; Git má samostatná omezení. Token se předává pouze do prostředí dočasného procesu; neukládá se do souboru, plánovače ani profilu. Po použití ho lze zneplatnit na GitHubu.

Soukromá data jsou ve složce `%LOCALAPPDATA%\SquashArchiveManualV1\vault`, oddělené od přenosné Git kopie i pravidelné instalace. Příští ruční spuštění naváže na stejný deník a frontu. Po ukončení procesu se nic dalšího neplánuje. Počítač nemusí zůstat zapnutý. Během vypnutí ale mohou zdrojová data expirovat. Ruční režim neprovádí automatické aktualizace ani neslučuje oddělené archivy.

## 3. Kontrola bez internetu

```powershell
.\windows\Manual-Metadata.ps1 -Verify
```

Kontrola existující kopie znovu přehraje deník, ověří SQLite/FTS a Git balíky. Při dokončeném sběru se spouští automaticky také po -Collect, i když sběr skončil návratovým kódem chyby. Zobrazený JSON obsahuje jen výslovně povolené souhrnné počty, příznaky a SHA programu. Neposílá názvy, texty, cesty ani přihlašovací údaje. `integrity_verified=true` znamená, že kontrola metadat i Git prošla; není to důkaz úplnosti, nezávislé zálohy nebo obnovení všech historických objektů. Sleduj zejména `sync_exit`, `verify_exit`, `paused`, `backlog`, `partial`, `gaps` a dostupné počty. Chybějící údaje nejsou nuly. Při chybě zachovej soubory, neoslabuj ochranu.

Podrobné místní výsledky jsou v soukromém dashboardu a reportu. Nevkládej celé výpisy do chatu. Pro nezávislou zálohu použij [provozní návod](../docs/OPERATIONS.md) s kořenem ručního archivu. Záloha musí být na dalším šifrovaném disku a musí projít obnovou. Před obnovou zastav ruční běh. Starý adresář nikdy nepřepisuj.

## 4. Hranice

Zatím pouze syntetické ověření, nikoli prokázaný provoz na zařízení vlastníka. Sběr PR a metadat neobnoví data odstraněná před prvním čtením. Ani nulový binární rozpočet neomezuje celkový objem metadat a Git. Větší artefakty se řeší odděleně. Projektová pravidla nepovolují odesílání originálů do GitHubu, AI ani cloudu bez samostatného rozhodnutí vlastníka. Nevytváří se žádný nový repozitář nebo plánovaná úloha.
