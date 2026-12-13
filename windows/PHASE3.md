# Záchrana originálů ve Windows

Instalace zůstává vypnutá. Veřejný index a zelené CI nepotvrzují stažení originálů.

## Před spuštěním

1. V běžném účtu ověř šifrování BitLocker, NTFS a soukromý profil mimo cloud. Připrav Git pro Windows, Python 3.11+ a čistou ověřenou kopii **squash-engine-archive** podle [návodu](README.md). Nepoužívej složku zdrojového enginu. WSL ani desktopový Codex nejsou potřeba.
2. V adresáři archivu otevři Windows PowerShell 5.1. Bez aktivace lze spustit dvě místní kontroly.

```powershell
.\windows\Install.ps1
.\windows\Test-Setup.ps1
```

3. Při blízké expiraci použij [nouzový postup](URGENT.md). Jednorázová záchrana má vlastní úložiště. Už uložené soubory nepřepisuj a neotevírej.
4. Až po rozhodnutí vlastníka o zapnutí použij níže uvedený příkaz. Do skryté výzvy zadej omezený token jen pro čtení jediného zdrojového repozitáře. Do chatu ani do příkazové řádky žádný token nevkládej.

```powershell
.\windows\Install.ps1 -Activate -WithToken
```

## Kolik místa připravit

Ve snímku ze 13. prosince 2026 představovaly známé artefakty 128,43 GB. Na každý šifrovaný disk počítej přibližně 150 GiB jen na ně. Logy, metadata, Git, obnovu do nového adresáře a nové přírůstky přičti zvlášť. Druhá nezávislá kopie vyžaduje samostatný šifrovaný disk.

Nová instalace má horní hranici přenosu binárních dat 65 536 MiB na jeden běh. Skutečný rozpočet snižuje podle volného místa. Rezerva pro ostatní data je desetina volného místa, nejméně 2 GiB a nejvýše 8 GiB. Při stahování se prostor kontroluje i průběžně. Odložené soubory zůstávají ve frontě. Nejde o záruku kapacity pro ostatní operace nebo o limit celkové velikosti úložiště. Volbou `-MaxMiB 8192` při instalaci snížíš strop na 8 GiB, nula vypne binární přenosy. Dříve nainstalovaný kód a konfigurace se samy nezmění.

## Jak poznat stav

- První běh je plánovaný za pět minut, další po přihlášení a každých šest hodin. Vypnutý počítač nedokáže zachránit mezitím expirovaná data. Po přerušení se opakuje nedokončený soubor. Již potvrzené objekty zůstávají.
- Ve [výpisu report](../docs/OPERATIONS.md) sleduj oddíl `rescue`. Pole `artifacts_seen` a `logs_seen` počítají známé položky. Pole `artifacts_saved` a `logs_saved` počítají místní uložení. `bytes` vyjadřuje jedinečné bajty po deduplikaci. `artifacts_with_remote_digest` uvádí počet uložených artefaktů s odpovídajícím SHA-256 z GitHubu.
- `next_expiry` je první známý termín dosud neuloženého artefaktu v UTC. Uplynulý termín bez dalšího potvrzení nestačí k závěru o ztrátě. `expired` vyžaduje výslovný příznak z API. `artifacts_unavailable` a `logs_unavailable` jsou nevyřešené HTTP 404 nebo 410. Nadále patří i do `failures`.
- Po dokončení přenosové fáze zkontroluj `allowance_bytes`, `above_allowance` a `space_deferred`. Při překročení stropu nebo nedostatku místa nejdřív zajisti kapacitu. `paused` a chybějící údaje o přenosu mohou signalizovat přerušený cyklus.
- Po první dávce ověř [zálohu a samostatnou obnovu](../docs/OPERATIONS.md). Zkontroluj oba výsledky v soukromém prostředí. Nezveřejňuj původní logy, odpovědi, údaje účtu ani artefakty.
