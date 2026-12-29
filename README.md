# nanoMixer

Eigen vervanger voor MIDI Mixer: regel het volume van aparte apps en apparaten op Windows met een Korg nanoKONTROL2. Draait als tray-icoontje, geen venster.

## Wat het doet

- **Faders en knobs** zetten het volume van een app, een groep apps, je master, je mic of een specifiek apparaat.
- **S / M / R knoppen**: mute (met LED), media-toetsen, of een "activity"-LED die brandt als die app geluid maakt.
- **Transportknoppen**: play/pause, volgende, vorige, stop (werkt met Spotify, YouTube, enz.).
- **Apps die later opstarten** krijgen meteen het volume dat hun fader aangeeft. Geen "fader even wiebelen" meer.
- **Mute-LED's blijven synchroon**, ook als je iets mute via de Windows volumemixer.
- **Werkt met alle uitvoerapparaten**, niet enkel je standaardapparaat (bv. Discord op je headset en Spotify op je speakers).
- **Hot-plug**: trek de nanoKONTROL2 uit en steek hem terug, nanoMixer pikt hem vanzelf weer op.
- **Config herlaadt live** zodra je `config.yaml` opslaat.
- Snelle fader-bewegingen worden samengevoegd, zodat Windows niet overspoeld wordt met honderden updates (een van de klassieke oorzaken van haperen).

## Op de controller zelf

- **Volume-popup**: beweeg je een fader of knob, dan zie je rechts- of linksboven welke app het is (met icoon) en hoe luid. Positie en aan/uit kies je in Instellingen > Transport & algemeen.
- **SET = app toewijzen**: klik in het venster van een app (bv. een game), druk op **SET**, en raak daarna een fader, knob of knop van een strip aan. Die app staat nu op die strip (en wordt van andere strips gehaald). SET nog eens = annuleren. Werkt het beste als de app al geluid maakt of gemaakt heeft.
- **R = strip leegmaken**: druk **2x** op R (binnen 2,5 s) om alle apps van die fader te halen. Na de eerste druk brandt de R-LED als waarschuwing.
- **Uitvoer per strip**: kies in Instellingen bij UITVOER (🔈) naar welk apparaat de apps van een strip gaan, bv. Spotify naar je speakers en de browser naar je oortjes. Windows onthoudt dat per app. Met de knopactie *Wissel uitvoer* spring je tussen 🔈 en ⇄. Sommige apps wisselen pas als hun geluid even herstart (pauze/play). Dit gebruikt een ongedocumenteerde Windows-functie (zoals EarTrumpet); na een grote Windows-update kan het tijdelijk niet werken.
- Popups verschijnen niet boven games in *exclusieve* fullscreen; in borderless/venstermodus wel.

## Installeren

1. Download **nanoMixer-Setup.exe** bij [Releases](https://github.com/Maarten522/nanomixer/releases) en voer hem uit. Python en adminrechten zijn niet nodig.
2. Windows kan waarschuwen voor een "onbekende uitgever", omdat de installer niet ondertekend is. Kies **Meer info > Toch uitvoeren**.
3. **Sluit MIDI Mixer af** (en verwijder hem uit autostart), anders vechten twee programma's om dezelfde controller.
4. Start nanoMixer via het startmenu. Je ziet een oranje fader-icoontje in de tray.

Je instellingen, log en iconen staan in `%APPDATA%\nanoMixer` en blijven bij een update bewaard. Updaten doe je door de nieuwe installer uit te voeren. Verwijderen kan via **Windows-instellingen > Apps > Geïnstalleerde apps**; je kiest dan zelf of je instellingen ook weg mogen.

Gebruikte je eerst de Python-versie met **Start met Windows** aan? Dan neemt de exe je `config.yaml` bij de eerste start over. Stond dat uit, kopieer `config.yaml` dan zelf naar `%APPDATA%\nanoMixer`.

## Vanaf de broncode draaien

1. Installeer **Python 3.12** van python.org (vink "Add to PATH" aan). Nieuwere versies werken ook, maar dan moet `python-rtmidi` mogelijk gecompileerd worden.
2. **Sluit MIDI Mixer af** (en verwijder hem uit autostart). Op Windows kan maar één programma tegelijk de nanoKONTROL2 openen.
3. Dubbelklik `install.bat`. Op het einde zie je welke apps en apparaten er gevonden zijn.
4. Bij de eerste start wordt `config.yaml` gemaakt uit `config.example.yaml`. Pas hem aan via het instellingen-venster.
5. Dubbelklik `start.bat`. Je ziet een oranje fader-icoontje in de tray.
6. Rechtsklik op het icoon > **Start met Windows** om het automatisch te laten starten.

## LED's laten werken

Standaard beheert de nanoKONTROL2 zijn LED's zelf (Internal mode). Om nanoMixer ze te laten aansturen:

1. Installeer de **KORG KONTROL Editor** (gratis op korg.com).
2. Open hem, ga naar **Common > LED Mode** en zet die op **External**.
3. Klik **Write Scene Data** zodat het opgeslagen wordt op het toestel.

Zorg ook dat de controller in **CC mode** staat met de fabrieks-CC-nummers (niet in een DAW-mode zoals Cubase/Live). Doen de faders niks? Open de MIDI-monitor via `tools.bat`: elke fader moet een `control_change` sturen. Zo niet, zet de scene terug naar fabrieksinstellingen in de KONTROL Editor.

## Instellingen

Dubbelklik op het tray-icoon (of rechtsklik > **Instellingen...**). Je krijgt 8 kanaalstroken, net als op de nanoKONTROL2:

- Geef elke strip een **naam** en een eigen **kleur** (🎨).
- Kies per fader en knob welke apps of apparaten erop zitten (**+ Toevoegen**, ✕ om te verwijderen).
- Kies wat de **S / M / R**-knoppen doen.
- Het balkje onderaan elke strip toont **live** of daar geluid uit komt.
- Tabblad *Transport & algemeen*: transportknoppen, donker/licht thema, MIDI en volumecurve.

**Opslaan** (of Ctrl+S) en nanoMixer past het meteen toe. Draai je vanaf de broncode en ontbreekt `customtkinter`, dan installeert het venster dat zelf; lukt dat niet, dan krijg je het eenvoudige klassieke venster.

## Handige tools

`tools.bat` (of `nanoMixer-cli.exe --list` en `--monitor` in de installatiemap) geeft je:
- **Lijst**: welke apps nu een audiosessie hebben (die namen gebruik je in de config) en welke audio-apparaten er zijn.
- **MIDI-monitor**: druk op knoppen en zie wat er binnenkomt. Handig als je ooit de CC-nummers in de Korg Editor aanpast.

Problemen? Kijk in `nanomixer.log` (of rechtsklik op het tray-icoon > Log openen).

## Meewerken

Ideeën en verbeteringen zijn welkom via een **pull request**. Je kan niet rechtstreeks naar deze repo pushen:

1. Maak op GitHub een **fork** van deze repo.
2. Maak in je fork een nieuwe branch, pas de code aan en test ze.
3. Push naar je fork en open een pull request naar `main`.

Een bug of vraag? Open gerust een [issue](https://github.com/Maarten522/nanomixer/issues).

## Zelf bouwen

`build.bat` maakt `dist\nanoMixer-Setup.exe`. Je hebt Python 3.11 en Inno Setup 6 nodig (`winget install JRSoftware.InnoSetup`).

### Release maken (enkel voor de beheerder)

Voor een nieuwe release pas je `VERSION` in `nanomixer.py` aan, commit en push je, en push je daarna een tag met hetzelfde nummer:

```
git tag v1.0.1
git push origin v1.0.1
```

GitHub bouwt dan zelf de installer en zet hem onder Releases.

## Licentie

nanoMixer valt onder de [MIT-licentie](LICENSE). In de Windows-versie zitten ook libraries van anderen, zoals `pystray` (LGPLv3). Hun licenties staan in `THIRD-PARTY-LICENSES.txt` in de installatiemap.
