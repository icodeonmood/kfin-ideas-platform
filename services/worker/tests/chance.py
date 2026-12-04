"""What the tests that hide things draw their made-up numbers and names from. `conftest` seeds it with the test's own name, so a
test reads the same ones in every run, and no two tests the same ones (BLD-F124). With new ones in each run, train 62 went
red over a file's name that the name model reads another way for about one number in 1,000."""

import random

rng = random.Random()
