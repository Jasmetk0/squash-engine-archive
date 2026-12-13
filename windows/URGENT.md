# Rychlá záchrana přes prohlížeč ve Windows

**[Otevři rovnou běh 46313646732 na GitHubu](https://github.com/Jasmetk0/squash-tour-beta/actions/runs/46313646732)** a přihlas se. Stačí účet s přístupem ke čtení. Nepotřebuješ token, Codex, WSL ani instalaci.

Při kontrole 13. prosince 2026 měl běh **18 dostupných artefaktů o celkové velikosti 474 512 bajtů**. Podle GitHubu začínají jednotlivé soubory expirovat **13. 12. ve 23:04:10** a poslední expiruje **14. 12. ve 4:19:21** českého času. Počet se může mezitím změnit.

1. Na soukromém účtu Windows ověř v nastavení BitLockeru, že je místní disk NTFS zašifrovaný a ochrana zapnutá. Ve Windows stiskni **Win + R**, napiš `%LOCALAPPDATA%` a potvrď. Vytvoř novou složku `SquashZachrana-46313646732`. Musí být soukromá, mimo Git, sdílené složky a synchronizaci s cloudem. Při pochybnostech zvol jiný bezpečný počítač.
2. V prohlížeči otevři **Nastavení → Stahování** a zapni dotaz, kam má každý soubor uložit. Tím zabráníš uložení do běžné složky Stažené soubory.
3. Na stránce běhu otevři **Summary**, sjeď k **Artifacts** a postupně klikni na název každého dostupného artefaktu. Každý ZIP ulož rovnou do připravené složky pod původním názvem. Při shodě názvů nic nepřepisuj. Na tlačítka **Re-run** neklikej.
4. Ověř v seznamu stahování, že přenosy doběhly. V Průzkumníku vyber všechny stažené ZIPy a stiskni **Alt + Enter**. Porovnej počet a údaj **Velikost** s hodnotami výše. Shoda počtu a velikosti sama o sobě nepotvrzuje integritu. Chybějící nebo expirované položky poznamenej zvlášť, pokračuj se zbývajícími.

**ZIPy ponech zavřené.** Obsah není prověřený. Nepřidávej je do repozitáře, do chatu ani do veřejného úložiště. Ponech si originály pro pozdější kontrolu SHA-256 a druhou šifrovanou zálohu. Ruční stažení samo nevytvoří záznamy v databázi ani nezapne pravidelnou synchronizaci.

[Oficiální postup GitHubu pro stažení artefaktů](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts)

## Volitelně pro zkušenější uživatele

Pokud už máš důvěryhodnou zkontrolovanou kopii **squash-engine-archive**, místní Python 3.11+ a běžný účet ve Windows, můžeš jednorázově zkusit zachránit širší výběr artefaktů s expirací v příštích 24 hodinách. Limit stahování je 5 120 MiB. Dopřej disku alespoň 6 GiB volného místa. Tato varianta vyžaduje krátkodobý fine-grained token omezený na jediný zdrojový repozitář, s oprávněním **Actions → Read-only** a základním přístupem Metadata. V prohlížeči žádný token nepotřebuješ.

Ve složce ověřeného archivu nejprve spusť náhled v 64bitovém Windows PowerShellu 5.1 bez oprávnění správce.

```powershell
powershell.exe -NoProfile -File .\windows\Urgent.ps1
```

Pouze pokud se rozhodneš pro jednorázové stažení, použij obě volby.

```powershell
powershell.exe -NoProfile -File .\windows\Urgent.ps1 -Download -WithToken
```

Token zadej až do skryté výzvy. Nevkládej ho do příkazu ani do zprávy. Skript ho předá jen spuštěnému procesu ve zde používané proměnné `SEA_TOKEN`. Na disk jej neukládá. Po dokončení krátkodobý token zneplatni na GitHubu.

Každé spuštění vytvoří novou soukromou složku `%LOCALAPPDATA%\SquashRescue-<náhodný identifikátor>\vault`. Přesnou cestu ukáže před zahájením stahování. Platí stejné kontroly BitLockeru a přístupu jako u [místního archivu](README.md). Při odmítnutí kontroly ochranu neobcházej. Skript nezakládá plánovanou úlohu, neinstaluje služby a nemění žádný repozitář.

V souhrnu znamená `eligible` počet nalezených kandidátů, `saved` počet uložených, `pending` zbývající položky a `failures` počet chyb. Při neúplném výsledku zachovej už stažená data. Další spuštění má samostatný cíl a může znovu stáhnout stejné soubory.
