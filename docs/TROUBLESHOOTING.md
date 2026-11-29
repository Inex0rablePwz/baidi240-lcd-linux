# Диагностика и частые проблемы

## Экран чёрный

1. Убедитесь, что кабель от СЖО воткнут именно во **внутренний USB-разъём**
   матплаты, а не в корпусный/дополнительный контроллер.

```bash
lsusb | grep -i 1a2c
# должно быть: ID 1a2c:4d4e ... USB Gaming Keyboard
```

2. Проверьте, что сервис запущен и пишет в устройство:

```bash
systemctl status baidi-lcd
journalctl -u baidi-lcd -n 20 --no-pager
```

Ожидаемая строка: `connected to /dev/hidrawN`. Если её нет — демон не нашёл
нужный интерфейс; проверьте дескриптор:

```bash
for d in /sys/bus/hid/devices/0003:1A2C:4D4E.*; do
  echo "$d"; cat "$d/report_descriptor" | xxd -g1 | head -n 12
done
```

Искомый интерфейс содержит `06 01 ff 09 01 a1 01 85 07` и `95 3f`.

3. Если экран погас после выхода из сна/перезагрузки:

```bash
sudo systemctl restart baidi-lcd
```

Демон при переподключении заново отправляет стартовую команду `07 FD`.
Повторное подключение можно проверить по `dmesg -w`.

4. Проверьте отправку картинки вручную:

```bash
sudo python3 tools/probe.py 44 --seconds 15
```

Если `44` появилось, а демон показывает чёрный экран — проблема в сервисе
(права/путь/датчик), смотрите `journalctl`.

## Экран погас через некоторое время: `Protocol error`

Бывает, что контроллер перестаёт отвечать на **все** HID-отчёты:

```
journalctl -u baidi-lcd -f
send failed: [Errno 71] Protocol error
open /dev/hidraw1 failed: [Errno 71] Protocol error
```

Это состояние прошивки/USB-HID устройства: после десятков минут непрерывной
отправки оно перестаёт принимать любые отчёты. Раньше демон слал Output-отчёты;
сейчас используется Feature/65 — вариант, подтверждённый на железе. Если сбой
повторится и на нём, причина почти наверняка в прошивке или кабеле low-speed
USB.

Лечится программным USB-reset и переподключением драйвера. Демон делает это
[**автоматически**](../baidi_lcd.py): при трёх подряд ошибках HID он выполняет
`USBDEVFS_RESET`, `unbind`/`bind` usbhid и заново отправляет `07 FD`.

Вручную:

```bash
sudo python3 tools/usb_reset.py
sudo systemctl restart baidi-lcd
```

Проверить, что HID снова отвечает:

```bash
ls -l /dev/hidraw*        # должен появиться нужный hidraw
sudo python3 tools/probe.py 44 --seconds 10
```

## На экране не та температура

Сравните с датчиком:

```bash
sensors | grep -A3 k10temp
cat /sys/class/hwmon/hwmon*/temp1_input
```

Демон по умолчанию берёт первый доступный `temp*_input` у `k10temp` (обычно
`Tctl`). Если нужно другое значение:

```bash
sudo python3 baidi_lcd.py --sensor /sys/class/hwmon/hwmonN/tempX_input --dry-run
```

Если число отличается на 1 — это нормально: OLED показывает **целое**, а
`int()` округляет вниз (29.8 → 29).

## Permission denied

Работать нужно от root (hidraw-узлы belong to root:root, mode 600). Правильный
способ — systemd-сервис из этого репозитория; запускать `python3 baidi_lcd.py`
от обычного пользователя не нужно.

Для ручного теста: `sudo python3 tools/probe.py 44`.

## Устройство не находится после перезагрузки

Номер `/dev/hidrawN` нестабилен — это нормально. Демон ищет устройство по
VID/PID и дескриптору, поэтому `connected to /dev/hidraw1` вместо
`hidraw2` — не ошибка.

Если `lsusb` вообще не показывает `1a2c:4d4e`:

```bash
dmesg | grep -i -E 'usb|reset|over-current'
lsusb -t
```

Попробуйте другой внутренний USB-порт и проверьте, что кабель СЖО подключён
к разъёму на плате (а не к помпе/вентилятору).

## Экран показывает 00

Значит, кадр доходит, но переданное значение равно нулю — проверьте датчик:

```bash
python3 baidi_lcd.py --dry-run
```

Должно быть `value=29.0 frame=07ffff000209`. Если `value=0.0`, укажите
`--sensor` вручную (см. README).

## Полезные команды

```bash
systemctl status baidi-lcd
journalctl -u baidi-lcd -f
sudo systemctl restart baidi-lcd
sudo python3 tools/probe.py 123 --seconds 5
./uninstall.sh
```
