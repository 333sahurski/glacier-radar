"""Облачный радар Melt a Glacier для GitHub Actions. Только стандартная библиотека.
python cloud.py poll | digest | weekly | --selftest
Секреты (GitHub Secrets): TG_TOKEN, TG_CHAT. Данные: каталог DATA_DIR (ветка data)."""
import collections, datetime as dt, json, os, re, sys, time, urllib.parse, urllib.request, uuid
from pathlib import Path

UID, NAME = 10786000640, "Melt a Glacier"
DROP_PCT, DROP_MIN_AVG = 30, 5
LIKE_MIN_PCT, LIKE_MIN_VOTES = 80, 10
SPIKE_FACTOR, SPIKE_MIN, RECORD_MIN = 3, 1000, 10
SORTS = ("top-trending", "up-and-coming", "top-playing-now")
D = Path(os.environ.get("DATA_DIR", "data"))
HERE = Path(__file__).parent


def get(url, data=None, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "glacier-radar/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))


def tg(text):
    text = text[:4000]
    token, chat = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT")
    if not (token and chat):
        print(text)  # локальный запуск без секретов
        return
    get(f"https://api.telegram.org/bot{token}/sendMessage",
        urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode())


# ---------- чистая логика (проверяется selftest) ----------
def online_drop(history, now):
    if not history:
        return False
    avg = sum(history) / len(history)
    return avg >= DROP_MIN_AVG and now < avg * (1 - DROP_PCT / 100)


def like_ratio(up, down):
    return round(100 * up / (up + down)) if up + down else None


def spikes(now_rows, old_players):
    """now_rows: [(uid, name, players)]; old_players: {uid: players ~72ч назад}. Новые в чартах тоже считаются."""
    out = [(u, n, p, old_players.get(u)) for u, n, p in now_rows
           if p >= SPIKE_MIN and (old_players.get(u) is None or p >= old_players[u] * SPIKE_FACTOR)]
    return sorted(out, key=lambda r: -r[2])


STOP = set("the and for with new update upd beta game games simulator tycoon roblox".split())


def title_words(name):
    return {w for w in re.findall(r"[a-zа-яё]{3,}", name.lower()) if w not in STOP}


def upcoming(events, today, horizon=None):
    """events: [{date: 'MM-DD' | 'YYYY-MM-DD', name, hint, lead}] → [(дней, name, hint)] по возрастанию."""
    out = []
    for e in events:
        d = e["date"]
        if len(d) == 5:
            cand = [dt.date(today.year + k, int(d[:2]), int(d[3:])) for k in (0, 1)]
            when = next(x for x in cand if x >= today)
        else:
            when = dt.date.fromisoformat(d)
        left = (when - today).days
        if 0 <= left <= (horizon or e.get("lead", 14)):
            out.append((left, e["name"], e.get("hint", "")))
    return sorted(out)


# ---------- хранилище ----------
def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")


def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def trend_files():
    return sorted((D / "trends").glob("*.jsonl")) if (D / "trends").exists() else []


def trend_snaps(t0, t1):
    """Снимки чартов с ts в [t0, t1)."""
    out = []
    for f in trend_files():
        day = dt.datetime.strptime(f.stem, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()
        if day + 86400 < t0 or day >= t1:
            continue
        out += [s for s in read_jsonl(f) if t0 <= s["ts"] < t1]
    return out


def alert_once(alerts, key, text, now):
    if key in alerts:
        return
    alerts[key] = now
    tg(text)


# ---------- poll ----------
def poll():
    now = int(time.time())
    g = get(f"https://games.roblox.com/v1/games?universeIds={UID}")["data"][0]
    v = get(f"https://games.roblox.com/v1/games/votes?universeIds={UID}")["data"][0]
    playing, up, down = g.get("playing", 0), v.get("upVotes", 0), v.get("downVotes", 0)
    stats = read_jsonl(D / "stats.jsonl")
    hist = [r[1] for r in stats if r[0] > now - 3600]
    record = max([r[1] for r in stats] + [0])
    append_jsonl(D / "stats.jsonl", [now, playing, g.get("visits", 0), g.get("favoritedCount", 0), up, down])
    alerts = {k: t for k, t in load_json(D / "alerts.json", {}).items() if t > now - 4 * 86400}
    hour, day = now // 3600, time.strftime("%Y%m%d", time.gmtime(now))

    if online_drop(hist, playing):
        alert_once(alerts, f"drop:{hour}", f"📉 {NAME}: онлайн {playing}, за час в среднем {sum(hist) / len(hist):.0f}", now)
    r = like_ratio(up, down)
    if r is not None and up + down >= LIKE_MIN_VOTES and r < LIKE_MIN_PCT:
        alert_once(alerts, f"like:{day}", f"👎 {NAME}: рейтинг {r}% ({up + down} голосов)", now)
    if playing >= RECORD_MIN and playing > record:
        alert_once(alerts, f"record:{playing}", f"🏆 {NAME}: новый рекорд онлайна — {playing}", now)

    latest = load_json(D / "latest.json", {})
    latest.update(ts=now, game=dict(name=NAME, playing=playing, visits=g.get("visits", 0), favorites=g.get("favoritedCount", 0), up=up, down=down),
                  record=max(record, playing))
    if now - latest.get("trends_ts", 0) >= 55 * 60:  # чарты раз в час
        try:
            poll_trends(now, latest, alerts, day)
        except Exception as e:
            print("trends failed:", e)
    save_json(D / "latest.json", latest)
    save_json(D / "alerts.json", alerts)
    # хранить 16 суток чартов
    for f in trend_files():
        if f.stem < time.strftime("%Y-%m-%d", time.gmtime(now - 16 * 86400)):
            f.unlink()


def poll_trends(now, latest, alerts, day):
    data = get(f"https://apis.roblox.com/explore-api/v1/get-sorts?sessionId={uuid.uuid4()}&device=all&country=all")
    out = {}
    for s in data["sorts"]:
        if s.get("sortId") in SORTS:
            g = [[x["universeId"], x["name"], x.get("playerCount", 0), x.get("genreL1", "")] for x in (s.get("games") or [])[:50]]
            out[s["sortId"]] = g
            append_jsonl(D / "trends" / (time.strftime("%Y-%m-%d", time.gmtime(now)) + ".jsonl"), {"ts": now, "sort": s["sortId"], "g": g})
    latest["trends_ts"] = now
    latest["trends"] = {k: [[i + 1] + x for i, x in enumerate(v)] for k, v in out.items()}
    latest["spikes"] = current_spikes(now, out)
    for uid, name, p, old in latest["spikes"][:5]:
        was = f"было {old}" if old else "новая в чартах"
        alert_once(alerts, f"spike:{uid}:{day}", f"🚀 {name}: {p} игроков ({was})\nhttps://www.roblox.com/games/start?universeId={uid}", now)


def current_spikes(now, out):
    files = trend_files()
    first_ts = min([s["ts"] for s in read_jsonl(files[0])] + [now]) if files else now
    if now - first_ts < 48 * 3600:  # shortcut: первые 2 суток истории нет — все игры выглядели бы «новыми»
        return []
    cur = {}
    for sort in out.values():
        for uid, name, p, _ in sort:
            cur[uid] = (name, max(p, cur.get(uid, (0, 0))[1]))
    old = {}
    for s in trend_snaps(now - 78 * 3600, now - 66 * 3600):
        for uid, _, p, _ in s["g"]:
            old[uid] = max(p, old.get(uid, 0))
    return [list(r) for r in spikes([(u, n, p) for u, (n, p) in cur.items()], old)][:20]


# ---------- сводки ----------
def nearest(stats, ts):
    return min(stats, key=lambda r: abs(r[0] - ts))


def digest():
    now = int(time.time())
    stats = read_jsonl(D / "stats.jsonl")
    latest = load_json(D / "latest.json", {})
    if not stats:
        return tg("Данных пока нет")
    cur, day_ago = stats[-1], nearest(stats, now - 86400)
    last24 = [r[1] for r in stats if r[0] > now - 86400]
    r = like_ratio(cur[4], cur[5])
    lines = [f"☀️ {NAME} — сводка",
             f"Онлайн сейчас {cur[1]}, пик за 24 ч {max(last24 or [0])}",
             f"Визиты: +{cur[2] - day_ago[2]} за сутки (всего {cur[2]})",
             f"⭐ {cur[3]} · 👍 {r if r is not None else '—'}% ({cur[4] + cur[5]} голосов)"]
    if latest.get("spikes"):
        lines += ["", "🚀 Взлёты в чартах:"] + [f"• {n}: {p}" for _, n, p, _ in latest["spikes"][:3]]
    up_c = (latest.get("trends") or {}).get("up-and-coming", [])[:3]
    if up_c:
        lines += ["", "📈 Up-and-Coming: " + ", ".join(f"{x[2]} ({x[3]})" for x in up_c)]
    ev = upcoming(load_json(HERE / "docs" / "calendar.json", []), dt.date.today())
    if ev:
        lines += ["", "📅 Скоро:"] + [f"• {n} — {'сегодня' if d == 0 else f'через {d} дн.'}: {h}" for d, n, h in ev[:4]]
    tg("\n".join(lines))


def weekly():
    now = int(time.time())
    cur, prev = trend_snaps(now - 7 * 86400, now), trend_snaps(now - 14 * 86400, now - 7 * 86400)
    if not cur:
        return tg("Недельный отчёт: данных по чартам пока нет")

    def genres(snaps):
        tot, share = collections.Counter(), collections.Counter()
        for s in snaps:
            if s["sort"] == "top-playing-now":
                for _, _, p, gn in s["g"]:
                    share[gn or "—"] += p
                    tot["all"] += p
        return {g: 100 * p / tot["all"] for g, p in share.items()} if tot["all"] else {}

    def words(snaps):
        seen = collections.defaultdict(set)
        for s in snaps:
            if s["sort"] in ("top-trending", "up-and-coming"):
                for uid, name, _, _ in s["g"]:
                    for w in title_words(name):
                        seen[w].add(uid)
        return {w: len(u) for w, u in seen.items()}

    g1, g0, w1, w0 = genres(cur), genres(prev), words(cur), words(prev)
    lines = ["📊 Неделя в Roblox"]
    lines += ["", "Жанры по онлайну (топ-игроки):"] + [
        f"• {g} — {s:.0f}%" + (f" ({s - g0[g]:+.0f} п.п.)" if g in g0 else "") for g, s in sorted(g1.items(), key=lambda x: -x[1])[:6]]
    lines += ["", "Слова в названиях растущих игр:"] + [
        f"• {w} — {n} игр" + (f" ({n - w0.get(w, 0):+d})" if w0 else "") for w, n in sorted(w1.items(), key=lambda x: -x[1])[:8]]
    old_ids = {u for s in prev for u, *_ in s["g"] if s["sort"] == "up-and-coming"}
    best = {}
    for s in cur:
        if s["sort"] == "up-and-coming":
            for uid, name, p, gn in s["g"]:
                if uid not in old_ids:
                    best[uid] = (name, max(p, best.get(uid, ("", 0))[1]), gn)
    if best:
        lines += ["", "Новые в Up-and-Coming:" if prev else "В Up-and-Coming на этой неделе:"] + [
            f"• {n} — {p} ({gn})" for n, p, gn in sorted(best.values(), key=lambda x: -x[1])[:5]]
    if not prev:
        lines += ["", "Сравнение с прошлой неделей появится, когда накопится 2 недели данных."]
    stats = read_jsonl(D / "stats.jsonl")
    if stats:
        w = [r for r in stats if r[0] > now - 7 * 86400] or stats[-1:]
        lines += ["", f"🎮 {NAME}: визиты +{stats[-1][2] - w[0][2]} за неделю, пик онлайна {max(r[1] for r in w)}"]
    ev = upcoming(load_json(HERE / "docs" / "calendar.json", []), dt.date.today(), horizon=30)
    if ev:
        lines += ["", "📅 Ближайший месяц:"] + [f"• {n} — через {d} дн.: {h}" for d, n, h in ev[:4]]
    tg("\n".join(lines))


def selftest():
    assert online_drop([10, 10, 10], 6) and not online_drop([10, 10, 10], 8)
    assert not online_drop([2, 2], 0) and not online_drop([], 0)
    assert like_ratio(3, 1) == 75 and like_ratio(0, 0) is None
    assert [r[0] for r in spikes([(1, "a", 3000), (2, "b", 1500), (3, "c", 900), (4, "d", 5000), (5, "e", 2000)],
                                 {1: 900, 2: 1000, 4: 4000})] == [1, 5]
    assert title_words("[UPD] Steal a Glacier 🧊 Simulator") == {"steal", "glacier"}
    ev = [{"date": "12-25", "name": "Рождество", "lead": 14}, {"date": "2027-03-28", "name": "Пасха", "lead": 10},
          {"date": "01-01", "name": "НГ", "lead": 3}]
    assert [e[1] for e in upcoming(ev, dt.date(2026, 12, 20))] == ["Рождество"]
    assert [e[1] for e in upcoming(ev, dt.date(2026, 12, 30))] == ["НГ"]  # год переходит
    assert upcoming(ev, dt.date(2027, 3, 28))[0][0] == 0
    print("selftest ok")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"poll": poll, "digest": digest, "weekly": weekly, "--selftest": selftest}.get(cmd, lambda: sys.exit("poll|digest|weekly|--selftest"))()
