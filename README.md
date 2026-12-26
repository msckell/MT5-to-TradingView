# MT5 → TradingView (Trade.LINK)

**Pull your closed XAU/USD trades out of MetaTrader 5 and draw them on a TradingView chart automatically — entry, exit, stop-loss and take-profit — through an MCP-powered drawing agent.**

After a trading week, reviewing your executions means manually re-plotting every position on the chart. This tool removes that busywork: it reads the week's closed trades straight from the MT5 terminal, reconstructs each position (including the *original* SL and the *final* TP), converts every timestamp to the exact Unix seconds TradingView expects, and hands a file to an MCP tool that draws native, editable long/short positions on the chart.

https://github.com/user-attachments/assets/bd200c86-db28-436c-9b6e-b7cb3e7a49ac

<sub>48 seconds, with sound. Demo trades on real gold candles. The file is also in [`docs/media/trade-link.mp4`](docs/media/trade-link.mp4).</sub>

> **Scope.** Standalone review tool for discretionary XAU/USD trading. It reads from MT5 and produces drawing data — it never places, modifies, or closes orders.

## What's new

- **Native positions.** Trades are drawn with TradingView's own long/short tool instead of loose lines, so you can select, drag and restyle them.
- **A note on every trade**: target, stop, reach and close, in points.
- **Reach.** How far price went in your favor before you got out, measured on the broker's ticks.
- **One tool call.** The app writes a local file and copies a short prompt. The model never copies a price, and every object is checked after it is drawn.
- **Safe to repeat.** Trades already on the chart are skipped, the edits you made to them stay, and an interrupted import is completed.

---

## The story — why I built this

I journal my trading by saving a chart image of every session with the trades I took marked on it — that's how I review my decisions later. For a long time the marking was manual: every weekend I'd sit down, read each closed position off my broker, and hand-plot it on the chart in TradingView, one line at a time. It worked, but copying numbers by hand every single week is exactly the kind of thing that should be automated — so I set out to automate it.

It turned out harder than expected. The data I most needed for review — the **original stop-loss** (the one you first set, before any trailing) and the **take-profit you had set** — often isn't there to read. Your broker keeps it, but **MetaTrader 5 doesn't**: MT5's history is accounting-oriented. It stores the price you entered at and the price you exited at, and little else. The initial SL, the last TP, the gap between what you planned and what actually happened — the parts that matter for *trading* review rather than bookkeeping — are gone the moment you trail a stop or close early.

That limitation is why this project has two halves: a small **Expert Advisor** that captures those levels live while you trade, and a **script** that later reads them back and rebuilds each position on the chart.

## How it works

```mermaid
flowchart LR
    A[MetaTrader 5<br/>closed deals] --> B[SLTPLogger.mq5<br/>logs SL/TP → CSV]
    A --> C[app/mt5_to_tradingview.py]
    B --> C
    C -->|pairs deals · resolves SL/TP ·<br/>converts timezones · reads ticks| D[Trades file, local JSON<br/>+ short prompt on the clipboard]
    D --> E[Your AI agent<br/>+ TradingView MCP]
    E -->|one draw_trades call| F[TradingView chart<br/>native positions · notes · exit lines]
```

1. **An Expert Advisor (`mql5/SLTPLogger.mq5`)** runs on the MT5 chart and appends every stop-loss / take-profit change to a CSV, keyed by `position_id`. MT5's deal history doesn't retain the *original* SL once a position is closed, so this log is what lets the tool recover the real risk levels afterwards.
2. **`app/mt5_to_tradingview.py`** connects to the terminal, fetches the closed XAU/USD deals for the chosen business week, and pairs entry/exit deals into complete trades. For each one it resolves the entry, exit, SL and TP (falling back to configurable distances when no valid level can be recovered), its reach from the broker's ticks, and an optional "exit line".
3. **Timestamps** are the tricky part. MT5 encodes deal times as server-local time labelled as UTC. The tool works out the broker's GMT offset for each trade's own date (ICMarkets' server clock is New York time + 7h, so it follows the US DST calendar: GMT+3 while New York is on DST, GMT+2 otherwise; the current value is cross-checked against a live tick) and converts everything to true Unix **seconds** UTC — the unit TradingView's drawing API expects.
4. **The result is a local JSON file plus a short prompt** copied to the clipboard (with a Notepad fallback). You paste it into your AI agent (Claude Code, Codex or any other that runs MCP servers) and it makes a single `draw_trades` call with the path of the file. The model never reads or copies a price: the tool draws, checks every object against the file and returns a summary.

## What it draws

Each trade becomes up to three native TradingView objects, all editable and saved with your layout:

![Five demo trades drawn on a one-minute gold chart: long and short positions, their notes and two purple exit lines](docs/media/chart.png)

<sub>TradingView after one import. The trades are made up for the demo; the candles are real.</sub>

- **A long or short position** — your real entry, the *first* stop-loss you set (the original risk, before any trailing) and the *last* take-profit, from the entry candle to the exit candle. Colors are whatever your own long/short tool uses by default. Trades shorter than a minute are drawn two minutes wide so they stay visible.
- **A note** with four numbers, in points of price movement:

  ```
  TP: 700
  SL: 100
  R: 480
  C: 230
  ```

  `TP` and `SL` are the distances to the target and the stop, or `n/a` when the level is only the default distance. `R` is the **reach**: how far price went in your favor while the trade was open (highest Bid for a long, lowest Ask for a short, from the broker's ticks between the exact entry and exit milliseconds, never below 0, `n/a` if MT5 has no complete ticks for it). `C` is where it closed, with its sign.
- **A purple line** — only when the actual exit was neither the TP nor the SL (a manual close, break even, a trailing exit or a slipped fill). It marks the price you really got out at, starting on the real exit candle.

Running it again is safe: every object carries the trade's id in its title, so trades already on the chart are skipped and an interrupted import is completed. Drawings you made by hand are never touched, which also means that a trade you had already drawn by hand is drawn again.

**The fallback.** `"draw_mode": "lines"` in `config.json` brings back the original method: a long prompt that draws black / red / green / purple reference lines with `draw_shape`, for you to drop the long/short tool over.

## Why the Expert Advisor (and what you need to run it)

`SLTPLogger.mq5` is a tiny Expert Advisor that runs inside MetaTrader and writes every SL/TP change to a CSV as it happens. It exists to capture exactly what MT5's API won't hand back later: the original stop-loss and the take-profit you set. The script reads that CSV to rebuild the real risk/target levels for each trade.

In practice:

- Install the EA once in the **MT5 desktop app** (compile it in MetaEditor, attach it to a chart) and keep it running while you trade.
- You can still place your trades from your **phone** — the EA doesn't care where the order comes from — as long as the desktop app is open with the EA running, so it can log the levels in real time.

## The TradingView bridge — credit

The actual on-chart drawing is done by the **[`tradingview-mcp`](https://github.com/tradesdontlie/tradingview-mcp)** MCP server, created by **[tradesdontlie](https://github.com/tradesdontlie)**. This project does **not** reimplement any of that — it builds the MT5 → prompt half of the pipeline and relies on their MCP for the TradingView side. All credit for the TradingView drawing/automation layer goes to them.

## History (a real gotcha worth knowing)

TradingView only knows the candles it has loaded, and a drawing placed on a time it doesn't have is silently moved to another candle. `draw_trades` loads the period first, and if a trade's candle still doesn't exist, it leaves that trade out and says so: a pending trade is better than one on the wrong date. On the 1-minute timeframe TradingView goes back roughly two weeks, so import each week soon after it ends.

In `lines` mode the generated prompt still draws sequentially in small batches.

## Requirements

- Windows with **MetaTrader 5** (terminal logged into an account)
- **Python 3.10+**
- Python packages: see [`requirements.txt`](requirements.txt) — `MetaTrader5`, `pytz`, `pyperclip`
- An AI agent that runs MCP servers, such as [Claude Code](https://claude.com/claude-code) or [Codex](https://github.com/openai/codex), with the [`tradingview-mcp`](https://github.com/tradesdontlie/tradingview-mcp) server configured. The tool is tested with Claude Code. The native mode needs a build of that server that includes the `draw_trades` tool; with one that doesn't, set `"draw_mode": "lines"`
- The TradingView desktop app
- The `mql5/SLTPLogger.mq5` Expert Advisor attached and running in the MT5 desktop app while you trade (see [Why the Expert Advisor](#why-the-expert-advisor-and-what-you-need-to-run-it))

## Setup

1. Run the installer once — it installs the Python dependencies, creates `config.json` from the example, and builds the desktop shortcut that launches the app:

   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\install.ps1
   ```

   Add `-Desktop` to drop a copy of the shortcut on your Desktop.
2. Edit `config.json` for your setup — in particular `sltp_log_path`, which points at your MT5 `Common\Files\sltp_log.csv`.
3. Attach `mql5/SLTPLogger.mq5` to a chart in MT5 (compile it in MetaEditor first). It starts logging SL/TP changes to the CSV.
4. Set up the `tradingview-mcp` server in your AI agent following [its instructions](https://github.com/tradesdontlie/tradingview-mcp).

The app icon ships in `assets/icon.ico` and the installer applies it to the shortcut. It is generated from vector geometry by [`tools/make_logo.py`](tools/make_logo.py) — seven frames from 16 to 256 px, each drawn at its own size rather than downscaled — so if you change the mark, re-run that script and then `tools/install.ps1` to refresh the shortcut. See [`assets/README.md`](assets/README.md).

## Configuration

`config.json` (copied from `config.example.json`) is where you adapt the tool to your setup — nothing is hardcoded to a region:

- `user_timezone` — your IANA timezone, e.g. `Asia/Kolkata`, `Europe/London`, `America/New_York`. All trade times are converted to this zone.
- `symbol_mt5` / `symbol_tradingview` — your broker's symbol on each platform (e.g. `XAUUSD` and `OANDA:XAUUSD`).
- `sltp_log_path` — path to your MT5 `Common\Files\sltp_log.csv` (where the EA writes).
- `server_offset_override` — leave `null` to auto-detect the broker's GMT offset (tuned for New York + 7h brokers like ICMarkets: GMT+3 while New York is on DST, GMT+2 otherwise). If your broker's clock works differently, set this to its fixed GMT offset (e.g. `2`).
- `default_sl_points` / `default_tp_points` — distance from the entry (in points, 150 / 400) used when no valid SL / TP can be recovered. The zone is still drawn, and the note says `n/a`.
- `min_diff_for_exit_line` — how far (in price) the close must be from both SL and TP to get a purple line.
- `draw_mode` — `"native"` (default) or `"lines"`, the previous method, kept as a fallback.
- `annotation` — the note next to each position: `color`, `font_size`, `bold`, `anchor` (price level it hangs from: `target`, `stop`, `entry`, `top` or `bottom`) and `offset_candles` (candles to the right of the position; negative puts it left of the entry).

**Other instruments.** This tool is built and tested **only for XAU/USD (gold)**. It will technically run on any symbol you set via `symbol_mt5` / `symbol_tradingview`, but the **SL/TP fallback** — the default levels drawn when the EA log has no data for a trade — is calibrated to gold's price scale and has **not** been tested on other instruments, so don't rely on those fallback levels outside XAU/USD. Full multi-instrument support isn't there yet. It processes one symbol per run.

## Usage

Open MetaTrader 5 and log in, then double-click the **MT5 to TradingView (Trade.LINK)** shortcut created by the installer.

<img src="docs/media/app.png" width="760" alt="The Trade.LINK window with five demo trades loaded and the prompt already copied">

Pick a week and a day range, click **Generate & copy prompt**. The trades show up in the table (entry, exit, side, P&L) and the drawing prompt lands on your clipboard. Open your AI agent, paste with `Ctrl+V`, press Enter — the trades are drawn and you get a short summary (positions, notes and exit lines created, duplicates skipped, estimated levels, errors).

The app is Qt (PySide6), built from the design in `docs/design/`. Every MetaTrader call runs on a worker thread, so the window never freezes while a week loads. The **Log** control in the status bar opens a drawer with the full engine output — that is where a missing SL/TP row shows up.

**Fallbacks.** Two, both intentionally kept:

```bash
pythonw app/gui.py               # the older Tkinter window — no dependencies beyond Python
python app/mt5_to_tradingview.py # the engine's interactive console menu
```

## Project layout

```
.
├─ MT5 to TradingView (Trade.LINK).lnk   ← the launcher (created by tools/install.ps1)
├─ app/
│  ├─ gui_qt.py              desktop app (Qt) — the main entry point
│  ├─ gui.py                 the older Tkinter window, kept as a fallback
│  └─ mt5_to_tradingview.py  the engine (also runnable as a console menu)
├─ mql5/SLTPLogger.mq5       Expert Advisor: logs live SL/TP to CSV
├─ tools/
│  ├─ install.ps1            deps + config + shortcut
│  └─ make_logo.py           redraws the icon and logos from vector geometry
├─ tests/                    unit tests, no MT5 or TradingView needed
├─ docs/design/              the design canvas the Qt app is built from
├─ docs/media/               the video and screenshots of this README (demo trades)
├─ imports/                  generated trade files (gitignored)
├─ assets/                   icon.ico + logo PNGs (see assets/README.md)
├─ config.example.json       copy to config.json (gitignored) and edit
└─ requirements.txt
```

## Design notes

- **Separation of concerns.** The data engine (fetch, pair, resolve SL/TP, convert time, build prompt) is fully decoupled from the CLI menu, which is exactly why two different GUIs could take over as the entry point without the core changing a line.
- **One thread owns MetaTrader.** Every MT5 call in the Qt app happens on a single worker thread and comes back as a signal; the engine's module-level `log()` is repointed at that signal, so the whole pipeline ends up in the log drawer.
- **Robust timezone detection.** The broker offset is computed per trade from the US DST calendar (the European one is an hour off for ~4 weeks a year) and only *cross-checked* against the live tick (which depends on the PC clock and can lie) — never trusted blindly. A `server_offset_override` in config wins unconditionally.
- **Atomic, retry-safe CSV cleanup.** Old cache rows are pruned with a tempfile + atomic replace, retried if the EA briefly holds the file open.

## Roadmap

- Multi-symbol runs in a single pass.

## Credits

- **TradingView drawing/automation** — the [`tradingview-mcp`](https://github.com/tradesdontlie/tradingview-mcp) server by [tradesdontlie](https://github.com/tradesdontlie). All on-chart drawing is done by their MCP; this project does not reimplement any of it.
- **MT5 → prompt pipeline, the `SLTPLogger.mq5` Expert Advisor, and the desktop app** — built for this project.
