import asyncio
import ipaddress
import json
import socket
import time
import urllib.request
from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse, PlainTextResponse, StreamingResponse

app = FastAPI(title="IP & Network Diagnostics", docs_url=None, redoc_url=None)

def get_client_ip(request: Request) -> str:
    xff = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    xri = request.headers.get("x-real-ip")
    if xri:
        return xri.strip()
    return request.client.host if request.client else "127.0.0.1"

def fetch_geo(ip: str) -> dict:
    url = f"http://ip-api.com/json/{ip}?lang=ru&fields=status,country,countryCode,regionName,city,isp,org,as,reverse,proxy,hosting,query"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return {"status": "fail", "query": ip}

@app.get("/api/ip")
async def api_ip_info(request: Request):
    ip = get_client_ip(request)
    data = await asyncio.to_thread(fetch_geo, ip)
    data["ip"] = ip
    data["user_agent"] = request.headers.get("user-agent", "Unknown")
    return data

@app.get("/api/check-port")
async def check_port(host: str = Query(...), port: int = Query(..., ge=1, le=65535)):
    host = host.strip()
    try:
        resolved_ip = await asyncio.to_thread(socket.gethostbyname, host)
        ip_obj = ipaddress.ip_address(resolved_ip)
        if ip_obj.is_loopback or ip_obj.is_private or ip_obj.is_link_local:
            return {"open": False, "error": "Локальные и приватные адреса закрыты для сканирования"}
    except Exception:
        return {"open": False, "error": "Не удалось определить IP-адрес или домен"}

    start = time.perf_counter()
    try:
        conn = asyncio.open_connection(resolved_ip, port)
        reader, writer = await asyncio.wait_for(conn, timeout=2.5)
        latency = round((time.perf_counter() - start) * 1000)
        writer.close()
        await writer.wait_closed()
        return {"open": True, "ip": resolved_ip, "port": port, "ping_ms": latency}
    except Exception:
        return {"open": False, "ip": resolved_ip, "port": port}

@app.get("/api/ping")
async def ping():
    return {"ok": True}

@app.get("/api/speedtest/download")
async def speedtest_download(mb: int = Query(10, ge=1, le=25)):
    chunk = b"0" * 65536  # 64 KB
    chunks_count = mb * 16

    async def stream():
        for _ in range(chunks_count):
            yield chunk
            await asyncio.sleep(0)

    return StreamingResponse(
        stream(),
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store"}
    )

@app.post("/api/speedtest/upload")
async def speedtest_upload(request: Request):
    body = await request.body()
    return {"received_bytes": len(body)}

@app.post("/api/terminal")
async def terminal_exec(request: Request):
    try:
        data = await request.json()
    except Exception:
        return {"output": "", "error": "Неверный формат запроса"}
    
    cmd = data.get("command", "").strip()
    if not cmd:
        return {"output": "", "error": "Введите команду (например, ping 8.8.8.8 или help)"}
    
    # Internal helpers
    if cmd in ("help", "?"):
        help_text = (
            "🚀 Доступные утилиты сетевой песочницы:\n"
            "  • ping <хост>           - замер пинга и потерь пакетов (авто -c 4)\n"
            "  • traceroute <хост>     - трассировка маршрута к узлу\n"
            "  • curl -I <url>         - просмотр HTTP-заголовков любого сайта\n"
            "  • dig <домен>           - подробный DNS-резолв и проверка записей\n"
            "  • nslookup <домен>      - проверка DNS сервера\n"
            "  • whois <ip/домен>      - поиск владельца домена или автономной системы\n"
            "  • mtr <хост>            - продвинутая сетевая трассировка\n"
            "  • host <домен>          - DNS запрос адреса\n"
            "  • uname -a, uptime, date, df -h, free -m\n"
            "  • clear                 - очистка консоли"
        )
        return {"output": help_text, "exit_code": 0}
    
    if cmd == "clear":
        return {"output": "", "clear": True, "exit_code": 0}

    # Security policy: disallow dangerous or destructive actions
    dangerous = [
        "rm ", "mkfs", "dd ", "shutdown", "reboot", "init ",
        ":(){", "> /dev/sd", "chmod -R", "chown -R", "wget -O - |",
        "curl -s | sh", "curl -s | bash", "kill -9 1", "pkill -9", "mv /"
    ]
    for d in dangerous:
        if d in cmd.lower():
            return {"output": "", "error": f"Команда заблокирована политикой изоляции песочницы."}
    
    # Auto-limit commands to avoid infinite runs
    parts = cmd.split()
    first = parts[0].lower() if parts else ""
    if first == "ping" and "-c" not in parts:
        cmd = f"ping -c 4 {' '.join(parts[1:])}"
    elif first == "traceroute" and "-m" not in parts:
        cmd = f"traceroute -m 15 -w 2 {' '.join(parts[1:])}"
    elif first == "mtr" and "--report" not in parts:
        cmd = f"mtr -c 4 --report {' '.join(parts[1:])}"
    elif first == "ssh" and "ConnectTimeout" not in cmd:
        cmd = f"ssh -o ConnectTimeout=5 -o BatchMode=yes -o StrictHostKeyChecking=no {' '.join(parts[1:])}"
    
    try:
        proc = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=16.0)
        output = stdout.decode("utf-8", errors="replace")
        if len(output) > 30000:
            output = output[:30000] + "\n... [вывод усечен]"
        return {"output": output, "exit_code": proc.returncode}
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except Exception:
            pass
        return {"output": "", "error": "Превышен лимит времени выполнения (16 секунд)."}
    except Exception as e:
        return {"output": "", "error": str(e)}

@app.get("/raw", response_class=PlainTextResponse)
async def raw_ip(request: Request):
    return get_client_ip(request) + "\n"

HTML_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>🌐 Проверка IP, Портов, Скорости и Терминал — iloveputinnnn.ru</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700;800&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-deep: #06080d;
            --card-bg: rgba(15, 23, 42, 0.65);
            --card-border: rgba(255, 255, 255, 0.08);
            --card-hover-border: rgba(56, 189, 248, 0.35);
            --card-glow: rgba(56, 189, 248, 0.08);
            --accent-cyan: #38bdf8;
            --accent-blue: #3b82f6;
            --accent-indigo: #6366f1;
            --accent-purple: #a855f7;
            --accent-emerald: #10b981;
            --accent-amber: #f59e0b;
            --accent-rose: #f43f5e;
            --text-primary: #f8fafc;
            --text-secondary: #94a3b8;
            --text-muted: #64748b;
            --input-bg: rgba(10, 15, 29, 0.75);
            --inner-border: rgba(255, 255, 255, 0.06);
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
            -webkit-font-smoothing: antialiased;
        }

        body {
            background-color: var(--bg-deep);
            background-image: 
                radial-gradient(circle at 50% 0%, rgba(56, 189, 248, 0.12) 0%, transparent 50%),
                radial-gradient(circle at 85% 20%, rgba(99, 102, 241, 0.08) 0%, transparent 40%),
                radial-gradient(circle at 15% 70%, rgba(168, 85, 247, 0.07) 0%, transparent 50%);
            background-attachment: fixed;
            color: var(--text-primary);
            font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
            min-height: 100vh;
            padding: 32px 16px 48px;
            display: flex;
            justify-content: center;
        }

        .container {
            width: 100%;
            max-width: 960px;
            display: flex;
            flex-direction: column;
            gap: 22px;
        }

        /* Top Header Bar */
        .top-nav {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 8px 4px 4px;
        }

        .brand-badge {
            display: inline-flex;
            align-items: center;
            gap: 10px;
            background: rgba(255, 255, 255, 0.04);
            border: 1px solid var(--card-border);
            padding: 6px 14px;
            border-radius: 999px;
            font-size: 0.82rem;
            font-weight: 600;
            color: var(--text-secondary);
            letter-spacing: 0.5px;
            backdrop-filter: blur(12px);
        }

        .live-pulse {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--accent-emerald);
            box-shadow: 0 0 12px var(--accent-emerald);
            animation: pulse-dot 2s infinite ease-in-out;
        }

        @keyframes pulse-dot {
            0%, 100% { transform: scale(1); opacity: 1; }
            50% { transform: scale(1.3); opacity: 0.6; }
        }

        .top-links {
            display: flex;
            gap: 10px;
        }

        .cli-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.78rem;
            background: rgba(15, 23, 42, 0.7);
            border: 1px solid var(--card-border);
            padding: 6px 12px;
            border-radius: 8px;
            color: var(--text-secondary);
            cursor: pointer;
            transition: all 0.2s ease;
        }

        .cli-pill:hover {
            border-color: var(--accent-cyan);
            color: var(--accent-cyan);
            background: rgba(56, 189, 248, 0.08);
        }

        /* Glass Cards */
        .card {
            background: var(--card-bg);
            border: 1px solid var(--card-border);
            border-radius: 20px;
            padding: 26px 28px;
            backdrop-filter: blur(24px);
            -webkit-backdrop-filter: blur(24px);
            box-shadow: 0 20px 40px -15px rgba(0, 0, 0, 0.5), inset 0 1px 0 rgba(255, 255, 255, 0.05);
            transition: border-color 0.3s ease, box-shadow 0.3s ease;
            position: relative;
            overflow: hidden;
        }

        .card:hover {
            border-color: var(--card-hover-border);
            box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.6), 0 0 30px var(--card-glow);
        }

        .card::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 1px;
            background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.15), transparent);
        }

        /* Hero IP Section */
        .hero-section {
            text-align: center;
            padding: 10px 0 24px;
            position: relative;
        }

        .hero-subtitle {
            font-size: 0.78rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 2px;
            color: var(--text-muted);
            margin-bottom: 12px;
            display: inline-flex;
            align-items: center;
            gap: 8px;
        }

        .hero-ip-wrapper {
            position: relative;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 14px;
            margin: 6px 0 18px;
            cursor: pointer;
            padding: 4px 18px;
            border-radius: 16px;
            transition: all 0.25s ease;
        }

        .hero-ip-wrapper:hover {
            background: rgba(255, 255, 255, 0.03);
            transform: translateY(-2px);
        }

        .hero-ip {
            font-family: 'JetBrains Mono', monospace;
            font-size: clamp(2.4rem, 6vw, 3.8rem);
            font-weight: 800;
            letter-spacing: -1px;
            background: linear-gradient(135deg, #ffffff 10%, #38bdf8 55%, #818cf8 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            text-shadow: 0 0 40px rgba(56, 189, 248, 0.3);
            user-select: all;
        }

        .copy-btn {
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba(255, 255, 255, 0.1);
            color: var(--text-secondary);
            border-radius: 12px;
            width: 42px;
            height: 42px;
            display: flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            transition: all 0.2s ease;
            flex-shrink: 0;
        }

        .copy-btn:hover {
            background: var(--accent-cyan);
            border-color: var(--accent-cyan);
            color: #000;
            box-shadow: 0 0 16px rgba(56, 189, 248, 0.4);
            transform: scale(1.05);
        }

        .location-pill {
            display: inline-flex;
            align-items: center;
            gap: 10px;
            background: rgba(15, 23, 42, 0.85);
            border: 1px solid rgba(255, 255, 255, 0.1);
            padding: 8px 20px;
            border-radius: 999px;
            font-size: 1.05rem;
            font-weight: 600;
            color: #e2e8f0;
            box-shadow: 0 8px 20px -6px rgba(0, 0, 0, 0.4);
        }

        .location-pill img {
            width: 26px;
            height: 18px;
            border-radius: 4px;
            object-fit: cover;
            box-shadow: 0 2px 6px rgba(0,0,0,0.3);
        }

        /* 6 Info Grid */
        .info-grid {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 14px;
            margin-top: 10px;
        }

        @media (max-width: 768px) {
            .info-grid {
                grid-template-columns: 1fr;
            }
        }

        .info-cell {
            background: var(--input-bg);
            border: 1px solid var(--inner-border);
            border-radius: 14px;
            padding: 16px 18px;
            display: flex;
            flex-direction: column;
            gap: 6px;
            transition: all 0.2s ease;
        }

        .info-cell:hover {
            border-color: rgba(255, 255, 255, 0.12);
            background: rgba(15, 23, 42, 0.85);
            transform: translateY(-2px);
        }

        .cell-header {
            display: flex;
            align-items: center;
            gap: 8px;
            color: var(--text-muted);
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }

        .cell-icon {
            color: var(--accent-cyan);
            display: flex;
            align-items: center;
        }

        .cell-val {
            font-size: 0.98rem;
            font-weight: 700;
            color: var(--text-primary);
            word-break: break-word;
            line-height: 1.4;
        }

        .cell-val.mono {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.9rem;
            color: #cbd5e1;
        }

        .status-dot {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            margin-right: 6px;
        }

        .status-clean {
            color: var(--accent-emerald) !important;
        }
        .status-clean .status-dot {
            background: var(--accent-emerald);
            box-shadow: 0 0 8px var(--accent-emerald);
        }

        .status-vpn {
            color: var(--accent-amber) !important;
        }
        .status-vpn .status-dot {
            background: var(--accent-amber);
            box-shadow: 0 0 8px var(--accent-amber);
        }

        /* Section Titles */
        .card-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 20px;
        }

        .card-title {
            display: flex;
            align-items: center;
            gap: 12px;
            font-size: 1.22rem;
            font-weight: 700;
            color: #f1f5f9;
        }

        .title-icon {
            width: 36px;
            height: 36px;
            border-radius: 10px;
            display: flex;
            align-items: center;
            justify-content: center;
            background: rgba(56, 189, 248, 0.12);
            color: var(--accent-cyan);
            border: 1px solid rgba(56, 189, 248, 0.2);
        }

        .terminal-badge {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            background: rgba(16, 185, 129, 0.1);
            border: 1px solid rgba(16, 185, 129, 0.3);
            padding: 5px 12px;
            border-radius: 999px;
            font-size: 0.76rem;
            font-weight: 600;
            color: #34d399;
            font-family: 'JetBrains Mono', monospace;
        }

        /* Form Controls */
        .port-form-row {
            display: flex;
            gap: 12px;
            flex-wrap: wrap;
        }

        .input-group {
            position: relative;
            flex: 1;
            min-width: 220px;
        }

        .input-group.sm {
            max-width: 170px;
            min-width: 120px;
        }

        .input-field {
            width: 100%;
            background: var(--input-bg);
            border: 1px solid var(--inner-border);
            color: #fff;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.95rem;
            font-weight: 500;
            padding: 14px 16px 14px 42px;
            border-radius: 12px;
            outline: none;
            transition: all 0.2s ease;
        }

        .input-field:focus {
            border-color: var(--accent-cyan);
            background: rgba(15, 23, 42, 0.9);
            box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.15);
        }

        .input-icon {
            position: absolute;
            left: 14px;
            top: 50%;
            transform: translateY(-50%);
            color: var(--text-muted);
            pointer-events: none;
        }

        .btn-primary {
            background: linear-gradient(135deg, var(--accent-blue) 0%, var(--accent-indigo) 100%);
            color: #fff;
            border: 1px solid rgba(255, 255, 255, 0.15);
            padding: 14px 28px;
            border-radius: 12px;
            font-size: 0.95rem;
            font-weight: 700;
            font-family: inherit;
            cursor: pointer;
            transition: all 0.2s ease;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            white-space: nowrap;
            box-shadow: 0 4px 14px rgba(59, 130, 246, 0.35);
        }

        .btn-primary:hover:not(:disabled) {
            transform: translateY(-1px);
            box-shadow: 0 6px 20px rgba(59, 130, 246, 0.5);
            background: linear-gradient(135deg, #2563eb 0%, #4f46e5 100%);
        }

        .btn-primary:disabled {
            opacity: 0.6;
            cursor: not-allowed;
        }

        /* Chips / Presets */
        .presets-row {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
            margin-top: 16px;
        }

        .preset-chip {
            background: rgba(255, 255, 255, 0.04);
            border: 1px solid var(--inner-border);
            color: var(--text-secondary);
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.8rem;
            font-weight: 500;
            padding: 6px 12px;
            border-radius: 8px;
            cursor: pointer;
            transition: all 0.18s ease;
            user-select: none;
        }

        .preset-chip:hover {
            border-color: var(--accent-cyan);
            color: #fff;
            background: rgba(56, 189, 248, 0.08);
            transform: translateY(-1px);
        }

        .preset-chip.active {
            border-color: var(--accent-cyan);
            color: var(--accent-cyan);
            background: rgba(56, 189, 248, 0.12);
        }

        /* Port Result Alert */
        .port-result {
            margin-top: 18px;
            padding: 16px 20px;
            border-radius: 12px;
            font-size: 0.95rem;
            font-weight: 600;
            display: none;
            align-items: center;
            gap: 12px;
            animation: fadeIn 0.25s ease;
        }

        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(-4px); }
            to { opacity: 1; transform: translateY(0); }
        }

        .port-result.success {
            background: rgba(16, 185, 129, 0.12);
            border: 1px solid rgba(16, 185, 129, 0.3);
            color: #34d399;
        }

        .port-result.error {
            background: rgba(244, 63, 94, 0.12);
            border: 1px solid rgba(244, 63, 94, 0.3);
            color: #fb7185;
        }

        .port-result.loading {
            background: rgba(56, 189, 248, 0.1);
            border: 1px solid rgba(56, 189, 248, 0.25);
            color: #7dd3fc;
        }

        /* Speedtest Gauges */
        .speed-grid {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 16px;
            margin-bottom: 20px;
        }

        @media (max-width: 680px) {
            .speed-grid {
                grid-template-columns: 1fr;
            }
        }

        .speed-box {
            background: var(--input-bg);
            border: 1px solid var(--inner-border);
            border-radius: 16px;
            padding: 22px 18px;
            text-align: center;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            gap: 6px;
            position: relative;
            overflow: hidden;
            transition: all 0.25s ease;
        }

        .speed-box:hover {
            border-color: rgba(255, 255, 255, 0.15);
            background: rgba(15, 23, 42, 0.85);
        }

        .speed-box::after {
            content: '';
            position: absolute;
            bottom: 0;
            left: 20%;
            right: 20%;
            height: 2px;
            border-radius: 2px;
        }

        .speed-box.ping::after { background: var(--accent-cyan); box-shadow: 0 0 10px var(--accent-cyan); }
        .speed-box.dl::after { background: var(--accent-emerald); box-shadow: 0 0 10px var(--accent-emerald); }
        .speed-box.ul::after { background: var(--accent-purple); box-shadow: 0 0 10px var(--accent-purple); }

        .speed-title {
            font-size: 0.78rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 1px;
            color: var(--text-muted);
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .speed-number {
            font-family: 'JetBrains Mono', monospace;
            font-size: 2.3rem;
            font-weight: 800;
            line-height: 1.1;
            margin: 6px 0 2px;
        }

        .speed-box.ping .speed-number { color: var(--accent-cyan); }
        .speed-box.dl .speed-number { color: var(--accent-emerald); }
        .speed-box.ul .speed-number { color: var(--accent-purple); }

        .speed-unit {
            font-size: 0.8rem;
            font-weight: 600;
            color: var(--text-muted);
        }

        .btn-speed {
            width: 100%;
            padding: 16px;
            font-size: 1.05rem;
            background: linear-gradient(135deg, #0ea5e9 0%, #3b82f6 50%, #6366f1 100%);
            border: 1px solid rgba(255, 255, 255, 0.15);
            box-shadow: 0 4px 20px rgba(14, 165, 233, 0.35);
        }

        .btn-speed:hover:not(:disabled) {
            box-shadow: 0 6px 26px rgba(14, 165, 233, 0.5);
            transform: translateY(-2px);
        }

        /* Real macOS Terminal Window */
        .terminal-window.macos-terminal {
            background: #181c24;
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 12px;
            overflow: hidden;
            display: flex;
            flex-direction: column;
            box-shadow: 0 20px 50px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(255, 255, 255, 0.05);
            margin-top: 10px;
            font-family: 'JetBrains Mono', -apple-system, BlinkMacSystemFont, monospace;
            cursor: text;
        }

        .terminal-topbar {
            background: #252a34;
            border-bottom: 1px solid rgba(0, 0, 0, 0.4);
            padding: 10px 16px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            user-select: none;
            cursor: default;
        }

        .term-dots {
            display: flex;
            gap: 8px;
        }

        .term-dot {
            width: 12px;
            height: 12px;
            border-radius: 50%;
            cursor: pointer;
            transition: transform 0.15s, opacity 0.15s;
        }
        .term-dot:hover {
            transform: scale(1.15);
        }

        .term-dot.red { background: #ff5f56; border: 1px solid #e0443e; }
        .term-dot.yellow { background: #ffbd2e; border: 1px solid #dea123; }
        .term-dot.green { background: #27c93f; border: 1px solid #1aab29; }

        .term-title {
            font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
            font-size: 0.82rem;
            font-weight: 500;
            color: #9da7b3;
            letter-spacing: 0.3px;
        }

        .terminal-body {
            min-height: 320px;
            max-height: 520px;
            overflow-y: auto;
            padding: 16px 18px;
            font-family: 'JetBrains Mono', Menlo, Monaco, Consolas, monospace;
            font-size: 0.92rem;
            line-height: 1.6;
            color: #d1d7e0;
            background: #12161f;
        }

        .term-line {
            word-break: break-all;
            white-space: pre-wrap;
            margin: 2px 0;
        }

        .term-line.last-login {
            color: #7d8795;
            font-size: 0.85rem;
            margin-bottom: 6px;
        }

        .term-line.cmd-entry {
            display: flex;
            gap: 8px;
            align-items: baseline;
            margin-top: 8px;
        }

        .term-line.out {
            color: #e2e8f0;
            margin-bottom: 6px;
        }

        .term-line.err {
            color: #ff7b72;
            margin-bottom: 6px;
        }

        .term-active-line {
            display: flex;
            align-items: baseline;
            gap: 8px;
            width: 100%;
            margin-top: 6px;
        }

        .term-prompt {
            font-family: 'JetBrains Mono', Menlo, Monaco, monospace;
            font-size: 0.92rem;
            font-weight: 600;
            color: #79c0ff;
            white-space: nowrap;
            user-select: none;
        }

        .term-inline-input {
            flex: 1;
            background: transparent !important;
            border: none !important;
            outline: none !important;
            box-shadow: none !important;
            color: #f0f6fc !important;
            font-family: 'JetBrains Mono', Menlo, Monaco, monospace !important;
            font-size: 0.92rem !important;
            line-height: 1.6 !important;
            padding: 0 !important;
            margin: 0 !important;
            caret-color: #f0f6fc;
            caret-shape: block;
        }

        .term-inline-input:disabled {
            opacity: 0.5;
            cursor: wait;
        }

        /* Toast notification */
        .toast {
            position: fixed;
            bottom: 30px;
            left: 50%;
            transform: translateX(-50%) translateY(100px);
            background: #0f172a;
            border: 1px solid var(--accent-cyan);
            color: #fff;
            padding: 12px 24px;
            border-radius: 999px;
            font-size: 0.9rem;
            font-weight: 600;
            box-shadow: 0 10px 30px rgba(0,0,0,0.6), 0 0 20px rgba(56, 189, 248, 0.3);
            display: flex;
            align-items: center;
            gap: 8px;
            transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
            opacity: 0;
            z-index: 1000;
        }

        .toast.show {
            transform: translateX(-50%) translateY(0);
            opacity: 1;
        }

        /* Footer */
        .footer-note {
            text-align: center;
            font-size: 0.82rem;
            color: var(--text-muted);
            padding: 10px 0;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
        }
    </style>
</head>
<body>

<div class="container">
    <!-- Top Navigation -->
    <div class="top-nav">
        <div class="brand-badge">
            <span class="live-pulse"></span>
            NETWORK DIAGNOSTICS & IP HUB
        </div>
        <div class="top-links">
            <span class="cli-pill" onclick="copyCurl()" title="Скопировать curl команду">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="4 17 10 11 4 5"></polyline><line x1="12" y1="19" x2="20" y2="19"></line></svg>
                curl /ip
            </span>
        </div>
    </div>

    <!-- Блок 1: Основная информация об IP -->
    <div class="card">
        <div class="hero-section">
            <div class="hero-subtitle">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"></circle><line x1="2" y1="12" x2="22" y2="12"></line><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"></path></svg>
                Ваш публичный IP-адрес
            </div>

            <div class="hero-ip-wrapper" onclick="copyIp()" title="Нажмите, чтобы скопировать">
                <div class="hero-ip" id="ipDisplay">...</div>
                <button class="copy-btn" id="copyBtn" aria-label="Copy IP">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                </button>
            </div>

            <div>
                <div class="location-pill" id="countryBadge" style="display:none;">
                    <img id="flagImg" src="" alt="flag">
                    <span id="locationText">Определяем...</span>
                </div>
            </div>
        </div>

        <div class="info-grid">
            <div class="info-cell">
                <div class="cell-header">
                    <span class="cell-icon">
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12.55a11 11 0 0 1 14.08 0"></path><path d="M1.42 9a16 16 0 0 1 21.16 0"></path><path d="M8.53 16.11a6 6 0 0 1 6.95 0"></path><line x1="12" y1="20" x2="12.01" y2="20"></line></svg>
                    </span>
                    Провайдер (ISP)
                </div>
                <div class="cell-val" id="ispVal">—</div>
            </div>

            <div class="info-cell">
                <div class="cell-header">
                    <span class="cell-icon">
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="2" width="20" height="8" rx="2" ry="2"></rect><rect x="2" y="14" width="20" height="8" rx="2" ry="2"></rect><line x1="6" y1="6" x2="6.01" y2="6"></line><line x1="6" y1="18" x2="6.01" y2="18"></line></svg>
                    </span>
                    Имя хоста (Reverse DNS)
                </div>
                <div class="cell-val mono" id="hostVal">—</div>
            </div>

            <div class="info-cell">
                <div class="cell-header">
                    <span class="cell-icon">
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="18" cy="5" r="3"></circle><circle cx="6" cy="12" r="3"></circle><circle cx="18" cy="19" r="3"></circle><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"></line><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"></line></svg>
                    </span>
                    ASN / Сеть
                </div>
                <div class="cell-val mono" id="asnVal">—</div>
            </div>

            <div class="info-cell">
                <div class="cell-header">
                    <span class="cell-icon">
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path></svg>
                    </span>
                    Тип IP (VPN / Хостинг)
                </div>
                <div class="cell-val" id="proxyVal">—</div>
            </div>

            <div class="info-cell">
                <div class="cell-header">
                    <span class="cell-icon">
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="20" height="14" rx="2" ry="2"></rect><line x1="8" y1="21" x2="16" y2="21"></line><line x1="12" y1="17" x2="12" y2="21"></line></svg>
                    </span>
                    Операционная система
                </div>
                <div class="cell-val" id="osVal">—</div>
            </div>

            <div class="info-cell">
                <div class="cell-header">
                    <span class="cell-icon">
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"></polygon></svg>
                    </span>
                    Браузер и экран
                </div>
                <div class="cell-val" id="browserVal">—</div>
            </div>
        </div>
    </div>

    <!-- Блок 2: Проверка любого порта на любом IP -->
    <div class="card">
        <div class="card-header">
            <div class="card-title">
                <span class="title-icon">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>
                </span>
                Проверка открытых портов
            </div>
        </div>

        <div class="port-form-row">
            <div class="input-group">
                <span class="input-icon">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="2" y1="12" x2="22" y2="12"></line><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"></path></svg>
                </span>
                <input type="text" id="portHost" class="input-field" placeholder="IP или домен (например, 8.8.8.8)">
            </div>
            <div class="input-group sm">
                <span class="input-icon">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect><path d="M7 11V7a5 5 0 0 1 10 0v4"></path></svg>
                </span>
                <input type="number" id="portNum" class="input-field" placeholder="Порт" value="443" min="1" max="65535">
            </div>
            <button onclick="checkPort()" id="portBtn" class="btn-primary">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>
                Проверить порт
            </button>
        </div>

        <div class="presets-row">
            <span class="preset-chip" onclick="setPort(22)">22 (SSH)</span>
            <span class="preset-chip" onclick="setPort(80)">80 (HTTP)</span>
            <span class="preset-chip active" onclick="setPort(443)">443 (HTTPS)</span>
            <span class="preset-chip" onclick="setPort(3389)">3389 (RDP)</span>
            <span class="preset-chip" onclick="setPort(8080)">8080 (Web)</span>
            <span class="preset-chip" onclick="setPort(25565)">25565 (Minecraft)</span>
        </div>

        <div class="port-result" id="portResult"></div>
    </div>

    <!-- Блок 3: Быстрый замер скорости -->
    <div class="card">
        <div class="card-header">
            <div class="card-title">
                <span class="title-icon">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 12A10 10 0 1 0 12 22"></path><path d="M12 2a10 10 0 0 1 10 10"></path><polyline points="12 6 12 12 16 14"></polyline></svg>
                </span>
                Быстрый тест скорости и задержки
            </div>
        </div>

        <div class="speed-grid">
            <div class="speed-box ping">
                <div class="speed-title">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"></path></svg>
                    Ping / Задержка
                </div>
                <div class="speed-number" id="pingVal">—</div>
                <div class="speed-unit">миллисекунд (мс)</div>
            </div>

            <div class="speed-box dl">
                <div class="speed-title">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="12" y1="5" x2="12" y2="19"></line><polyline points="19 12 12 19 5 12"></polyline></svg>
                    Скачивание (Download)
                </div>
                <div class="speed-number" id="dlVal">—</div>
                <div class="speed-unit">Мбит/с (Mbps)</div>
            </div>

            <div class="speed-box ul">
                <div class="speed-title">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="12" y1="19" x2="12" y2="5"></line><polyline points="5 12 12 5 19 12"></polyline></svg>
                    Отдача (Upload)
                </div>
                <div class="speed-number" id="ulVal">—</div>
                <div class="speed-unit">Мбит/с (Mbps)</div>
            </div>
        </div>

        <button onclick="runSpeedtest()" id="speedBtn" class="btn-primary btn-speed">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>
            Запустить тест скорости
        </button>
    </div>

    <!-- Блок 4: Интерактивный сетевой терминал -->
    <div class="card">
        <div class="card-header">
            <div class="card-title">
                <span class="title-icon">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="4 17 10 11 4 5"></polyline><line x1="12" y1="19" x2="20" y2="19"></line></svg>
                </span>
                Сетевой терминал и песочница
            </div>
            <div class="terminal-badge">
                <span class="live-pulse"></span>
                1 vCPU · 1 GB RAM
            </div>
        </div>

        <div class="presets-row" style="margin-bottom: 14px; margin-top: 0;">
            <span class="preset-chip" onclick="runPreset('ping -c 4 8.8.8.8')">ping 8.8.8.8</span>
            <span class="preset-chip" onclick="runPreset('ping -c 4 ya.ru')">ping ya.ru</span>
            <span class="preset-chip" onclick="runPreset('traceroute 1.1.1.1')">traceroute 1.1.1.1</span>
            <span class="preset-chip" onclick="runPreset('curl -I https://google.com')">curl -I google.com</span>
            <span class="preset-chip" onclick="runPreset('dig +short google.com')">dig google.com</span>
            <span class="preset-chip" onclick="runPreset('whois 1.1.1.1')">whois 1.1.1.1</span>
            <span class="preset-chip" onclick="runPreset('help')">help</span>
            <span class="preset-chip" onclick="clearTerminal()">clear</span>
        </div>

        <div class="terminal-window macos-terminal" onclick="focusTermInput()">
            <div class="terminal-topbar">
                <div class="term-dots">
                    <span class="term-dot red" onclick="clearTerminal(); event.stopPropagation();" title="Очистить экран"></span>
                    <span class="term-dot yellow" onclick="event.stopPropagation();" title="Свернуть"></span>
                    <span class="term-dot green" onclick="toggleTermExpand(); event.stopPropagation();" title="Развернуть"></span>
                </div>
                <div class="term-title">ilnaz — -zsh — 120×30</div>
                <div class="term-actions">
                    <button class="term-action-btn" onclick="clearTerminal(); event.stopPropagation();" title="Очистить экран">Clear</button>
                </div>
            </div>
            <div class="terminal-body" id="termBody">
                <div class="term-line last-login" id="termLastLogin">Last login: Fri Nov 20 20:45:10 on ttys002</div>
                <div id="termLogs"></div>
                <div class="term-active-line" id="termActiveLine">
                    <span class="term-prompt">ilnaz@MacBook-Air ~ %</span>
                    <input type="text" id="termInput" class="term-inline-input" autocomplete="off" spellcheck="false" autofocus>
                </div>
            </div>
        </div>
    </div>

    <div class="footer-note">
        iloveputinnnn.ru • Высокоскоростная сетевая диагностика & терминал
    </div>
</div>

<div class="toast" id="toast">
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>
    <span id="toastMsg">IP-адрес скопирован в буфер!</span>
</div>

<script>
function showToast(msg) {
    const t = document.getElementById("toast");
    document.getElementById("toastMsg").innerText = msg;
    t.classList.add("show");
    setTimeout(() => t.classList.remove("show"), 2200);
}

function copyIp() {
    const ip = document.getElementById("ipDisplay").innerText;
    if (!ip || ip === "...") return;
    navigator.clipboard.writeText(ip);
    showToast("IP-адрес " + ip + " скопирован!");
}

function copyCurl() {
    navigator.clipboard.writeText("curl https://iloveputinnnn.ru/api/ip");
    showToast("Команда curl скопирована!");
}

function detectSystem() {
    const ua = navigator.userAgent;
    let os = "Неизвестная ОС";
    if (ua.includes("Win")) os = "Windows";
    else if (ua.includes("Android")) os = "Android";
    else if (ua.includes("iPhone") || ua.includes("iPad")) os = "iOS";
    else if (ua.includes("Mac")) os = "macOS";
    else if (ua.includes("Linux")) os = "Linux";

    let browser = "Браузер";
    if (ua.includes("YaBrowser")) browser = "Яндекс Браузер";
    else if (ua.includes("Edg/")) browser = "Edge";
    else if (ua.includes("OPR/") || ua.includes("Opera")) browser = "Opera";
    else if (ua.includes("Chrome/")) browser = "Chrome";
    else if (ua.includes("Firefox/")) browser = "Firefox";
    else if (ua.includes("Safari/")) browser = "Safari";

    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
    document.getElementById("osVal").innerText = os + " (" + tz + ")";
    document.getElementById("browserVal").innerText = browser + " • " + window.screen.width + "x" + window.screen.height;
}

async function loadIpInfo() {
    detectSystem();
    try {
        const res = await fetch("/api/ip");
        const data = await res.json();
        document.getElementById("ipDisplay").innerText = data.ip;
        document.getElementById("portHost").value = data.ip;

        if (data.status === "success") {
            const badge = document.getElementById("countryBadge");
            badge.style.display = "inline-flex";
            if (data.countryCode) {
                document.getElementById("flagImg").src = "https://flagcdn.com/w80/" + data.countryCode.toLowerCase() + ".png";
            }
            document.getElementById("locationText").innerText = data.country + (data.city ? ", " + data.city : "");
            document.getElementById("ispVal").innerText = data.isp || data.org || "—";
            document.getElementById("hostVal").innerText = data.reverse || "Нет PTR записи";
            document.getElementById("asnVal").innerText = data.as || "—";
            
            const isVpn = data.proxy || data.hosting;
            const pVal = document.getElementById("proxyVal");
            if (isVpn) {
                pVal.innerHTML = '<span class="status-dot"></span>Обнаружен Хостинг / VPN / Прокси';
                pVal.className = "cell-val status-vpn";
            } else {
                pVal.innerHTML = '<span class="status-dot"></span>Чистый домашний/мобильный IP';
                pVal.className = "cell-val status-clean";
            }
        }
    } catch (e) {
        document.getElementById("ipDisplay").innerText = "Ошибка загрузки";
    }
}

function setPort(p) {
    document.getElementById("portNum").value = p;
    document.querySelectorAll(".presets-row .preset-chip").forEach(el => {
        el.classList.toggle("active", el.innerText.startsWith(p + " "));
    });
    checkPort();
}

async function checkPort() {
    const host = document.getElementById("portHost").value.trim();
    const port = document.getElementById("portNum").value.trim();
    const box = document.getElementById("portResult");
    const btn = document.getElementById("portBtn");
    if (!host || !port) return;

    btn.disabled = true;
    btn.innerHTML = `Проверяем...`;
    box.style.display = "flex";
    box.className = "port-result loading";
    box.innerHTML = `<span>⏳</span><span>Проверяем доступность порта ${port} на ${host}...</span>`;

    try {
        const res = await fetch(`/api/check-port?host=${encodeURIComponent(host)}&port=${encodeURIComponent(port)}`);
        const data = await res.json();
        btn.disabled = false;
        btn.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg> Проверить порт`;

        if (data.error) {
            box.className = "port-result error";
            box.innerHTML = `<span>❌</span><span><b>Ошибка:</b> ${data.error}</span>`;
        } else if (data.open) {
            box.className = "port-result success";
            box.innerHTML = `<span>✅</span><span>Порт <b>${data.port}</b> на ${host} (${data.ip}) <b>ОТКРЫТ</b>! Отклик: <b>${data.ping_ms} мс</b></span>`;
        } else {
            box.className = "port-result error";
            box.innerHTML = `<span>🔒</span><span>Порт <b>${data.port}</b> на ${host} (${data.ip}) <b>ЗАКРЫТ</b> или фильтруется фаерволом.</span>`;
        }
    } catch (e) {
        btn.disabled = false;
        btn.innerHTML = `Проверить порт`;
        box.className = "port-result error";
        box.innerHTML = `<span>❌</span><span>Сбой запроса к серверу проверки</span>`;
    }
}

async function runSpeedtest() {
    const btn = document.getElementById("speedBtn");
    btn.disabled = true;
    btn.innerHTML = `<span>⏱️</span> Замеряем Ping...`;

    try {
        let pings = [];
        for (let i = 0; i < 4; i++) {
            const t0 = performance.now();
            await fetch("/api/ping?t=" + Math.random());
            pings.push(performance.now() - t0);
        }
        document.getElementById("pingVal").innerText = Math.round(Math.min(...pings));

        btn.innerHTML = `<span>📥</span> Тестируем скачивание (Download)...`;
        const dlStart = performance.now();
        const resp = await fetch("/api/speedtest/download?mb=10&t=" + Math.random());
        const blob = await resp.blob();
        const dlSec = (performance.now() - dlStart) / 1000;
        const dlMbps = ((blob.size * 8) / (dlSec * 1024 * 1024)).toFixed(1);
        document.getElementById("dlVal").innerText = dlMbps;

        btn.innerHTML = `<span>📤</span> Тестируем отдачу (Upload)...`;
        const dummyData = new Uint8Array(4 * 1024 * 1024);
        const ulStart = performance.now();
        await fetch("/api/speedtest/upload", { method: "POST", body: dummyData });
        const ulSec = (performance.now() - ulStart) / 1000;
        const ulMbps = ((dummyData.length * 8) / (ulSec * 1024 * 1024)).toFixed(1);
        document.getElementById("ulVal").innerText = ulMbps;

        btn.disabled = false;
        btn.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg> Повторить тест скорости`;
        showToast("Тестирование скорости завершено!");
    } catch (e) {
        btn.disabled = false;
        btn.innerHTML = `Повторить тест скорости`;
        showToast("Ошибка при тестировании скорости");
    }
}

/* === TERMINAL LOGIC === */
let termHistory = [];
let historyIndex = -1;

function focusTermInput() {
    const input = document.getElementById("termInput");
    if (input) input.focus();
}

function clearTerminal() {
    const logs = document.getElementById("termLogs");
    if (logs) logs.innerHTML = "";
    focusTermInput();
}

function toggleTermExpand() {
    const body = document.getElementById("termBody");
    if (body) {
        if (body.style.maxHeight === "750px") {
            body.style.maxHeight = "520px";
        } else {
            body.style.maxHeight = "750px";
        }
    }
}

function appendLogEntry(htmlContent) {
    const logs = document.getElementById("termLogs");
    if (!logs) return;
    const div = document.createElement("div");
    div.innerHTML = htmlContent;
    logs.appendChild(div);
    const body = document.getElementById("termBody");
    if (body) body.scrollTop = body.scrollHeight;
}

function escapeHtml(text) {
    const p = document.createElement("p");
    p.textContent = text;
    return p.innerHTML;
}

async function executeCommand(cmd) {
    cmd = (cmd || "").trim();
    if (!cmd) return;

    termHistory.push(cmd);
    historyIndex = termHistory.length;

    const input = document.getElementById("termInput");
    if (input) {
        input.value = "";
        input.disabled = true;
    }

    appendLogEntry(`
        <div class="term-line cmd-entry">
            <span class="term-prompt">ilnaz@MacBook-Air ~ %</span>
            <span style="color:#f0f6fc; font-weight:500;">${escapeHtml(cmd)}</span>
        </div>
    `);

    if (cmd === "clear") {
        clearTerminal();
        if (input) {
            input.disabled = false;
            focusTermInput();
        }
        return;
    }

    try {
        const res = await fetch("/api/terminal", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ command: cmd })
        });
        const data = await res.json();

        if (data.clear) {
            clearTerminal();
        } else if (data.error) {
            appendLogEntry(`<div class="term-line err">${escapeHtml(data.error)}</div>`);
        } else if (data.output) {
            appendLogEntry(`<div class="term-line out">${escapeHtml(data.output)}</div>`);
        } else {
            appendLogEntry(`<div class="term-line" style="color:#8b949e;">(команда выполнена без вывода)</div>`);
        }
    } catch (e) {
        appendLogEntry(`<div class="term-line err">❌ Сбой связи с сервером терминала.</div>`);
    } finally {
        if (input) {
            input.disabled = false;
            input.value = "";
            focusTermInput();
        }
        const body = document.getElementById("termBody");
        if (body) body.scrollTop = body.scrollHeight;
    }
}

function runPreset(cmd) {
    executeCommand(cmd);
}

document.addEventListener("DOMContentLoaded", () => {
    const input = document.getElementById("termInput");
    if (input) {
        input.addEventListener("keydown", function(e) {
            if (e.key === "Enter") {
                e.preventDefault();
                executeCommand(this.value);
            } else if (e.key === "ArrowUp") {
                e.preventDefault();
                if (termHistory.length > 0) {
                    if (historyIndex > 0) {
                        historyIndex--;
                    } else {
                        historyIndex = 0;
                    }
                    this.value = termHistory[historyIndex] || "";
                }
            } else if (e.key === "ArrowDown") {
                e.preventDefault();
                if (historyIndex < termHistory.length - 1) {
                    historyIndex++;
                    this.value = termHistory[historyIndex] || "";
                } else {
                    historyIndex = termHistory.length;
                    this.value = "";
                }
            } else if (e.ctrlKey && e.key.toLowerCase() === "l") {
                e.preventDefault();
                clearTerminal();
            } else if (e.ctrlKey && e.key.toLowerCase() === "c") {
                e.preventDefault();
                appendLogEntry(`
                    <div class="term-line cmd-entry">
                        <span class="term-prompt">ilnaz@MacBook-Air ~ %</span>
                        <span style="color:#8b949e;">${escapeHtml(this.value)}^C</span>
                    </div>
                `);
                this.value = "";
            }
        });

        // Focus on click
        focusTermInput();
    }

    const lastLoginEl = document.getElementById("termLastLogin");
    if (lastLoginEl) {
        const d = new Date();
        const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
        const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
        const dayName = days[d.getDay()];
        const monName = months[d.getMonth()];
        const dayNum = d.getDate();
        const timeStr = d.toTimeString().split(" ")[0];
        lastLoginEl.textContent = `Last login: ${dayName} ${monName} ${dayNum} ${timeStr} on ttys002`;
    }
});

loadIpInfo();
</script>
</body>
</html>"""

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    ua = request.headers.get("user-agent", "").lower()
    if any(cli in ua for cli in ("curl", "wget", "httpie", "fetch")):
        return PlainTextResponse(get_client_ip(request) + "\n")
    return HTMLResponse(HTML_PAGE)
