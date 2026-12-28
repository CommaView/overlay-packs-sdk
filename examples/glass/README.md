# Glass: an onroad screen of its own

Glass is an overlay pack that's a whole onroad screen (a pack as a design: CommaView's `docs/overlay-packs.md`),
inspired by an electric car's instrument display. Choose it in the app's **Display › Screen** once it's installed. It's
drawn by the app alone (standalone): nothing is installed on the comma, so it draws on every fork.

What it draws: the road camera as it is, and down the left a card in the app's theme (`theme`: white with dark words
in the light theme, black with white words in the dark one, as Settings › Display › Theme has it now):

- **The gauges.** P R N D (the gear the car's in lit, from `car.gear`; hidden with a runtime that doesn't send it), the
  speed large in Inter and its unit, green arrows either side blinking with the turn signals, the steering wheel in the
  status's colour (blue while openpilot steers, amber while you override) with the set speed beside it, and the
  speed-limit sign of the car's region (a US or Canadian rectangle, else a round sign).
- **The car view.** The road curving as openpilot's path does (`path.right.0` and `path.right.30`), its outer lines and
  its dashed lines passing at the car's speed (`odometer`), the lane's own turning blue while openpilot steers; a
  car-wide blue band from your car up to the lead (or far ahead), as an electric car draws its planned path; your car
  from behind with its blue glass roof; openpilot's two leads where they are (their distance and side offset) with how
  far the nearest is; and a red car in either blind spot. Packs know openpilot's two leads alone, so the other cars
  round you aren't drawn.

Nothing is drawn over the road itself.

Every layer draws only while Glass is the design (`design`): added over another design it draws nothing. The app's
alerts and connection notices draw over it, as on CommaView's own screen.

It's level 4: `car.gear`, `theme` and `path.right.*` came
with it.

`build-overlay.py` writes `overlay.json`; edit that, not the JSON. Preview it in the pack studio, my.commaview.com/studio, as **Its own design**.
