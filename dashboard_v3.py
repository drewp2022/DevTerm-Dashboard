#!/usr/bin/env python3
import csv
import json
import math
import random
import shutil
import subprocess
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import pygame

TEST_EVERY = 600
DATA_DIR = Path.home() / ".devterm_dashboard"
LOG_FILE = DATA_DIR / "speedtests.csv"
QUOTE_CACHE = DATA_DIR / "daily_quote.json"
QUOTE_URL = "https://zenquotes.io/api/today"

BG = (3, 10, 13)
PANEL = (7, 22, 27)
TEXT = (178, 232, 216)
DIM = (91, 145, 142)
ACCENT = (79, 224, 185)
BORDER = (29, 87, 92)
YELLOW = (235, 205, 91)
RED = (235, 95, 95)

FALLBACK_QUOTES = [
    ("Keep going. Small steps still move you forward.", "DevTerm fallback"),
    ("Progress matters more than perfection.", "DevTerm fallback"),
    ("Do the next right thing.", "DevTerm fallback"),
]

def quote_day_key(now=None):
    now = now or datetime.now()
    if now.hour < 6:
        now -= timedelta(days=1)
    return now.date().isoformat()

class QuoteWorker:
    def __init__(self):
        self.lock = threading.Lock()
        self.quote = "Loading today's quote..."
        self.author = ""
        self.source = "ZenQuotes.io"
        self.day_key = ""
        self.last_attempt_key = ""
        self.fetching = False
        self.load_cache()
        threading.Thread(target=self.loop, daemon=True).start()

    def load_cache(self):
        try:
            if QUOTE_CACHE.exists():
                d = json.loads(QUOTE_CACHE.read_text(encoding="utf-8"))
                self.quote = d.get("quote", self.quote)
                self.author = d.get("author", "")
                self.source = d.get("source", "ZenQuotes.io")
                self.day_key = d.get("day_key", "")
        except Exception:
            pass

    def snapshot(self):
        with self.lock:
            return self.quote, self.author, self.source, self.fetching

    def loop(self):
        while True:
            key = quote_day_key()
            if key != self.day_key and key != self.last_attempt_key:
                self.last_attempt_key = key
                self.fetch(key)
            time.sleep(20)

    def fetch(self, key):
        with self.lock:
            self.fetching = True
        try:
            req = urllib.request.Request(
                QUOTE_URL,
                headers={"User-Agent": "DevTerm-Dashboard/3.0"}
            )
            with urllib.request.urlopen(req, timeout=12) as r:
                data = json.loads(r.read().decode("utf-8"))
            item = data[0]
            quote = str(item.get("q", "")).strip()
            author = str(item.get("a", "Unknown")).strip()
            if not quote:
                raise ValueError("Empty quote")
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            QUOTE_CACHE.write_text(json.dumps({
                "day_key": key,
                "quote": quote,
                "author": author,
                "source": "ZenQuotes.io"
            }, indent=2), encoding="utf-8")
            with self.lock:
                self.quote = quote
                self.author = author
                self.source = "ZenQuotes.io"
                self.day_key = key
        except Exception:
            with self.lock:
                if self.quote.startswith("Loading"):
                    i = datetime.now().date().toordinal() % len(FALLBACK_QUOTES)
                    self.quote, self.author = FALLBACK_QUOTES[i]
                    self.source = "offline fallback"
        finally:
            with self.lock:
                self.fetching = False

class SpeedWorker:
    def __init__(self):
        self.lock = threading.Lock()
        self.result = None
        self.error = ""
        self.running = False
        self.next_test = time.monotonic()
        self.stop = False
        self.force = False
        threading.Thread(target=self.loop, daemon=True).start()

    def snapshot(self):
        with self.lock:
            return self.result, self.error, self.running, self.next_test

    def request(self):
        self.force = True

    def loop(self):
        while not self.stop:
            if time.monotonic() >= self.next_test or self.force:
                self.force = False
                self.run_test()
                self.next_test = time.monotonic() + TEST_EVERY
            time.sleep(0.25)

    def run_test(self):
        exe = shutil.which("speedtest-cli")
        if not exe:
            with self.lock:
                self.error = "speedtest-cli not found"
            return
        with self.lock:
            self.running = True
            self.error = ""
        try:
            p = subprocess.run([exe, "--json", "--secure"],
                               capture_output=True, text=True, timeout=180)
            if p.returncode != 0:
                raise RuntimeError((p.stderr or p.stdout).strip())
            data = json.loads(p.stdout)
            data["local_time"] = datetime.now().astimezone().isoformat(timespec="seconds")
            self.save(data)
            with self.lock:
                self.result = data
        except Exception as e:
            with self.lock:
                self.error = str(e)[:160]
        finally:
            with self.lock:
                self.running = False

    def save(self, d):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        new = not LOG_FILE.exists()
        server = d.get("server", {})
        client = d.get("client", {})
        row = [
            d.get("local_time", ""),
            d.get("download", 0) / 1_000_000,
            d.get("upload", 0) / 1_000_000,
            d.get("ping", ""),
            client.get("isp", ""),
            client.get("ip", ""),
            server.get("sponsor", ""),
            server.get("name", ""),
            server.get("country", "")
        ]
        with LOG_FILE.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["timestamp","download_mbps","upload_mbps","ping_ms",
                            "isp","ip","server","server_city","server_country"])
            w.writerow(row)

RIGHT_FISH = [
    "><(((('>",
    "><((°>",
    "><>",
    "><(((°>",
]
LEFT_FISH = [
    "<'))))><",
    "<°))><",
    "<><",
    "<°)))><",
]

class Fish:
    def __init__(self, cols, rows, layer):
        self.cols = cols
        self.rows = rows
        self.layer = layer
        self.reset()

    def reset(self):
        self.right = random.choice([True, False])
        self.kind = random.randrange(len(RIGHT_FISH))
        self.x = random.uniform(-10, self.cols + 10)
        self.base_y = random.randint(2, max(3, self.rows - 5))
        self.phase = random.uniform(0, math.tau)
        self.speed = random.uniform(1.8, 5.5) * (0.7 + self.layer * 0.2)

    def update(self, dt):
        self.x += self.speed * dt * (1 if self.right else -1)
        self.phase += dt * (0.8 + self.layer * 0.25)
        if self.right and self.x > self.cols + 10:
            self.x = -10
            self.base_y = random.randint(2, max(3, self.rows - 5))
        elif not self.right and self.x < -10:
            self.x = self.cols + 10
            self.base_y = random.randint(2, max(3, self.rows - 5))

    def art(self):
        return RIGHT_FISH[self.kind] if self.right else LEFT_FISH[self.kind]

    def y(self):
        return int(self.base_y + math.sin(self.phase) * (0.5 + self.layer * 0.15))

class Bubble:
    def __init__(self, cols, rows):
        self.cols = cols
        self.rows = rows
        self.reset(True)

    def reset(self, randomize=False):
        self.x = random.uniform(2, max(3, self.cols - 3))
        self.y = random.uniform(1, self.rows - 3) if randomize else self.rows - 3
        self.speed = random.uniform(1.2, 3.8)
        self.phase = random.uniform(0, math.tau)

    def update(self, dt):
        self.y -= self.speed * dt
        self.phase += dt * 2
        if self.y < 1:
            self.reset()
        return int(self.x + math.sin(self.phase)), int(self.y)

class Aquarium:
    def __init__(self):
        self.cols = 0
        self.rows = 0
        self.fish = []
        self.bubbles = []

    def ensure(self, cols, rows):
        if (cols, rows) == (self.cols, self.rows):
            return
        self.cols, self.rows = cols, rows
        self.fish = [Fish(cols, rows, i % 3) for i in range(16)]
        self.bubbles = [Bubble(cols, rows) for _ in range(30)]

    def frame(self, cols, rows, dt, ticks):
        self.ensure(cols, rows)
        grid = [[" " for _ in range(cols)] for _ in range(rows)]

        wave = "~≈~~≈~"
        shift = (ticks // 4) % len(wave)
        for x in range(cols):
            grid[0][x] = wave[(x + shift) % len(wave)]

        # distant dots/plankton
        for x in range(4, cols - 4, 13):
            y = 2 + ((x * 5 + ticks // 20) % max(2, rows - 7))
            grid[y][x] = random.choice([".", "·", "'"])

        # seaweed
        for idx, anchor in enumerate([4, 15, 28, 42, 58, 73, 89, cols - 7]):
            x0 = anchor % max(3, cols - 2)
            h = 3 + idx % 5
            for k in range(h):
                y = rows - 2 - k
                sway = ((ticks // 10 + k + idx) % 3) - 1
                x = x0 + (sway if k > 1 else 0)
                if 1 <= y < rows and 0 <= x < cols:
                    grid[y][x] = ["|", "{", "}", "Y"][(k + idx) % 4]

        # rocks
        for anchor in [8, cols // 3, (cols * 2) // 3]:
            rock = [" /\\ ", "/OO\\", "----"]
            for ry, line in enumerate(rock):
                y = rows - 5 + ry
                for rx, ch in enumerate(line):
                    x = anchor + rx
                    if ch != " " and 0 <= x < cols and 0 <= y < rows:
                        grid[y][x] = ch

        for b in self.bubbles:
            b.cols, b.rows = cols, rows
            x, y = b.update(dt)
            if 0 <= x < cols and 1 <= y < rows - 2:
                grid[y][x] = random.choice([".", "o", "o", "O", "°"])

        for f in self.fish:
            f.cols, f.rows = cols, rows
            f.update(dt)
            y = max(1, min(rows - 4, f.y()))
            x0 = int(f.x)
            for i, ch in enumerate(f.art()):
                x = x0 + i
                if ch != " " and 0 <= x < cols:
                    grid[y][x] = ch

        # treasure chest
        if cols > 30 and rows > 8:
            chest_x = cols - 22
            chest_y = rows - 5
            chest = [" .----. ", "/____/| ", "|_[]_|/ "]
            for ry, line in enumerate(chest):
                for rx, ch in enumerate(line):
                    x = chest_x + rx
                    y = chest_y + ry
                    if ch != " " and 0 <= x < cols and 0 <= y < rows:
                        grid[y][x] = ch

        sand = "._..:.."
        for y in range(max(1, rows - 2), rows):
            for x in range(cols):
                if grid[y][x] == " ":
                    grid[y][x] = sand[(x + y * 3) % len(sand)]

        return ["".join(row) for row in grid]

def put(screen, font, text, x, y, color=TEXT):
    screen.blit(font.render(str(text), True, color), (x, y))

def wrap_lines(font, text, max_width, max_lines=2):
    words = text.split()
    lines = []
    cur = ""
    for word in words:
        test = word if not cur else cur + " " + word
        if font.size(test)[0] <= max_width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = word
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines

def main():
    pygame.init()
    screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    pygame.display.set_caption("DevTerm Dashboard")
    pygame.mouse.set_visible(False)
    clock = pygame.time.Clock()

    mono = pygame.font.match_font("dejavusansmono") or None
    font = pygame.font.Font(mono, 14)
    small = pygame.font.Font(mono, 12)
    big = pygame.font.Font(mono, 22)
    quote_font = pygame.font.Font(mono, 16)

    speed_worker = SpeedWorker()
    quote_worker = QuoteWorker()
    aquarium_engine = Aquarium()

    running = True
    ticks = 0

    while running:
        dt = clock.tick(30) / 1000.0
        ticks += 1

        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.KEYDOWN:
                if e.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                elif e.key == pygame.K_s:
                    speed_worker.request()

        W, H = screen.get_size()
        screen.fill(BG)

        margin = 10
        header_h = 36
        quote_h = 94
        speed_w = 455
        body_top = margin + header_h
        body_bottom = H - margin - quote_h

        aquarium = pygame.Rect(margin, body_top, W - speed_w - margin * 3, body_bottom - body_top)
        speedbox = pygame.Rect(aquarium.right + margin, body_top, speed_w, body_bottom - body_top)
        quotebox = pygame.Rect(margin, body_bottom + margin, W - margin * 2, quote_h - margin)

        now = datetime.now()
        put(screen, big, now.strftime("%a %b %d  %H:%M:%S"), margin, 5, ACCENT)
        put(screen, small, "S = speed test    Q/ESC = quit", W - 250, 12, DIM)

        for r in (aquarium, speedbox, quotebox):
            pygame.draw.rect(screen, PANEL, r, border_radius=6)
            pygame.draw.rect(screen, BORDER, r, 1, border_radius=6)

        put(screen, small, "ASCII AQUARIUM  //  LIVE", aquarium.x + 8, aquarium.y + 6, ACCENT)
        char_w = max(1, font.size("M")[0])
        line_h = font.get_linesize()
        cols = max(20, (aquarium.w - 16) // char_w)
        rows = max(6, (aquarium.h - 35) // line_h)

        aqua_lines = aquarium_engine.frame(cols, rows, dt, ticks)
        yy = aquarium.y + 25
        for row_index, line in enumerate(aqua_lines):
            color = TEXT
            if row_index == 0:
                color = ACCENT
            elif row_index >= len(aqua_lines) - 2:
                color = YELLOW
            put(screen, font, line, aquarium.x + 8, yy, color)
            yy += line_h

        result, error, testing, next_test = speed_worker.snapshot()
        put(screen, small, "NETWORK / SPEEDTEST-CLI", speedbox.x + 10, speedbox.y + 6, ACCENT)
        y = speedbox.y + 30

        if testing:
            put(screen, font, "SPEED TEST RUNNING...", speedbox.x + 10, y, YELLOW)
            y += 24

        if result:
            dl = result.get("download", 0) / 1_000_000
            ul = result.get("upload", 0) / 1_000_000
            ping = result.get("ping", 0)
            server = result.get("server", {})
            client = result.get("client", {})

            put(screen, big, "DOWN %6.1f Mbps" % dl, speedbox.x + 10, y, ACCENT); y += 29
            put(screen, big, "UP   %6.1f Mbps" % ul, speedbox.x + 10, y, ACCENT); y += 29
            put(screen, big, "PING %6.1f ms" % ping, speedbox.x + 10, y, YELLOW); y += 34

            details = [
                ("TIME", result.get("local_time", "")),
                ("ISP", client.get("isp", "")),
                ("IP", client.get("ip", "")),
                ("SERVER", server.get("sponsor", "")),
                ("CITY", server.get("name", "")),
                ("COUNTRY", server.get("country", "")),
                ("DIST", str(server.get("d", "")) + " km"),
                ("RX", str(result.get("bytes_received", "")) + " bytes"),
                ("TX", str(result.get("bytes_sent", "")) + " bytes"),
            ]
            for label, value in details:
                put(screen, small, (label + ":").ljust(9) + str(value)[:43],
                    speedbox.x + 10, y, DIM if label != "TIME" else TEXT)
                y += 17
        else:
            put(screen, font, "Waiting for first result...", speedbox.x + 10, y)

        if error:
            put(screen, small, "ERROR: " + error[:55], speedbox.x + 10,
                speedbox.bottom - 42, RED)

        secs = max(0, int(next_test - time.monotonic()))
        put(screen, small, "Next automatic test: %02d:%02d" % (secs // 60, secs % 60),
            speedbox.x + 10, speedbox.bottom - 22, DIM)

        quote, author, source, fetching = quote_worker.snapshot()
        qlines = wrap_lines(quote_font, '"' + quote + '"', quotebox.w - 80, 2)
        total_h = len(qlines) * quote_font.get_linesize() + small.get_linesize()
        qy = quotebox.centery - total_h // 2 - 2
        for line in qlines:
            surf = quote_font.render(line, True, TEXT)
            screen.blit(surf, (quotebox.centerx - surf.get_width() // 2, qy))
            qy += quote_font.get_linesize()

        credit = "- " + author + "   |   Inspirational quotes provided by ZenQuotes.io"
        if fetching:
            credit += "   [refreshing]"
        csurf = small.render(credit, True, DIM)
        screen.blit(csurf, (quotebox.centerx - csurf.get_width() // 2, qy + 3))

        pygame.display.flip()

    speed_worker.stop = True
    pygame.quit()

if __name__ == "__main__":
    main()
