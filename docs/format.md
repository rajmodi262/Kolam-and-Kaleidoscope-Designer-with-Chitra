# How the app stores a kolam

## The design data (JSON)

`kolam_design.json` holds everything needed to draw the same kolam again.

| Field | Meaning |
|---|---|
| `format` | `echoes-of-kolam/1` |
| `size` | dots across the middle row |
| `dots` | `[x, y]` of every dot. Both numbers are odd, and `y` grows downwards. |
| `nodes` | `[x, y, wall]` for every point half way between two neighboring dots |
| `lines`, `crossings`, `symmetry` | facts to check the result with |
| `number` | the design number, for a new kolam that was not changed by hand |

`wall` is one of three things:

- `x`: two strands cross here.
- `|`: the strands bend away from each other, as if a wall stood between them.
- `-`: the same, with a lying wall.

At the edge of the grid, where there is a dot on one side only, the line always turns back. Nothing is stored for that.

To rebuild it: `sikku.Kolam(size, frozenset(map(tuple, dots)), {(x, y): wall for x, y, wall in nodes})`.

The idea of describing a kolam by what happens between its dots is older than this project. See [research.md](research.md).

## The name format

**This format must never change.** Kolams that people have printed would become unreadable. A test guards it.

1. Plain English letters become capitals.
2. Bits: one for the alphabet, then 5 for each of A to Z and space, or a 12-bit number for the script and then 7 for each character, then zeros to end. Names that mix scripts use 12 bits for each character, as all Indian names did before December 2026. Both ways are read.
3. The grid is square, with an odd number of dots across from 7 to 21. The nodes form groups of four that turn into each other by quarter turns.
4. In a one-line kolam with that symmetry, every group has exactly two settings that keep the line unbroken. That is one bit for each group. This held in all our tests. We have not written a proof.
5. At least 8 spare groups are filled from the name itself. Reading the name back must give the same spare groups, or the app says it found no name.

### Step by step

Coordinates: dots at odd `x` and `y`, `y` downwards, the middle at `(n, n)` for `n` dots across.

1. **Letters.** A to Z are 1 to 26, a space is 27, and 0 ends the name. In 5 bits each, highest bit first. One bit `0` stands in front of all.
2. **Other scripts.** One bit `1`, then the block number in 12 bits (the code point divided by 128, or 31 for plain ASCII), then each character modulo 128 in 7 bits, a space as 127, and 0 to end. If that cannot be done, one bit `1`, then each code point in 12 bits and 0 to end.
3. **Order of the groups.** Nodes have one odd and one even coordinate, between 1 and `2n - 1`. Take the node with the smallest `x`, and among these the smallest `y`. It starts a group, together with its places after one, two and three quarter turns: `(x, y)` becomes `(2n - y, x)`. Take these four out, and go on until none is left. With each quarter turn, `|` becomes `-` and `-` becomes `|`.
4. **The start.** Take `s = (x - n)(y - n)` at every node. If `x` is even: `-` where `s` is 0 or more, otherwise `|`. If `x` is odd: `|` where `s` is 0 or less, otherwise `-`. This is one line.
5. **One bit for each group, in order.** Put `x`, then `|`, then `-` on the first node of the group, with the other three turned as above. Two of the three leave one line in the whole kolam. Bit 0 takes the first of these two, bit 1 the second. Keep it, and go to the next group.

**Example, the name OM.** O is 15 and M is 13, so the bits are `0 01111 01101 00000`, 16 of them. With 8 spare ones that makes 24, more than the 21 groups of a grid of 7. So the grid has 9 dots across and 36 groups, with 20 spare bits. The first nodes of the 36 groups, in order, are:

`xx---|x|-|-xxx|xxx-|x|-|-x-x|---xxxx`

To write this in another language: the spare bits are `random.Random(name).getrandbits(n)` in Python 3. That is the Mersenne Twister MT19937, seeded with the UTF-8 bytes of the name followed by their SHA-512 hash, read as one big number (Python's "version 2" seeding). `name` is the cleaned name, as the letters are written. The number is written with n binary digits, zeros in front, highest digit first, and follows directly after the bits of the name. **To test your version:** the 20 spare bits of OM are `00100010101001110000`.

| Dots across | 7 | 9 | 11 | 13 | 15 | 17 | 19 | 21 |
|---|---|---|---|---|---|---|---|---|
| Groups (bits) | 21 | 36 | 55 | 78 | 105 | 136 | 171 | 210 |

The name is **not secret**. Anyone with this app can read it. "Hidden" means hidden from the eye, not protected.
