# Snow tracker

Forecast script for Ryan's Snow Tracker page and snow alerts (scheduled task: full runs about 5:39 AM and 5:39 PM Mountain, lift-only runs at 9:39, 11:39 and 1:39). Not part of the Kalshi bot.

`python3 snow/snow.py --out /tmp/snowout` writes `data.json`, `index.html` and the map images. `--lifts-only` refreshes just lifts and the canyon drive.

Files:
- `snow.py`: fetches forecasts, blends them, builds the page (the page's HTML, CSS and script are in `TEMPLATE`).
- `radar.py`: map layers. HRRR (hourly, 48 hours, 0.03 degree grid in the West, 15 intensity steps), National Blend (6-hourly to 10 days), GFS (coarse, for the ocean and Canada) and wind.
- `longrange.py`: days 8 to 15 as odds. Counts how many of NOAA's 31 GEFS ensemble runs bring snow each day per region (read from NOAA's public archive on AWS), plus the official NOAA 8-14 day outlook. Also backs the "Early look" alert.
- `live.py`, `lifts.py`, `canyon.py`, `outside.py`: cams, roads, lifts, canyon drive, Snow-Forecast comparison.
- `verify.py`, `weights.json`, `verify/`: accuracy log, scorecard and per-region model corrections.

Sources: NWS forecast grid (official), MET Norway (ECMWF), Open-Meteo multi-model when not rate-limited, NOAA HRRR / NBM / GFS / GEFS, SNOTEL depth, NWS Salt Lake forecast discussion. No resort-reported numbers.

Map drawing notes (page script): the weather canvas is drawn at screen resolution (up to 2x on high-density screens, capped at about 1.5 million pixels; a quick low-res pass while dragging). Sharp grids use cubic sampling with a hard cutoff so shapes have clean edges. Map files load two at a time, the frame on screen first; wind loads when its tab is first opened.
