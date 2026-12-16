# Draw your creature

hearth comes with a raccoon's look, in `art/creatures/raccoon.txt`. Any other creature borrows it until you draw one of its own.

1. Copy `art/creatures/raccoon.txt` into `data/identity/`, beside the identity file, and name it after your creature's species, such as `hedgehog.txt`.
2. In the identity file, set `look` to that name (`look = "hedgehog"`), or take the `look` line out so its species chooses.
3. Redraw each picture in your copy, keeping its name and size. The header at the top of the file says what each picture is for.
4. Start hearth. It checks the look as it starts, and says what is wrong if it cannot use it.

## How a picture is drawn

Each picture starts with a line naming it and giving its size in tiles, such as `== resident idle 1 1x1 ==`. A tile is 32 pixels square. Then come its rows, a character for each pixel:

- a character from the palette in `art/palette.toml`, for a color
- `.` for a clear pixel
- `-` for shade, a see-through dark for the shadow it casts

Draw it facing right; the town mirrors it to face left.

## Which pictures it needs

Keep every picture the raccoon has. hearth needs at least the first frame of each:

- its own frames, such as `resident walk 1` and `resident tinker 1`, one for each pose the town uses (`content/map.toml` lists them under `[poses]`)
- `inside`, its face, shown over a building while it is indoors
- furniture with your creature in it, such as `bed asleep` and `beanbag reading 1`, which stands in for that furniture while it sleeps, reads or sits there

More frames with the same name and the next number take turns, as the raccoon's four walking frames do.
