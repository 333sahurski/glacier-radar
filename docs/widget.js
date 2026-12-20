// Scriptable (iPad/iPhone): виджет с онлайном Melt a Glacier. Вставить в новый скрипт, добавить виджет Scriptable на экран «Домой».
const BASE = "https://raw.githubusercontent.com/333sahurski/glacier-radar/data/";
const d = await new Request(BASE + "latest.json").loadJSON();
const g = d.game, votes = g.up + g.down, like = votes ? Math.round(100 * g.up / votes) + "%" : "—";
const w = new ListWidget();
w.backgroundColor = new Color("#11141a");
const t = w.addText("🧊 " + g.name); t.textColor = Color.white(); t.font = Font.boldSystemFont(13);
const n = w.addText(String(g.playing)); n.font = Font.boldSystemFont(34); n.textColor = new Color("#4ea1ff");
const s = w.addText(`👍 ${like} · визитов ${g.visits}`); s.textColor = new Color("#8b93a3"); s.font = Font.systemFont(11);
w.refreshAfterDate = new Date(Date.now() + 15 * 60000);
if (config.runsInWidget) Script.setWidget(w); else await w.presentSmall();
Script.complete();
