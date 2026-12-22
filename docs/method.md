# How it works, for someone who will be asked

Read this with [sikku.py](../sikku.py) and [kolam_core.py](../kolam_core.py) open. The numbers come from [tools/measure.py](../tools/measure.py), which takes about two minutes, and from [tools/simulate_photos.py](../tools/simulate_photos.py).

## 1. Following the line (`trace`)

Stand half way between two dots, at a **node**. Walk diagonally to the next node. There, either go straight on (a crossing) or bounce off a wall (a bend). Repeat until you are back where you started.

**Why it always comes back:** there are finitely many places and directions, and every step can also be walked backwards in only one way. So two different walks can never merge, and the first place seen twice must be the start. If any stretch is still unused, a second line begins there.

## 2. From the letter R to crossings

R is the 18th letter. 18 is `10010` in binary. Nodes come in groups of four that a quarter turn moves onto each other, so the app sets all four alike. Each group has two settings that keep the line in one piece. The first means 0, the second means 1. R therefore takes five groups, 20 nodes. On the page, **Show my letters** lights them up.

5 bits only have room for 26 letters and a space. Digits and Indian scripts take 7 bits for each sign, after 12 bits that name the script. So one digit moves the whole name to the larger code.

## 3. Two settings for each group

For **one** node this is simple. Cut the line at the node: four loose ends. They can be joined in three ways. One way is the line we had. Of the other two, one gives a single line again, and one splits it in two. So exactly two of three settings keep one line.

For a **group of four** at once we have no proof. We checked 7,249 groups in 200 random kolams of 49 to 121 dots, and it held every time. The tests check it too. If it ever failed, making the name would stop with an error. It could not produce a wrong name.

## 4. The number "minus the crossings"

For a drawing where every crossing has four arms, corners minus edges is always minus the number of crossings. It tells you nothing new for a dot kolam, so the app does not show it. This part is here for anyone who asks about Euler's formula.

## 5. The fixed numbers

**We chose all of them by eye and by trying, on our own pictures.** None comes from a paper or from measuring real kolams. So we moved each one by 20% and read the same 120 imitation photos again (25 dots, hand strays by 2, 3 and 4%). Each cell: right / wrong without a sign / refused. As it is: **94 / 0 / 0**.

| Limit in `kolam_core.py` | Value | What it decides | 20% smaller | 20% larger |
|---|---|---|---|---|
| `CLEAR_FIT` | 0.35 | a place that fits its sign worse than this is marked unsure | 93 / 0 / 0 | 94 / 0 / 2 |
| `CLEAR_LEAD` | 0.3 | a place is marked when the second-best sign comes closer than this | 93 / 0 / 0 | 94 / 0 / 0 |
| `IN_ROWS` | 0.6 | share of the dots that must stand in straight rows | 94 / 0 / 0 | 94 / 0 / 0 |
| `SAME_AFTER_TURN` | 0.9 | share of the clear places that must agree before symmetry helps | 94 / 0 / 0 | 74 / 0 / 0 |
| `OUTSIDE_INK` | 0.4 | ink that counts as a line around the edge | 94 / 0 / 0 | 94 / 0 / 0 |
| `OUTSIDE_SHARE` | 0.7 | share of the edge that must have such a line | 94 / 0 / 0 | 94 / 0 / 0 |
| `MOST_UNSURE` | 0.25 | with more unsure places than this, the picture is refused | 92 / 0 / 6 | 94 / 0 / 0 |

The symmetry of a picture has three more. Here the question is how often turns and mirror lines both come out right, for 120 clean kolams. As it is: **113**.

| Limit | Value | What it decides | 20% smaller | 20% larger |
|---|---|---|---|---|
| `LANDS` | 0.0125 | how near a point must land, as a share of the radius | 120 | 102 |
| `AS_GOOD` | 0.07 | how much worse a higher order may fit | 114 | 112 |
| `CLEAR` | 0.95 | below this score we report no symmetry | 11 | 0 |

A `CLEAR` 20% larger would be above 1, so it would report no symmetry at all. A smaller `CLEAR` is bad: a kolam with quarter turns is nearly its own mirror image, and the app would call it one. An earlier version had 0.015 and 0.85, and was right for only 28 of the 120. This matters only for pictures whose dots the app cannot read. For dot kolams the symmetry is counted from the design, and exact.

Other numbers are sizes, not limits: the search for a strand runs from 0.14 to 0.5 of half the gap between dots, the picture is worked on at 24 pixels per half gap, and 1.2 and 2 set how round the drawn curve is. The dot layouts, diamond and square, were chosen because they are simple and common, not because others are wrong.

The test pictures are new ones, but they come from the same program as those we tried with. Only real photos are a fair test.

## 6. Six words in one sentence each

| Word | Means |
|---|---|
| Homography (found with RANSAC, Fischler and Bolles 1981) | The rule that turns a photo of a flat floor taken at an angle into the view from straight above. Four dots are enough to find it, and we use all of them. |
| Otsu's threshold (1979) | Picks the brightness that best separates ink from floor. |
| Skeleton (Zhang and Suen 1984) | The same line, thinned to one pixel. |
| Spline | A smooth curve through given points. |
| KD-tree | A quick way to find the nearest dot. |
| Minimum spanning tree | The shortest set of links that joins all points. Its longer links show how far apart the points of a line lie. |

## 7. How a card is read

A card has a known layout. The app cuts out the part with the kolam and reads that. It is a shortcut, and it works only for our own cards.

## 8. How a new kolam is made (`random_nodes`)

Start with random crossings and bends, the same for all nodes that the symmetry links. Then go through the groups, try the three settings, and keep one that leaves fewer lines. Stop at one line. It is a search with chance in it. Nothing is learned. Others, such as Naranan and colleagues with their Fibonacci kolams, build by a strict rule. A rule gives a family with a proof; chance gives variety and no proof. We chose variety, because a visitor wants to see many.

## 9. Why only odd numbers of dots

With a half or quarter turn, an even grid can **never** give one line. Color the areas of the drawing like a chessboard: areas with a dot dark, areas without a dot light, outside light. That works for every setting. A line winds around a dark point an odd number of times, and around a light point an even number of times. Now take one line that looks the same after a half or quarter turn. It must wind around the middle an odd number of times. So the middle must be dark: it must hold a dot. On an even grid it does not.

The count agrees: of all 729 quarter-turn settings of a 4 × 4 grid, none gives one line.

## 10. Why hide a name that anyone can read

For the same reason as a monogram. It is a gift and a small riddle, not a lock. It also shows that the choices inside a kolam carry information, which is the mathematics we were asked about. In numbers: 5 bits a letter, up to 39 letters on 441 dots. Section 17 has the error rates. We do not try to make it undetectable.

## 11. How many kolams are there?

Two kolams are the same design if one is the other turned or mirrored. With quarter-turn symmetry:

| Grid | Dots | Settings | One line | Different designs |
|---|---|---|---|---|
| Diamond, 3 across | 5 | 3 | 2 | 2 |
| Diamond, 5 across | 13 | 81 | 24 | 12 |
| Diamond, 7 across | 25 | 19,683 | 3,520 | 1,760 |
| Square, 3 across | 9 | 27 | 12 | 6 |

So small grids repeat soon, and larger ones do not. Half-turn and mirror kolams come on top.

## 12. Words we use

| Word | Means here |
|---|---|
| Design principle | A choice that lets someone else draw the kolam again, or a relative of it: the grid, the crossings and bends, the number of lines, the symmetry |
| Line, loop | One closed line. "Loop" is used in the code. |
| Strand | The short piece of line that passes a node |
| Piece | A part of the drawing that touches no other part |
| Node | The point half way between two neighboring dots |

**From 5 dots to the next in the family:** add one ring of dots around the diamond (5, 13, 25, 41), keep the symmetry, and choose each new group so that one line remains.

## 13. Our words and the literature

| We say | Others say |
|---|---|
| Wall: `\|` or `-` | A two-sided mirror, in Gerdes' mirror curves |
| Crossing or bend at a node | A crossing and its smoothings, in knot theory |
| A list of nodes | Close to the codes of Nagata, Yanagisawa and Waring. Siromoney's array grammars instead describe how a pattern grows. |

We have not compared our code with theirs in a test. See [research.md](research.md).

## 14. Can a one-line kolam have a mirror line?

Yes: the 5-dot kolam has, and the app offers mirror symmetry. But with quarter turns **and** one line, none of the 13-dot and 25-dot diamonds has a mirror line. We counted all of them. That is why such kolams look like a wheel that turns.

## 15. How good is the search?

100 tries for each size, quarter turns, square grid:

| Dots across | 3 | 5 | 7 | 9 | 11 |
|---|---|---|---|---|---|
| Ended with more than one line | 0 | 0 | 0 | 0 | 0 |
| Time for one | 1 ms | 3 ms | 11 ms | 35 ms | 76 ms |

Following the line takes time in proportion to the number of dots, and the search follows it a few times for each group. So the time grows roughly with the square of the number of dots. The search has no guarantee, and it does not pick all designs equally often: it favors those close to a random start. The chance of 0.3 for a sideways move was chosen by trying.

## 16. The curve

Pieces of cubic curves that share direction where they meet, so there are no corners. How strongly they bend may jump a little at a node. Every dot is enclosed because the line always turns around the outside of the grid and passes between any two neighboring dots.

The **number of enclosed areas** of a kolam in one piece is its crossings plus one. That is Euler's formula.

## 16b. The sound

"Hear Kolam" follows the line. A crossing is a drum beat, a turn at the edge a soft tap, and the farther from the middle, the higher the note. The notes are Sa Ri Ga Pa Dha, steps 0, 2, 4, 7 and 9 above the first. South Indian music calls this scale raga Mohanam. We chose it for one plain reason: any two of these five notes sound pleasant together, so every kolam sounds well. It is our idea, and no tradition links kolam to this raga.

## 17. How much damage a name survives

INDIA, 121 dots, 200 tries for each row. "Set at random" means one of the three signs was picked, which is right by luck one time in three.

| Damage | Read right | Refused | Another name |
|---|---|---|---|
| 5% of the nodes set at random | 195 | 5 | 0 |
| 10% | 169 | 31 | 0 |
| 15% | 138 | 62 | 0 |
| 20% | 113 | 87 | 0 |
| 30% | 0 | 200 | 0 |
| One patch of 10%, like a footprint | 186 | 14 | 0 |
| One patch of 25%, like a wet corner | 33 | 167 | 0 |

A wrong choice early in the name changes which settings are asked for later. That is why it fails suddenly and not slowly.

What a node is read as, 25 dots, hand strays by 4% of the gap:

| Drawn | Read as crossing | Read as the right bend | Read as the other bend |
|---|---|---|---|
| Crossing | 752 (144 of them marked) | 24 as a bend (4 marked) | |
| Bend | 5 (4 marked) | 623 (44 marked) | 0 |

So the usual mistake is a crossing taken for a bend. One picture of 1600 × 1600 pixels takes about 0.2 seconds on our laptop.

## 18. How the app knows a name is right

The four nodes of a group say the same thing and vote. At least 8 spare groups are filled from the name itself. If eight random signs had to match, that would happen by luck about once in 256 times. The app also writes the name again and compares it with the picture, which is a much harder test. A standard code such as Reed-Solomon would use the spare places better. We did not know that when we fixed the format, and printed cards must stay readable.

## 19. Where things are

| Change this | Look in |
|---|---|
| How a node is judged in a picture | `read_kolam`, the part "Look at each node" |
| How dots are found | `_find_dots`, `_fit_grid` |
| Names | `sikku.py`, below "Names" |
| Texts | `story.py` |
| The day of a kolam | `player/index.html`: `live()` holds the list `story`, `feast()` moves the ants and birds, `dusk()` starts the next morning |
| Tracing and its score | `player/index.html`: `trace()`, `cover()`, `check()` |
| Card and video | `player/index.html`: `drawCard()` and the button `film` |

`read_kolam` is one long function, and `kolam_core.py` holds sound, files and reading together. It works and is tested, so we left it. Split it when a second person starts to work on reading.

Tests: more than 480, and they run 94% of the lines and branches of the four main files (measured with `coverage`, December 2026). What they miss is mostly the voice and error messages of `kolam.py`.

## 20. What each step of the reading is worth

The same 40 imitation photos of 25-dot kolams for each column. The number of kolams read without one mistake, for a hand that strays by 2%, 3% and 4% of the gap:

| Reader | 2% | 3% | 4% |
|---|---|---|---|
| As it is | 40 | 37 | 17 |
| Without evening out the light | 40 | 37 | 16 |
| Without the correct tilt, only stretch and turn | 36 | 28 | 11 |
| Without help from the symmetry | 39 | 29 | 6 |
| A simple rival: ink in the middle means a crossing, else the side with more ink | 40 | 26 | 4 |
| As it is, on a floor of tiles | 5 | 4 | 1 |

So the symmetry and the tilt earn their place. Evening out the light does almost nothing on these pictures. We keep it for real shadows, which these pictures do not have, and cannot prove yet that it helps there. On neat pictures the simple rival is as good as ours. `tools/measure.py` repeats this.
