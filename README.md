Name: Shivendra Thakur
Email: 1272250845@mitwpu.edu.in
Video: (https://youtu.be/EzBGUtgBTGs)
Run: python checker.py <pack_folder>
 
# Ridgeline weather network: data checker and report
 
This repo checks six weeks of data from 8 volunteer weather stations and helps the coordinator decide two things: which data to trust for the spring summary, and where to send the technician.
 
**Short answer.** Use 7 of 8 stations (some with small fixes). Do not use S04's daytime temperature after about 19 March or its rain from 29 March to 2 April. Send the technician to **S04** to look at the radiation shield.
 
## Files
| File | What it is |
|---|---|
| `checker.py` | The checker. Reads the pack, writes `flags.csv` |
| `flags.csv` | The 16 problems it found on this pack |
| `report.pdf` | One-page report for the coordinator (A4) |
| `DECISIONS.md` | My reasoning, in my own words |
| `ai_logs/` | My AI chats, unedited, plus a short index |
 
The data pack is **not** in this repo.
 
## How to run
1. Install Python 3, then install dependencies: `python -m pip install pandas numpy` (`py` may be used instead of `python` on Windows).
2. Ensure your data pack contains `stations.csv`, `data/`, and `gps/`.
3. From the project folder, run `python checker.py "<path-to-data-pack>"` (use `.` if the pack is in the current folder).
4. The checker writes `flags.csv` to the folder where you ran the command.
 
## What each check does
1. **GPS position.** The median GPS fix is compared with `stations.csv`. More than 2 km apart means the install sheet is wrong. *Found:* S05.
2. **Clock.** Logger time minus GPS time. A steady whole-hour difference means the logger clock restarted wrong. Rows are shifted back. *Found:* S06, 6 h slow after 24 March.
3. **Repeated and missing rows.** Repeated timestamps with a good clock are a pasted copy. Gaps of 30 min or more are listed. *Found:* S08.
4. **Impossible and frozen values.** Error codes (-40, 85), values outside physical range, a non-zero value repeating for 3 h or more, humidity at 99%+ for a day or in full sun. *Found:* S03, S05.
5. **Comparison with the other stations.**
   - Pressure is reduced to sea level; a sudden, lasting step is a board change. *Found:* S02 (+6.8 hPa).
   - Wind compared with the network; a lasting change of more than 2x is a scale or unit change, snapped to 3.6 if it fits. *Found:* S07.
   - Temperature in sunshine vs at night; a daytime-only drift is shield heating. *Found:* S04.
   - Rain: others get rain, this gauge gets none, then dumps it all at once. *Found:* S04.
6. **Keep flags.** Very cold or very low-pressure readings that match the network once height is accounted for. *Found:* S01. (Odd-looking but real.)
## Assumptions I made
- When a step is flagged "correct" (S02 pressure, S07 wind), I assume the equipment from before the change was right.
- GPS time is true UTC.
- I used the maintenance log to understand causes, not as proof. Every flag has evidence in the data itself.
- Thresholds were chosen by looking at this pack. I have not been able to test them on a second pack, so on a new pack some flags may be missed or noisy.
## What I did not get to
- No check of GHI against a clear-sky curve, and no wind-direction checks.
- S04's daytime temperature is excluded, not corrected, because the bias grows over time.
- The thresholds are fixed numbers, not learned.
- No automatic tests.
## How I used AI
I used AI to write and debug the code and to draft the report. 
I checked its output against the data myself and kept the dead ends in `ai_logs/`. `DECISIONS.md` is my own writing.
 
