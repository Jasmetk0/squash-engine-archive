# Nativní Windows – místní sběr

**Výchozí stav je vypnuto.** Stažení kódu ani kontrola níže nic neplánují. Instalační skript bez přepínače `-Activate` pouze vypíše zprávu. Instalaci provádí vlastník až po výslovném rozhodnutí o aktivaci. Skripty nepoužívají WSL, cloudový runner, AI ani placenou službu.

## Neaktivní kontrola

Z kořene ověřené kopie **squash-engine-archive** spusť v 64bitovém Windows PowerShellu 5.1

```powershell
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File .\windows\Test-Setup.ps1
```

Test pracuje se syntetickou hodnotou v dočasné složce. Ověří zákaz nepovolených cest, kontrolu šifrování, ACL, skladbu příkazů, předání DPAPI a definici úlohy v paměti. Neprovádí přístup ke GitHubu, nezakládá úlohu a neověřuje stav šifrování skutečného cíle.

## Předpoklady pro případnou aktivaci

- Použij běžný účet bez zvýšených oprávnění, Windows PowerShell 5.1, Git for Windows a místní Python 3.11+ v PATH. Vyžaduje se skutečný `python.exe`. Systémové zásady spouštění skriptů mají přednost.
- Cíl je pevný, mimo checkout. `%LOCALAPPDATA%\SquashArchiveV1\vault` leží pod běžným místním profilem na pevném disku NTFS s aktivní ochranou BitLocker. Skripty nepovolují přesměrovaný profil, známá sdílená a cloudová umístění, předky s Gitem ani reparse points. Předem ověř, že profil nezrcadlí jiný synchronizační program a že na něm není veřejné sdílení.
- BitLocker ověř také v nastavení Windows. Skript bez elevace čte vlastnost Průzkumníka `System.Volume.BitLockerProtection` a přijímá pouze stav 1. Na některých edicích nemusí být dostupná. Při nejasném výsledku se sběr zastaví. Skript nemění šifrování ani bezpečnostní politiku.
- Použij čistý, důvěryhodný checkout zkontrolovaného commitu archivu. Prověř zejména Python moduly, PowerShell skripty a cesty k oběma spustitelným programům. Změny prostředí nebo cizí software běžící pod účtem uživatele jsou mimo ochranu ACL a DPAPI.
- Volitelný fine-grained token vytvoř pro jediný zdrojový repozitář, pouze pro čtení požadovaných kategorií, zejména Actions, Contents, Issues, Pull requests a Metadata. Bez oprávnění k zápisu. Ověř oprávnění a expiraci v GitHubu. Instalační skript práva sám neověří. Token nevkládej do chatu, proměnných prostředí, souboru v Gitu ani příkazové řádky.

## Budoucí vědomá aktivace

Vyber jedinou variantu. Druhá načte token skrytým vstupem.

```powershell
.\windows\Install.ps1 -Activate
# NEBO
.\windows\Install.ps1 -Activate -WithToken
```

Instalátor vytvoří nový adresář s chráněným DACL pro aktuální SID a SYSTEM. Již existující adresář ani úlohu nepřepíše. Obsahuje místní kopii sledovaných modulů a spouštěcích skriptů v `app`, jejich SHA-256 v `config.json`, soukromé `tmp` a oddělený `vault`. Volitelný `credential.dpapi` je šifrovaný pro přihlášeného uživatele. Obnovuje se do prostředí procesu sběru jako `SEA_TOKEN` pouze pro synchronizaci. Ověření archivu probíhá bez přihlašovacího údaje. Sběr nic neodesílá do repozitářů. Aktualizaci checkoutu spouštěč nepřebírá.

První plánovaný běh je za pět minut, další každých šest hodin a při přihlášení. Úloha používá omezená oprávnění, dohání zmeškaný start a odmítá souběh. Běží jen během přihlášení, bez probouzení počítače a s výchozími omezeními napájení. Vypnutý počítač nebo dlouhá nepřítomnost mohou vést ke ztrátě expirovaných dat. Pětihodinový limit běhu ponechává prostor před dalším cyklem.

Synchronizace předává `--requests 750` s tokenem, jinak `45`, a výchozí horní mez `--max-mib 65536` upravenou podle místa na disku. Viz [kapacita a expirace](PHASE3.md). Volitelný instalační parametr `-MaxMiB` v rozsahu 0 až 65536 omezuje binární přenos v jednom běhu. Nula ho vypne. Bez tokenu se binární soubory nestahují. Hodnotu zvol podle velikosti šifrovaného úložiště a naměřeného přírůstku. Sleduj skutečně volné místo, tyto parametry neomezují velikost celého archivu ani přenos Git objektů. Po synchronizaci následuje `verify`. Výstupy podřízených procesů se zahazují. Místní `last-run.json` obsahuje čas UTC, commit a návratové kódy. Kód úlohy 2 označuje problém synchronizace, 3 problém ověření. Při chybě před startem může zůstat starší výsledek.

## Kontrola a zastavení po aktivaci

```powershell
$name = 'SquashArchiveV1-' + [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
Get-ScheduledTaskInfo -TaskName $name
Get-Content -LiteralPath "$env:LOCALAPPDATA\SquashArchiveV1\last-run.json"
# Zastavit budoucí starty, aktuální běh doběhne
Disable-ScheduledTask -TaskName $name
```

Při chybě registrace může zůstat soukromá složka bez úlohy. Nesnižuj oprávnění složky ani nepoužívej administrátorskou úlohu. Při změně tokenu, přenosu či přechodu na nový commit nejprve zastav plánování, vyčkej dokončení, ověř samostatnou šifrovanou zálohu dat z `vault` a zachovej původní kopii. Zneplatni starý token přímo v GitHubu. Do záloh dat nekopíruj přihlašovací údaj ani programy. Tento instalátor nepřepisuje živá data ani neprovádí automatické aktualizace.

## Referenční dokumentace

- [Ochrana BitLocker](https://learn.microsoft.com/windows/security/operating-system-security/data-protection/bitlocker/operations-guide) a [omezení čtení stavu z Průzkumníka](https://learn.microsoft.com/en-us/answers/questions/5959260/system-volume-bitlockerprotection-shell-property-r)
- [DPAPI v PowerShellu](https://learn.microsoft.com/powershell/module/microsoft.powershell.security/convertfrom-securestring?view=powershell-5.1)
- [Spouštěče](https://learn.microsoft.com/powershell/module/scheduledtasks/new-scheduledtasktrigger), [nastavení](https://learn.microsoft.com/powershell/module/scheduledtasks/new-scheduledtasksettingsset) a [identita úlohy](https://learn.microsoft.com/powershell/module/scheduledtasks/new-scheduledtaskprincipal)
