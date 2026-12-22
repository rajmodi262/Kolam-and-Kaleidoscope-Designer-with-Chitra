# What works, what does not, and how we know

## Reading a kolam from a picture

We have **no real floor photos yet**. These numbers come from imitation photos made by [tools/simulate_photos.py](../tools/simulate_photos.py): a shaking hand, uneven flour, a rough floor, light from one side, a tilted camera. Real floors also have tiles, shadows, feet and stains, so expect worse.

60 pictures for each row. "Right" means every crossing and bend is right, or the whole name.

| Kolam | Hand strays by | Right | 95% interval | Refused | Wrong, places marked | Wrong, no sign |
|---|---|---|---|---|---|---|
| New, 25 dots | 2% of the gap between dots | 60 | 94 to 100% | 0 | 0 | 0 |
| New, 25 dots | 3% | 55 | 82 to 96% | 0 | 4 | 1 |
| New, 25 dots | 4% | 29 | 36 to 61% | 1 | 30 | 0 |
| New, 25 dots | 5% | 4 | 3 to 16% | 29 | 27 | 0 |
| New, 25 dots | 6% | 1 | 0 to 9% | 48 | 11 | 0 |
| New, 25 dots, flour half as bright | 3% | 26 | 32 to 56% | 2 | 32 | 0 |
| New, 25 dots, very faint flour | 3% | 0 | 0 to 6% | 60 | 0 | 0 |
| The name INDIA, 121 dots | 3% | 60 | 94 to 100% | 0 | 0 | 0 |
| The name INDIA, 121 dots | 4% | 57 | 86 to 98% | 3 | 0 | 0 |
| The name INDIA, 121 dots | 5% | 14 | 14 to 35% | 46 | 0 | 0 |
| The name INDIA, 121 dots | 6% | 0 | 0 to 6% | 60 | 0 | 0 |
| The name INDIA, flour half as bright | 3% | 5 | 4 to 18% | 55 | 0 | 0 |
| The name INDIA, very faint flour | 3% | 0 | 0 to 6% | 60 | 0 | 0 |

Larger kolams, longer names and a lens that bends straight lines (60 pictures each):

| What changes | Right |
|---|---|
| New kolams 9, 13, 17, 21 and 25 dots across, 2% | 60, 60, 60, 57, 58 |
| Random names of 2, 5, 10, 20 and 30 letters, 3% | 60, 60, 59, 57, 53 |
| Lens moves the corners by 3%, 6% and 12%: 25 dots, 2% | 60, 60, 60 |
| The same lens: INDIA, 2% | 60, 57, 3 |

All rows, with the number of single places misread and marked: [reading_test.csv](reading_test.csv). `tools/simulate_photos.py` makes the table again.

What this means:

- With dots 10 cm apart, 3% is 3 mm. That is a careful hand. **Most beginners' floor kolams will not be read without mistakes.** Clear pictures from a screen will.
- Names survive better, because four places say each bit and they vote.
- **A wrong picture almost always carries a warning:** only 1 of the 1,800 pictures was wrong with no place marked. **A single wrong place often does not:** in the 25-dot rows above, 176 places were misread and only 60 of them were marked. Seen the other way: 1.4% of the places without a mark were wrong (116 of 8,088), and 7.5% of those with one (60 of 804). So when the app marks one place, compare the whole kolam, not only that place.
- Reading fails suddenly between 4% and 5%. The app refuses a picture when more than a quarter of its places are unclear, and at 5% many pictures cross that limit at once. From 3% to 4% something else happens: the 25-dot kolams are still read, but 30 instead of 4 of them have a wrong place, with a mark somewhere in the picture.
- With a wide phone lens, stand back and zoom in. A strongly bent picture of a large kolam is refused.
- The app knows three answers for a place: crossing, or one of two bends. A broken line, a double line or two lines that touch have no answer of their own. They come out as one of the three, or as unclear.
- Faint flour is read badly, and very faint flour never. Draw thick lines.
- **Tiles break it.** With dark joints drawn over the same pictures, 5 of 40 very careful kolams were read, not 40 of 40. Use a floor without tiles.
- When a turn is unclear, the app looks at the same place in the other quarters. It still marks the place, because the maker may have changed it on purpose.

## Pictures that are no dot kolam

The app should refuse these. We drew 60 of each kind with the computer (`tools/measure.py`). We have no collection of real photos to test with. The last row is no mistake: a ring around every dot is a kolam with as many lines as dots, and the app says so.

| Picture | Taken for a kolam | Of these, without a warning |
|---|---|---|
| Strokes | 0 | 0 |
| Circles | 0 | 0 |
| Loose dots and strokes | 0 | 0 |
| Grid only | 0 | 0 |
| Grid and strokes | 0 | 0 |
| Grid and petals | 0 | 0 |
| Grid and circles | 0 | 0 |
| Grid with a ring around every dot | 60 | 60 |

## Other limits

| Part | Limit |
|---|---|
| New kolams | Dot kolams with one line only. No flower kolams, no color, no border. Turns of a half or a quarter, or one mirror line. |
| Reading | Square grids of separate round dots, at least 5 in all and at most 25 across, seen from above. Other pictures are only outlined. |
| Symmetry of a picture | Compared with random angles. Below a score of 0.95 we report none, so a slightly crooked drawing counts as having none. |
| Sample pictures | Their numbers are estimates from pixels. |
| Names refused on cards | A short list of rude words, offices and parties, in English, Hindi and Tamil. It can never be complete, so a host should look at cards before showing them. |
| Chitra | A fixed list of commands. Not an AI. Voice needs the internet and goes to Google. |
| Languages | The app is in English. The Tamil and Hindi texts have not been checked by native speakers. |
| Server | The free server sleeps when nobody visits, and takes about a minute to wake. It is not meant for thousands of visitors at once. |

## Never tested

- Real floor photos
- An iPhone, or any real phone in the hand: only phone-sized windows on a computer
- People who are blind, or who cannot use a mouse
- Kolam artists, teachers and other people outside the team
- Cutting or engraving from the DXF file
- Security, by anyone outside the team
- Accessibility, by anyone outside the team. We followed common advice (labels, keyboard, contrast) and claim no standard.

[The test sheet](kit/user-test.md) is ready for this.
