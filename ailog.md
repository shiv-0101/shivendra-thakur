# AI logs

Complete, unedited exports of my AI chats are in this folder. I did not tidy them.

 Tool | What i did with it |
---|---|
Gemini | Reading the brief, exploring the data.
Claude | writing `checker.py`, the report, and draft notes in DECISIONS.md 

## Short summary of how the work went
1. Read the brief and the data pack. Looked at each file and the maintenance log.
2. Explored the data in code: gaps, repeated rows, stuck values, ranges, GPS vs logger time, station-to-station comparisons.
3. Wrote the first checker. It gave 37 flags, many of them false alarms (for example, rain = 0 and night sunlight = 0 looked like "stuck sensors").
4. Fixed it: minimum sizes for changes, a check that a step is sudden and lasting, and a better pressure reduction. Flags dropped to 16, and each one has evidence in the data.
5. Built the one-page report and checked it prints on one A4 page.
6. Wrote DECISIONS.md myself and checked every number against the data.