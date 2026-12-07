"""Lane A's narrow variant of BLD-F128, for counting only (never landed): a part left outside a colleague's name is kept as a
person's only if one of its words is in our name tables. Applied in the throwaway CI job to lane F's pii/detect.py.
arg: the detect.py to edit in place."""
import sys

p = sys.argv[1]; t = open(p, encoding="utf-8").read()
old = '''        elif (
            name not in d.never_person
'''
new = '''        elif (
            (
                not any(c.priority == 3 for c in over)
                or any(w[2] in table for w in _latin_words(value) for table in _lexicon())
            )
            and name not in d.never_person
'''
assert t.count(old) == 1, "the PERSON branch of _parts is not where lane A expects it"
assert "never = (2,) if f.type" in t, "not lane F's BLD-F128 code"
open(p, "w", encoding="utf-8").write(t.replace(old, new))
print("narrow variant applied")
