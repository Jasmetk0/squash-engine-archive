# Experiment Intelligence · census původního kontextu

~~~powershell
python -B report_context.py --source C:\Protected\restored.git
~~~

Lokální čtečka důvěryhodné obnovené bare Git kopie. Používá dosavadní kandidátní katalog z Git historie a existující ověřené blob čtení i parser měření včetně přesných konvencí známých harnessů. Skenuje JSON a JSONL; Markdown je výslovně mimo tento první krok. Nezměňuje původní veřejný index ani private SQLite index. Výstup obsahuje jen souhrnné počty, žádné původní hodnoty, názvy cest, texty, identifikátory lidí či konfigurace.

Každé rozpoznané měření se hodnotí s vlastním objektem. Přesná celočíselná pole a explicitní povolené aliasy lze najít přímo (direct) nebo v pojmenovaném bezprostředním dítěti (nested_candidate). Vnořený kandidát není prokázaný kontext konkrétního měření. Rozpory, chybné deklarace a absence mají odlišné stavy; platná hodnota nesmí přepsat konfliktní nebo chybný alias. Žádné dědění z předků, sourozenců, volného textu, názvu souboru, názvu scénáře či jiného řádku. Cílový týden není automaticky měřený týden. Obecné git_sha není testovaná revize. Konfigurace znamená pouze přítomnost neprázdného slovníku; neprokazuje srovnatelnost. Warmup a platforma přijímají jen přesně povolené hodnoty.

Počty parser_present (original_parser_fields) a additional_explicit_candidates jsou počítány proti současnému parseru na stejné sadě reportů, ne přímo proti starému veřejnému snímku. Počty jsou pozorování metrik, nikoli nezávislé experimenty; i záznam s úplným scénářem zůstává kandidát. Automaticky srovnatelných měření je nula: stále chybí důkaz o shodném hardware, konfiguraci, režimu měření a skutečné revizi. Pozdější audit může využít explicitní schémata jednotlivých harnessů, ale tento nástroj je neodhaduje.

Používá stávající limity parseru (2 MiB na report, 96 MiB strukturovaných reportů, 120 000 měření), nejvýše 10 000 kandidátů. Počítá odmítnuté a nepřečtené položky. Síťových požadavků uvnitř auditu je nula; případné dřívější získání Git objektů je samostatný krok. Žádný nový plánovač, zdrojový zápis ani aktivace privátního úložiště.
