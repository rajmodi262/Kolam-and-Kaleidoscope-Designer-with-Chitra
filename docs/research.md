# Research and credits

## Read for this project

These are published sources. **Nobody named here has seen, checked or approved this app.** Where we took an idea for the app from a person's published words, the last table says so.

**The tradition**

- Anni Kumari, [Significance of Kolam in Tamil Culture](https://www.sahapedia.org/significance-of-kolam-tamil-culture), Sahapedia
- Anna Laine, [Complementarity Between Art and Anthropology: Experiences Among Kolam Makers in South India](https://journals.openedition.org/anthrovision/607), Anthrovision, 2013
- Vijaya Nagarajan, *Feeding a Thousand Souls*, Oxford University Press, 2018. We know its main idea from summaries and have not read the whole book.
- Gayathri Ramachandran, [Kolam: Ritual Art that Feeds a Thousand Souls Every Day](https://www.dailygood.org/story/2737/kolam-ritual-art-that-feeds-a-thousand-souls-every-day-gayathri-ramachandran/), DailyGood
- [Ravishankar and Surya VM](https://thebetterindia.com/263547/), two brothers who draw kolams, The Better India

**The mathematics**

- Marcia Ascher, [The Kolam Tradition](https://doi.org/10.1511/2002.13.56), American Scientist 90(1), 2002
- Gift Siromoney, Rani Siromoney and Kamala Krithivasan, array grammars and kolam, Computer Graphics and Image Processing 3, 1974
- Paulus Gerdes, mirror curves, Computers & Mathematics with Applications 17(4-6), 1989
- Kiwamu Yanagisawa and Shojiro Nagata, on the design system of kolam, Forma 22, 2007
- Timothy Waring, sequential encoding of Tamil kolam patterns, Forma 27, 2012
- S. Naranan, T. V. Suresh and Swarna Srinivasan, [Kolam designs based on Fibonacci numbers](https://www.nieuwarchief.nl/serie5/pdf/naw5-2019-20-3-195.pdf), Nieuw Archief voor Wiskunde 5/20(3), 2019. Known from a summary. They build kolams by strict rules; we search with chance.
- Gopalan, [symmetry classification of dot kolams](https://arxiv.org/abs/2304.14134), Journal of Mathematics and the Arts 18, 2024

**The picture reading**

- Nobuyuki Otsu, A threshold selection method from gray-level histograms, IEEE Transactions on Systems, Man, and Cybernetics 9(1), 1979
- T. Y. Zhang and C. Y. Suen, A fast parallel algorithm for thinning digital patterns, Communications of the ACM 27(3), 1984: the skeleton
- Martin Fischler and Robert Bolles, Random sample consensus, Communications of the ACM 24(6), 1981: straightening the grid when some dots are wrong

**How we searched.** In December 2026, with a general web search and arXiv. Words: kolam, sikku, pulli, rangoli, each with mathematics, algorithm, generator, recognition, array grammar, mirror curve, Fibonacci, name, encoding, data. We did not search a library database such as Scopus or JSTOR, and not in Tamil. A proper review would do both.

**Words we are not sure of.** We say "sikku kolam" for a line around dots. Other names, such as *chikku*, *neli* and *kambi*, are in use, and they may mean other things in other places. Nobody who knows has checked our use.

**Close to the name kolam**

- Ramesh and Rajabiyazdi, [Pulli Kolam: A Traditional South Indian Craft Practice for Representing Data](https://arxiv.org/abs/2603.02343), 2026. We found it after making the name kolam. Putting data in a kolam is therefore not our idea alone.

## What is ours and what is not

| Not new | What we added |
|---|---|
| Describing a kolam by its crossings and bends | A generator with a choice of symmetry that shows its rule in plain words |
| Counting lines, symmetry of dot kolams | Reading a dot kolam from a picture, and saying where it is unsure |
| Putting data in a kolam | A name in most Indian scripts as **one** symmetric line, read back from a picture |
| Kolam generators and drawing apps | Story, tracing, name, floor guide and test numbers in one free app |

**Others who make kolam tools.** We found these by web search in December 2026. We know them from the search results and have not run them.

| Project | What it has that we do not |
|---|---|
| [OpenKolam](https://github.com/LogicIncZo/OpenKolam) | An endless canvas that works without internet |
| [dhawal-pandya/kolam](https://github.com/dhawal-pandya/kolam) | Kambi kolams too, all inside the browser, with no server to wait for |
| [macshivadi/kolam](https://github.com/macshivadi/kolam) | One simple page with a new kolam each day |
| [kolam on PyPI](https://pypi.org/project/kolam/) | A library other programs can use, with one-line kolams and video |
| [KolamGenV2](https://github.com/SureshReddy-31/KolamGenV2) | Reads and makes kolams as well, with machine learning |
| [Kolam Grid Studio](https://janaganamana.net/d3/d/index211) | Dragging on the grid itself |

What we did not see in them: a name that can be read back, a floor guide for real flour, the story with sources, and published test numbers. So we are not the only ones, and generating kolams is not our strong point: teaching the hand is.

In a limited search of the web and of papers we found no one-line name kolam that can be read back. That is not proof that there is none.

## What we changed after reading practitioners

| They write | In the app |
|---|---|
| The flour falls from between thumb and forefinger, about an inch above the floor (Sahapedia) | The steps under "Now at your own door" |
| Girls learn by doing, first in notebooks, then small kolams (Laine) | Three levels, a practice sheet with only the dots, and "Only the dots" mode |
| Many patterns grow from one grid by small changes (Krishnaveni, in Sahapedia) | "Change it a little" |
| The line shows the mood of the day, and a first kolam can end in tears (Ramachandran) | "It will look shaky. That is how everyone begins." Your own line is kept as you drew it. |
| No kolam in a house of mourning; rules about closed lines (Sahapedia) | The texts on "Discover" |

## Help we used

Code and texts were written with the help of an AI assistant (Claude). The team directed it, and is responsible for the result. The app itself contains no AI model.

Built with Streamlit, NumPy, SciPy, OpenCV, scikit-image, Matplotlib, svgwrite, streamlit-drawable-canvas, streamlit-mic-recorder, SpeechRecognition and gTTS.

The three sample pictures are our own, drawn by [tools/draw_samples.py](../tools/draw_samples.py). They are simple designs in the style of flower and star kolams, not traditional ones.
