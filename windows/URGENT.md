# Rychlá záchrana přes prohlížeč ve Windows

**[Otevři rovnou běh 46313646732 na GitHubu](https://github.com/Jasmetk0/squash-tour-beta/actions/runs/46313646732)** a přihlas se. Stačí účet s přístupem ke čtení. Nepotřebuješ token, Codex, WSL ani instalaci.

Při kontrole 13. prosince 2026 měl běh **18 dostupných artefaktů o celkové velikosti 474 512 bajtů**. Podle GitHubu začínají jednotlivé soubory expirovat **13. 12. ve 23:04:10** a poslední expiruje **14. 12. ve 4:19:21** českého času. Počet se může mezitím změnit.

1. Na soukromém účtu Windows ověř v nastavení BitLockeru, že je místní disk NTFS zašifrovaný a ochrana zapnutá. Ve Windows stiskni **Win + R**, napiš `%LOCALAPPDATA%` a potvrď. Vytvoř novou složku `SquashZachrana-46313646732`. Musí být soukromá, mimo Git, sdílené složky a synchronizaci s cloudem. Při pochybnostech zvol jiný bezpečný počítač.
2. V prohlížeči otevři **Nastavení → Stahování** a zapni dotaz, kam má každý soubor uložit. Tím zabráníš uložení do běžné složky Stažené soubory.
3. Na stránce běhu otevři **Summary**, sjeď k **Artifacts** a postupně klikni na název každého dostupného artefaktu. Každý ZIP ulož rovnou do připravené složky pod původním názvem. Při shodě názvů nic nepřepisuj. Na tlačítka **Re-run** neklikej.
4. Ověř v seznamu stahování, že přenosy doběhly. V Průzkumníku vyber všechny stažené ZIPy a stiskni **Alt + Enter**. Porovnej počet a údaj **Velikost** s hodnotami výše. Shoda počtu a velikosti sama o sobě nepotvrzuje integritu. Chybějící nebo expirované položky poznamenej zvlášť, pokračuj se zbývajícími.

**ZIPy ponech zavřené.** Obsah není prověřený. Nepřidávej je do repozitáře, do chatu ani do veřejného úložiště. Ponech si originály pro pozdější kontrolu SHA-256 a druhou šifrovanou zálohu. Ruční stažení samo nevytvoří záznamy v databázi ani nezapne pravidelnou synchronizaci.

[Oficiální postup GitHubu pro stažení artefaktů](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts)

## Kapacita a ověření

[Pořadí 43 běhů podle expirace](PRIORITY.md) vychází z kontrolního okna 13. 12. 22:00 až 14. 12. 22:00 SEČ. Každý z těchto běhů byl ověřen přímo před začátkem okna. Nové soubory mohou přibýt.

| Rozsah | Velikost dostupných dat | Doporučené volné místo na jednu kopii |
| --- | ---: | ---: |
| První běh | 474 512 B | 1 MB pro ruční stažení |
| 24 hodin od 22:00 SEČ | 3,98 GB | 8 GiB včetně rezervy pro skript |
| 7 dní od 22:00 SEČ | 104,15 GB | 120 GiB |
| Všech 8 859 tehdy pozorovaných artefaktů | 128,43 GB | 150 GiB |

Sedm dní a celý inventář jsou odhady ze snímku, logy a budoucí přírůstky nejsou zahrnuty. Druhá nezávislá kopie potřebuje další šifrovaný disk. Začni nejmenší dávkou, nemusíš čekat na přípravu celé kapacity.

Volitelně ověř prvních 18 ZIPů pomocí zkontrolované kopie skriptů z archivačního repozitáře. Ve složce se soubory projektu otevři běžný Windows PowerShell. Příkaz čte pouze soubory v uvedené složce, nevolá žádnou síť a porovná souhrnný otisk ze všech 18 SHA-256, které GitHub poskytl před expirací. Složka musí obsahovat právě tuto dávku. Na názvech souborů nezáleží.

~~~powershell
powershell.exe -NoProfile -File .\windows\Check-FirstBatch.ps1
~~~

Při výsledku OK 18/18 jsou bajty v dávce shodné s otisky GitHubu. Bezpečnost obsahu tím není prokázána. Pokud Windows nepovolí běh skriptů, ponech zabezpečení zapnuté a zůstaň u ruční varianty.

## Volitelně pro zkušenější uživatele

Pokud už máš důvěryhodnou zkontrolovanou kopii **squash-engine-archive**, místní Python 3.11+ a běžný účet ve Windows, můžeš jednorázově zkusit zachránit širší výběr artefaktů s expirací v příštích 24 hodinách. Limit stahování je 5 120 MiB. Dopřej disku alespoň 8 GiB volného místa. Tato varianta vyžaduje krátkodobý fine-grained token omezený na jediný zdrojový repozitář, s oprávněním **Actions → Read-only** a základním přístupem Metadata. V prohlížeči žádný token nepotřebuješ.

Ve složce ověřeného archivu nejprve spusť náhled v 64bitovém Windows PowerShellu 5.1 bez oprávnění správce.

```powershell
powershell.exe -NoProfile -File .\windows\Urgent.ps1
```

Pouze pokud se rozhodneš pro jednorázové stažení, použij obě volby.

```powershell
powershell.exe -NoProfile -File .\windows\Urgent.ps1 -Download -WithToken
```

Token zadej až do skryté výzvy. Nevkládej ho do příkazu ani do zprávy. Skript ho předá jen spuštěnému procesu ve zde používané proměnné `SEA_TOKEN`. Na disk jej neukládá. Po dokončení krátkodobý token zneplatni na GitHubu.

První spuštění vytvoří novou soukromou složku `%LOCALAPPDATA%\SquashRescue-<náhodný identifikátor>\vault`. Přesnou cestu ukáže před zahájením stahování. Platí stejné kontroly BitLockeru a přístupu jako u [místního archivu](README.md). Při odmítnutí kontroly ochranu neobcházej. Skript nezakládá plánovanou úlohu, neinstaluje služby a nemění žádný repozitář.

V souhrnu znamená `eligible` počet nalezených kandidátů, `saved` počet uložených, `pending` zbývající položky a `failures` počet chyb. Při neúplném výsledku zachovej už stažená data. Pro pokračování použij stejný identifikátor ve tvaru 32 malých hexadecimálních znaků za názvem SquashRescue-. Bez něj vznikne nový cíl. Opakování nejdřív načte aktuální seznam a ověří stáhnuté objekty.

~~~powershell
powershell.exe -NoProfile -File .\windows\Urgent.ps1 -Download -WithToken -ResumeId ID_Z_NAZVU_SLOZKY
~~~

Pro větší dávku můžeš přidat například `-Hours 168 -MaxMiB 16384`. Při každém spuštění se stáhne nejvýše nastavený objem binárních dat a proběhne nejvýše 750 dotazů na API. Zbylé položky vyžadují další běh se stejným ID. Objem metadat je navíc. Nové expirace mají přednost podle termínu. Při změnách během stránkování může být inventura neúplná i při úspěšném ověření všech vybraných položek. Dokončení uvidíš jako `complete=1` v číselném výpisu. Po posledním běhu zneplatni token.
