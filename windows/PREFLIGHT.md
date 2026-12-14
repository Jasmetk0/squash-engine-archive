# První kopie Git – kontrola počítače bez aktivace

Tento postup je určen pro vlastníka projektu. Nezakládá žádné nové úložiště, nezapíná synchronizaci, nepřenáší originály a nepotřebuje token. Používej pouze důvěryhodnou, zkontrolovanou kopii archivu (nikoli zdrojového enginu). Po integraci této změny a ověření výsledného commitu lze pokračovat podle návodu [GIT_ONLY.md](GIT_ONLY.md).

## 1. Bezpečné předpoklady

- Přihlas se do svého běžného účtu Windows. Nepoužívej režim správce.
- Otevři klasický 64bitový Windows PowerShell (5.1).
- Na místním disku musí být aktivní šifrování BitLocker nebo podporované šifrování zařízení, formát NTFS a alespoň 2 GiB volného místa pro Git. Ověř také, že složku profilu nezálohuje jiný synchronizační program.
- Používej Git pro Windows a Python 3.11 nebo novější. Nikdy nezadávej token, heslo ani obnovovací klíč do chatu.

## 2. Kontrola bez stahování historie

V ověřené kopii archivu spusť:

```powershell
.\windows\Save-Git.ps1 -Check
```

Kontrola používá stejné místní předpoklady jako skutečné uložení. Nevolá sběrač, nevytváří cílový adresář, neregistruje úlohy a neprovádí síťový přenos. Používá místní Git a Python; předpokládá důvěryhodný checkout i konfiguraci těchto programů. Samotné spuštění může podléhat bezpečnostním zásadám Windows.

Pokud vše projde, uvidíš krátký JSON. Obsahuje pouze:

| Pole | Význam |
| --- | --- |
| ready | Místní předpoklady prošly. |
| checkout_commit | Veřejné SHA zkontrolovaného checkoutu; porovnej se schválenou verzí. |
| free_gib | Volné celé GiB na disku. |
| target_exists | Soukromá cílová složka již existuje. |
| capture_attempted | V režimu Check vždy false. |

Výsledek neprokazuje, že byl pořízen byť jediný originál. Není to kontrola skutečného historického pokrytí, dostupnosti serveru, nezávislé zálohy ani nastavení všech synchronizačních aplikací.

## 3. Pokud se objeví chyba

| Kód | Co zkontrolovat |
| --- | --- |
| HOST | Běžný účet, PowerShell 5.1, místní profil, NTFS a aktivní šifrování. |
| TOKEN | Otevři novou běžnou relaci bez zděděných přístupových tokenů. |
| TOOLS | Git pro Windows a skutečný python.exe alespoň verze 3.11. |
| CHECKOUT | Zkontrolovaná kopie archivu bez místních změn Pythonu a složky windows. |
| SPACE | Uvolni bezpečně prostor; nemaž existující archiv ani zálohy. |
| TARGET | Existující cíl má neočekávanou cestu nebo oprávnění. Zachovej jeho obsah. |

Stačí oznámit kód chyby; nezveřejňuj celé výpisy, cesty nebo přihlašovací údaje. Nesnižuj šifrování, oprávnění ani bezpečnostní zásady. Pokud nelze ověřit stav šifrování, nic neukládej.

## 4. Další krok je samostatné rozhodnutí

Samotné spuštění bez parametrů je jen informační náhled. Volby -Check a -Save nelze kombinovat. Teprve po výslovném souhlasu vlastníka a kontrole schváleného commitu lze spustit příkaz s -Save podle GIT_ONLY.md. Dokončenou kopii je třeba samostatně ověřit, zachovat její kontrolní soupis a zkusit obnovit z druhého šifrovaného disku. Pravidelný sběr, větší artefakty a přístupové údaje vyžadují další samostatné rozhodnutí.
