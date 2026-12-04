# Name lexicons (KFin recogniser)

Common Indian given names and surnames, used by `pii/detect.py` to recognise person names that the small
English NER model labels as organisations or places. These are public, generic name lists, not records of any
person. Matching a name here only means "tag this as a person before any model call"; it never blocks.

Grow the lists from reviewer corrections (a person name that reached the model untagged). Keep one name per
line, lower case. Names that are also common English words (for example "will", "grace") are left out.

`given_more.txt` and `surnames_more.txt` (BLD-C274) hold names from Tamil Nadu, Kerala, Andhra and Telangana, Karnataka,
Bengal, Odisha, Assam and the north-east, Gujarat, Maharashtra and Goa, and Punjabi, Muslim, Christian and Parsi names, in the
same form. They are lane G's, from general knowledge: no download, no list of real people. A word that is also an everyday
word, a place or a company is left out ("das", "varsha", "kadu"). **New names go into these two files, not into the first
two.** What the first two and the name model find is never given up for a name that only these find (`_more_people`). So a
name that was hidden whole stays whole, whatever is added here.

`devanagari.tsv` (DEC-139 (d), BLD-C247) holds the same kind of names written in Devanagari, one per line with its
kind (`given` or `surname`), and the `stop` words that end a name in Hindi (postpositions, "and", the verbs that
follow a name, the respectful "जी", and the honorifics). Devanagari has no capitals, so a name is a word in the table;
a given name takes one unknown word after it and a surname one before it, never a stop word. Names that are also
everyday Hindi words are left out, as English words are left out of the Latin lists. Other scripts wait for r8.

In lower case (BLD-C251, DEC-142) a name counts only as a known given name followed by a known surname ("ravi kumar"): one word alone never does, since many names are everyday words too.

`ordinary.txt` (BLD-F119) is not a list of names. It holds the words people say beside a number ("folio", "PAN", "number",
"and"). When the assistant or the name model reads "folio 4125557/89 Rameshbhai" as one detail, the number has its own mask
and the rest is hidden as a detail too, except these words and the one-word context words of `pii/patterns.yaml` at its ends.
A hidden value is hidden again all over the idea, so "folio" must not become one. Keep it short, and never add a name, a place
or anything that says something about a person: whatever is not on it stays hidden.
