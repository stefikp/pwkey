# pwkey: heslo z Macu napíše Arduino Due ako USB klávesnica

[**⬇ Stiahnuť aplikáciu**](https://github.com/stefikp/pwkey/releases/latest) · [🇬🇧 English version](README.md)

**Najjednoduchšie: hotová aplikácia.** Firmvér do Arduina nahrá sama, Arduino IDE nemusíš
ani otvoriť.

1. Stiahni `pwkey-X.Y-macos.zip` z [najnovšieho vydania](https://github.com/stefikp/pwkey/releases/latest),
   rozbaľ ho a presuň **pwkey.app** do **Aplikácií**.
2. Otvor ju. Aplikácia nie je notarizovaná Apple, preto ju pri prvom otvorení povoľ v
   **Nastavenia systému → Súkromie a bezpečnosť → Napriek tomu otvoriť**
   (alebo `xattr -dr com.apple.quarantine /Applications/pwkey.app`).
3. Ak macOS hlási, že chýba `python3`, spusti `xcode-select --install` (Xcode Command Line Tools).
4. Nainštaluj [Arduino IDE](https://www.arduino.cc/en/software). Stačí ho nainštalovať: pwkey
   použije `arduino-cli`, ktoré je v ňom, a balík pre Arduino Due si pri prvom nahrávaní doinštaluje sám.
5. Pripoj **Programming port** Due do Macu a v pwkey klikni **Settings → General → Upload to Arduino…**
   (Nahrať do Arduina). Skompiluje firmvér pribalený v appke, nahrá ho a overí (cca minúta,
   prvýkrát o pár minút dlhšie kvôli balíku pre Due). Funguje aj s úplne novým, prázdnym Due.
6. Pokračuj kapitolou 2 (okno pwkey.app) – zostavovanie cez `build_app.sh` preskoč.

Nový firmvér neskôr nahráš rovnako: keď ho prinesie nová verzia appky, oranžový pruh v okne
ponúkne **Nahrať do Arduina** (viď [Nová verzia](#nová-verzia)).

Ak chceš všetko zostaviť sám zo zdrojákov, postupuj od kapitoly 1.

<p align="center"><img src="docs/pwkey-app.png" alt="Okno pwkey" width="560"></p>

Skopíruješ heslo (napr. LAPS heslo z Intune) na Macu a stlačíš klávesovú skratku.
Arduino Due ho napíše na cieľovom PC ako klávesnica, znak po znaku a bez preklepov
v `I l 1 |`.

```
 ┌──────────┐  USB            ┌─────────────────────────┐            USB  ┌──────────────┐
 │   Mac    │────────────────▶│ PROGRAMMING   NATIVE    │────────────────▶│ cieľový Mac  │
 │ pwkey.py │  serial 115200  │ port       Due  port    │  HID klávesnica │ (alebo PC)   │
 └──────────┘                 └─────────────────────────┘                 └──────────────┘
```

* **Programming port** (bližšie k napájaciemu konektoru) → **Mac**
* **Native port** (bližšie k resetu) → **cieľový Mac** (ten, kde zadávaš heslo)

Heslo je len v RAM Arduina a po napísaní sa hneď prepíše nulami. Do flash sa nič
neukladá. Mac skript po úspešnom odoslaní vymaže heslo zo schránky.

## Obsah

| Súbor | Čo to je |
|---|---|
| `firmware/pwkey/pwkey.ino` | firmware pre Arduino Due |
| `firmware/pwkey/layouts.h` | tabuľky rozložení klávesnice (vygenerované) |
| `mac/pwkey.py` | Mac klient, len štandardný Python bez `pip install` |
| `mac/app/`, `mac/build_app.sh` | okno **pwkey.app** (dvojklik, vyplníš meno a heslo, Napísať) |
| `tools/gen_layouts.py` | generátor `layouts.h` (US / SK / CZ) |
| `tools/mac_layout_dump.py` | vypíše macOS rozloženie klávesnice (zdroj pre `MACSK`) |
| `tests/` | testy bez hardvéru (simulácia firmvéru + modely rozložení macOS a Windows) |

---

## 1. Nahratie firmvéru do Due

Ak používaš pwkey.app, preskoč to: urobí to za teba (viď vyššie). Ručne v Arduino IDE:

1. Arduino IDE → **Boards Manager** → nainštaluj **„Arduino SAM Boards (32-bits ARM Cortex-M3)“**.
2. Netreba žiadnu knižnicu. USB klávesnica je priamo v projekte (`pwk_keyboard.h`).
3. Otvor `firmware/pwkey/pwkey.ino`.
4. Doska: **Arduino Due (Programming Port)**. Port: `/dev/cu.usbmodem…` (Programming port).
5. **Upload**.

Alebo to nechaj na pwkey: **Settings → General → Upload to Arduino…** v appke
(alebo `python3 mac/pwkey.py --flash`). Použije `arduino-cli` z Arduino IDE a chýbajúci balík
SAM Boards doinštaluje.

> ⚠️ Programming port nikdy neotváraj na **1200 baud**: Due by si vymazal flash.
> Skript používa vždy 115200.

## 2. Okno pwkey.app (najjednoduchšie)

```bash
mac/build_app.sh
```

Zostaví `pwkey.app` a dá ju do `~/Applications` (nájdeš ju cez Spotlight, dá sa pretiahnuť
do Docku). Treba len Xcode Command Line Tools. Po zmene `pwkey.py` spusti skript znova.

* Dvojklikom otvoríš okno s poľami **Meno** a **Heslo**.
* **Jazyk okna:** predvolene angličtina. Na slovenčinu prepneš v **pwkey → Settings…** (⌘,)
  na záložke General → Language / Jazyk. Zmena platí hneď. Nižšie sú názvy ovládacích
  prvkov uvedené po slovensky, v angličtine sú to User, Password, User only, Password only,
  Between user and password, At the end, Target, Text or command, Saved, Save a Type text.
* **Meno + heslo** (alebo Enter v okne) napíše oboje. **Len meno** a **Len heslo** napíšu
  len jedno pole.
* **Medzi menom a heslom:** Tab, Enter alebo nič. Pri Enteri sa pred heslom chvíľu počká,
  aby sa cieľ stihol prepnúť na ďalšie pole.
* **Na konci:** Enter, Tab alebo nič. Platí aj pre Len meno a Len heslo.
* **Cieľ:** rozloženie klávesnice cieľového počítača.
* Na cieľovom Macu klikni do poľa pre meno (alebo pre heslo, ak posielaš len heslo)
  a v okne stlač tlačidlo alebo Enter.
* **Uložené mená:** každé odoslané meno si okno zapamätá a vyberieš ho šípkou vedľa poľa
  Meno. Zoznam upravíš v **pwkey → Settings…** (⌘,), záložka Names / Mená: pridať, zmazať, presunúť ťahaním.
* Okno si pamätá aj voľby Tab/Enter a rozloženie.
* Polia sa po odoslaní **nemažú**, takže to isté môžeš poslať znova alebo len prepísať heslo.
  Heslo sa samo nikam neukladá: po zatvorení okna zmizne, ak ho neuložíš (nižšie).
* **Uložené heslá** (voliteľné, v angličtine Computer → Saved passwords a Save password…):
  * Vyplň Meno a Heslo a stlač **Uložiť heslo…**. Nechaj navrhnuté meno, alebo ho prepíš
    na názov počítača (napr. `MacBook-042`). Heslo k menu uložíš aj v **Settings → Mená**:
    vyber meno a stlač **Heslo…**.
  * Nabudúce ho vyber v **Počítač → Uložené heslá** alebo rovno šípkou vedľa poľa **Meno**
    (mená s uloženým heslom majú 🔑). macOS si vypýta **Touch ID**
    (alebo heslo k Macu) a až potom pwkey vyplní meno a heslo. Vedľa je dátum uloženia.
  * V **Settings → Heslá** ich vidíš a zmažeš a nastavíš, po koľkých dňoch sa staré heslá
    **samy zmažú** (7, 30 – predvolene, 90 dní, 1 rok alebo nikdy). Hodí sa, keď sa heslá menia.
  * Ukladajú sa šifrovane do **kľúčenky macOS** (login keychain) tohto Macu, každý počítač
    ako položka `pwkey: <počítač>`. Nie do nastavení appky, nie do Arduina, nikdy na GitHub.
  * Appka je podpísaná len ad-hoc, preto sa macOS po aktualizácii môže raz spýtať, či smie
    pwkey použiť svoje položky v kľúčenke. Zvoľ **Vždy povoliť**.
* **Text alebo príkaz** (spodná časť okna): sem napíš alebo vlož dlhší text, napr. príkaz
  do Terminálu na cieľovom Macu, a stlač **Napísať text** (⌘↩).
  * Každý riadok končí Enterom. **Na konci Enter (spustiť)** určuje, či sa Enter stlačí
    aj po poslednom riadku.
  * Max. 2000 znakov, len ASCII (bez diakritiky). Prázdne riadky sa vynechajú.
    Píše sa rýchlosťou cca 10–15 znakov za sekundu.
  * **Uložiť** (hviezdička) pridá príkaz do zoznamu, **Uložené** ho vráti do poľa.
    Zoznam upravíš v Settings… (⌘,) na záložke Commands / Príkazy. Ukladá sa bez šifrovania,
    takže doň nedávaj príkazy s heslami.
  * Pole nemení úvodzovky ani pomlčky, príkaz sa napíše presne tak, ako je.
* Okno ikonou oka ukáže heslo písmom, v ktorom sa dajú rozlíšiť `l I 1 |`.
* Zelená bodka znamená, že je Arduino pripojené. Okno drží spojenie otvorené, takže sa
  Arduino medzi heslami nereštartuje a ďalšie heslo sa napíše hneď.
* **Kým je okno otvorené, port je obsadený.** Arduino IDE (nahrávanie firmvéru) ani
  `pwkey.py` v termináli sa k nemu nedostanú, kým okno nezavrieš.

### Nová verzia

pwkey pri štarte (a potom každých 12 hodín) zistí na GitHube, či je nová verzia. Ručne cez
**pwkey → Check for Updates…** alebo tlačidlom v **Settings → General**.

* **Nová verzia aplikácie:** hore v okne sa objaví modrý pruh. **What's new / Čo je nové**
  ukáže zmeny. Ak si appku zostavil sám, **Update / Aktualizovať** spustí `git pull`
  v priečinku projektu, znova ju zostaví a reštartuje. Ak si ju stiahol, **Download / Stiahnuť**
  otvorí najnovšie vydanie a starú pwkey.app nahradíš novou.
* **Nový firmvér Arduina:** oranžový pruh ukáže verziu v Arduine a dostupnú verziu.
  **Upload to Arduino / Nahrať do Arduina** uvoľní port, firmvér skompiluje, nahrá a overí verziu,
  ktorú Arduino hlási. Trvá to asi minútu, Arduino medzitým neodpájaj. Ak nahrávanie zlyhá
  (Due je potom prázdne), stlač **Try again / Skúsiť znova**. Treba mať nainštalované Arduino IDE.
  Ak pruh hlási *Najprv aktualizuj pwkey*, aktualizuj aplikáciu a potom nahraj firmvér.
* Automatickú kontrolu vypneš v **Settings → General**. Kontrola len stiahne dva verejné súbory
  z repa, nič o tebe ani o počítačoch sa neposiela.
* Novú verziu vydáš zvýšením čísla v súbore `VERSION` (a pri zmene firmvéru `FW_VERSION`
  v `pwkey.ino`) a pushnutím do `main`. GitHub Actions potom spustí testy, zostaví
  univerzálnu pwkey.app a vytvorí GitHub Release `vX.Y` so zipom.

## 3. Mac klient v termináli

```bash
chmod +x mac/pwkey.py
```

Over spojenie (Arduino stačí mať zapojené do Macu):

```bash
python3 mac/pwkey.py --ping
```

### Bežné použitie

1. V Intune skopíruj heslo (⌘C).
2. Na cieľovom PC klikni do poľa pre heslo.
3. Na Macu spusti:

```bash
python3 mac/pwkey.py
```

| Prepínač | Význam |
|---|---|
| `-e`, `--enter` | po hesle stlačí Enter |
| `-u admin` | najprv napíše meno používateľa, stlačí Tab a potom heslo |
| `-l MACSK` / `SK` / `US` / `CZ` / `ALT` | rozloženie klávesnice **na cieľovom počítači** (predvolené `MACSK`, pozri kapitolu 4) |
| `--arm` | napíše sa až po stlačení tlačidla na Arduine (pozri nižšie) |
| `--spell` | len vypíše heslo po znakoch: `l = malé L`, `I = veľké i`, `\| = zvislá čiara`… |
| `--test` | napíše všetky ASCII znaky (test rozloženia) |
| `--flash` | skompiluje a nahrá firmvér do Arduina (treba Arduino IDE) |
| `-d 40` | pomalšie písanie (ms medzi stlačeniami, predvolené 20) |
| `--keep` | nemazať schránku |
| `--notify` | macOS notifikácia s výsledkom (hodí sa pri klávesovej skratke) |

Predvolené hodnoty sa dajú nastaviť premennými prostredia: `PWKEY_LAYOUT=US`,
`PWKEY_ENTER=1`, `PWKEY_USER=admin`, `PWKEY_DELAY=30`, `PWKEY_PORT=/dev/cu.usbmodem…`.
`--no-user` jednorazovo vypne `PWKEY_USER` (napíše len heslo).

### Klávesová skratka (aplikácia Skratky)

1. **Skratky** → nová skratka → akcia **Spustiť shellový skript** (Run Shell Script).
2. Obsah (cestu uprav podľa toho, kde máš projekt):
   ```
   /opt/homebrew/bin/python3 "$HOME/pwkey/mac/pwkey.py" -u admin -e --notify
   ```
   (`admin` nahraď menom admin účtu z Intune. Bez `-u` sa píše len heslo.)
3. Informácie o skratke (ⓘ) → **Pridať klávesovú skratku**, napr. ⌃⌥⌘V.

Postup potom je: skopírovať heslo, na cieľovom Macu kliknúť do poľa pre meno a stlačiť skratku.
Bez `-u` klikni rovno do poľa pre heslo.

## 4. Rozloženie klávesnice: dôležité

USB klávesnica posiela **polohy kláves, nie znaky**. Aký znak sa objaví, rozhoduje
rozloženie nastavené **na cieľovom počítači**. Preto treba vybrať správne `-l`:

| Cieľový počítač | Prepínač |
|---|---|
| **Mac, slovenská klávesnica** | `-l MACSK` (predvolené, netreba písať) |
| Windows, slovenská (SLK) | `-l SK` |
| Windows, anglická (ENG/US) | `-l US` |
| Windows, česká (CES) | `-l CZ` |
| Windows, neznáme rozloženie | `-l ALT` (Alt + 0NNN na numerickej klávesnici, treba zapnutý NumLock) |

* Rozloženie Macu (`MACSK`) je vygenerované priamo z macOS cez `tools/mac_layout_dump.py`
  a uložené v `tools/macos_slovak.json`.
* **Caps Lock sa vypína automaticky.** Arduino číta stav Caps Lock z cieľového počítača
  a pred písaním ho vypne (pri `ALT` zapne NumLock). Ak sa to nepodarí, heslo nenapíše
  a ohlási chybu. Hlásenie „nehlási stav Caps Lock“ znamená, že počítač stav neposlal.
  Vtedy treba Caps Lock skontrolovať ručne.
* Na Macu sa `\` a `|` píšu klávesou vľavo od `1`. Ak by sa na niektorom Macu objavili
  `<` `>` namiesto `\` `|`, Mac považuje klávesnicu za ISO typ (dá sa to opraviť).

**Pred ostrým nasadením otestuj** na Macu, ktorý je prihlásený a má rovnaké rozloženie:
otvor TextEdit (Formát → Vytvoriť čistý text) a spusti

```bash
python3 mac/pwkey.py --test
```

Skript vypíše, čo sa má objaviť. Porovnaj to znak po znaku.

## 5. Voliteľné: potvrdzovacie tlačidlo

Tlačidlo medzi **pin 2** a **GND** (pull-up je interný). S `--arm` Arduino heslo
prijme a LED 13 rýchlo bliká. Heslo napíše až po stlačení tlačidla, max. do 60 s.
`Ctrl+C` na Macu ho zruší. Chráni to pred napísaním hesla do nesprávneho okna.

## 6. Dobré vedieť

* **Otvorenie portu Due reštartuje.** Každé spustenie skriptu preto trvá cca 2–3 s
  a cieľový počítač zaregistruje nové USB zariadenie. Je to normálne: firmware počká
  2,5 s, kým systém klávesnicu načíta, a až potom píše.
* Heslá do 128 znakov, len tlačiteľné ASCII. Skript odmietne text s medzerou alebo
  diakritikou (`--allow-space` to vypne), aby omylom nenapísal niečo iné ako heslo.
* Ak sa na niektorom PC strácajú znaky, spomaľ písanie: `-d 40`.

## Riešenie problémov

| Problém | Riešenie |
|---|---|
| `Arduino Due sa nenašlo` | do Macu má ísť **Programming** port, nie Native |
| `target PC not connected` | Native port nie je v cieľovom PC, alebo PC ešte nenačítalo klávesnicu |
| Zlé symboly (`+ľščť` namiesto číslic, Y↔Z) | zlé `-l`, pozri kapitolu 4 |
| Chyba `caps lock is on and could not be turned off` | vypni Caps Lock na cieľovom počítači ručne |
| `ALT` píše nezmysly | zapni NumLock |
| `Port používa iný program` | zavri okno pwkey (alebo sériový monitor v Arduino IDE) |
| Na Macu je viac Arduín | nastav `-p /dev/cu.usbmodem…` alebo `PWKEY_PORT` |
| Chyba kompilácie `USBDevice.configured` | v `pwkey.ino` odkomentuj `#define PWKEY_NO_CONFIGURED_CHECK` |

## Vývoj a testy

```bash
python3 tools/gen_layouts.py   # po úprave rozložení pregeneruje layouts.h
python3 tests/test_all.py      # 28 testov, netreba žiadny hardvér (potrebuje clang++)
```

Testy skompilujú firmware na Macu so stubmi Arduino API. HID reporty potom
dekódujú modelom rozložení (macOS podľa UCKeyTranslate, Windows SK/CZ podľa KBDSL/KBDCZ). Pre
všetkých 95 ASCII znakov v MACSK, US, SK, CZ aj ALT režime overia, že vyjde presne
pôvodný text. Overujú tiež, že heslo nezostane v RAM. Mac klienta testujú
end-to-end cez pseudo-terminál.

Protokol (serial 115200, riadky):

```
PING                                 -> PONG pwkey 1.2
TYPE <US|SK|CZ|MACSK|ALT> <0|1> <ms> <hex> -> OK <n>        (0|1 = Enter)
ARM  <US|SK|CZ|MACSK|ALT> <0|1> <ms> <hex> -> ARMED ... OK <n> | TIMEOUT | CANCELLED
TEST <US|SK|CZ|MACSK|ALT> <ms>             -> OK 95
CANCEL
```

## Licencia

MIT, pozri [LICENSE](LICENSE).
