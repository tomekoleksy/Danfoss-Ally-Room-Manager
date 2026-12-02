# Danfoss Ally Room Manager

[🇬🇧 English](README.md) · 🇵🇱 Polski

Kompleksowa integracja Home Assistant (ZHA) do zarządzania pokojem z głowicą **Danfoss Ally**:
- okresowe oraz progowe przekazywanie temperatury z zewnętrznego termometru (np. Xiaomi Miot) do rejestru `0x4015` głowicy (bez ryzyka 35-minutowego timeoutu Danfossa),
- agregacja jednego lub wielu czujników otwarcia okien (np. Aqara T1) z konfigurowalnym opóźnieniem otwarcia i zamknięcia wysyłana do rejestru `0x4003`,
- wgrywanie **harmonogramu tygodniowego** bezpośrednio do pamięci głowicy (`set_weekly_schedule` na klastrze `0x0201`) wraz z okresową synchronizacją zegara RTC (`0x000A`), dzięki czemu harmonogram działa również wtedy, gdy HA nie działa,
- konfiguracja sprzętowa głowicy z jednego miejsca: tryb grzejnika zakrytego (`0x4016`), blokada rodzicielska (`0x0204/0x0001`), obrót ekranu o 180° (`0x0204/0x4000`), limity min/max temperatury (`0x0015`/`0x0016`) oraz dzień i godzina rozruchu zaworu (`0x4010`/`0x4011`).

Integracja działa jako **kontroler w tle** na istniejącej encji `climate` z ZHA — nie tworzy duplikatów termostatów, a dla każdego pokoju wystawia jedno urządzenie z encjami statusu, przełącznikami i przyciskami synchronizacji.

## Instalacja w Home Assistant

### Sposób 1: Ręcznie
Skopiuj katalog [`custom_components/danfoss_ally_room_manager`](custom_components/danfoss_ally_room_manager) do katalogu `config/custom_components/danfoss_ally_room_manager` w swoim Home Assistant, a następnie zrestartuj Home Assistant.

### Sposób 2: HACS (Custom repository)
1. Wypchnij to repozytorium na GitHub.
2. W HACS wybierz **Integrations** -> menu 3 kropki -> **Custom repositories** -> dodaj URL repozytorium jako typ **Integration**.
3. Zainstaluj **Danfoss Ally Room Manager** i zrestartuj Home Assistant.

## Konfiguracja pokoju (UI)

Przejdź do **Ustawienia -> Urządzenia i usługi -> Dodaj integrację -> Danfoss Ally Room Manager** i skonfiguruj pokój w kreatorze (powtórz dla każdego z 3 pokoi):
1. **Pokój i encje:** nazwa pokoju, głowica Danfoss Ally (ZHA), opcjonalnie zewnętrzny termometr, czujnik(i) otwarcia okien (można wybrać kilka), opcjonalnie ręczny adres IEEE Zigbee (normalnie wykrywany automatycznie z ZHA).
2. **Synchronizacja temperatury i okien:** interwał odświeżania (5–25 min, domyślnie 15 min) i minimalna zmiana temperatury do natychmiastowego wysłania (tylko gdy ustawiono zewnętrzny termometr), opóźnienia otwarcia/zamknięcia okna, tryb *grzejnik zakryty*.
3. **Ustawienia głowicy:** włączenie harmonogramu w głowicy, blokada rodzicielska, obrót ekranu o 180°, limity min/max, dzień i godzina rozruchu zaworu.
4. **Harmonogram tygodniowy:** przedziały w formacie `GG:MM=TEMP`, np.:
   `06:00=21.0, 08:30=18.5, 16:00=21.5, 22:30=17.5`
   (maksymalnie 6 przełączeń dziennie w kolejności rosnącej; opcjonalnie osobno dla każdego z 7 dni).

Wszystkie ustawienia i harmonogramy można w dowolnym momencie zmienić klikając **Konfiguruj** przy wybranym pokoju.

## Encje tworzone dla każdego pokoju

- **Sensory:**
  - `Wysłana temperatura zewnętrzna` (ostatnia wysłana wartość oraz czas wysłania),
  - `Status synchronizacji` (`ok` / `error` + czasy ostatnich synchronizacji i ewentualny błąd),
  - `Podsumowanie harmonogramu` (pełna rozpiska dni w atrybutach),
  - `Adres IEEE głowicy`.
- **Sensory binarne:**
  - `Okno w pokoju otwarte` (zsumowany stan okien po zastosowaniu opóźnień),
  - `Nieaktualna temperatura zewnętrzna` (alarm, jeśli od ponad 35 min nie wysłano temperatury).
- **Przełączniki:**
  - `Harmonogram w głowicy`, `Grzejnik zakryty`, `Blokada rodzicielska`.
- **Przyciski:**
  - `Wgraj harmonogram teraz`, `Synchronizuj czas teraz`, `Wyślij ustawienia teraz`, `Wyślij temperaturę teraz`.

## Usługi (Akcje)

Dostępne akcje w domenie `danfoss_ally_room_manager` (z opcjonalnym `entry_id`, bez niego działają dla wszystkich pokoi):
- `danfoss_ally_room_manager.sync_schedule`
- `danfoss_ally_room_manager.sync_time`
- `danfoss_ally_room_manager.sync_settings`
- `danfoss_ally_room_manager.sync_temperature`

## Uruchamianie testów lokalnie

```bash
python3 -m unittest discover -s tests -v
```
