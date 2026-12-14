# Ověřený plán záchrany Git revizí

Po auditu historického řetězce (#13) lze použít přesný seznam všech dříve pozorovaných commitů, nikoli jen jejich počty. Nový nástroj deduplikuje úplný sjednocený graf veřejných historických snímků a 432 připnutých kandidátů. Pořadí zachovává dříve připnuté špičky před přepisem, poté další historicky pozorované revize mimo aktuální graf a nakonec současný graf. Kontrolní otisk SHA-256 odpovídá formátu target_digest stávajícího vaultu.

## Offline ověření

V důvěryhodné lokální kopii archivačního repozitáře s načtenou veřejnou větví history:

```powershell
python -B recovery_plan.py --archive .
```

Nástroj čte ověřený řetězec a nic neukládá. Pokud je přítomen přesný připnutý historický soupis, ověří jeho původní kontrolní součet a velikost množiny. Vypíše počet nových kandidátů oproti původnímu plánu. Chybějící soupis se označí jako neověřený, nikoli jako prázdný.

Po samostatně schválené a provedené obnově do důvěryhodného bare Git repozitáře lze porovnat každý cíl se skutečně dostupným lokálním objektem typu commit:

```powershell
python -B recovery_plan.py --archive . --source 'E:\SeaPrivate\mirror-001.git'
```

Cesta je příklad, nikoli schválené úložiště. Příkaz nic neobnovuje, nepřipojuje síť a nevypisuje soukromé cesty či zdrojový obsah. Objekt jiného typu ani chybějící objekt se nezapočítá jako obnovený commit. Bez parametru --source není dostupnost ověřená. Rozpočet přehrání je stejný jako v history_chain.py. Lokální porovnání používá dávky maximálně 2048 SHA. Úplná shoda znamená pouze pokrytí konkrétního známého soupisu.

## Dočasná zkouška

Samostatný trial_recovery_plan.py používá existující vaultgit.capture a předá mu celý ověřený plán, nejvýše 32 cílených dodatečných Git požadavků. Pak přehraje balíky do nového bare repozitáře a porovná dostupné objekty se všemi kandidáty. Úspěch zkoušky nezaručuje dostupnost všech kandidátů; nevyřešené případy jsou výslovně uvedeny. Síťové čtení zdroje probíhá anonymně, v odděleném dočasném prostředí. Žádné původní bajty ani logy se nepublikují; pracovní kopie jsou odstraněny před vydáním souhrnu. Toto není nezávislá fyzická záloha.

Workflow je omezený na ruční spuštění v archivu a vývojové PR, bez nového časovače. Běžný Save-Git.ps1, jeho cílový adresář, trvalé soukromé ukládání ani pravidelná synchronizace se nemění. Integrace dynamického plánu do trvalého sběru vyžaduje samostatný návrh retence a offline ověřování důkazů.
