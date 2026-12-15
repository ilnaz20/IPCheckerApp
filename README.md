# IPCheckerApp

iOS-приложение сетевой диагностики (`IPCheckerApp`) и его FastAPI-бэкенд (`app.py`).

## Структура репозитория

- `ios/` — Xcode-проект (`IPCheckerApp.xcodeproj`) на SwiftUI:
  - `Services/IPNetworkService.swift` — HTTP-клиент диагностики (IP, порты, ping, speedtest)
  - `Views/WebCompanionView.swift` — встроенный просмотр веб-версии сервиса
- `server/` — серверная часть (`ip-checker.service`, работает на `uvicorn app:app --host 127.0.0.1 --port 8085`):
  - `app.py` — FastAPI-приложение с веб-интерфейсом и JSON API для проверки IP, портов, задержки и скорости канала.

## Как приложение обращается к серверу

Базовый адрес в `IPNetworkService.swift` и `WebCompanionView.swift`: `https://iloveputinnnn.ru`.

### Используемые API-эндпоинты

- `GET /api/ip` — определение внешнего IP-адреса клиента, геолокации и заголовков запроса
- `GET /api/check-port?host=<host>&port=<port>` — проверка доступности TCP-порта со стороны сервера
- `GET /api/ping?t=<timestamp>` — измерение RTT задержки до сервера
- `GET /api/speedtest/download?...` — тест скорости скачивания
- `POST /api/speedtest/upload` — тест скорости отдачи
